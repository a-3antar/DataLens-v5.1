"""
core/query_engine.py
====================
تنفيذ SQL على البيانات النظيفة عبر DuckDB.
لا يكتب في قاعدة البيانات — يقرأ فقط، ولا يُعدّل أي بيانات دائمة على
الإطلاق (project.db لا يُلمس هنا إطلاقاً في أي مسار).

توحيد اقتباس المعرّفات (backticks → "..."):
----------------------------------------------
بعض نماذج AI (خصوصاً المدرَّبة على MySQL) تكتب أسماء الأعمدة بين
backticks (`العمود`)، وDuckDB لا يقبلها (Parser Error عند "`"). قبل أي
فحص أو تنفيذ، تُحوَّل كل المعرّفات المحاطة بـ backticks إلى صيغة
DuckDB القياسية ("العمود") عبر _normalize_identifier_quotes، دون لمس
أي شيء داخل النصوص الحرفية '...'. التحويل حتمي ولا يستدعي AI، فيوفّر
محاولة كاملة كانت تُستهلك على خطأ صياغة بحت.

تصحيح تلقائي لأسماء الأعمدة (مرحلتان):
------------------------------------------
نماذج AI المحلية (مثل Qwen) تُخطئ أحياناً في اسم عمود مذكور بوضوح في
الـ schema (مثلاً تكتب "سليم" بدل "السليم"، أو "الحالة" بدل "الحاله").

  ١) استباقي (_precorrect_columns): قبل التنفيذ الأول نقارن كل معرّف
     مقتبس بعلامتي اقتباس مزدوجتين في الـ SQL بأعمدة الجداول المحمَّلة
     فعلاً (متاحة مجاناً بعد التحميل). الاسم الذي لا وجود له ويطابق
     عموداً واحداً بثقة (تطابق تام بعد توحيد الإملاء العربي ه/ة أ/ا...
     أو تشابه ≥ QUERY_PRECORRECT_MIN_RATIO دون تعادل) يُستبدل قبل أن
     يصل لـ DuckDB — فنوفّر تنفيذاً فاشلاً كاملاً لكل خطأ إملائي.
     تُستثنى أسماء الأعمدة المُعرَّفة داخل الاستعلام نفسه (AS "x"،
     أسماء CTE) وكل ما بداخل النصوص الحرفية '...'. يُعطَّل بالكامل عبر
     config.QUERY_PRECORRECT_COLUMNS.
  ٢) رد فعلي (_try_auto_fix_column): لما يفشل DuckDB فعلاً، يُرجع أقرب
     الأسماء الصحيحة ضمن رسالة الخطأ ("Candidate bindings") فنستغلها
     لتصحيح الاستعلام وإعادة تنفيذه — بدل استهلاك محاولة كاملة من
     محاولات الذكاء الاصطناعي على خطأ يمكن حله فوراً بدون استدعاء AI.

🆕 قواعد الثقة في التصحيح الفعلي (_try_auto_fix_column) — أكثر تحفظاً:
-------------------------------------------------------------------------
النسخة السابقة كانت تختار "أول مرشح مقبول" بحد 0.5 أو بأي احتواء نصي،
وتستبدل الاسم في كل نص الـ SQL بما فيه النصوص الحرفية '...' — فتُفسد
قيماً مثل 'سليم' في WHERE وتختار عموداً خاطئاً بصمت. الآن:
  - المرشحون يُقيَّمون كلهم بـ SequenceMatcher (على الأسماء بعد توحيد
    الإملاء العربي) ويُختار الأعلى نسبة وليس الأول؛ الحد الأدنى 0.8.
  - لو تعادل أعلى مرشحين بنفس النسبة: لا تصحيح (نتيجة خاطئة بصمت أخطر
    من فشل واضح يُصلحه الـ AI).
  - الاحتواء (الاسم الخاطئ جزء من اسم صحيح أو العكس، وطول كل منهما ≥ 3)
    لا يُقبل إلا حين لا يوجد أي مرشح بنسبة ≥ 0.8، وبشرط أن يطابق
    مرشحاً واحداً فقط (بلا منافس).
  - مرشحو DuckDB في الاستعلامات متعددة الجداول تأتي مسبوقة باسم الجدول
    ("a.العمود"): تُزال البادئة فقط إن كانت اسماً ظاهراً فعلاً في الـ SQL
    (جدول/alias)، ويُدمج المكرر بعدها.
  - الاستبدال يتم على أجزاء كود الـ SQL فقط؛ النصوص الحرفية '...' لا تُمس
    (_STRING_LITERAL_SPLIT)، وبمرور واحد فلا يُعاد فحص النص المُدرَج.

كاش الجداول المحمَّلة (راجع _TABLE_CACHE أدناه):
------------------------------------------------------
خطة QA/Story تُنفِّذ عدة استعلامات متتالية على نفس البيانات، وكان كل
استعلام يُعيد قراءة كل جداول المشروع من SQLite. الآن يُحفظ DataFrame
كل جدول (لكل لوحة معلومات على حدة) في كاش على مستوى الوحدة، ويُعاد
استخدامه ما دام ملف project.db (وملف WAL المرافق له) لم يتغيّر — البصمة من
core.project_db.file_signature (مشتركة مع كاش الإعدادات) — فأي
حفظ بيانات أو إعدادات أو تعديل فلاتر لوحة (CREATE VIEW) يُبطل الكاش
تلقائياً بتغيّر البصمة. حدّ زمني وحجمي (LRU) يمنعان تضخّم الذاكرة.
كل شيء قابل للإيقاف عبر config.QUERY_TABLE_CACHE_ENABLED.
الكاش داخل QueryEngine فقط (لا يمر عبر DashboardViews.read_table) لأن
الـ DataFrames المخزَّنة تُسجَّل في DuckDB قراءةً فقط ولا يعدّلها أحد؛
المستهلكون الآخرون (مثل knowledge_manager) يقرؤون نسخهم الخاصة.

🆕 get_table(alias, dashboard_id=None, settings=None):
------------------------------------------------------
قراءة جدول واحد بنفس الطريقة التي يراه بها QueryEngine تماماً (نفس
مفتاح الكاش والبصمة وview اللوحة) — لمستهلكي الطبقة الخفيفة لـ Ollama:
ai/lite_context.py (تأريض القيم) وValueResolver (loader). النتيجة
DataFrame مشترك مع الكاش: للقراءة فقط، ومن يريد تعديله فليأخذ نسخة
(.copy()) أولاً. تُرجع None للجدول المفقود/الفارغ أصلاً (كما يتخطاه
_load_tables)، وDataFrame فارغاً للجدول الذي أفرغه فلتر اللوحة.

فلاتر لوحات المعلومات = طبقة بيانات منفصلة (views):
---------------------------------------------------------
لم يعد QueryEngine يبني أي WHERE أو view مؤقتة في DuckDB. فلاتر كل لوحة
تُحفظ كـ views دائمة داخل project.db (راجع core/dashboard_views.py)،
وهذا الملف يكتفي بقراءة "البيانات كما يجب أن تُرى":

  - run(sql) بدون dashboard_id (محادثة/تقارير/أي مكان آخر): تُحمَّل كل
    الجداول الأصلية كما كانت دائماً.
  - run(sql, dashboard_id=...): لكل جدول له view في هذه اللوحة تُحمَّل
    البيانات المفلترة منه، وإلا الجدول الأصلي — وتُسجَّل في DuckDB
    بنفس اسم الجدول الأصلي تماماً. فيبقى الـ SQL (وbase_sql المحفوظ)
    خالياً من أي فلتر ولا يعرف شيئاً عن قيم Slicers.

كل استدعاء يفتح اتصال DuckDB جديداً في الذاكرة (يُغلق فور الانتهاء)،
منفصلاً تماماً عن أي استدعاء آخر؛ الكاش يوفّر فقط قراءة SQLite وبناء
DataFrame، لا اتصال DuckDB نفسه.
"""


