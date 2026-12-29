"""
ai/lite_guard.py
================
حواجز حتمية (بلا AI) حول النماذج المحلية الصغيرة (مثل qwen2.5-coder:3b).

القاعدة: النموذج الصغير يكتب SQL بسيطاً، أما عرض الأرقام فيتولاه الكود.
هذه الوحدة لا تعتمد على schema بعينه، وتقدم ثلاث خدمات:

  ensure_year   : يضيف شرط السنة لفلتر شهر بلا سنة (كي لا يُجمع الشهر نفسه من سنتين).
  add_breakdown : يضيف للسؤال التحليلي استعلام توزيع حسب فئة، حتى لا يختلق النموذج تفاصيل.
  guard_answer  : إجابة المحرك المحلي تُبنى من نتائج الاستعلام لا من نص النموذج، لأنه
                  يختلق تفاصيل ووحدات وينسب الأرقام إلى عناوين خاطئة.
"""

import re
import logging
from datetime import date
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

# ── أنماط عامة ──
_ANALYSIS_RE = re.compile(r"حلّ?ل|تحليل|\banaly[sz]|\banalysis\b", re.IGNORECASE)

_MONTH_NUMBER = r"(?:0?[1-9]|1[0-2])"
_COLUMN = r'(?:\w+\.|"[^"]+"\.)?(?:"[^"]+"|\w+)'
_MONTH_FILTER_RE = re.compile(
    rf"(?:EXTRACT\s*\(\s*MONTH\s+FROM\s+(?P<c1>{_COLUMN})\s*\)"
    rf"|MONTH\s*\(\s*(?P<c2>{_COLUMN})\s*\)"
    rf"|date_part\s*\(\s*'month'\s*,\s*(?P<c3>{_COLUMN})\s*\))"
    rf"\s*=\s*(?P<month>{_MONTH_NUMBER})\b",
    re.IGNORECASE)
# وجود أي قيد سنة أو تاريخ صريح في SQL يعني أن النموذج (أو المستخدم) حدد الفترة
_HAS_YEAR_RE = re.compile(r"\bYEAR\b|'(?:19|20)\d\d\b|strftime", re.IGNORECASE)
_ALL_YEARS_RE = re.compile(r"كل السنوات|جميع السنوات|كل الأعوام|all years|every year", re.IGNORECASE)

# أعمدة تصلح للتوزيع، بترتيب الأفضلية
_BREAKDOWN_HINTS = ("الخط", "line", "النوع", "type", "category", "الفئة", "فئة", "القسم", "قسم")

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")

_ACTUAL_RE = re.compile(r"سليم|منفذ|منفّذ|فعلي|actual|good", re.IGNORECASE)
_PLAN_RE = re.compile(r"خطة|خطه|هدف|مستهدف|plan|target", re.IGNORECASE)
_REQUIRED_RE = re.compile(r"مطلوب|required", re.IGNORECASE)
_ID_RE = re.compile(r"رقم|كود|معرف|(^|_)(id|code|no)($|_)", re.IGNORECASE)

# حدود صفوف الجدول حسب طول الإجابة المطلوب
_TABLE_ROWS = {"short": 15, "long": 30}


# ══════════════════════════════════════════════════════════════
#  SQL
# ══════════════════════════════════════════════════════════════

def ensure_year(sql: str, question: str) -> str:
    """
    إضافة شرط السنة لكل فلتر «الشهر = N» إن خلا SQL من أي قيد سنة.
    السنة: المذكورة في السؤال إن كانت واحدة، وإلا أحدث سنة لا يتجاوز فيها
    الشهر تاريخ اليوم. سؤال يذكر عدة سنوات أو «كل السنوات» لا يُمس.
    """
    question = (question or "").translate(_ARABIC_DIGITS)
    if not sql or _HAS_YEAR_RE.search(sql) or _ALL_YEARS_RE.search(question):
        return sql
    years = set(re.findall(r"(?<!\d)(20\d\d)(?!\d)", question))
    if len(years) > 1:
        return sql
    today = date.today()

    def add_year(match) -> str:
        column = match["c1"] or match["c2"] or match["c3"]
        month = int(match["month"])
        year = int(next(iter(years))) if years else today.year - (month > today.month)
        return f"({match[0]} AND EXTRACT(YEAR FROM {column}) = {year})"

    fixed = _MONTH_FILTER_RE.sub(add_year, sql)
    if fixed != sql:
        logger.info("Year filter added to month condition")
    return fixed


