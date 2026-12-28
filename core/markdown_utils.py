"""
core/markdown_utils.py
========================
أدوات تنظيف نص الماركداون الذي يُنتجه الذكاء الاصطناعي قبل عرضه أو تخزينه.

لماذا هذا الملف؟
-----------------
النماذج اللغوية لا تلتزم دائماً بصياغة الماركداون الصحيحة، وأكثر ما يتأثر
بذلك الجداول: تأتي أحياناً كل الصفوف على سطر واحد، أو لا يطابق عدد أعمدة
سطر الفاصل عدد أعمدة الرأس، فيعرضها Streamlit والمُصدِّرات كنص خام.
الإصلاح يتم هنا في بايثون حتى يعمل مع أي محرك AI وأي ملف بيانات، بدل
الاعتماد على التزام النموذج بتعليمات الـ prompt.

لا يعتمد الملف على Streamlit، فيصلح للاستخدام في طبقات ai/ وcore/ وexporters/.
"""


import re
from functools import wraps

from core.logger_config import trace_calls

# سطر الفاصل بين رأس الجدول وصفوفه، مثل: | :--- | ---: |
_SEPARATOR = re.compile(r"\|(?:[ \t]*:?-{3,}:?[ \t]*\|)+")


@trace_calls
def _split_cells(row: str) -> list[str]:
    """خلايا صف جدول واحد بعد إزالة الخط الرأسي من طرفيه."""
    row = row.strip().removeprefix("|").removesuffix("|")
    return [cell.strip() for cell in row.split("|")]


@trace_calls
def _format_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


@trace_calls
def _split_glued_rows(text: str, width: int) -> tuple[list[str], str]:
    """
    تقسيم صفوف ملتصقة على سطر واحد اعتماداً على عدد أعمدة الرأس، لأن
    "| |" وحدها قد تكون حدّاً بين صفين أو خلية فارغة.

    يرجع (الصفوف بصيغة ماركداون، أي نص متبقٍّ بعد الجدول).
    """
    rows = []
    rest = text.strip()
    while rest.startswith("|"):
        parts = rest[1:].split("|", width)
        cells = [c.strip() for c in parts[:width]]
        rest = parts[width].strip() if len(parts) > width else ""
        if any(cells):
            rows.append(_format_row(cells + [""] * (width - len(cells))))
    return rows, rest


@trace_calls
def normalize_markdown_tables(text: str) -> str:
    """
    إعادة بناء جداول الماركداون في النص: كل صف على سطر مستقل، وسطر فاصل
    مطابق لعدد أعمدة الرأس، وسطر فارغ قبل الجدول.

    النص الخالي من الجداول، وكذلك محتوى كتل الكود، يبقى كما هو.
    """
    if not text or "|" not in text:
        return text

    out: list[str] = []
    in_code = False
    in_table = False   # داخل صفوف جدول عولج رأسه بالفعل

    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code

        match = None if in_code else _SEPARATOR.search(line)
        if in_table and stripped.startswith("|"):
            out.append(line)
            continue
        in_table = False

        if not match:
            out.append(line)
            continue

        # الرأس إما على نفس السطر قبل الفاصل، أو على السطر السابق
        head = line[:match.start()].strip()
        if "|" in head:
            start = head.index("|")
            intro, header = head[:start].strip(), head[start:]
            if intro:
                out.append(intro)
        elif not head and out and out[-1].strip().startswith("|"):
            header = out.pop()
        else:
            out.append(line)
            continue

        titles = _split_cells(header)
        width = len(titles)
        aligns = re.findall(r":?-{3,}:?", match.group())
        aligns = (aligns + ["---"] * width)[:width]
        rows, leftover = _split_glued_rows(line[match.end():], width)

        if out and out[-1].strip():
            out.append("")
        out += [_format_row(titles), _format_row(aligns), *rows]
        in_table = not leftover
        if leftover:
            out += ["", leftover]

    return "\n".join(out)


@trace_calls
def fix_story_result(func):
    """
    Decorator لدوال توليد السرد التي ترجع dict يحوي المفتاح "story":
    يُصلح الجداول مرة واحدة عند المصدر، فيصل النص سليماً إلى اللوحات
    والمحادثة والتقارير دون تكرار المعالجة في كل واجهة.
    """
    @wraps(func)
    def wrapper(*args, **kwargs):
        result = func(*args, **kwargs)
        if isinstance(result, dict) and result.get("story"):
            result["story"] = normalize_markdown_tables(result["story"])
        return result

    return wrapper