from core.logger_config import trace_calls

import re
import time
import logging
import threading
from collections import OrderedDict
from difflib import SequenceMatcher
from typing import Optional

import duckdb

from config import (
    SQL_FORBIDDEN,
    QUERY_TABLE_CACHE_ENABLED, QUERY_TABLE_CACHE_MAX_MB, QUERY_TABLE_CACHE_TTL_SECONDS,
    QUERY_PRECORRECT_COLUMNS, QUERY_PRECORRECT_MIN_RATIO,
)
from core.project_db           import ProjectDB, file_signature
from core.dashboard_views      import DashboardViews

logger = logging.getLogger(__name__)

# مثال على رسالة DuckDB التي نحللها:
#   Binder Error: Referenced column "سليم" not found in FROM clause!
#   Candidate bindings: "السليم", "وزن_المنتج"
# (في الاستعلامات متعددة الجداول: "a.السليم", "b.السليم"...)
_MISSING_COL_PATTERN = re.compile(
    r'Referenced column "([^"]+)" not found[^\n]*\n?Candidate bindings:\s*(.+)',
    re.IGNORECASE,
)
_MAX_AUTO_FIX_ATTEMPTS = 3
# (قديم) حد أدنى للتشابه استُخدم في _is_confident_match — لم يعد يستعمله
# _try_auto_fix_column (راجع _AUTOFIX_MIN_RATIO). أُبقي مع الدالة للتوافق.
_MIN_SIMILARITY = 0.5

# 🆕 حد التصحيح التلقائي بعد فشل DuckDB: أدنى نسبة SequenceMatcher لقبول مرشح
_AUTOFIX_MIN_RATIO = 0.8
# 🆕 اعتبار نسبتين متعادلتين (لا تصحيح عند تعادل أعلى مرشحين)
_AUTOFIX_TIE_EPS = 1e-9
# 🆕 أدنى طول لكل من الاسمين حتى تُقبل قاعدة الاحتواء
_AUTOFIX_CONTAIN_MIN_LEN = 3