def add_breakdown(plan: list, question: str, schema: dict) -> list:
    """
    للسؤال التحليلي الذي جاءت خطته باستعلام إجمالي واحد: نشتق منه استعلام
    توزيع حسب أول عمود فئة مناسب. الاشتقاق للصيغ البسيطة فقط (جدول واحد
    بلا JOIN أو GROUP BY)؛ غير ذلك تُرجع الخطة كما هي.
    """
    if len(plan) != 1 or not _ANALYSIS_RE.search(question or ""):
        return plan
    sql = str(plan[0].get("sql", "")).strip().rstrip(";")
    upper = sql.upper()
    if (not upper.startswith("SELECT ") or upper.count("SELECT") != 1 or "SUM(" not in upper
            or re.search(r"\b(GROUP\s+BY|JOIN|ORDER\s+BY|LIMIT|UNION|HAVING)\b", upper)):
        return plan
    table = re.search(r'\bFROM\s+"?(\w+)"?(?!\s*[,.(])', re.sub(r"EXTRACT\s*\([^)]*\)", "", sql), re.IGNORECASE)
    if not table:
        return plan
    columns = (schema.get(table.group(1)) or {}).get("columns") or {}
    text_columns = [c for c, t in columns.items() if str(t).upper().startswith(("TEXT", "VARCHAR"))]
    column = next(
        (c for hint in _BREAKDOWN_HINTS for c in text_columns if c.lower() == hint), None)
    if column is None:
        return plan
    quoted = '"' + column.replace('"', '""') + '"'
    breakdown = f"SELECT {quoted}, {sql[7:]} GROUP BY {quoted} ORDER BY 2 DESC"
    return plan + [{"title": f"التوزيع حسب {column.replace('_', ' ')}", "sql": breakdown}]


# ══════════════════════════════════════════════════════════════
#  الإجابة المبنية من البيانات
# ══════════════════════════════════════════════════════════════

def _numeric_columns(df) -> list:
    return [c for c in df.columns
            if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])]


def _fmt(value) -> str:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return "—"
    # is_number يشمل أعداد numpy التي لا تُعد int في بايثون
    if pd.api.types.is_number(value) and not pd.api.types.is_bool(value):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return str(value).replace("|", "/")


def _label(column) -> str:
    return str(column).replace("_", " ").replace("|", "/")


def _plan_columns(columns: list) -> tuple:
    """
    (عمود المنفَّذ، عمود الخطة) أو (None, None). الكمية المطلوبة لا تُعد هدفاً:
    هي كمية التعاقد وليست ما يجب تنفيذه في فترة السؤال.
    """
    plan = next((c for c in columns if _PLAN_RE.search(str(c))), None)
    actual = next((c for c in columns if _ACTUAL_RE.search(str(c)) and c != plan
                   and not _REQUIRED_RE.search(str(c))), None)
    return (actual, plan) if actual is not None and plan is not None else (None, None)


def _achievement(actual, target) -> Optional[float]:
    """نسبة التحقيق المئوية؛ None لو الهدف صفر أو سالب أو إحدى القيمتين مفقودة."""
    if pd.isna(actual) or pd.isna(target) or target <= 0:
        return None
    return actual / target * 100


def _ratios(row: dict) -> list:
    """نسبة التحقيق والفارق لصف إجمالي واحد."""
    actual, plan = _plan_columns(list(row))
    if actual is None:
        return []
    ratio = _achievement(row[actual], row[plan])
    if ratio is None:
        return []
    gap = row[plan] - row[actual]
    word = "العجز" if gap > 0 else "الزيادة"
    return [f"• نسبة التحقيق من الخطة: **{ratio:.1f}%**، و{word} **{_fmt(abs(gap))}**."]


