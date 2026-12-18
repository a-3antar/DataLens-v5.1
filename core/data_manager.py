"""
core/data_manager.py
====================
تنظيف ومعالجة البيانات وحفظها في project.db.
يعمل فوق FileManager و ProjectDB.

الوظائف الرئيسية:
- تحميل ملف من الذاكرة (load_file) وإعادة تحديثه (refresh_from_bytes).
- تغيير نوع عمود، تصفية الصفوف، معالجة النصوص والقيم الفارغة.
- حذف الصفوف الفارغة، المعاينة، وإحصاءات الأعمدة حسب نوعها.

ملاحظات تصميمية مهمة:
- load_file يستدعي db.add_file() لتسجيل الملف في source_files
  حتى يتمكن QueryEngine من تحميل الجداول عبر get_files().
- fill_nulls يفحص صحة strategy قبل فحص null_count == 0.
- filter_rows تحوّل القيمة المُدخلة (نصية دائماً من واجهة Streamlit)
  إلى نوع العمود الفعلي (رقمي/تاريخ/منطقي) قبل المقارنة.
- get_stats تكتشف نوع العمود فعلياً (رقمي/تاريخ/نصي) وتُرجع إحصاءات
  مناسبة لكل نوع.
- _basic_clean تقصّ المسافات الزائدة من قيم الأعمدة النصية عند التحميل
  حتى تتطابق قيم فلاتر لوحات المعلومات مع شروط WHERE التي يكتبها الـ AI.

🆕 أسماء الأعمدة بين الملف الخام والجدول المحفوظ:
------------------------------------------------------
_basic_clean يغيّر أسماء الأعمدة (strip + مسافة → "_" + lower)، فتصبح
الأسماء المسجَّلة في source_files.selected_columns مختلفة عن أسماء
الملف الخام (مثل "القسم الفعلي" ← "القسم_الفعلي"). لذلك:
  - الرفع الأول: المستخدم يختار الأعمدة بأسماء الملف الخام، فتُقرأ
    بها مباشرة عبر read_bytes (كما كان).
  - التحديث (refresh_from_bytes): لا يمكن تمرير الأسماء المسجَّلة
    لـ read_bytes (كانت تسبب خطأ "أعمدة غير موجودة" مع أن الملف
    نفسه). بدلاً من ذلك يُقرأ الملف كاملاً، ينظَّف، ثم تُصفّى الأعمدة
    بعد التنظيف عبر _select_columns_after_clean بعد توحيد الأسماء
    المسجَّلة بنفس دالة التنظيف (_normalize_col_name) — فتعمل سواء
    سُجّلت الأسماء بصيغتها الأصلية أو المنظَّفة.

🆕 تذكّر خطوات التنظيف وإعادة تطبيقها عند التحديث:
------------------------------------------------------
كل عملية تنظيف يدوية ناجحة (تغيير نوع، تصفية صفوف، حذف صفوف فارغة،
تنظيف نصوص، تعبئة فراغات) تُسجَّل كخطوة في project.db (جدول
cleaning_steps — راجع core/project_db.py) بإعداداتها وليس بنتائجها
(مثلاً strategy="mean" فيُعاد حسابه على البيانات الجديدة).
  - منطق كل عملية موحَّد في _apply_op(df, op, column, params): دالة تعمل
    على DataFrame في الذاكرة فقط (لا حفظ ولا تسجيل)، فتستخدمها العمليات
    الفردية (التي تحفظ وتسجّل) وإعادة التطبيق عند التحديث بنفس الشيفرة.
  - refresh_from_bytes(replay_steps=...):
        "replay"         → (الافتراضي) تُطبَّق الخطوات المفعّلة بالترتيب بعد
                            التنظيف الأولي، ثم يُحفظ الجدول مرة واحدة.
        "skip"           → لا تُطبَّق هذه المرة وتبقى الخطوات محفوظة.
        "skip_and_clear" → لا تُطبَّق ويُمسح سجل الخطوات بعد نجاح الحفظ.
    الخطوة التي تفشل (مثل عمود لم يعد موجوداً) تُتخطّى وتُكمل البقية،
    ويرجع steps_applied وsteps_skipped (مع السبب) للتقرير في الواجهة.
  - الرفع الأول (load_file) لجدول بنفس الاسم يمسح خطواته القديمة.
  - فشل تسجيل الخطوة لا يفشّل العملية نفسها (يُسجَّل في اللوج فقط).

🆕 تحويل العمود إلى int:
-------------------------
لو لم تكن كل القيم الفعلية أعداداً صحيحة (مثل 12.5)، يبقى العمود float بدل
خطأ "cannot safely cast"، ويرجع "kept_as": "float" مع "message" يعرضه
ui/data.py كتحذير. القيم النصية التي لا تُحوَّل لرقم تصبح فارغة (كما
كان دائماً) لكن يُبلَّغ عددها الآن في "lost_values"/"message".
"""