# ── التصحيح الاستباقي ────────────────────────────────────────
# توحيد الإملاء العربي للمقارنة فقط (ه/ة، أ/إ/آ/ا، ى/ي...) — نفس
# جدول التحويل المستخدم في AIManager._norm_col حتى تتطابق نتيجة الطريقتين.
_AR_NORMALIZE = str.maketrans({"ة": "ه", "أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ؤ": "و", "ئ": "ي"})
# النصوص الحرفية '...' (مع '' للهروب) — لا نلمس أي شيء بداخلها
_STRING_LITERAL_SPLIT = re.compile(r"('(?:[^']|'')*')")
_QUOTED_IDENT = re.compile(r'"([^"]+)"')
# اسم مُعرَّف داخل الاستعلام نفسه (AS "x") أو CTE ("x" AS (...)) → ليس عموداً
_DEFINED_ALIAS = re.compile(r'\bAS\s+"([^"]+)"', re.IGNORECASE)
_DEFINED_CTE = re.compile(r'"([^"]+)"\s+AS\s*\(', re.IGNORECASE)

# معرّف بين backticks (`name`) — `` بداخله تعني backtick حرفياً (هروب MySQL)
_BACKTICK_IDENT = re.compile(r"`((?:[^`]|``)*)`")


@trace_calls
def _normalize_identifier_quotes(sql: str) -> tuple[str, bool]:
    """
    تحويل المعرّفات المحاطة بـ backticks إلى علامتي اقتباس مزدوجتين
    (صيغة DuckDB). النصوص الحرفية '...' تُترك كما هي تماماً، وعلامة "
    داخل الاسم تُضاعف للهروب. يرجع (sql, هل_تغيّر_شيء).
    """
    if "`" not in sql:
        return sql, False

    @trace_calls
    def _swap(match: re.Match) -> str:
        name = match.group(1).replace("``", "`").replace('"', '""')
        return f'"{name}"'

    parts = _STRING_LITERAL_SPLIT.split(sql)
    # الأجزاء الزوجية = كود SQL، والفردية = نصوص حرفية لا تُمس
    for i in range(0, len(parts), 2):
        parts[i] = _BACKTICK_IDENT.sub(_swap, parts[i])
    return "".join(parts), True


@trace_calls
def _is_confident_match(wrong: str, candidate: str) -> bool:
    """
    هل نثق بأن candidate هو المقصود الفعلي بدل wrong؟
    (لم تعد مستخدمة في _try_auto_fix_column — حلّ محلها اختيار أفضل
    مرشح بقواعد أشد تحفظاً؛ أُبقيت للتوافق مع أي استدعاء خارجي.)
    """
    if not wrong or not candidate:
        return False
    ratio = SequenceMatcher(None, wrong, candidate).ratio()
    if ratio >= _MIN_SIMILARITY:
        return True
    # حالات شائعة: الاسم الخاطئ جزء من الاسم الصحيح أو العكس
    # (مثل "وزن" ضمن "وزن_المنتج")، حتى لو كانت نسبة التشابه الكلية منخفضة
    if len(wrong) >= 3 and (wrong in candidate or candidate in wrong):
        return True
    return False


@trace_calls
def _norm_ident(name) -> str:
    """توحيد معرّف للمقارنة: حروف صغيرة + توحيد الإملاء العربي."""
    return str(name).strip().lower().translate(_AR_NORMALIZE)


@trace_calls
def _strip_known_qualifier(name: str, code: str) -> str:
    """
    إزالة بادئة الجدول من مرشح DuckDB ("a.السليم" → "السليم") فقط إن كانت
    البادئة اسماً ظاهراً فعلاً في كود الـ SQL (جدول أو alias). اسم عمود
    يحتوي نقطة بحكم تسميته ولا علاقة لبادئته بالاستعلام يبقى كما هو.
    """
    if "." not in name:
        return name
    prefix, _, rest = name.partition(".")
    if prefix and rest and re.search(
        r"(?<![\w.])" + re.escape(prefix) + r"(?!\w)", code, re.IGNORECASE
    ):
        return rest
    return name


# ══════════════════════════════════════════════════════════════
#  كاش الجداول المحمَّلة (على مستوى الوحدة — مشترك بين كل المستخدمين
#  لكن المفتاح يحوي مسار project.db فلا اختلاط بين المشاريع)
# ══════════════════════════════════════════════════════════════

# المفتاح: (مسار project.db, dashboard_id أو "", table_alias)
# القيمة : {"sig", "ts", "df", "has_view", "bytes"}
# "sig" بصمة core.project_db.file_signature (مأخوذة قبل القراءة دائماً: لو حدثت
# كتابة أثناء القراءة تُخزَّن البيانات تحت بصمة أقدم فتُرفض في الطلب التالي —
# لا بيانات قديمة تُقدَّم كحديثة).
_TABLE_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()
_TABLE_CACHE_LOCK = threading.Lock()