def _highlights(df, label, actual, plan) -> list:
    """أعلى وأدنى نسبة تحقيق وأكبر عجز بين صفوف التوزيع."""
    rows = [(r[label], _achievement(r[actual], r[plan]), r[plan] - r[actual])
            for r in df.to_dict(orient="records")]
    rows = [r for r in rows if r[1] is not None]
    if len(rows) < 2:
        return []
    best = max(rows, key=lambda r: r[1])
    worst = min(rows, key=lambda r: r[1])
    name = _label(label)
    lines = [f"• أعلى تحقيق: {name} **{_fmt(best[0])}** بنسبة **{best[1]:.1f}%**.",
             f"• أدنى تحقيق: {name} **{_fmt(worst[0])}** بنسبة **{worst[1]:.1f}%**."]
    deficit = max(rows, key=lambda r: r[2])
    if deficit[2] > 0:
        lines.append(f"• أكبر عجز: {name} **{_fmt(deficit[0])}** بمقدار **{_fmt(deficit[2])}**.")
    return lines


def build_answer(datasets: list, answer_length: str = "short") -> str:
    """
    صياغة إجابة Markdown من البيانات نفسها: قيم الصف الواحد ونسبها، أو جدول.
    الجدول الذي فيه منفَّذ وخطة يُضاف له عمود نسبة التحقيق وأبرز الملاحظات.
    """
    max_rows = _TABLE_ROWS.get(answer_length, _TABLE_ROWS["short"])
    parts = []
    for ds in datasets:
        df = ds["df"]
        block = [f"**{ds['title']}**"]
        # التجميع بلا صفوف مطابقة يرجع صفاً كله NULL، فيُعامل كالنتيجة الفارغة
        if df.empty or bool(df.isna().all().all()):
            block.append("لا توجد بيانات مطابقة للشروط.")
        elif df.shape == (1, 1):
            # قيمة واحدة: عنوان الاستعلام أوضح من اسم عمود مثل total
            block = [f"{ds['title']}: **{_fmt(df.iloc[0, 0])}**"]
        elif len(df) == 1:
            row = df.to_dict(orient="records")[0]
            block += [f"• {_label(c)}: **{_fmt(v)}**" for c, v in row.items()]
            block += _ratios(row)
        else:
            columns = list(df.columns)
            numeric = _numeric_columns(df)
            actual, plan = _plan_columns(numeric)
            label = next((c for c in columns if c not in numeric), None)
            headers = [_label(c) for c in columns] + (["نسبة التحقيق"] if actual is not None else [])
            table = ["| " + " | ".join(headers) + " |", "|" + " --- |" * len(headers)]
            for row in df.head(max_rows).to_dict(orient="records"):
                cells = [str(row[c]) if _ID_RE.search(str(c)) else _fmt(row[c]) for c in columns]
                if actual is not None:
                    ratio = _achievement(row[actual], row[plan])
                    cells.append("—" if ratio is None else f"{ratio:.1f}%")
                table.append("| " + " | ".join(cells) + " |")
            block.append("\n".join(table))
            if len(df) > max_rows:
                block.append(f"معروض أول {max_rows} صفاً من {len(df)}.")
            if actual is not None and label is not None:
                block += _highlights(df, label, actual, plan)
        parts.append("\n\n".join(block))
    return "\n\n".join(parts)


def guard_answer(send_result: dict, text: str, question: str, datasets: list,
                 answer_length: str = "short") -> str:
    """
    إرجاع الإجابة المبنية من البيانات بدل نص النموذج المحلي (text). تُزال علامة
    truncated كي لا يُلحق تحذير القطع بإجابة كاملة. أي خلل أثناء البناء يُبقي
    نص النموذج (الحارس لا يُفشل السؤال).
    """
    try:
        answer = build_answer(datasets, answer_length)
        send_result["truncated"] = False
        return answer
    except Exception as e:
        logger.warning("Data-built answer failed, keeping model text: %s", e)
        return text