from core.logger_config import trace_calls

import json
import logging
from typing import Optional

import numpy as np
import pandas as pd

from core.file_manager import FileManager
from core.project_db   import ProjectDB

logger = logging.getLogger(__name__)

# عمليات تنظيف النصوص: اسم العملية المسجَّلة ← دالة pandas str
_TEXT_OPS = {
    "strip_text"     : "strip",
    "capitalize_text": "capitalize",
    "uppercase_text" : "upper",
    "lowercase_text" : "lower",
}
_TEXT_OP_LABELS = {
    "strip_text"     : "إزالة المسافات (Strip)",
    "capitalize_text": "حرف أول كبير (Capitalize)",
    "uppercase_text" : "أحرف كبيرة (UPPER)",
    "lowercase_text" : "أحرف صغيرة (lower)",
}
_DROP_MODE_LABELS = {
    "all": "حذف الصفوف الفارغة كلياً",
    "any": "حذف الصفوف التي فيها أي قيمة فارغة",
}


class DataManager:
    """
    تنظيف البيانات وحفظها في project.db.

    الاستخدام:
        dm = DataManager(db, file_manager)
        dm.load_file("f001", ".xlsx", "sales", sheet="Sheet1")
        dm.change_dtype("sales", "amount", "float")
        dm.fill_nulls("sales", "amount", "mean")
        dm.drop_empty_rows("sales", mode="all")
    """

    # الـ strategies الصحيحة — نعرفها هنا لإعادة الاستخدام
    VALID_STRATEGIES = {"mean", "median", "mode", "zero", "value"}
    # طرق حذف الصفوف الفارغة المدعومة
    VALID_DROP_MODES = {"all", "any", "column"}
    # 🆕 أوضاع التعامل مع خطوات التنظيف المسجَّلة عند تحديث الملف
    VALID_REPLAY_MODES = {"replay", "skip", "skip_and_clear"}

    @trace_calls
    def __init__(self, db: ProjectDB, fm: FileManager):
        self.db = db
        self.fm = fm

    # ──────────────────────────────────────────────────────────
    #  تحميل ملف وحفظ البيانات النظيفة
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _mark_knowledge_stale(self, table_alias: str) -> None:
        """وسم معرفة الجدول stale بعد تعديل بياناته (تلميح فقط بلا حساب؛ لا يكسر أي عملية)."""
        try:
            from core.knowledge_manager import KnowledgeManager
            KnowledgeManager(self.db).mark_stale(table_alias)
        except Exception as e:
            logger.debug("mark_knowledge_stale skipped: %s", e)

    @staticmethod
    @trace_calls
    def _normalize_col_name(name) -> str:
        """
        توحيد اسم عمود بنفس قاعدة _basic_clean بالضبط (strip + مسافة
        → "_" + lower) — مصدر واحد للقاعدة حتى لا تتباعد النسختان.
        """
        return str(name).strip().replace(" ", "_").lower()

    @trace_calls
    def _store_dataframe(
        self,
        df           : pd.DataFrame,
        table_alias  : str,
        extension    : str,
        sheet        : Optional[str],
        selected_cols: Optional[list],
        original_name: str,
        file_id      : Optional[str],
    ) -> dict:
        """
        الجزء المشترك بين الرفع الأول والتحديث: تنظيف أولي + حفظ في
        project.db + تسجيل الملف في source_files. يستقبل df خاماً
        (قبل _basic_clean) ويرجع نفس شكل نتيجة load_file.
        """
        df = self._basic_clean(df)
        return self._save_clean_and_register(
            df, table_alias, extension, sheet, selected_cols, original_name, file_id,
        )

    @trace_calls
    def _save_clean_and_register(
        self,
        df           : pd.DataFrame,
        table_alias  : str,
        extension    : str,
        sheet        : Optional[str],
        selected_cols: Optional[list],
        original_name: str,
        file_id      : Optional[str],
    ) -> dict:
        """حفظ DataFrame منظَّف فعلياً وتسجيل الملف (لا تنظيف إضافي هنا)."""
        try:
            self.db.save_clean_data(table_alias, df)
        except Exception as e:
            logger.error("save_clean_data error: %s", e)
            return {"ok": False, "error": str(e)}

        import uuid as _uuid
        record_id = file_id or str(_uuid.uuid4())
        try:
            self.db.add_file(
                file_id         = record_id,
                original_name   = original_name or f"{table_alias}{extension}",
                table_alias     = table_alias,
                selected_sheet  = sheet,
                selected_columns= selected_cols or list(df.columns),
            )
        except Exception as e:
            logger.debug("add_file skipped (already exists?): %s", e)

        logger.info("table saved: '%s' — %d rows, %d cols", table_alias, len(df), len(df.columns))
        return {"ok": True, "rows": len(df), "cols": len(df.columns), "file_id": record_id}

    @trace_calls
    def load_file(
        self,
        file_bytes : bytes,
        extension  : str,
        table_alias: str,
        sheet      : Optional[str] = None,
        columns    : Optional[list] = None,
        original_name: str = "",
        file_id    : Optional[str] = None,
    ) -> dict:
        """
        قراءة ملف من الذاكرة (بدون أي نسخة على القرص) + تنظيف أولي +
        حفظ في project.db — يُستخدم للرفع الأول. `columns` هنا بأسماء
        الملف الخام كما اختارها المستخدم (تُقرأ بها مباشرة).

        🆕 الرفع الأول يبدأ سجل خطوات التنظيف من جديد: أي خطوات قديمة
        لجدول بنفس الاسم تُمسح بعد نجاح الحفظ.

        يرجع: {"ok": True, "rows": N, "cols": M}
        """
        result = self.fm.read_bytes(file_bytes, extension, sheet, columns)
        if not result["ok"]:
            return result

        stored = self._store_dataframe(
            result["df"], table_alias, extension, sheet, columns, original_name, file_id,
        )
        if stored.get("ok"):
            try:
                self.db.clear_cleaning_steps(table_alias)
            except Exception as e:
                logger.warning("clear_cleaning_steps after load skipped (%s): %s", table_alias, e)
        return stored

    @trace_calls
    def _basic_clean(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        تنظيف أولي تلقائي لكل DataFrame عند التحميل:
        - حذف الصفوف والأعمدة الفارغة كلياً.
        - توحيد أسماء الأعمدة (strip + مسافة → "_" + lower).
        - قصّ المسافات الزائدة من بداية/نهاية قيم الأعمدة النصية، حتى
          تتطابق القيم المعروضة في فلاتر اللوحات مع القيم التي يكتبها
          الـ AI في شروط WHERE. القيم غير النصية تبقى كما هي.
        """
        df = df.dropna(how="all")
        df = df.dropna(axis=1, how="all")
        df.columns = [self._normalize_col_name(c) for c in df.columns]

        for col in df.columns:
            if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
                df[col] = df[col].map(lambda v: v.strip() if isinstance(v, str) else v)

        return df.reset_index(drop=True)

    @trace_calls
    def _select_columns_after_clean(self, df: pd.DataFrame, wanted: Optional[list]) -> dict:
        """
        🆕 تصفية أعمدة DataFrame منظَّف بحسب قائمة الأعمدة المسجَّلة
        للجدول. القائمة تُوحَّد أسماؤها بنفس قاعدة التنظيف أولاً، فتعمل
        سواء سُجّلت بالاسم الأصلي ("القسم الفعلي") أو المنظَّف
        ("القسم_الفعلي").

        - لا قائمة مسجَّلة → كل الأعمدة.
        - عمود مسجَّل غير موجود في الملف الجديد → يُتجاهل مع تحذير في
          اللوج (الملف المحدَّث قد يكون حذف عموداً فعلاً).
        - لا يتطابق أي عمود إطلاقاً → خطأ واضح بدل جدول فارغ.
        """
        if not wanted:
            return {"ok": True, "df": df}

        wanted_clean = [self._normalize_col_name(c) for c in wanted]
        available = set(df.columns)
        keep = [c for c in wanted_clean if c in available]
        missing = [c for c in wanted_clean if c not in available]

        if not keep:
            return {
                "ok": False,
                "error": "لا يوجد أي عمود من الأعمدة المسجَّلة للجدول في الملف الجديد "
                         "— تأكد أنك اخترت نفس الملف/الشيت",
            }
        if missing:
            logger.warning("refresh: columns missing in new file (ignored): %s", missing)

        return {"ok": True, "df": df[keep]}

    # ──────────────────────────────────────────────────────────
    #  🆕 تنفيذ العمليات (DataFrame في الذاكرة) + تسجيل الخطوات
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _record_step(self, table_alias: str, op: str, column: Optional[str], params: dict) -> None:
        """تسجيل خطوة ناجحة في السجل. أي فشل يُسجَّل في اللوج فقط ولا يفشّل العملية."""
        try:
            safe = json.loads(json.dumps(params or {}, ensure_ascii=False, default=str))
            self.db.add_cleaning_step(table_alias, op, column, safe)
        except Exception as e:
            logger.warning("record cleaning step skipped (%s.%s, %s): %s", table_alias, column, op, e)

    @trace_calls
    def _apply_op(self, df: pd.DataFrame, op: str, column: Optional[str], params: Optional[dict]) -> dict:
        """
        تطبيق عملية تنظيف واحدة على DataFrame في الذاكرة (لا حفظ ولا تسجيل).
        المصدر الوحيد لمنطق العمليات: تستخدمه العمليات الفردية وإعادة
        التطبيق عند تحديث الملف.

        كل عملية تحسب النتيجة كاملة قبل تعديل df، فلا يبقى df معدَّلاً جزئياً
        عند الفشل.

        يرجع: {"ok": True, "df": DataFrame, ...معلومات خاصة بالعملية}
               أو {"ok": False, "error": "..."}
        معلومات العمليات: change_dtype → kept_as/message/lost_values،
        filter_rows وdrop_empty_rows → before/after، fill_nulls → filled
        (+ noop=True حين لا فراغات).
        """
        params = params or {}
        try:
            # ── عمليات لا تشترط عموداً ──
            if op == "drop_empty_rows":
                mode = params.get("mode", "all")
                if mode not in self.VALID_DROP_MODES:
                    return {"ok": False, "error": f"طريقة غير مدعومة: {mode}"}
                before = len(df)
                if mode == "column":
                    if not column:
                        return {"ok": False, "error": "يجب تحديد عمود لهذه الطريقة"}
                    if column not in df.columns:
                        return {"ok": False, "error": f"العمود '{column}' غير موجود"}
                    out = df[df[column].notna()]
                elif mode == "any":
                    out = df.dropna(how="any")
                else:
                    out = df.dropna(how="all")
                out = out.reset_index(drop=True)
                return {"ok": True, "df": out, "before": before, "after": len(out)}

            # ── عمليات تشترط عموداً موجوداً ──
            if op == "fill_nulls":
                strategy = params.get("strategy")
                if strategy not in self.VALID_STRATEGIES:
                    return {"ok": False, "error": f"strategy غير مدعوم: {strategy}"}
                if strategy == "value" and params.get("value") is None:
                    return {"ok": False, "error": "يجب تحديد value مع strategy='value'"}

            if op not in ("change_dtype", "filter_rows", "fill_nulls") and op not in _TEXT_OPS:
                return {"ok": False, "error": f"عملية غير معروفة: {op}"}
            if not column or column not in df.columns:
                return {"ok": False, "error": f"العمود '{column}' غير موجود"}

            if op == "change_dtype":
                return self._op_change_dtype(df, column, params.get("new_type"))
            if op == "filter_rows":
                return self._op_filter_rows(df, column, params.get("operator"), params.get("value"))
            if op == "fill_nulls":
                return self._op_fill_nulls(df, column, params.get("strategy"), params.get("value"))

            # تنظيف النصوص
            s = df[column].astype(str)
            method = _TEXT_OPS[op]
            if method == "strip":
                new_col = s.str.strip()
            elif method == "capitalize":
                new_col = s.str.capitalize()
            elif method == "upper":
                new_col = s.str.upper()
            else:
                new_col = s.str.lower()
            df[column] = new_col
            return {"ok": True, "df": df}

        except Exception as e:
            logger.error("_apply_op error (%s.%s): %s", op, column, e)
            return {"ok": False, "error": str(e)}

    @trace_calls
    def _op_change_dtype(self, df: pd.DataFrame, column: str, new_type: str) -> dict:
        """تغيير نوع عمود (راجع توثيق الوحدة لسلوك int)."""
        series = df[column]
        extra: dict = {}

        if new_type in ("int", "float"):
            num = pd.to_numeric(series, errors="coerce").astype(float)
            lost = int((num.isna() & series.notna()).sum())
            if lost:
                extra["lost_values"] = lost
                extra["message"] = f"تنبيه: {lost} قيمة لم تُحوَّل إلى رقم وصارت فارغة"

            if new_type == "float":
                new_col = num
            else:
                valid = num.dropna()
                with np.errstate(invalid="ignore"):
                    non_integral = int((~(np.isfinite(valid) & (valid % 1 == 0))).sum())
                if non_integral == 0:
                    new_col = num.astype("Int64")
                else:
                    new_col = num
                    extra["kept_as"] = "float"
                    msg = (f"تعذّر التحويل إلى int لأن العمود يحتوي {non_integral} قيمة عشرية "
                           f"— أُبقي العمود float")
                    extra["message"] = msg + ("؛ " + extra["message"] if extra.get("message") else "")
        elif new_type == "str":
            new_col = series.astype(str)
        elif new_type == "date":
            # نُبقي النوع datetime64 فعلياً (وليس نصاً منسقاً) حتى
            # تعمل دوال التاريخ في DuckDB (مثل DATE_TRUNC) مباشرة
            # بدون الحاجة لأي CAST يدوي من الذكاء الاصطناعي.
            new_col = pd.to_datetime(series, errors="coerce")
        elif new_type == "bool":
            new_col = series.astype(bool)
        else:
            return {"ok": False, "error": f"نوع غير مدعوم: {new_type}"}

        df[column] = new_col
        return {"ok": True, "df": df, **extra}

    @trace_calls
    def _op_filter_rows(self, df: pd.DataFrame, column: str, operator: str, value: object) -> dict:
        """تصفية الصفوف (القيمة تُحوَّل لنوع العمود أولاً)."""
        before = len(df)
        coerced_value, coerce_error = self._coerce_filter_value(df[column], operator, value)
        if coerce_error:
            return {"ok": False, "error": coerce_error}

        if operator == "==":
            out = df[df[column] == coerced_value]
        elif operator == "!=":
            out = df[df[column] != coerced_value]
        elif operator == ">":
            out = df[df[column] > coerced_value]
        elif operator == "<":
            out = df[df[column] < coerced_value]
        elif operator == ">=":
            out = df[df[column] >= coerced_value]
        elif operator == "<=":
            out = df[df[column] <= coerced_value]
        elif operator == "contains":
            out = df[df[column].astype(str).str.contains(str(coerced_value), na=False)]
        else:
            return {"ok": False, "error": f"عملية غير مدعومة: {operator}"}

        out = out.reset_index(drop=True)
        return {"ok": True, "df": out, "before": before, "after": len(out)}

    @trace_calls
    def _op_fill_nulls(self, df: pd.DataFrame, column: str, strategy: str, value: object) -> dict:
        """تعبئة الفراغات. لا فراغات → noop (لا حفظ ولا تسجيل في العملية الفردية)."""
        null_count = int(df[column].isna().sum())
        if null_count == 0:
            return {"ok": True, "df": df, "filled": 0, "noop": True}

        if strategy == "mean":
            fill_val = df[column].mean()
        elif strategy == "median":
            fill_val = df[column].median()
        elif strategy == "mode":
            fill_val = df[column].mode()[0]
        elif strategy == "zero":
            fill_val = 0
        else:  # value
            fill_val = value

        df[column] = df[column].fillna(fill_val)
        return {"ok": True, "df": df, "filled": null_count}

    @trace_calls
    def _execute_op(self, table_alias: str, op: str, column: Optional[str], params: dict) -> dict:
        """
        عملية فردية كاملة: تحميل الجدول ← تطبيق ← حفظ ← وسم المعرفة stale ←
        تسجيل الخطوة. يرجع نتيجة _apply_op بدون "df" (ومعها noop لو لا تغيير).
        """
        df = self.db.get_clean_data(table_alias)
        if df is None:
            return {"ok": False, "error": f"الجدول '{table_alias}' غير موجود"}

        result = self._apply_op(df, op, column, params)
        if not result["ok"]:
            return result

        info = {k: v for k, v in result.items() if k not in ("df", "ok")}
        if info.get("noop"):
            return {"ok": True, **info}

        try:
            self.db.save_clean_data(table_alias, result["df"])
        except Exception as e:
            logger.error("%s save error: %s", op, e)
            return {"ok": False, "error": str(e)}

        self._mark_knowledge_stale(table_alias)
        self._record_step(table_alias, op, column, params)
        return {"ok": True, **info}

    @trace_calls
    def _replay_steps(self, df: pd.DataFrame, steps: list) -> tuple:
        """
        إعادة تطبيق خطوات مسجَّلة بالترتيب على DataFrame في الذاكرة. الخطوة
        الفاشلة تُتخطّى وتُكمل البقية.
        يرجع (df, applied, skipped): applied = [{"id","text"}]،
        skipped = [{"id","text","reason"}].
        """
        applied, skipped = [], []
        for step in steps:
            text = self.describe_step(step)
            res = self._apply_op(df, step["op"], step.get("column_name"), step.get("params"))
            if res["ok"]:
                df = res["df"]
                applied.append({"id": step["id"], "text": text})
            else:
                skipped.append({"id": step["id"], "text": text, "reason": res.get("error", "")})
                logger.warning("replay step skipped (%s): %s", text, res.get("error"))
        return df, applied, skipped

    @staticmethod
    @trace_calls
    def describe_step(step: dict) -> str:
        """وصف عربي قصير لخطوة مسجَّلة (للعرض في الواجهة وتقارير التحديث)."""
        op = step.get("op")
        col = step.get("column_name") or ""
        p = step.get("params") or {}
        if op == "change_dtype":
            return f"تغيير نوع «{col}» إلى {p.get('new_type')}"
        if op == "filter_rows":
            return f"تصفية الصفوف: «{col}» {p.get('operator')} {p.get('value')}"
        if op == "drop_empty_rows":
            mode = p.get("mode", "all")
            if mode == "column":
                return f"حذف الصفوف التي «{col}» فيها فارغ"
            return _DROP_MODE_LABELS.get(mode, "حذف الصفوف الفارغة")
        if op in _TEXT_OP_LABELS:
            return f"{_TEXT_OP_LABELS[op]} على «{col}»"
        if op == "fill_nulls":
            strategy = p.get("strategy")
            extra = f" = {p.get('value')}" if strategy == "value" else ""
            return f"تعبئة فراغات «{col}» ({strategy}{extra})"
        return str(op)

    # ──────────────────────────────────────────────────────────
    #  تغيير نوع البيانات
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def change_dtype(self, table_alias: str, column: str, new_type: str) -> dict:
        """
        تغيير نوع عمود وحفظ التعديل.
        الأنواع المدعومة: int | float | str | date | bool

        🆕 int: لو وُجدت قيم عشرية يبقى العمود float دون خطأ، ويرجع
        {"ok": True, "kept_as": "float", "message": "..."}.
        قد يرجع أيضاً "lost_values"/"message" لقيم لم تُحوَّل لأرقام.
        """
        result = self._execute_op(table_alias, "change_dtype", column, {"new_type": new_type})
        if result["ok"]:
            logger.info("dtype changed: %s.%s -> %s%s", table_alias, column, new_type,
                        f" (kept {result['kept_as']})" if result.get("kept_as") else "")
        return result

    # ──────────────────────────────────────────────────────────
    #  تصفية الصفوف
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _coerce_filter_value(self, col: pd.Series, operator: str, raw_value: object):
        """
        تحويل القيمة المُدخلة (نصية دائماً من st.text_input) إلى نوع
        العمود الفعلي قبل المقارنة — يمنع "Invalid comparison between
        dtype=int64 and str" على الأعمدة الرقمية، ويمنع مقارنة صامتة
        فارغة النتيجة على أعمدة التاريخ (نص مقابل Timestamp).

        "contains" مستثناة عمداً (تعمل دائماً على تمثيل نصي للعمود).

        يرجع: (القيمة المُحوَّلة, رسالة خطأ أو None)
        """
        if operator == "contains":
            return raw_value, None

        if pd.api.types.is_datetime64_any_dtype(col):
            converted = pd.to_datetime(raw_value, errors="coerce")
            if pd.isna(converted):
                return None, f"القيمة '{raw_value}' ليست تاريخاً صالحاً لهذا العمود"
            return converted, None

        if pd.api.types.is_bool_dtype(col):
            normalized = str(raw_value).strip().lower()
            if normalized in ("true", "1", "yes", "نعم", "صح"):
                return True, None
            if normalized in ("false", "0", "no", "لا", "خطأ"):
                return False, None
            return None, f"القيمة '{raw_value}' ليست قيمة منطقية صالحة (true/false)"

        if pd.api.types.is_integer_dtype(col) or pd.api.types.is_float_dtype(col):
            try:
                num = float(raw_value)
            except (TypeError, ValueError):
                return None, f"القيمة '{raw_value}' ليست رقماً صالحاً لهذا العمود"
            if pd.api.types.is_integer_dtype(col) and num.is_integer():
                return int(num), None
            return num, None

        # عمود نصي عادي — بدون تحويل
        return raw_value, None

    @trace_calls
    def filter_rows(
        self,
        table_alias: str,
        column     : str,
        operator   : str,
        value      : object,
    ) -> dict:
        """
        تصفية الصفوف وحفظ النتيجة.
        العمليات المدعومة: == | != | > | < | >= | <= | contains
        """
        result = self._execute_op(
            table_alias, "filter_rows", column, {"operator": operator, "value": value},
        )
        if result["ok"]:
            logger.info("filter_rows: %s — %d -> %d rows", table_alias, result["before"], result["after"])
        return result

    # ──────────────────────────────────────────────────────────
    #  حذف الصفوف الفارغة
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def drop_empty_rows(
        self,
        table_alias: str,
        mode       : str = "all",
        column     : Optional[str] = None,
    ) -> dict:
        """
        حذف الصفوف الفارغة من الجدول.

        mode:
            "all"    — يُحذف الصف فقط لو كل أعمدته فارغة معاً.
            "any"    — يُحذف الصف لو أي عمود فيه قيمة فارغة (أكثر صرامة).
            "column" — يُحذف الصف فقط لو كان عمود محدد (column) فارغاً.

        يرجع: {"ok": True, "before": N, "after": M} أو {"ok": False, "error": "..."}
        """
        if mode not in self.VALID_DROP_MODES:
            return {"ok": False, "error": f"طريقة غير مدعومة: {mode}"}

        col = column if mode == "column" else None
        result = self._execute_op(table_alias, "drop_empty_rows", col, {"mode": mode})
        if result["ok"]:
            logger.info(
                "drop_empty_rows: %s (mode=%s%s) — %d -> %d rows",
                table_alias, mode, f", column={column}" if col else "", result["before"], result["after"],
            )
        return result

    # ──────────────────────────────────────────────────────────
    #  تنظيف النصوص
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def strip_text(self, table_alias: str, column: str) -> dict:
        return self._text_op(table_alias, column, "strip_text")

    @trace_calls
    def capitalize_text(self, table_alias: str, column: str) -> dict:
        return self._text_op(table_alias, column, "capitalize_text")

    @trace_calls
    def uppercase_text(self, table_alias: str, column: str) -> dict:
        return self._text_op(table_alias, column, "uppercase_text")

    @trace_calls
    def lowercase_text(self, table_alias: str, column: str) -> dict:
        return self._text_op(table_alias, column, "lowercase_text")

    @trace_calls
    def _text_op(self, table_alias: str, column: str, op: str) -> dict:
        return self._execute_op(table_alias, op, column, {})

    # ──────────────────────────────────────────────────────────
    #  معالجة القيم الفارغة
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def fill_nulls(
        self,
        table_alias: str,
        column     : str,
        strategy   : str,
        value      : object = None,
    ) -> dict:
        """
        معالجة القيم الفارغة.
        الـ strategies المدعومة: mean | median | mode | zero | value

        نفحص صحة strategy أولاً قبل فحص null_count حتى لا يمر strategy
        خاطئ عندما تكون nulls == 0. عند عدم وجود فراغات لا يُحفظ شيء ولا
        تُسجَّل خطوة.
        """
        if strategy not in self.VALID_STRATEGIES:
            return {"ok": False, "error": f"strategy غير مدعوم: {strategy}"}

        if strategy == "value" and value is None:
            return {"ok": False, "error": "يجب تحديد value مع strategy='value'"}

        result = self._execute_op(
            table_alias, "fill_nulls", column, {"strategy": strategy, "value": value},
        )
        if result["ok"] and result.get("filled"):
            logger.info(
                "fill_nulls: %s.%s — %d nulls filled (%s)",
                table_alias, column, result["filled"], strategy,
            )
        return {k: v for k, v in result.items() if k != "noop"}

    # ──────────────────────────────────────────────────────────
    #  معلومات الجدول
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def get_preview(self, table_alias: str, rows: int = 10) -> dict:
        """أول N صفوف من الجدول للمعاينة."""
        df = self.db.get_clean_data(table_alias)
        if df is None:
            return {"ok": False, "error": f"الجدول '{table_alias}' غير موجود"}
        return {
            "ok"     : True,
            "data"   : df.head(rows).to_dict(orient="records"),
            "columns": list(df.columns),
            "total"  : len(df),
        }

    @trace_calls
    def get_stats(self, table_alias: str, column: str) -> dict:
        """
        إحصاءات أساسية لعمود، مبنية على نوعه الفعلي بدل فرض تحويل
        رقمي على كل الأعمدة.

        يرجع "kind" يوضّح نوع الإحصاء المُرجَع فعلياً:
            "numeric" → count/nulls/min/max/mean/median (أرقام حقيقية)
            "date"    → count/nulls/min/max (كتواريخ)
            "text"    → count/nulls/unique/most_common
        """
        df = self.db.get_clean_data(table_alias)
        if df is None:
            return {"ok": False, "error": f"الجدول '{table_alias}' غير موجود"}
        if column not in df.columns:
            return {"ok": False, "error": f"العمود '{column}' غير موجود"}

        try:
            col = df[column]
            total = len(col)
            nulls = int(col.isna().sum())
            count = total - nulls
            valid = col.dropna()

            if pd.api.types.is_datetime64_any_dtype(col):
                return {
                    "ok"    : True,
                    "kind"  : "date",
                    "count" : count,
                    "nulls" : nulls,
                    "min"   : valid.min().isoformat() if count > 0 else None,
                    "max"   : valid.max().isoformat() if count > 0 else None,
                }

            if pd.api.types.is_bool_dtype(col):
                # منطقي: لا معنى لمتوسط/وسيط — نعرضه كنص (عدد True/False)
                return {
                    "ok"          : True,
                    "kind"        : "text",
                    "count"       : count,
                    "nulls"       : nulls,
                    "unique"      : int(valid.nunique()),
                    "most_common" : str(valid.mode().iloc[0]) if count > 0 and not valid.mode().empty else None,
                }

            if pd.api.types.is_numeric_dtype(col):
                return {
                    "ok"    : True,
                    "kind"  : "numeric",
                    "count" : count,
                    "nulls" : nulls,
                    "min"   : float(valid.min())    if count > 0 else None,
                    "max"   : float(valid.max())    if count > 0 else None,
                    "mean"  : float(valid.mean())   if count > 0 else None,
                    "median": float(valid.median()) if count > 0 else None,
                }

            # نصي/فئوي — لا نفرض pd.to_numeric (كان يُنتج NaN لكل شيء)
            most_common = None
            if count > 0:
                mode_result = valid.astype(str).mode()
                if not mode_result.empty:
                    most_common = mode_result.iloc[0]
            return {
                "ok"          : True,
                "kind"        : "text",
                "count"       : count,
                "nulls"       : nulls,
                "unique"      : int(valid.astype(str).nunique()) if count > 0 else 0,
                "most_common" : most_common,
            }

        except Exception as e:
            logger.error("get_stats error: %s", e)
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────────────────────
    #  إعادة تحميل (تحديث) جدول موجود
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def refresh_from_bytes(
        self,
        file_id    : str,
        file_bytes : bytes,
        extension  : str,
        table_alias: str,
        original_name: str = "",
        sheet      : Optional[str] = None,
        columns    : Optional[list] = None,
        replay_steps: str = "replay",
    ) -> dict:
        """
        إعادة تحميل البيانات: يُطلب من المستخدم إعادة اختيار نفس الملف
        من جهازه (لا يُحتفظ بأي نسخة سابقة على السيرفر)، ثم تُحفظ
        البيانات الجديدة بنفس file_id لتحديث السجل بدل تكراره.

        🆕 `columns` هنا هي الأعمدة المسجَّلة سابقاً في source_files
        (بعد التنظيف، أي بأسماء مثل "القسم_الفعلي")، فلا تُمرَّر إلى
        read_bytes (التي تبحث بأسماء الملف الخام وكانت تُرجع "أعمدة غير
        موجودة" رغم أن الملف نفسه). نقرأ الملف كاملاً، ننظّفه، ثم نصفّي
        الأعمدة المسجَّلة بعد التنظيف — راجع _select_columns_after_clean.

        🆕 replay_steps: "replay" (الافتراضي) | "skip" | "skip_and_clear" —
        راجع توثيق الوحدة. يرجع علاوة على الحقول المعتادة:
        "steps_applied": [{"id","text"}]، "steps_skipped": [{"id","text","reason"}].
        """
        if replay_steps not in self.VALID_REPLAY_MODES:
            return {"ok": False, "error": f"وضع خطوات التنظيف غير مدعوم: {replay_steps}"}

        logger.info("Refreshing table '%s' from freshly re-uploaded file (steps=%s)",
                    table_alias, replay_steps)

        result = self.fm.read_bytes(file_bytes, extension, sheet, None)
        if not result["ok"]:
            return result

        df = self._basic_clean(result["df"])

        selected = self._select_columns_after_clean(df, columns)
        if not selected["ok"]:
            return selected
        df = selected["df"]

        applied, skipped = [], []
        if replay_steps == "replay":
            steps = self.db.get_cleaning_steps(table_alias, only_enabled=True)
            if steps:
                df, applied, skipped = self._replay_steps(df, steps)
                logger.info("Cleaning steps replayed for '%s': %d applied, %d skipped",
                            table_alias, len(applied), len(skipped))

        saved = self._save_clean_and_register(
            df, table_alias, extension, sheet, list(df.columns), original_name, file_id,
        )
        if not saved.get("ok"):
            return saved

        if replay_steps == "skip_and_clear":
            try:
                self.db.clear_cleaning_steps(table_alias)
            except Exception as e:
                logger.warning("clear_cleaning_steps after refresh skipped (%s): %s", table_alias, e)

        saved["steps_applied"] = applied
        saved["steps_skipped"] = skipped
        return saved