@trace_calls
def _cache_get(key: tuple, sig: tuple) -> Optional[dict]:
    """إدخال الكاش لو صالح (نفس البصمة وضمن المهلة)، وإلا None مع حذفه."""
    if not QUERY_TABLE_CACHE_ENABLED:
        return None
    with _TABLE_CACHE_LOCK:
        entry = _TABLE_CACHE.get(key)
        if entry is None:
            return None
        expired = (
            QUERY_TABLE_CACHE_TTL_SECONDS > 0
            and time.monotonic() - entry["ts"] > QUERY_TABLE_CACHE_TTL_SECONDS
        )
        if entry["sig"] != sig or expired:
            del _TABLE_CACHE[key]
            return None
        _TABLE_CACHE.move_to_end(key)   # LRU: الأحدث استخداماً في النهاية
        return entry


@trace_calls
def _cache_put(key: tuple, sig: tuple, df, has_view: bool) -> None:
    """تخزين جدول في الكاش مع إخلاء الأقدم استخداماً عند تجاوز السقف الحجمي."""
    if not QUERY_TABLE_CACHE_ENABLED:
        return
    max_bytes = int(QUERY_TABLE_CACHE_MAX_MB * 1024 * 1024)
    try:
        size = int(df.memory_usage(deep=True).sum())
    except Exception:
        return
    if size > max_bytes:
        return   # جدول وحده أكبر من السقف: لا يُخزَّن (يُقرأ كل مرة كما كان)

    with _TABLE_CACHE_LOCK:
        # أي إدخال لنفس المشروع ببصمة أقدم صار باطلاً — نحذفه الآن بدل انتظار
        # مهلته أو إخلائه، حتى لا يشغل ذاكرة بلا فائدة
        stale = [k for k, e in _TABLE_CACHE.items() if k[0] == key[0] and e["sig"] != sig]
        for k in stale:
            del _TABLE_CACHE[k]

        _TABLE_CACHE[key] = {
            "sig": sig, "ts": time.monotonic(), "df": df,
            "has_view": has_view, "bytes": size,
        }
        _TABLE_CACHE.move_to_end(key)

        total = sum(e["bytes"] for e in _TABLE_CACHE.values())
        while total > max_bytes and len(_TABLE_CACHE) > 1:
            _, evicted = _TABLE_CACHE.popitem(last=False)
            total -= evicted["bytes"]


class QueryEngine:
    """
    تنفيذ SQL على جداول المشروع عبر DuckDB.

    الاستخدام العادي (محادثة/تقارير/أي مكان آخر):
        qe = QueryEngine(db)
        result = qe.run("SELECT SUM(amount) FROM sales")

    الاستخدام ضمن لوحة معلومات (البيانات تُقرأ من views فلاتر اللوحة):
        result = qe.run("SELECT ...", dashboard_id="...")

    قراءة جدول واحد كما يراه المحرك (للقراءة فقط):
        df = qe.get_table("sales", dashboard_id="...")
    """

    @trace_calls
    def __init__(self, db: ProjectDB):
        self.db = db
        self.views = DashboardViews(db)

    # ──────────────────────────────────────────────────────────
    #  فحص الأمان
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def validate(self, sql: str) -> dict:
        """
        فحص SQL قبل التنفيذ.
        يرفض أي كلمة من SQL_FORBIDDEN.
        يرجع: {"ok": True} أو {"ok": False, "error": "..."}
        """
        # ارفض أي رد لا يبدأ باستعلام قراءة. إزالة التعليقات الافتتاحية
        # تمنع تمرير نص تفسيري/أوامر مخفية قبل SELECT أو WITH.
        without_comments = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
        without_comments = re.sub(r"--[^\r\n]*", " ", without_comments)
        if not re.match(r"^\s*(SELECT|WITH)\b", without_comments, re.IGNORECASE):
            return {"ok": False, "error": "يُسمح باستعلامات SELECT أو WITH فقط؛ لم يبدأ الرد باستعلام قراءة صالح"}

        # نسمح بفاصلة منقوطة نهائية واحدة فقط؛ تعدد الأوامر مرفوض.
        if ";" in sql.rstrip().rstrip(";"):
            return {"ok": False, "error": "يُسمح باستعلام SQL واحد فقط"}

        sql_upper = sql.upper()
        for word in SQL_FORBIDDEN:
            # نستخدم word boundary لتجنب false positives
            if re.search(rf"\b{word}\b", sql_upper):
                logger.warning("SQL forbidden word detected: %s", word)
                return {"ok": False, "error": f"كلمة محظورة في الاستعلام: {word}"}
        return {"ok": True}

    # ──────────────────────────────────────────────────────────
    #  قراءة الجداول عبر الكاش (مشتركة بين _load_tables وget_table)
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _table_key(self, alias: str, dashboard_id: Optional[str]) -> tuple:
        """مفتاح الكاش: (مسار project.db, dashboard_id أو "", alias)."""
        return (str(self.db.db_path), dashboard_id or "", alias)

    @trace_calls
    def _fetch_table(
        self,
        alias: str,
        dashboard_id: Optional[str],
        sig: tuple,
        settings: Optional[dict] = None,
    ) -> tuple:
        """
        جدول واحد: من الكاش لو صالح، وإلا من الـ view/الجدول الأصلي.
        الإعدادات تُقرأ كسولاً (عند أول فشل كاش فقط) وتُعاد للمستدعي
        ليمررها لقراءة الجدول التالي بدل قراءتها مجدداً.

        يرجع (df, has_view, hit, settings). لا يخزّن في الكاش — القرار
        للمستدعي بعد فحص أهلية الجدول (فارغ/مفقود).
        """
        entry = _cache_get(self._table_key(alias, dashboard_id), sig)
        if entry is not None:
            return entry["df"], entry["has_view"], True, settings

        has_view = bool(dashboard_id) and self.views.has_view(dashboard_id, alias)
        if settings is None:
            settings = self.db.get_settings()
        df = self.views.read_table(alias, dashboard_id, settings=settings)
        return df, has_view, False, settings

    # ──────────────────────────────────────────────────────────
    #  تحميل الجداول في DuckDB (عبر الكاش)
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _load_tables(
        self,
        conn: duckdb.DuckDBPyConnection,
        dashboard_id: Optional[str] = None,
        columns_out: Optional[dict] = None,
    ) -> list[str]:
        """
        تسجيل كل الجداول النظيفة من project.db في DuckDB بأسمائها
        الأصلية (alias). مع dashboard_id: الجدول الذي له view في هذه
        اللوحة يُحمَّل مفلتراً من الـ view (راجع
        DashboardViews.read_table)، وغيره من الجدول الأصلي.

        القراءة تمر عبر _TABLE_CACHE: الاستدعاء الأول يقرأ من SQLite
        ويخزّن، وما بعده (حتى تتغير البصمة) يستعمل الـ DataFrame نفسه.
        إعدادات المشروع تُقرأ مرة واحدة فقط وعند أول فشل كاش فقط، وتُمرَّر
        لكل قراءة جدول (بدل get_settings لكل جدول).

        جدول الأصل الفارغ/المفقود يُتخطّى كما كان دائماً. أما الجدول
        الذي أفرغه فلتر اللوحة فيُسجَّل فارغاً (بأنواع أعمدته الصحيحة)
        حتى يعود الاستعلام بنتيجة فارغة سليمة بدل خطأ "جدول غير موجود".

        columns_out (اختياري): dict يُملأ بـ {alias: [أسماء الأعمدة]} للجداول
        المحمَّلة — يستهلكه التصحيح الاستباقي لأسماء الأعمدة دون أي قراءة إضافية.

        يرجع قائمة بأسماء الجداول المحملة.
        """
        loaded = []
        summary = []
        settings = None   # كسول: لا يُقرأ لو كل الجداول جاءت من الكاش
        sig = file_signature(self.db.db_path)

        for f in self.db.get_files():
            alias = f["table_alias"]

            df, has_view, hit, settings = self._fetch_table(alias, dashboard_id, sig, settings)

            filtered_empty = df is not None and df.empty and has_view
            if df is None or (df.empty and not filtered_empty):
                logger.warning("Table '%s' is empty or missing — skipped", alias)
                continue

            if not hit:
                _cache_put(self._table_key(alias, dashboard_id), sig, df, has_view)

            conn.register(alias, df)
            loaded.append(alias)
            if columns_out is not None:
                columns_out[alias] = [str(c) for c in df.columns]
            summary.append(
                f"{alias}({len(df)} rows{', view' if has_view else ''}{', cache' if hit else ''})"
            )

        # يُسجَّل فقط حين قُرئ جدول من SQLite فعلاً؛ الاستعلامات المتتالية التي تأتي كلها من الكاش (خطط QA/Story وتحديث اللوحات) لا تكرر نفس السطر
        if summary and not all(", cache" in s for s in summary):
            logger.debug("Tables ready in DuckDB: %s", ", ".join(summary))
        return loaded

    # ──────────────────────────────────────────────────────────
    #  🆕 قراءة جدول واحد كما يراه المحرك (للطبقة الخفيفة / الـ Resolver)
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def get_table(
        self,
        alias: str,
        dashboard_id: Optional[str] = None,
        settings: Optional[dict] = None,
    ):
        """
        جدول واحد بنفس منطق _load_tables بالضبط: نفس مفتاح الكاش والبصمة
        وview اللوحة (لو dashboard_id وله view)، فيرى المستهلك البيانات
        نفسها التي سيراها الـ SQL عند التنفيذ.

        ⚠️ الـ DataFrame المُعاد مشترك مع الكاش — للقراءة فقط. لا تعدّله؛
        استخدم .copy() أولاً إن لزم.

        يرجع:
          - DataFrame: الجدول (فارغاً لو أفرغه فلتر اللوحة).
          - None: الجدول مفقود أو فارغ أصلاً (يتخطاه _load_tables أيضاً).
        alias يجب أن يكون جدول مشروع فعلياً (الاسم غير المعروف يُسجَّل
        خطأ قراءة في get_clean_data) — المستدعون يفلترون الأسماء قبلها.
        settings (اختياري): لقطة إعدادات جاهزة (تفادي قراءتها عند الفشل).
        """
        sig = file_signature(self.db.db_path)
        df, has_view, hit, _ = self._fetch_table(alias, dashboard_id, sig, settings)

        filtered_empty = df is not None and df.empty and has_view
        if df is None or (df.empty and not filtered_empty):
            return None

        if not hit:
            _cache_put(self._table_key(alias, dashboard_id), sig, df, has_view)
        return df

    # ──────────────────────────────────────────────────────────
    #  تصحيح استباقي لأسماء الأعمدة (قبل التنفيذ الأول)
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _precorrect_columns(self, sql: str, columns_by_table: dict) -> tuple[str, list]:
        """
        يصحّح المعرّفات المقتبسة ("...") التي لا تطابق أي عمود فعلي
        لكنها تطابق عموداً واحداً بثقة (راجع توثيق الوحدة). يرجع
        (sql_مصحَّح, [{"from", "to"}]) — نفس بنية auto_fixes فتظهر
        في واجهة المحادثة دون أي تغيير هناك.

        الثقة: تطابق تام بعد توحيد الإملاء العربي لعمود وحيد، أو أعلى
        تشابه ≥ QUERY_PRECORRECT_MIN_RATIO بشرط عدم تعادله مع مرشح ثانٍ.
        أي غموض = لا تصحيح (نتيجة خاطئة بصمت أخطر من فشل واضح يُصلحه
        المسار الفعلي أو الـ AI).
        """
        all_columns = {c for cols in columns_by_table.values() for c in cols}
        if not all_columns:
            return sql, []

        # أجزاء الـ SQL: الفردية (فهرس فردي) نصوص حرفية لا تُمس
        parts = _STRING_LITERAL_SPLIT.split(sql)
        code = "".join(parts[0::2])

        known_cf = {c.casefold() for c in all_columns} | {t.casefold() for t in columns_by_table}
        defined_cf = {
            n.casefold()
            for n in _DEFINED_ALIAS.findall(code) + _DEFINED_CTE.findall(code)
        }

        by_norm: dict[str, set] = {}
        for c in all_columns:
            by_norm.setdefault(_norm_ident(c), set()).add(c)

        fixes: dict[str, str] = {}
        for wrong in dict.fromkeys(_QUOTED_IDENT.findall(code)):
            wrong_cf = wrong.casefold()
            if wrong_cf in known_cf or wrong_cf in defined_cf:
                continue

            exact = by_norm.get(_norm_ident(wrong), set())
            if len(exact) == 1:
                best = next(iter(exact))
            else:
                wrong_norm = _norm_ident(wrong)
                scored = sorted(
                    ((SequenceMatcher(None, wrong_norm, _norm_ident(c)).ratio(), c)
                     for c in all_columns),
                    reverse=True,
                )
                if not scored or scored[0][0] < QUERY_PRECORRECT_MIN_RATIO:
                    continue
                if len(scored) > 1 and scored[1][0] == scored[0][0]:
                    continue   # غامض: مرشحان متساويان
                best = scored[0][1]

            fixes[wrong] = best

        if not fixes:
            return sql, []

        def _replace_in_code(segment: str) -> str:
            for wrong, best in fixes.items():
                safe_best = best.replace('"', '""')
                segment = segment.replace(f'"{wrong}"', f'"{safe_best}"')
            return segment

        for i in range(0, len(parts), 2):
            parts[i] = _replace_in_code(parts[i])

        applied = [{"from": w, "to": b} for w, b in fixes.items()]
        logger.info("Pre-execution column fix: %s", applied)
        return "".join(parts), applied

    # ──────────────────────────────────────────────────────────
    #  تصحيح تلقائي لاسم عمود خاطئ بناءً على رسالة DuckDB
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _try_auto_fix_column(self, sql: str, error_msg: str) -> Optional[tuple[str, str, str]]:
        """
        يحاول استخراج اسم العمود الخاطئ وأفضل بديل من رسالة الخطأ،
        ويرجع (sql_مُصحح, الاسم_الخاطئ, الاسم_الصحيح) أو None لو تعذر.

        قواعد الاختيار (راجع توثيق الوحدة):
          ١) كل المرشحين يُقيَّمون بـ SequenceMatcher (بعد توحيد الإملاء
             العربي) ويُختار الأعلى نسبة بحد أدنى _AUTOFIX_MIN_RATIO؛
             تعادل أعلى مرشحين → لا تصحيح.
          ٢) لو لا مرشح بنسبة كافية: قاعدة الاحتواء (طول كل اسم ≥ 3) تُقبل
             فقط إن طابقت مرشحاً واحداً بلا منافس.
        الاستبدال على أجزاء الكود فقط — النصوص الحرفية '...' لا تُمس.
        """
        match = _MISSING_COL_PATTERN.search(error_msg)
        if not match:
            return None

        wrong_name = match.group(1).strip()
        raw_names = re.findall(r'"([^"]+)"', match.group(2))
        if not wrong_name or not raw_names:
            return None

        # أجزاء الـ SQL: الزوجية كود، والفردية نصوص حرفية لا تُمس
        parts = _STRING_LITERAL_SPLIT.split(sql)
        code = "".join(parts[0::2])

        # مرشحو الاستعلامات متعددة الجداول يأتون مسبوقين باسم الجدول ("a.العمود")
        candidates: list[str] = []
        for name in raw_names:
            name = _strip_known_qualifier(name, code)
            if name and name not in candidates:
                candidates.append(name)
        if not candidates:
            return None
        if wrong_name in candidates:
            # الاسم "الخاطئ" ظاهر بين المرشحين نفسه: ليس خطأ اسم بسيطاً — لا نخمّن
            return None

        wrong_norm = _norm_ident(wrong_name)
        scored = [
            (SequenceMatcher(None, wrong_norm, _norm_ident(c)).ratio(), c)
            for c in candidates
        ]

        strong = sorted(
            (s for s in scored if s[0] >= _AUTOFIX_MIN_RATIO), key=lambda s: -s[0]
        )
        if strong:
            if len(strong) > 1 and abs(strong[0][0] - strong[1][0]) < _AUTOFIX_TIE_EPS:
                logger.info(
                    "Auto-fix skipped for '%s': tie between '%s' and '%s'",
                    wrong_name, strong[0][1], strong[1][1],
                )
                return None
            best = strong[0][1]
        else:
            contained = [
                c for c in candidates
                if min(len(wrong_norm), len(_norm_ident(c))) >= _AUTOFIX_CONTAIN_MIN_LEN
                and (wrong_norm in _norm_ident(c) or _norm_ident(c) in wrong_norm)
            ]
            if len(contained) != 1:
                return None
            best = contained[0]

        if best == wrong_name:
            return None

        # الاسم الخاطئ قد يرد في الـ SQL بين علامتي اقتباس ("تاريخ")
        # أو بدونهما إطلاقاً (تاريخ) — النماذج المحلية كثيراً ما تكتب
        # أسماء الأعمدة العربية بدون تقويسها. نتعامل مع الحالتين معاً في
        # مرور واحد (alternation) على أجزاء الكود فقط، فلا يُعاد فحص النص
        # المُدرَج ولا تُمس النصوص الحرفية '...'.
        pattern = re.compile(
            r'"' + re.escape(wrong_name) + r'"'
            r'|(?<!["\w])' + re.escape(wrong_name) + r'(?!["\w])'
        )
        replacement = '"' + best.replace('"', '""') + '"'

        replaced = False
        new_parts = list(parts)
        for i in range(0, len(parts), 2):
            new_seg, count = pattern.subn(lambda _m: replacement, parts[i])
            if count:
                new_parts[i] = new_seg
                replaced = True

        if not replaced:
            return None

        return "".join(new_parts), wrong_name, best

    # ──────────────────────────────────────────────────────────
    #  تنفيذ الاستعلام
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def run(self, sql: str, dashboard_id: Optional[str] = None) -> dict:
        """
        تنفيذ SQL وإرجاع النتيجة كـ DataFrame.

        dashboard_id (اختياري): عند تمريره تُقرأ الجداول عبر views فلاتر
        هذه اللوحة (راجع _load_tables) — الـ SQL نفسه لا يحتوي ولا يحتاج
        أي شرط فلترة للوحة. البيانات الأصلية في project.db لا تُلمس.

        يرجع:
            {"ok": True,  "df": DataFrame, "rows": N, "auto_fixes": [...]}
            {"ok": False, "error": "..."}

        "auto_fixes" (اختياري): قائمة تصحيحات تلقائية طُبّقت على أسماء
        أعمدة قبل نجاح التنفيذ (استباقية أو بعد خطأ DuckDB)، مثل
        [{"from": "سليم", "to": "السليم"}]. "sql" يحمل الاستعلام الذي
        نُفِّذ فعلاً بعد هذه التصحيحات (وبعد توحيد اقتباس المعرّفات).
        """
        sql = sql.strip()
        if not sql:
            return {"ok": False, "error": "الاستعلام فارغ"}

        # توحيد اقتباس المعرّفات (backticks → "...") قبل الفحص والتنفيذ
        sql, quotes_fixed = _normalize_identifier_quotes(sql)
        if quotes_fixed:
            logger.info("Identifier quotes normalized (backticks -> double quotes)")

        # فحص الأمان أولاً
        check = self.validate(sql)
        if not check["ok"]:
            return check

        auto_fixes = []
        current_sql = sql

        for attempt in range(_MAX_AUTO_FIX_ATTEMPTS + 1):
            result = self._execute_once(current_sql, dashboard_id=dashboard_id)

            # التصحيح الاستباقي (إن حدث) يُسجَّل ويصبح أساس أي محاولة لاحقة،
            # سواء نجح هذا التنفيذ أم فشل لسبب آخر
            pre_fixes = result.pop("pre_fixes", None)
            executed_sql = result.pop("sql_executed", None)
            if pre_fixes:
                auto_fixes.extend(pre_fixes)
            if executed_sql:
                current_sql = executed_sql

            if result["ok"]:
                if auto_fixes:
                    result["auto_fixes"] = auto_fixes
                    logger.info("Query succeeded after auto-fixing columns: %s", auto_fixes)
                if auto_fixes or quotes_fixed:
                    result["sql"] = current_sql
                return result

            # نحاول تصحيح اسم عمود تلقائياً فقط لو كان الخطأ من هذا النوع
            fix = self._try_auto_fix_column(current_sql, result["error"])
            if not fix or attempt >= _MAX_AUTO_FIX_ATTEMPTS:
                if auto_fixes:
                    result["auto_fixes"] = auto_fixes
                if auto_fixes or quotes_fixed:
                    result["sql"] = current_sql
                return result

            fixed_sql, wrong_name, correct_name = fix
            logger.info("Auto-fixing column name: '%s' -> '%s'", wrong_name, correct_name)
            auto_fixes.append({"from": wrong_name, "to": correct_name})
            current_sql = fixed_sql

        return result

    # ──────────────────────────────────────────────────────────
    #  تنفيذ SQL جاهز (base_sql) على بيانات لوحة — بدون AI
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def run_with_filters(self, base_sql: str, dashboard_id: Optional[str] = None) -> dict:
        """
        تنفيذ SQL أساسي (تم توليده سابقاً عبر AI مرة واحدة، ومحفوظ
        كـ base_sql لخلية لوحة معلومات) على بيانات اللوحة المفلترة.

        الاسم قديم عمداً (للتوافق مع المستدعين)، لكن لا يوجد "تطبيق
        فلاتر" هنا: الفلترة تحدث في طبقة البيانات (views اللوحة) قبل
        التنفيذ، فيكفي تمرير dashboard_id وتنفيذ base_sql كما هو.

        يرجع نفس بنية run().
        """
        base_sql = base_sql.strip().rstrip(";")
        if not base_sql:
            return {"ok": False, "error": "لا يوجد SQL أساسي محفوظ لهذه الخلية"}

        return self.run(base_sql, dashboard_id=dashboard_id)

    @trace_calls
    def _execute_once(self, sql: str, dashboard_id: Optional[str] = None) -> dict:
        """
        تنفيذ استعلام واحد فعلياً (بدون منطق التصحيح الفعلي المتكرر في run).
        يطبّق التصحيح الاستباقي للأعمدة بعد التحميل مباشرة؛ وعند حدوثه
        يضيف للنتيجة (نجاحاً أو فشلاً) "pre_fixes" و"sql_executed"
        ليبني عليهما run() — ويُزيلهما قبل إرجاع النتيجة للمستدعي.
        """
        conn = None
        exec_sql = sql
        pre_fixes: list = []
        msg = ""
        try:
            conn    = duckdb.connect()
            columns = {}
            loaded  = self._load_tables(conn, dashboard_id=dashboard_id, columns_out=columns)

            if not loaded:
                return {"ok": False, "error": "لا توجد جداول محملة في المشروع"}

            if QUERY_PRECORRECT_COLUMNS:
                exec_sql, pre_fixes = self._precorrect_columns(sql, columns)

            df   = conn.execute(exec_sql).df()
            rows = len(df)
            logger.info("SQL executed successfully: %d rows returned", rows)
            out = {"ok": True, "df": df, "rows": rows}
            if pre_fixes:
                out["pre_fixes"] = pre_fixes
                out["sql_executed"] = exec_sql
            return out

        except duckdb.CatalogException as e:
            msg = f"جدول أو عمود غير موجود: {e}"
            logger.error("DuckDB CatalogException: %s", e)

        except duckdb.BinderException as e:
            # هذا هو النوع الفعلي الذي يرفعه DuckDB لعمود غير موجود ضمن
            # تعبير (مثل CASE WHEN) — يحتوي عادة على "Candidate bindings".
            msg = f"عمود غير موجود: {e}"
            logger.error("DuckDB BinderException: %s", e)

        except duckdb.ParserException as e:
            msg = f"خطأ في صياغة SQL: {e}"
            logger.error("DuckDB ParserException: %s", e)

        except duckdb.Error as e:
            msg = str(e)
            logger.error("DuckDB error: %s", e)

        except Exception as e:
            msg = str(e)
            logger.error("QueryEngine unexpected error: %s", e)

        finally:
            if conn:
                conn.close()

        failure = {"ok": False, "error": msg}
        if pre_fixes:
            failure["pre_fixes"] = pre_fixes
            failure["sql_executed"] = exec_sql
        return failure
