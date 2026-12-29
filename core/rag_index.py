"""
core/rag_index.py
=================
الفهرس الدلالي (RAG) لمشروع DataLens — استرجاع أوصاف الأعمدة وأمثلة SQL الناجحة
المشابهة لسؤال المستخدم، لتحسين فهم الأسئلة (المرادفات واختلاف اللغة) دون المساس
بصحة الأرقام. هذا الملف مسؤول عن: التضمين (Embeddings)، التخزين في ملف منفصل،
الاسترجاع الهجين (دلالي + لفظي بدمج RRF)، والتحقق من كل ما يُسترجَع.

المبدأ الذي لا يُكسر: الأرقام
-----------------------------
RAG للسياق والفهم فقط. لا يُخزَّن في الفهرس أي رقم أو إحصاء أو نتيجة تنفيذ،
ولا يُرجع أي رقم يُقدَّم كحقيقة؛ كل رقم في أي إجابة يأتي من DuckDB. ولهذا:
  • السؤال يُنظَّف قبل التضمين (sanitize_question: إزالة التواريخ والأرقام).
  • كل عمود/جدول مُسترجَع يُتحقق من وجوده في الـ schema الحالي قبل أن يخرج.
  • لا يُرجَع مثال SQL إلا إذا ما زالت جداوله وأعمدته موجودة بنفس الأنواع، وكل قيمة
    نصية فيه موجودة فعلاً في العمود (بحسب البيانات كما يراها QueryEngine بفلتر اللوحة).
  • لا فلاتر تدخل الـ prompt من هنا: فلترة اللوحات تتم في طبقة البيانات.

التخزين: rag.db منفصل عن project.db
------------------------------------
الفهرس في ملف rag.db بجوار project.db (RAG_DB_FILENAME). السبب: كل كتابة في
project.db تغيّر بصمة core.project_db.file_signature فتُبطل كاشات الجداول
والفهارس والإعدادات؛ أما rag.db فلا تراقبه تلك البصمة. الملف قابل للفقد: يُنشأ
تلقائياً، ويُعاد بناؤه إن تلف (يُحذف ويُنشأ فارغاً ثم تُعيد الفهرسة ملأه)، ولا يلزم
تصديره مع المشروع. SQLite عبر sqlite3 مباشرة مع busy_timeout وإعادة محاولة عند
"database is locked" (الكتابة تأتي من خيوط الخلفية بينما القراءة من الـ main thread).
جدول rag_index(kind, scope, table_alias, column_name, ref, text, vector BLOB, dim,
model, signature, payload, updated_at) والمفتاح الأساسي (kind, scope, table_alias,
column_name, ref). kinds المنفَّذة في المرحلة 1: column | example. (kind=value
للقيم الدلالية مؤجَّل للمرحلة 2؛ الجدول مهيَّأ له بلا تعديل لاحق.)

النطاق (scope)
---------------
الأعمدة والأمثلة تُفهرَس مرة واحدة على scope="" (البيانات الكاملة)، ثم يُتحقق عند
الاسترجاع من وجود كل قيمة في الجدول كما يراه QueryEngine بفلتر اللوحة (table_getter).
فلا تظهر قيمة خارج فلتر اللوحة، دون نسخ متجهات لكل لوحة. معامل scope باقٍ في
التواقيع والجدول ليمكن تحويل التصميم لاحقاً لفهارس مستقلة لكل لوحة.

التضمين (Embedder)
------------------
RAG_EMBED_MODEL بصيغة "<backend>:<name>": "st:" = sentence-transformers على CPU
(الافتراضي multilingual-e5-small؛ لا يزاحم نموذج SQL على VRAM)، و"ollama:" = تضمين
عبر Ollama (/api/embed). نماذج e5 تحتاج بادئتي "query: " و"passage: " فيضيفهما
المضمِّن تلقائياً حسب kind. التحميل كسول وبخيط خلفية (singleton على مستوى الوحدة
مع lock، وليس st.cache_resource): لو لم يكن النموذج جاهزاً وقت السؤال يُطلق تحميله
في الخلفية ويُتخطى RAG لهذا السؤال فقط (لا انتظار 5-10 ثوانٍ). غياب المكتبة أو
فشل التنزيل يُسجَّل مرة واحدة ويُعطَّل RAG لبقية عمر العملية. المتجهات مُطبَّعة
(L2) فيكون cosine = ضرب داخلي. كاش LRU لمتجهات الأسئلة.

الاسترجاع الهجين (retrieve)
-----------------------------
دلالي (cosine على numpy) + لفظي (BM25 مصغَّر على normalize_text) يُدمجان بـ RRF.
يُقبل العنصر إن بلغ cosine حد RAG_MIN_SCORE أو نجح لفظياً، مع قاعدة نسبية
(RAG_REL_MARGIN) تُسقط الدلالي الأدنى بكثير من الأعلى. ⚠️ درجات e5 مضغوطة، فالحد
الافتراضي مبدئي ويُعايَر من تقرير core/rag_eval.py. عند الغموض (مرشحان متقاربان بأقل
من RAG_AMBIGUITY_MARGIN) يُدرجان معاً بعلامة ambiguous ولا اختيار صامتاً.
يُتحقق من كل مرشح أثناء الاجتياز (لا بعده) فيُكمَل العدد المطلوب k من التالي
في الترتيب بدل أن ينقص بسبب المرفوض.
retrieve تُرجع list[RagHit] (NamedTuple) بدل tuple ثلاثي لأن المستهلك يحتاج
table/column/ambiguous؛ أول ثلاثة حقول بترتيب (ref, text, score).

🆕 تحسينات الاسترجاع بعد أول قياس (probe/eval على brass)
---------------------------------------------------------
درجات e5-small مضغوطة جداً (الأعمدة الصحيحة وسيطها 0.845 مقابل 0.821 لغير الصحيحة)، وكلمة
مثل «الإنتاج» في سؤال «الإنتاج الجيد» كانت تشدّ كل عمود فيه «انتاج» فيضيع العمود المقصود
(السليم). لذلك:
  • استعلامات العبارات (للأعمدة): بجانب السؤال كاملاً تُضمَّن عبارات قصيرة منه (كلمة أو كلمتان
    غير وقفيتين، حتى RAG_PHRASE_MAX) ويؤخذ لكل عمود أعلى تشابه مع أي منها. فتقارَن «الإنتاج
    الجيد» وحدها بوصف السليم، و«الفاقد» وحدها بوصف الهالك. تُعطَّل بـ RAG_PHRASE_QUERIES=False.
  • عتبتان: RAG_MIN_SCORE للأعمدة، وRAG_EXAMPLE_MIN_SCORE للأمثلة (الافتراضي 0.90): تشابه
    سؤال بسؤال مرتفع بطبيعته (0.78-0.89 حتى لأسئلة غير متصلة)، فعتبة الأعمدة وحدها تُدخل
    أمثلة عامة طويلة من السجل كضوضاء. تمرير min_score صراحةً (المعايرة/probe) يطبَّق على النوعين.
  • نص وصف العمود: الوصف والمرادفات أولاً ثم الاسم مرة واحدة، بلا كلمة الدور (measure/category
    تتكرر في كل عمود فتقرّب الأعمدة بعضها من بعض). تغيّر النص يعني أن sync_columns تعيد تضمين
    الأعمدة تلقائياً عند أول index بعد التحديث.
  الثوابت الجديدة تُقرأ بـ getattr مع افتراضات، فيعمل الملف قبل إضافتها إلى config.py.

الأمثلة (kind=example)
-----------------------
مصدرها الالتقاط الحي عند نجاح استعلام (add_example من ai_manager، يُشترط فيه أن
تكون النتيجة غير فارغة) واستعادة سجل سابق (backfill_examples: chat_history وخلايا
اللوحات بـ base_sql). النص المُضمَّن هو السؤال المنظَّف؛ الـ SQL وجداوله وأعمدته
بأنواعها وقيمه النصية تُحفظ في payload. قيم الفلاتر الرقمية/التاريخية تجعل المثال
"ذا literals": يُقبَل في الفهرس ويُصفّى عند الاسترجاع حسب
RAG_EXAMPLES_ALLOW_LITERALS (فتغيير العلم لا يحتاج إعادة التقاط). عند
knowledge_send_values_to_ai=False لا يُحفظ أي مثال فيه أي literal في فلتر.
مثال فيه LIMIT لا يُقبل إلا لو احتوى السؤال رقماً (طلب المستخدم عدداً صراحةً).
الاستعادة من chat_history تقتصر على النتائج المفردة (table/chart/gauge/kpi) ذات
صفوف > 0؛ نتائج qa/story تُلتقط حياً فقط لأن عدد الصفوف المحفوظ فيها مجموع كل
الاستعلامات وليس الاستعلام الأول.

الفشل الآمن
-----------
كل دالة عامة لا ترمي استثناءً للمستدعي في مسار الاستعلام (retrieve ترجع [] عند أي
خلل)، وRAG_ENABLED=False (أو التجاوز المؤقت set_override) يعيد السلوك السابق: التفعيل
يُقرأ وقت الاستدعاء من config لا عند الاستيراد.

اختبار ذاتي بلا نموذج حقيقي (مضمِّن وهمي حتمي، في مجلد مؤقت):
    python -m core.rag_index --selftest
"""

from core.logger_config import trace_calls

import contextlib
import contextvars
import hashlib
import json
import logging
import math
import re
import sqlite3
import sys
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, NamedTuple, Optional

import numpy as np

import config
from core.value_resolver import (
    normalize_text, _tokenize, _collect_tables, _extract_predicates,
    _like_regex, _looks_numeric, _looks_date, _CLAUSE_WORDS, _FILTER_CLAUSES,
)
from ai.lite_context import _question_tokens, _question_words, _ngrams

logger = logging.getLogger(__name__)

__all__ = [
    "RagHit", "Embedder", "is_enabled", "set_override", "sanitize_question",
    "get_embedder", "warmup", "embed", "build_column_text", "sync_columns",
    "extract_sql_refs", "validate_example", "add_example", "backfill_examples",
    "purge_invalid_examples", "retrieve", "drop_table", "clear", "status",
]

# ─── ثوابت داخلية (ضبط خوارزمي لا يحتاج لوحة تحكم) ─────────────
_DB_TIMEOUT = 30                 # ثوانٍ: مهلة اتصال sqlite وbusy_timeout
_LOCK_RETRIES = 5                # محاولات عند "database is locked"
_EMBED_BATCH = 64                # حجم دفعة تضمين المقاطع (passages)
_QCACHE_MAX = 512                # أقصى متجهات أسئلة في كاش LRU
_RRF_DEPTH = 50                  # عمق القائمتين الدلالية/اللفظية المدمَجتين
_BM25_K1, _BM25_B = 1.5, 0.75
_LEX_MIN_SCORE = 1.0             # أدنى BM25 ليُعدّ التطابق اللفظي مؤهِّلاً
_LEX_PARTIAL_WEIGHT = 0.6        # وزن تطابق الاحتواء (≥4 أحرف) مقابل التطابق التام
_FILTER_KINDS = ("column", "example")
_CORRUPT_MARKERS = ("malformed", "not a database", "encrypted")
_PHRASE_MAX_WORDS = 2            # أطول عبارة تُضمَّن مستقلة (كلمتان)
_PHRASE_MIN_CHARS = 3            # أقصر عبارة (بعد التطبيع) تُعتدّ


def _cfg(name: str, default):
    """ثابت config اختياري بقيمة افتراضية (الثوابت الجديدة قد لا تكون في config.py بعد)."""
    return getattr(config, name, default)


# ══════════════════════════════════════════════════════════════
#  التفعيل والتجاوز المؤقت
# ══════════════════════════════════════════════════════════════

_OVERRIDE: Optional[bool] = None


@trace_calls
def set_override(value: Optional[bool]) -> None:
    """
    تجاوز مؤقت لحالة RAG داخل العملية (تستعمله أداة القياس core/rag_eval.py لتشغيل
    off/on دون تعديل config.py). None = العودة لقيمة config.RAG_ENABLED.
    """
    global _OVERRIDE
    _OVERRIDE = None if value is None else bool(value)


def is_enabled() -> bool:
    """هل RAG مفعَّل الآن؟ (التجاوز المؤقت أولاً، ثم config.RAG_ENABLED وقت الاستدعاء)."""
    return _OVERRIDE if _OVERRIDE is not None else bool(config.RAG_ENABLED)


# ══════════════════════════════════════════════════════════════
#  تنظيف السؤال قبل التضمين (لا أرقام ولا تواريخ)
# ══════════════════════════════════════════════════════════════

# أرقام عربية-هندية (٠-٩) وفارسية (۰-۹) → لاتينية ليلتقطها نمط واحد
_DIGIT_TRANS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DATETIME_RE = re.compile(
    r"\d{1,4}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{1,4}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?")
_TIME_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?")
_NUM_RE = re.compile(r"\d+(?:[.,٫٬]\d+)*\s*%?")


@trace_calls
def sanitize_question(text) -> str:
    """
    السؤال بلا تواريخ ولا أرقام (الأرقام والتواريخ لا تُضمَّن ولا يُبحث بها دلالياً؛
    تبقى لـ SQL). مثال: «اعرض أعلى 5 عملاء في 2026-01-01» ← «اعرض أعلى عملاء في».
    """
    t = str(text or "").translate(_DIGIT_TRANS)
    t = _DATETIME_RE.sub(" ", t)
    t = _TIME_RE.sub(" ", t)
    t = _NUM_RE.sub(" ", t)
    return " ".join(t.split()).strip(" ،,-/:؛;")


# ══════════════════════════════════════════════════════════════
#  المضمِّنات (Embedders)
# ══════════════════════════════════════════════════════════════

class Embedder:
    """
    واجهة مجرّدة للمضمِّن. embed() تُرجع float32 مُطبَّعة بشكل (n, dim).
    kind: "query" (أسئلة ومقارنة متماثلة) | "passage" (أوصاف أعمدة).
    ready(): هل النموذج محمَّل؟ failed: تعذّر التحميل نهائياً في هذه العملية.
    """
    name: str = ""
    dim: int = 0

    def __init__(self):
        self.failed = False
        self._loading = False

    def ready(self) -> bool:
        raise NotImplementedError

    def warmup(self) -> None:
        raise NotImplementedError

    def embed(self, texts: list, kind: str = "passage") -> np.ndarray:
        raise NotImplementedError


class SentenceTransformerEmbedder(Embedder):
    """sentence-transformers على CPU. المكتبة اختيارية: غيابها يُعطّل RAG بلطف."""

    def __init__(self, model_name: str):
        super().__init__()
        self.name = "st:" + model_name
        self._model_name = model_name
        self._model = None
        self._lock = threading.Lock()
        self._needs_prefix = "e5" in model_name.lower()   # e5 يتطلب query:/passage:

    def ready(self) -> bool:
        return self._model is not None

    def warmup(self) -> None:
        if self._model is not None or self.failed:
            return
        with self._lock:
            if self._model is not None or self.failed:
                return
            try:
                from sentence_transformers import SentenceTransformer
                model = SentenceTransformer(self._model_name, device="cpu")
                get_dim = getattr(model, "get_embedding_dimension", None) \
                    or model.get_sentence_embedding_dimension     # الاسم القديم في الإصدارات السابقة
                self.dim = int(get_dim())
                self._model = model
                logger.info("RAG embedder loaded: %s (dim=%d)", self.name, self.dim)
            except Exception as e:   # ImportError أو فشل تنزيل/قراءة النموذج
                self.failed = True
                logger.warning(
                    "RAG embedder unavailable (%s): %s — RAG معطَّل لبقية هذه العملية",
                    self.name, e)

    def embed(self, texts: list, kind: str = "passage") -> np.ndarray:
        self.warmup()
        if self._model is None:
            raise RuntimeError("المضمِّن غير متاح")
        prefix = ("query: " if kind == "query" else "passage: ") if self._needs_prefix else ""
        with self._lock:
            vecs = self._model.encode(
                [prefix + t for t in texts], batch_size=32, normalize_embeddings=True,
                convert_to_numpy=True, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32)


class OllamaEmbedder(Embedder):
    """تضمين عبر Ollama (/api/embed، مع رجوع لـ /api/embeddings في الإصدارات القديمة)."""

    def __init__(self, model: str, base_url: str):
        super().__init__()
        self.name = "ollama:" + model
        self._model = model
        self._base = (base_url or config.OLLAMA_DEFAULT_URL).rstrip("/")
        self._ok = False

    def ready(self) -> bool:
        return self._ok

    def _call(self, texts: list) -> np.ndarray:
        import httpx
        resp = httpx.post(f"{self._base}/api/embed", timeout=120,
                          json={"model": self._model, "input": texts, "keep_alive": "5m"})
        if resp.status_code == 404:   # إصدار Ollama قديم: نداء لكل نص
            rows = []
            for t in texts:
                r = httpx.post(f"{self._base}/api/embeddings", timeout=120,
                               json={"model": self._model, "prompt": t})
                r.raise_for_status()
                rows.append(r.json()["embedding"])
        else:
            resp.raise_for_status()
            rows = resp.json()["embeddings"]
        arr = np.asarray(rows, dtype=np.float32)
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        return arr / np.maximum(norms, 1e-12)

    def warmup(self) -> None:
        if self._ok or self.failed:
            return
        try:
            self.dim = int(self._call(["warmup"]).shape[1])
            self._ok = True
            logger.info("RAG embedder ready: %s (dim=%d)", self.name, self.dim)
        except Exception as e:
            self.failed = True
            logger.warning("RAG embedder unavailable (%s): %s", self.name, e)

    def embed(self, texts: list, kind: str = "passage") -> np.ndarray:
        self.warmup()
        if not self._ok:
            raise RuntimeError("المضمِّن غير متاح")
        return self._call(list(texts))


_EMBEDDERS: dict = {}
_EMBEDDERS_LOCK = threading.Lock()
_WARM_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rag-warm")


@trace_calls
def get_embedder(spec: Optional[str] = None, ollama_url: Optional[str] = None) -> Optional[Embedder]:
    """
    المضمِّن (singleton لكل spec) أو None لو الصيغة مجهولة. لا يحمّل النموذج هنا
    (التحميل كسول في warmup/embed).
    """
    spec = (spec or config.RAG_EMBED_MODEL or "").strip()
    backend, sep, name = spec.partition(":")
    if not sep:
        backend, name = "st", spec
    key = (backend, name, ollama_url or "")
    with _EMBEDDERS_LOCK:
        emb = _EMBEDDERS.get(key)
        if emb is None:
            if backend == "st" and name:
                emb = SentenceTransformerEmbedder(name)
            elif backend == "ollama" and name:
                emb = OllamaEmbedder(name, ollama_url or config.OLLAMA_DEFAULT_URL)
            else:
                logger.warning("RAG_EMBED_MODEL غير مفهوم: %r", spec)
                return None
            _EMBEDDERS[key] = emb
        return emb


def _ensure_warm(emb: Embedder) -> None:
    """طلب تحميل المضمِّن في الخلفية (مرة واحدة) دون حجب المستدعي."""
    if emb.ready() or emb.failed or emb._loading:
        return
    emb._loading = True

    def job() -> None:
        try:
            emb.warmup()
        finally:
            emb._loading = False

    _WARM_EXECUTOR.submit(contextvars.copy_context().run, job)


@trace_calls
def warmup(blocking: bool = False) -> bool:
    """تسخين المضمِّن الافتراضي. blocking=False يطلق التحميل في الخلفية ويرجع فوراً. يرجع: هل هو جاهز؟"""
    emb = get_embedder()
    if emb is None:
        return False
    if blocking:
        emb.warmup()
    else:
        _ensure_warm(emb)
    return emb.ready()


_QCACHE: "OrderedDict[tuple, np.ndarray]" = OrderedDict()
_QCACHE_LOCK = threading.Lock()


def _embed_queries(emb: Embedder, texts: list) -> np.ndarray:
    """متجهات أسئلة مع كاش LRU (المفتاح: اسم النموذج + بصمة النص)."""
    out: list = [None] * len(texts)
    missing = []
    with _QCACHE_LOCK:
        for i, t in enumerate(texts):
            key = (emb.name, hashlib.sha1(t.encode("utf-8")).hexdigest())
            hit = _QCACHE.get(key)
            if hit is None:
                missing.append(i)
            else:
                _QCACHE.move_to_end(key)
                out[i] = hit
    if missing:
        vecs = emb.embed([texts[i] for i in missing], "query")
        with _QCACHE_LOCK:
            for i, v in zip(missing, vecs):
                out[i] = v
                _QCACHE[(emb.name, hashlib.sha1(texts[i].encode("utf-8")).hexdigest())] = v
            while len(_QCACHE) > _QCACHE_MAX:
                _QCACHE.popitem(last=False)
    return np.vstack(out).astype(np.float32)


@trace_calls
def embed(texts: list, kind: str = "passage", embedder: Optional[Embedder] = None) -> Optional[np.ndarray]:
    """تضمين نصوص (حاجب: يحمّل النموذج لو لزم). يرجع None عند أي فشل بدل رمي استثناء."""
    emb = embedder or get_embedder()
    if emb is None or not texts:
        return None
    try:
        return _embed_queries(emb, list(texts)) if kind == "query" else emb.embed(list(texts), kind)
    except Exception as e:
        logger.warning("RAG embed failed (%s): %s", getattr(emb, "name", "?"), e)
        return None


def _embed_batches(emb: Embedder, texts: list, kind: str) -> np.ndarray:
    """تضمين دفعات (يرمي عند الفشل؛ المستدعون العامون يلتقطون)."""
    chunks = [emb.embed(texts[i:i + _EMBED_BATCH], kind) for i in range(0, len(texts), _EMBED_BATCH)]
    return np.vstack(chunks).astype(np.float32)


# ══════════════════════════════════════════════════════════════
#  التخزين (rag.db منفصل)
# ══════════════════════════════════════════════════════════════

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS rag_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rag_index (
    kind        TEXT NOT NULL,
    scope       TEXT NOT NULL DEFAULT '',
    table_alias TEXT NOT NULL DEFAULT '',
    column_name TEXT NOT NULL DEFAULT '',
    ref         TEXT NOT NULL,
    text        TEXT NOT NULL DEFAULT '',
    vector      BLOB,
    dim         INTEGER NOT NULL DEFAULT 0,
    model       TEXT NOT NULL DEFAULT '',
    signature   TEXT NOT NULL DEFAULT '',
    payload     TEXT NOT NULL DEFAULT '{}',
    updated_at  REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (kind, scope, table_alias, column_name, ref)
);
CREATE INDEX IF NOT EXISTS ix_rag_kind_scope ON rag_index (kind, scope);
INSERT OR IGNORE INTO rag_meta (key, value) VALUES ('schema_version', '1');
"""

_READY: set = set()
_READY_LOCK = threading.Lock()


def _rag_path(db_path) -> Path:
    """rag.db بجوار project.db."""
    return Path(db_path).parent / config.RAG_DB_FILENAME


def _discard(path: Path) -> None:
    """حذف ملف الفهرس ومرافقيه (يُعاد إنشاؤه فارغاً عند أول استخدام)."""
    with _READY_LOCK:
        _READY.discard(str(path))
    for suffix in ("", "-wal", "-shm"):
        try:
            Path(str(path) + suffix).unlink()
        except OSError:
            pass


def _is_corrupt(err: Exception) -> bool:
    return any(m in str(err).lower() for m in _CORRUPT_MARKERS)


@contextlib.contextmanager
def _open(db_path):
    """اتصال rag.db مع إنشاء المخطط عند أول استخدام، وإعادة بناء الملف التالف مرة واحدة."""
    path = _rag_path(db_path)
    spath = str(path)
    conn = None
    for attempt in range(2):
        try:
            conn = sqlite3.connect(spath, timeout=_DB_TIMEOUT)
            conn.row_factory = sqlite3.Row
            conn.execute(f"PRAGMA busy_timeout = {_DB_TIMEOUT * 1000}")
            with _READY_LOCK:
                ready = spath in _READY and path.exists()
            if not ready:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.executescript(_SCHEMA_SQL)
                conn.commit()
                with _READY_LOCK:
                    _READY.add(spath)
            break
        except sqlite3.DatabaseError as e:
            if conn is not None:
                conn.close()
                conn = None
            if attempt == 0 and _is_corrupt(e):
                logger.warning("rag.db تالف — يُعاد بناؤه فارغاً: %s", e)
                _discard(path)
                continue
            raise
    try:
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def _db(db_path, fn: Callable):
    """تنفيذ fn(conn) مع إعادة محاولة عند القفل (backoff)، وإسقاط الملف التالف."""
    delay = 0.2
    for attempt in range(_LOCK_RETRIES):
        try:
            with _open(db_path) as conn:
                return fn(conn)
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < _LOCK_RETRIES - 1:
                time.sleep(delay)
                delay *= 2
                continue
            raise
        except sqlite3.DatabaseError as e:
            if _is_corrupt(e):
                _discard(_rag_path(db_path))
            raise


def _sig(text: str) -> str:
    return hashlib.sha1(str(text).encode("utf-8")).hexdigest()[:16]


def _to_blob(vec) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def _from_blob(blob, dim: int) -> Optional[np.ndarray]:
    """متجه من BLOB، أو None لو تالف/بحجم غير مطابق للبُعد."""
    if not blob or dim <= 0 or len(blob) != dim * 4:
        return None
    return np.frombuffer(blob, dtype=np.float32)


# ══════════════════════════════════════════════════════════════
#  فهرسة الأعمدة (kind=column)
# ══════════════════════════════════════════════════════════════

@trace_calls
def build_column_text(
    column: str, *, description: str = "", synonyms=(), role: str = "", unit: str = "",
    purpose: str = "",
) -> str:
    """
    نص وصف عمود للتضمين: المعنى والمرادفات (عربي/إنجليزي) أولاً ثم الاسم (مع فك الشرطة السفلية
    ليُقطَّع كلمات) مرة واحدة، ثم الوحدة وغرض الجدول إن وُجدا. لا أرقام ولا إحصاءات ولا قيم.
    المرادفات هي ما يربط «إيراد» بـ net_amount، فكلما كانت الطبقة الدلالية للمعرفة مولَّدة كان
    الاسترجاع أقوى؛ وعند غيابها يبقى الاسم وحده.
    role يُقبل للتوافق مع المستدعين لكنه لا يدخل النص: كلمات مثل measure/category تتكرر في عشرات
    الأعمدة فتقرّبها من بعضها وتضغط الدرجات (لوحظ في أول probe).
    """
    column = str(column)
    parts = []
    if description:
        parts.append(str(description).strip())
    syn = [str(x).strip() for x in (synonyms or []) if str(x).strip()]
    if syn:
        parts.append("مرادفات: " + "، ".join(syn[:8]))
    parts.append(column.replace("_", " "))
    if unit:
        parts.append(str(unit).strip())
    if purpose:
        parts.append(str(purpose).strip())
    return " | ".join(parts)


@trace_calls
def sync_columns(db_path, alias: str, docs: list, scope: str = "",
                 embedder: Optional[Embedder] = None) -> dict:
    """
    مزامنة أوصاف أعمدة جدول واحد (تُستدعى من مهمة الخلفية — تحمّل النموذج بحجب).
    docs: [{"column": اسم العمود, "text": نص الوصف (build_column_text)}].
    تدريجية: يُعاد تضمين العمود الذي تغيّر نصه (أو نموذجه) فقط، وتُحذف أعمدة الجدول
    التي لم تعد في docs. يرجع {"added","updated","unchanged","removed","error"}.
    """
    stats = {"added": 0, "updated": 0, "unchanged": 0, "removed": 0, "error": ""}
    try:
        emb = embedder or get_embedder()
        if emb is None:
            stats["error"] = "لا يوجد مضمِّن"
            return stats

        wanted: dict = {}
        for d in docs or []:
            col, text = str(d.get("column", "")).strip(), str(d.get("text", "")).strip()
            if col and text:
                wanted[col] = (text, _sig(text))

        def read(conn):
            rows = conn.execute(
                "SELECT column_name, signature, model FROM rag_index "
                "WHERE kind='column' AND scope=? AND table_alias=?", (scope, alias)).fetchall()
            return {r["column_name"]: (r["signature"], r["model"]) for r in rows}

        existing = _db(db_path, read)
        todo = [c for c, (_, s) in wanted.items()
                if c not in existing or existing[c][0] != s or existing[c][1] != emb.name]
        gone = [c for c in existing if c not in wanted]
        stats["unchanged"] = len(wanted) - len(todo)

        vecs = _embed_batches(emb, [wanted[c][0] for c in todo], "passage") if todo else None
        now = time.time()

        def write(conn):
            for c, v in zip(todo, vecs if vecs is not None else []):
                text, sig = wanted[c]
                conn.execute(
                    "INSERT OR REPLACE INTO rag_index (kind, scope, table_alias, column_name, ref,"
                    " text, vector, dim, model, signature, payload, updated_at)"
                    " VALUES ('column', ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?)",
                    (scope, alias, c, c, text, _to_blob(v), int(len(v)), emb.name, sig, now))
            for c in gone:
                conn.execute(
                    "DELETE FROM rag_index WHERE kind='column' AND scope=? AND table_alias=? "
                    "AND column_name=?", (scope, alias, c))

        _db(db_path, write)
        stats["added"] = sum(1 for c in todo if c not in existing)
        stats["updated"] = len(todo) - stats["added"]
        stats["removed"] = len(gone)
        logger.debug("rag.sync_columns %s: %s", alias, stats)
    except Exception as e:
        logger.warning("rag.sync_columns failed (%s): %s", alias, e)
        stats["error"] = str(e)[:300]
    return stats


# ══════════════════════════════════════════════════════════════
#  أمثلة SQL (kind=example): استخراج المراجع والتحقق
# ══════════════════════════════════════════════════════════════

@trace_calls
def extract_sql_refs(sql: str, schema: dict) -> Optional[dict]:
    """
    مراجع SQL مقابل schema الحالي (بنفس tokenizer الـ ValueResolver):
      {"tables": [...], "columns": {alias: {col: type}},
       "string_literals": [{"tables","column","op","values"}],   # شروط نصية تصنيفية بسيطة
       "other_literals": N}                                     # أرقام/تواريخ/نصوص معقّدة في الفلاتر
    يرجع None لو تعذّر التحليل أو لا جدول معروفاً في الاستعلام.
    الـ literals تُحسب داخل WHERE/HAVING/ON فقط (وسائط الدوال مثل DATE_TRUNC('month') وأرقام
    GROUP BY 1 وLIMIT لا تُحسب).
    """
    tokens = _tokenize(sql)
    if not tokens or not schema:
        return None
    qualifiers, order = _collect_tables(tokens)
    table_ci = {t.casefold(): t for t in schema}
    used: list = []
    for name in order:
        real = table_ci.get(str(name).casefold())
        if real and real not in used:
            used.append(real)
    if not used:
        return None
    col_ci = {t: {str(c).casefold(): c for c in (schema[t].get("columns") or {})} for t in used}

    columns: dict = {}
    for tok in tokens:
        if tok.kind != "ident":
            continue
        key = tok.value.casefold()
        for t in used:
            c = col_ci[t].get(key)
            if c is not None:
                columns.setdefault(t, {})[c] = str(schema[t]["columns"][c])

    pred_positions: set = set()
    string_literals: list = []
    for pred in _extract_predicates(tokens):
        qual = pred["qualifier"]
        tname = qualifiers.get(qual.lower()) if qual else None
        cands = [table_ci[tname.casefold()]] if tname and tname.casefold() in table_ci else used
        key = pred["column"].casefold()
        owners = [t for t in cands if key in col_ci.get(t, {})]
        values = [tok.value for tok in pred["literals"]]
        if not owners or any(_looks_numeric(v) or _looks_date(v) for v in values):
            continue   # تُحسب ضمن other_literals أدناه
        string_literals.append({
            "tables": owners, "column": col_ci[owners[0]][key],
            "op": pred["op"], "values": values,
        })
        pred_positions.update(tok.start for tok in pred["literals"])

    other, clause = 0, None
    for tok in tokens:
        if tok.kind == "ident" and not tok.quoted and tok.is_kw(*_CLAUSE_WORDS):
            clause = tok.lower
            continue
        if clause in _FILTER_CLAUSES:
            if tok.kind == "number" or (tok.kind == "string" and tok.start not in pred_positions):
                other += 1

    return {"tables": used, "columns": columns,
            "string_literals": string_literals, "other_literals": other}


def _literal_exists(lit: dict, table_getter: Callable, memo: dict) -> bool:
    """هل قيم شرط نصي موجودة فعلاً في عموده (بيانات الجدول كما يراها QueryEngine)؟"""
    key_col = str(lit["column"]).casefold()
    for t in lit["tables"]:
        try:
            df = table_getter(t)
        except Exception as e:
            logger.debug("rag literal check: table getter failed for %s: %s", t, e)
            continue
        if df is None:
            continue
        col = next((c for c in df.columns if str(c).casefold() == key_col), None)
        if col is None:
            continue
        mkey = (t, str(col))
        if mkey not in memo:
            memo[mkey] = set(df[col].dropna().astype(str).unique())
        distinct = memo[mkey]
        op, values = lit["op"], lit["values"]
        if op == "=":
            ok = values[0] in distinct
        elif op == "IN":
            ok = all(v in distinct for v in values)
        else:   # LIKE / ILIKE
            rx = _like_regex(values[0], ignore_case=(op == "ILIKE"))
            ok = any(rx.fullmatch(v) for v in distinct)
        if ok:
            return True
    return False


@trace_calls
def validate_example(
    payload: dict, schema: dict, table_getter: Optional[Callable] = None, *,
    send_values: bool = True, allow_literals: Optional[bool] = None,
    verify_literals: bool = True, memo: Optional[dict] = None,
) -> tuple:
    """
    صلاحية مثال مخزَّن الآن: (ok, reason). الشروط: SQL ضمن الحد الأقصى للطول، كل جداوله
    وأعمدته موجودة بنفس الأنواع، لا literals رقمية/تاريخية إلا لو RAG_EXAMPLES_ALLOW_LITERALS،
    وكل قيمة نصية فيه موجودة في عمودها عبر table_getter (وإلا يُرفض).
    verify_literals=False يتخطى فحص القيم (لتنظيف المخطط فقط في purge_invalid_examples).
    """
    if allow_literals is None:
        allow_literals = bool(config.RAG_EXAMPLES_ALLOW_LITERALS)
    sql = str(payload.get("sql", ""))
    if not sql or len(sql) > int(config.RAG_EXAMPLE_MAX_CHARS):
        return False, "sql_length"

    for table, cols in (payload.get("columns") or {}).items():
        have = (schema.get(table) or {}).get("columns")
        if have is None:
            return False, "table_missing"
        for col, typ in cols.items():
            if col not in have:
                return False, "column_missing"
            if str(have[col]).upper() != str(typ).upper():
                return False, "type_changed"
    for table in payload.get("tables") or []:
        if table not in schema:
            return False, "table_missing"

    if not verify_literals:
        return True, ""
    other = int(payload.get("other_literals", 0))
    strings = payload.get("string_literals") or []
    if (other or strings) and not send_values:
        return False, "literals_disabled"
    if other and not allow_literals:
        return False, "literals_not_allowed"
    if strings:
        if table_getter is None:
            return False, "literals_unverifiable"
        memo = memo if memo is not None else {}
        for lit in strings:
            if not _literal_exists(lit, table_getter, memo):
                return False, "literal_missing"
    return True, ""


def _sql_fingerprint(sql: str) -> str:
    return hashlib.sha1(" ".join(sql.split()).lower().encode("utf-8")).hexdigest()


# ─── قواعد رفض الالتقاط (فهرس نظيف لا يتلوّث من جديد) ─────────
# أسئلة لا تُفهم خارج محادثتها. «السابق» وحدها لا تكفي («مقارنة بالشهر السابق» سؤال مستقل)
_FOLLOW_UP_TEXT_RE = re.compile(
    r"(الجدول|[اإ]لجدول|ال[اإ]جاب[ةه]|الجواب|النتيج[ةه]|القائم[ةه])\s+السابق"
    r"|(^|\s)(منهم|منها|لهم|كمان|هؤلاء)(\s|$|[؟?،,])"
    r"|^\s*([اإ]حذف|وماذا|وكم|وما|ماذا عن|طب|طيب|نفس)(\s|$)")

# أسباب عزل عيبها في الـ SQL نفسه: يُرفض الاستعلام مهما كان نص السؤال.
# باقي الأسباب (متابعة، فلتر لم يُطلب) يُرفض معها المثال نفسه (السؤال + SQL) فقط.
_BAD_SQL_REASONS = frozenset({
    "gauge_shape", "remaining_without_good", "wrong_plan_remaining",
    "weight_without_quantity", "bad_status_value", "join_missing_code",
})


def _join_is_complete(sql: str, tables: list, relations: Optional[list]) -> bool:
    """
    لو استعمل الاستعلام جدولين بينهما علاقات مسجَّلة، يجب أن تظهر كل علاقة كشرط
    مساواة (أو USING). ربط ناقص المفتاح يكرر الصفوف فتتضخم المجاميع.
    """
    needed = [r for r in relations or []
              if r.get("from_table") in tables and r.get("to_table") in tables
              and r.get("from_table") != r.get("to_table")]
    if not needed or re.search(r"\bUNION\b", sql, re.IGNORECASE):
        return True
    text = sql.replace('"', "")
    text = re.sub(r"\bCAST\s*\(\s*([\w.]+)\s+AS\s+\w+\s*\)", r"\1", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[^\W\d]\w*\.", "", text).casefold()
    using = {c.strip() for group in re.findall(r"\busing\s*\(([^)]*)\)", text)
             for c in group.split(",")}
    for r in needed:
        a, b = str(r["from_col"]).casefold(), str(r["to_col"]).casefold()
        if a == b and a in using:
            continue
        pair = rf"(?<!\w){re.escape(a)}\s*=\s*{re.escape(b)}(?!\w)|(?<!\w){re.escape(b)}\s*=\s*{re.escape(a)}(?!\w)"
        if not re.search(pair, text):
            return False
    return True


def _known_example(conn, scope: str, model: str, fp: str, ref: str, q_clean: str) -> str:
    """سبب عدم الحفظ بالنظر إلى المخزَّن: "quarantined" | "exists" | "duplicate_question" | ""."""
    for r in conn.execute(
            "SELECT ref, signature, payload FROM rag_index "
            "WHERE kind='example_quarantine' AND scope=? AND (ref=? OR signature=?)",
            (scope, ref, fp)).fetchall():
        if r["ref"] == ref:
            return "quarantined"
        try:
            why = json.loads(r["payload"]).get("quarantine_reason") or []
        except ValueError:
            why = []
        if _BAD_SQL_REASONS.intersection(why):
            return "quarantined"
    wanted = normalize_text(q_clean)
    rows = conn.execute(
        "SELECT signature, text FROM rag_index WHERE kind='example' AND scope=? AND model=?",
        (scope, model)).fetchall()
    if any(r["signature"] == fp for r in rows):
        return "exists"
    if any(normalize_text(r["text"]) == wanted for r in rows):
        return "duplicate_question"
    return ""


@trace_calls
def add_example(
    db_path, question: str, sql: str, schema: dict, *, scope: str = "", source: str = "live",
    send_values: bool = True, embedder: Optional[Embedder] = None,
    relations: Optional[list] = None,
) -> dict:
    """
    حفظ مثال (سؤال → SQL) نُفِّذ بنجاح وبنتيجة غير فارغة — الفحص على المستدعي (ai_manager).
    حاجب (تضمين واحد) فيُستدعى من الخلفية فقط. يرجع {"ok": bool, "reason": str}:
    ok=True مع reason="exists" لو نفس الـ SQL محفوظ سابقاً ولو بسؤال آخر (بلا إعادة تضمين).
    relations (اختياري): علاقات المشروع (db.get_relations) لرفض JOIN ناقص المفاتيح.
    الأسباب الرافضة: disabled، question_too_short، not_select، sql_length،
    limit_without_request، no_known_tables، literals_disabled، embedder_unavailable، error،
    follow_up، incomplete_join، quarantined، duplicate_question.
    """
    try:
        if not is_enabled():
            return {"ok": False, "reason": "disabled"}
        q_clean = sanitize_question(question)
        if len(q_clean) < 3:
            return {"ok": False, "reason": "question_too_short"}
        if _FOLLOW_UP_TEXT_RE.search(str(question)):
            return {"ok": False, "reason": "follow_up"}
        sql = str(sql or "").strip().rstrip(";").strip()
        if not re.match(r"^\s*(SELECT|WITH)\b", sql, re.IGNORECASE) or ";" in sql:
            return {"ok": False, "reason": "not_select"}
        if len(sql) > int(config.RAG_EXAMPLE_MAX_CHARS):
            return {"ok": False, "reason": "sql_length"}
        # لا LIMIT إلا لو ذكر المستخدم عدداً (وإلا يتعلم النموذج إضافته من تلقاء نفسه)
        has_limit = bool(re.search(r"\bLIMIT\b", sql, re.IGNORECASE))
        if has_limit and not re.search(r"\d", str(question).translate(_DIGIT_TRANS)):
            return {"ok": False, "reason": "limit_without_request"}

        refs = extract_sql_refs(sql, schema)
        if refs is None:
            return {"ok": False, "reason": "no_known_tables"}
        if not _join_is_complete(sql, refs["tables"], relations):
            return {"ok": False, "reason": "incomplete_join"}
        if not send_values and (refs["string_literals"] or refs["other_literals"]):
            return {"ok": False, "reason": "literals_disabled"}

        fp = _sql_fingerprint(sql)
        ref = hashlib.sha1((fp + "|" + normalize_text(q_clean)).encode("utf-8")).hexdigest()[:24]
        emb = embedder or get_embedder()
        if emb is None:
            return {"ok": False, "reason": "embedder_unavailable"}

        known = _db(db_path, lambda c: _known_example(c, scope, emb.name, fp, ref, q_clean))
        if known:
            return {"ok": known == "exists", "reason": known}

        vec = embed([q_clean], "query", emb)
        if vec is None:
            return {"ok": False, "reason": "embedder_unavailable"}
        payload = {
            "question": str(question).strip()[:300], "sql": sql, "tables": refs["tables"],
            "columns": refs["columns"], "string_literals": refs["string_literals"],
            "other_literals": refs["other_literals"], "has_limit": has_limit, "source": source,
        }
        cap = int(config.RAG_MAX_EXAMPLES_STORED)

        def write(conn):
            conn.execute(
                "INSERT OR REPLACE INTO rag_index (kind, scope, table_alias, column_name, ref,"
                " text, vector, dim, model, signature, payload, updated_at)"
                " VALUES ('example', ?, '', '', ?, ?, ?, ?, ?, ?, ?, ?)",
                (scope, ref, q_clean, _to_blob(vec[0]), int(vec.shape[1]), emb.name, fp,
                 json.dumps(payload, ensure_ascii=False), time.time()))
            conn.execute(
                "DELETE FROM rag_index WHERE rowid IN (SELECT rowid FROM rag_index "
                "WHERE kind='example' AND scope=? ORDER BY updated_at DESC LIMIT -1 OFFSET ?)",
                (scope, cap))

        _db(db_path, write)
        logger.debug("rag.add_example source=%s tables=%s", source, refs["tables"])
        return {"ok": True, "reason": ""}
    except Exception as e:
        logger.warning("rag.add_example failed: %s", e)
        return {"ok": False, "reason": "error"}


def _first_sql(text: str) -> str:
    """أول استعلام من نص قد يحمل عناوين '-- title' (صيغة sql المجمَّع لنتائج qa/story)."""
    first = re.split(r"\n\s*\n(?=--)", str(text or "").strip())[0]
    return "\n".join(ln for ln in first.splitlines() if not ln.strip().startswith("--")).strip()


_SINGLE_SQL_TYPES = ("table", "chart", "gauge", "kpi")


@trace_calls
def backfill_examples(db, schema: dict, *, send_values: bool = True, scope: str = "",
                      embedder: Optional[Embedder] = None) -> dict:
    """
    استعادة أمثلة من الماضي (للخلفية): chat_history (نتائج مفردة table/chart/gauge/kpi
    بصفوف > 0 وبلا خطأ) وخلايا اللوحات (base_sql نصي لخلية ناجحة). نتائج qa/story لا
    تُستعاد (انظر توثيق الوحدة). يرجع {"added": N, "existing": N, "skipped": {سبب: عدد}}.
    """
    out = {"added": 0, "existing": 0, "skipped": {}}
    candidates: list = []
    relations: list = []
    try:
        relations = db.get_relations()
    except Exception as e:
        logger.warning("rag.backfill_examples: reading relations failed: %s", e)
    try:
        for row in db.get_chat_history(limit=int(config.RAG_BACKFILL_CHAT_LIMIT)):
            data = row.get("result_data") or {}
            if (row.get("result_type") in _SINGLE_SQL_TYPES and not row.get("error")
                    and row.get("sql_query") and int(data.get("rows") or 0) > 0):
                candidates.append((row.get("question"), _first_sql(row["sql_query"]), "chat"))
        for dash in db.get_dashboards():
            for cell in db.get_dashboard_cells(dash["id"]):
                base = str(cell.get("base_sql") or "").strip()
                if (cell.get("display_type") in _SINGLE_SQL_TYPES and base and not base.startswith("[")
                        and not cell.get("last_error") and cell.get("last_result")):
                    candidates.append((cell.get("question"), base, "cell"))
    except Exception as e:
        logger.warning("rag.backfill_examples: reading sources failed: %s", e)
        return out

    for question, sql, source in candidates:
        if not question or not sql:
            continue
        r = add_example(db.db_path, question, sql, schema, scope=scope, source=source,
                        send_values=send_values, embedder=embedder, relations=relations)
        if r["ok"] and r["reason"] == "exists":
            out["existing"] += 1
        elif r["ok"]:
            out["added"] += 1
        else:
            out["skipped"][r["reason"]] = out["skipped"].get(r["reason"], 0) + 1
    logger.info("rag.backfill_examples: %s", out)
    return out


@trace_calls
def purge_invalid_examples(db_path, schema: dict, scope: str = "") -> int:
    """حذف الأمثلة التي لم تعد جداولها/أعمدتها/أنواعها مطابقة للـ schema الحالي. يرجع عدد المحذوف."""
    try:
        def run(conn):
            rows = conn.execute(
                "SELECT ref, payload FROM rag_index WHERE kind='example' AND scope=?", (scope,)).fetchall()
            bad = []
            for r in rows:
                try:
                    payload = json.loads(r["payload"])
                except ValueError:
                    bad.append(r["ref"])
                    continue
                if not validate_example(payload, schema, verify_literals=False)[0]:
                    bad.append(r["ref"])
            for ref in bad:
                conn.execute("DELETE FROM rag_index WHERE kind='example' AND scope=? AND ref=?",
                             (scope, ref))
            return len(bad)

        return _db(db_path, run)
    except Exception as e:
        logger.warning("rag.purge_invalid_examples failed: %s", e)
        return 0


# ══════════════════════════════════════════════════════════════
#  الاسترجاع الهجين
# ══════════════════════════════════════════════════════════════

class RagHit(NamedTuple):
    """
    عنصر مسترجَع. kind="column": table/column العمود وtext وصفه.
    kind="example": ref بصمة المثال وtext السؤال المنظَّف وpayload فيه question وsql.
    score = cosine (0-1). ambiguous = متقارب مع مرشح آخر (لا يُختار أحدهما صامتاً).
    """
    ref: str
    text: str
    score: float
    kind: str
    table: str
    column: str
    ambiguous: bool
    payload: dict


class _Matrix:
    """متجهات نوع/نطاق واحد + فهرس مقلوب لفظي (يُبنى مرة لكل تغيّر في الفهرس)."""
    __slots__ = ("stamp", "M", "rows", "postings", "doc_len", "avg_len")


_MATRICES: dict = {}
_MATRICES_LOCK = threading.Lock()


def _load_matrix(db_path, kind: str, scope: str, emb: Embedder) -> Optional[_Matrix]:
    """مصفوفة المتجهات للنوع (كاش مبني على (العدد، آخر تحديث) فيُبطَل بأي تغيير)."""
    def stamp_q(conn):
        r = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(MAX(updated_at), 0) AS m FROM rag_index "
            "WHERE kind=? AND scope=? AND model=?", (kind, scope, emb.name)).fetchone()
        return (r["c"], r["m"])

    stamp = _db(db_path, stamp_q)
    if stamp[0] == 0:
        return None
    key = (str(_rag_path(db_path)), kind, scope, emb.name)
    with _MATRICES_LOCK:
        cached = _MATRICES.get(key)
    if cached is not None and cached.stamp == stamp:
        return cached

    def load(conn):
        return conn.execute(
            "SELECT table_alias, column_name, ref, text, vector, dim, signature, payload FROM rag_index "
            "WHERE kind=? AND scope=? AND model=?", (kind, scope, emb.name)).fetchall()

    vectors, rows = [], []
    for r in _db(db_path, load):
        vec = _from_blob(r["vector"], int(r["dim"]))
        if vec is None or (emb.dim and len(vec) != emb.dim):
            continue   # متجه تالف أو من بُعد آخر: يُعامَل كمفقود
        vectors.append(vec)
        rows.append({"table": r["table_alias"], "column": r["column_name"], "ref": r["ref"],
                     "text": r["text"], "signature": r["signature"], "payload": r["payload"]})
    if not vectors:
        return None

    mat = _Matrix()
    mat.stamp, mat.M, mat.rows = stamp, np.vstack(vectors).astype(np.float32), rows
    mat.postings, lens = {}, []
    for i, row in enumerate(rows):
        toks = normalize_text(row["text"], keep_spaces=True).split()
        lens.append(len(toks))
        counts: dict = {}
        for t in toks:
            counts[t] = counts.get(t, 0) + 1
        for t, tf in counts.items():
            mat.postings.setdefault(t, []).append((i, tf))
    mat.doc_len = np.asarray(lens, dtype=np.float32)
    mat.avg_len = float(mat.doc_len.mean()) if len(lens) else 1.0
    with _MATRICES_LOCK:
        _MATRICES[key] = mat
    return mat


def _bm25(q_tokens: set, mat: _Matrix) -> np.ndarray:
    """BM25 مصغَّر: تطابق تام بوزن 1، واحتواء (≥4 أحرف للطرفين) بوزن _LEX_PARTIAL_WEIGHT."""
    n = len(mat.rows)
    scores = np.zeros(n, dtype=np.float32)
    for qt in q_tokens:
        for term, weight in _expand_term(qt, mat.postings):
            plist = mat.postings[term]
            idf = math.log(1 + (n - len(plist) + 0.5) / (len(plist) + 0.5))
            for i, tf in plist:
                norm = tf + _BM25_K1 * (1 - _BM25_B + _BM25_B * mat.doc_len[i] / max(mat.avg_len, 1e-6))
                scores[i] += weight * idf * tf * (_BM25_K1 + 1) / norm
    return scores


def _expand_term(qt: str, postings: dict) -> list:
    out = []
    for term in postings:
        if term == qt:
            out.append((term, 1.0))
        elif len(qt) >= 4 and len(term) >= 4 and (qt in term or term in qt):
            out.append((term, _LEX_PARTIAL_WEIGHT))
    return out


def _query_phrases(clean: str, limit: int) -> list:
    """
    عبارات قصيرة من السؤال المنظَّف (كلمة أو كلمتان غير وقفيتين) لتضمينها مستقلة: الأطول أولاً
    ثم الأكثر حروفاً، بلا تكرار (بعد التطبيع) وبلا عبارة تساوي السؤال كله، وحتى limit عبارة.
    """
    if limit <= 0:
        return []
    grams = [g for g in _ngrams(_question_words(clean)) if g[0] <= _PHRASE_MAX_WORDS]
    grams.sort(key=lambda g: (-g[0], -sum(len(t) for t in g[4]), g[1]))
    out, seen = [], set()
    for g in grams:
        phrase = g[3].strip()
        key = normalize_text(phrase)
        if len(key) < _PHRASE_MIN_CHARS or key in seen or phrase == clean:
            continue
        seen.add(key)
        out.append(phrase)
        if len(out) >= limit:
            break
    return out


def _rank(mat: _Matrix, sims: np.ndarray, q_tokens: set, min_score: float,
          lexical_gate: bool = True) -> tuple:
    """
    ترتيب مرشحي نوع واحد بدمج RRF. sims: درجات cosine لكل عنصر (لأعمدة: أعلى تشابه مع السؤال
    كاملاً أو أي عبارة منه). يرجع (فهارس مرتبة, sims). المؤهَّل: cosine ≥ min_score أو
    BM25 ≥ _LEX_MIN_SCORE؛ ثم تُسقط القاعدة النسبية الدلالي الأدنى بأكثر من RAG_REL_MARGIN
    من أعلى درجة دلالية (المطابقة اللفظية لا تُسقط).
    lexical_gate=False (الأمثلة): التطابق اللفظي يشارك في الترتيب فقط ولا يُؤهِّل وحده — كلمات
    شائعة مثل «السليم» و«المخطط» تتكرر في أسئلة سابقة كثيرة فتُدخل أمثلة بعيدة المعنى كضوضاء.
    """
    bm = _bm25(q_tokens, mat)
    k = int(config.RAG_RRF_K)
    rrf: dict = {}
    for r, i in enumerate(np.argsort(-sims)[:_RRF_DEPTH]):
        rrf[int(i)] = rrf.get(int(i), 0.0) + 1.0 / (k + r + 1)
    for r, i in enumerate([i for i in np.argsort(-bm)[:_RRF_DEPTH] if bm[i] >= _LEX_MIN_SCORE]):
        rrf[int(i)] = rrf.get(int(i), 0.0) + 1.0 / (k + r + 1)

    eligible = [i for i in rrf if sims[i] >= min_score or (lexical_gate and bm[i] >= _LEX_MIN_SCORE)]
    sem_scores = [float(sims[i]) for i in eligible if sims[i] >= min_score]
    if sem_scores:
        floor = max(sem_scores) - float(config.RAG_REL_MARGIN)
        eligible = [i for i in eligible if sims[i] >= floor or (lexical_gate and bm[i] >= _LEX_MIN_SCORE)]
    eligible.sort(key=lambda i: (-rrf[i], -float(sims[i])))
    return eligible, sims


def _flag_ambiguous(hits: list) -> list:
    """علامة الغموض: كل من يقع ضمن RAG_AMBIGUITY_MARGIN من الأعلى (لو كانوا اثنين فأكثر)."""
    if len(hits) < 2:
        return hits
    top = max(h.score for h in hits)
    close = [i for i, h in enumerate(hits) if top - h.score < float(config.RAG_AMBIGUITY_MARGIN)]
    if len(close) < 2:
        return hits
    return [h._replace(ambiguous=True) if i in close else h for i, h in enumerate(hits)]


@trace_calls
def retrieve(
    db_path, question: str, kinds=("column", "example"), k: Optional[int] = None, scope: str = "",
    *, schema: Optional[dict] = None, table_getter: Optional[Callable] = None,
    min_score: Optional[float] = None, send_values: bool = True,
) -> list:
    """
    أوصاف أعمدة وأمثلة SQL مرتبطة بالسؤال، بعد الحد الأدنى والتحقق. لا ترمي استثناءً
    (أي خلل ← [] مع سجل)، وترجع [] فوراً لو RAG معطَّل أو المضمِّن غير جاهز (يُطلق تحميله في الخلفية).

    k: None = الحد الافتراضي لكل نوع (RAG_TOP_K للأعمدة، RAG_EXAMPLES_K للأمثلة).
    schema: schema الحالي (db.get_schema/_schema) — مطلوب للتحقق من الأعمدة والأمثلة (بدونه
        يُتخطى النوع). table_getter(alias) → DataFrame: لتحقق القيم النصية في الأمثلة بحسب بيانات
        اللوحة (QueryEngine.get_table مربوطة بـ dashboard_id).
    min_score: تجاوز RAG_MIN_SCORE (للمعايرة).
    """
    if not is_enabled():
        return []
    t0 = time.monotonic()
    try:
        clean = sanitize_question(question)
        if len(clean) < 2 or not schema:
            return []
        emb = get_embedder()
        if emb is None or emb.failed:
            return []
        if not emb.ready():
            _ensure_warm(emb)
            logger.debug("rag.retrieve skipped: embedder warming up")
            return []

        # السؤال كاملاً أولاً ثم عباراته القصيرة (للأعمدة فقط): تشابه العمود = أعلى تشابه مع أيٍّ منها
        phrases = _query_phrases(clean, int(_cfg("RAG_PHRASE_MAX", 8))) \
            if ("column" in kinds and bool(_cfg("RAG_PHRASE_QUERIES", True))) else []
        qmat = _embed_queries(emb, [clean] + phrases)
        q_tokens = _question_tokens(clean)
        budget = float(config.RAG_QUERY_BUDGET_SECONDS)
        hits: list = []

        for kind in kinds:
            if kind not in _FILTER_KINDS:
                continue
            limit = int(k) if k is not None else int(
                config.RAG_TOP_K if kind == "column" else config.RAG_EXAMPLES_K)
            if limit <= 0:
                continue
            if time.monotonic() - t0 > budget:
                logger.debug("rag.retrieve budget exceeded before kind=%s", kind)
                break
            mat = _load_matrix(db_path, kind, scope, emb)
            if mat is None:
                continue
            # عتبة لكل نوع: min_score الصريح (معايرة/probe) يطبَّق على النوعين، وإلا RAG_MIN_SCORE
            # للأعمدة وRAG_EXAMPLE_MIN_SCORE للأمثلة (تشابه سؤال بسؤال مرتفع بطبيعته)
            if min_score is not None:
                threshold = float(min_score)
            elif kind == "example":
                threshold = float(_cfg("RAG_EXAMPLE_MIN_SCORE", 0.90))
            else:
                threshold = float(config.RAG_MIN_SCORE)
            raw = (mat.M @ qmat.T).max(axis=1) if kind == "column" else mat.M @ qmat[0]
            order, sims = _rank(mat, raw, q_tokens, threshold, lexical_gate=(kind == "column"))

            kind_hits, seen_sql, memo = [], set(), {}
            for i in order:
                row = mat.rows[i]
                if kind == "column":
                    cols = (schema.get(row["table"]) or {}).get("columns") or {}
                    if row["column"] not in cols:
                        continue
                    kind_hits.append(RagHit(row["ref"], row["text"], float(sims[i]), kind,
                                            row["table"], row["column"], False, {}))
                else:
                    if row["signature"] in seen_sql:
                        continue
                    try:
                        payload = json.loads(row["payload"])
                    except ValueError:
                        continue
                    ok, reason = validate_example(payload, schema, table_getter,
                                                  send_values=send_values, memo=memo)
                    if not ok:
                        logger.debug("rag.retrieve example rejected: %s", reason)
                        continue
                    seen_sql.add(row["signature"])
                    kind_hits.append(RagHit(row["ref"], row["text"], float(sims[i]), kind,
                                            "", "", False, payload))
                if len(kind_hits) >= limit:
                    break
            hits.extend(_flag_ambiguous(kind_hits))

        logger.debug(
            "rag.retrieve q=%r phrases=%s hits=%s (%.0fms)", clean, phrases,
            [(h.kind, f"{h.table}.{h.column}" if h.kind == "column" else h.ref[:8],
              round(h.score, 3), h.ambiguous) for h in hits],
            1000 * (time.monotonic() - t0))
        return hits
    except Exception as e:
        logger.warning("rag.retrieve failed — falling back to the lexical path: %s", e)
        return []


# ══════════════════════════════════════════════════════════════
#  صيانة وحالة
# ══════════════════════════════════════════════════════════════

@trace_calls
def drop_table(db_path, alias: str) -> None:
    """حذف أوصاف أعمدة جدول والأمثلة التي تستخدمه (عند حذف الجدول من المشروع)."""
    try:
        def run(conn):
            conn.execute("DELETE FROM rag_index WHERE table_alias=? AND kind='column'", (alias,))
            for r in conn.execute("SELECT scope, ref, payload FROM rag_index WHERE kind='example'").fetchall():
                try:
                    uses = alias in (json.loads(r["payload"]).get("tables") or [])
                except ValueError:
                    uses = True
                if uses:
                    conn.execute("DELETE FROM rag_index WHERE kind='example' AND scope=? AND ref=?",
                                 (r["scope"], r["ref"]))
        _db(db_path, run)
    except Exception as e:
        logger.warning("rag.drop_table failed (%s): %s", alias, e)


@trace_calls
def clear(db_path) -> None:
    """مسح الفهرس كله (يُعاد بناؤه بالفهرسة التالية)."""
    try:
        _db(db_path, lambda conn: conn.execute("DELETE FROM rag_index"))
    except Exception as e:
        logger.warning("rag.clear failed: %s", e)


@trace_calls
def status(db_path=None) -> dict:
    """حالة للواجهة/التشخيص: التفعيل، المضمِّن، وعدد العناصر لكل نوع (لو أُعطي db_path)."""
    emb = get_embedder()
    out = {"enabled": is_enabled(), "model": getattr(emb, "name", ""),
           "ready": bool(emb and emb.ready()), "failed": bool(emb and emb.failed), "counts": {}}
    if db_path is not None and _rag_path(db_path).exists():
        try:
            rows = _db(db_path, lambda c: c.execute(
                "SELECT kind, COUNT(*) AS n FROM rag_index GROUP BY kind").fetchall())
            out["counts"] = {r["kind"]: r["n"] for r in rows}
        except Exception as e:
            logger.debug("rag.status counts skipped: %s", e)
    return out


# ══════════════════════════════════════════════════════════════
#  اختبار ذاتي (مضمِّن وهمي حتمي — بلا نموذج ولا شبكة)
# ══════════════════════════════════════════════════════════════

def _selftest() -> int:
    """يتحقق من التخزين/الاسترجاع/التحقق على مجلد مؤقت. يرجع 0 عند النجاح."""
    import tempfile

    class _HashEmbedder(Embedder):
        """مضمِّن وهمي: حقيبة trigrams مُجزَّأة إلى 256 بُعداً (يلتقط التشابه اللفظي فقط)."""
        name, dim = "test:hash", 256

        def ready(self):
            return True

        def warmup(self):
            pass

        def embed(self, texts, kind="passage"):
            out = np.zeros((len(texts), self.dim), dtype=np.float32)
            for r, t in enumerate(texts):
                t = f" {normalize_text(t, keep_spaces=True)} "
                for i in range(len(t) - 2):
                    out[r, int(hashlib.md5(t[i:i + 3].encode()).hexdigest(), 16) % self.dim] += 1
            return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)

    failures = []

    def check(name, cond):
        print(("✔ " if cond else "✘ ") + name)
        if not cond:
            failures.append(name)

    check("sanitize يزيل الأرقام والتواريخ",
          sanitize_question("اعرض أعلى ٥ عملاء في 2026-01-01 بنسبة 12.5%") == "اعرض أعلى عملاء في بنسبة")

    with tempfile.TemporaryDirectory() as tmp:
        dbp = Path(tmp) / "project.db"
        emb = _HashEmbedder()
        set_override(True)
        try:
            schema = {"brass": {"columns": {"السليم": "INTEGER", "اجمالي_وزن_السليم": "REAL",
                                            "الهالك": "REAL", "العميل": "TEXT"}, "sample": []}}
            docs = [
                {"column": "السليم", "text": build_column_text("السليم", description="عدد القطع السليمة المنتجة")},
                {"column": "اجمالي_وزن_السليم", "text": build_column_text("اجمالي_وزن_السليم", description="وزن القطع السليمة بالكيلو")},
                {"column": "الهالك", "text": build_column_text("الهالك", description="القطع المعيبة والفاقد")},
            ]
            st = sync_columns(dbp, "brass", docs, embedder=emb)
            check("sync_columns يضيف 3", st["added"] == 3 and not st["error"])
            st = sync_columns(dbp, "brass", docs, embedder=emb)
            check("sync_columns تدريجي (لا إعادة تضمين)", st["unchanged"] == 3 and st["added"] == 0)

            import config as _cfg
            _EMBEDDERS[("st", _cfg.RAG_EMBED_MODEL.partition(":")[2], "")] = emb
            hits = retrieve(dbp, "وزن القطع السليمة", ("column",), schema=schema, min_score=0.2)
            check("retrieve column الأعلى = اجمالي_وزن_السليم", bool(hits) and hits[0].column == "اجمالي_وزن_السليم")
            gone = {"brass": {"columns": {"السليم": "INTEGER"}, "sample": []}}
            hits = retrieve(dbp, "وزن القطع السليمة", ("column",), schema=gone, min_score=0.2)
            check("retrieve يتحقق من وجود العمود في schema", all(h.column == "السليم" for h in hits))

            sql = 'SELECT "العميل", SUM("السليم") AS total FROM brass GROUP BY "العميل"'
            r = add_example(dbp, "اعرض إجمالي القطع السليمة لكل عميل", sql, schema, embedder=emb)
            check("add_example يقبل مثالاً سليماً", r["ok"] and not r["reason"])
            r = add_example(dbp, "اعرض إجمالي القطع السليمة لكل عميل", sql, schema, embedder=emb)
            check("add_example يتعرف على المكرر", r["reason"] == "exists")
            r = add_example(dbp, "مجموع السليم حسب العميل", sql, schema, embedder=emb)
            check("نفس الـ SQL بسؤال آخر لا يُكرَّر", r["reason"] == "exists")
            r = add_example(dbp, "رتب الجدول السابق بالعميل", sql, schema, embedder=emb)
            check("سؤال المتابعة يُرفض", r["reason"] == "follow_up")
            rels = [{"from_table": "a", "to_table": "b", "from_col": c, "to_col": c} for c in ("x", "y")]
            check("JOIN ناقص المفتاح يُرفض",
                  not _join_is_complete('SELECT 1 FROM a JOIN b ON a."x"=b."x"', ["a", "b"], rels))
            check("JOIN كامل يمر",
                  _join_is_complete('SELECT 1 FROM a JOIN b ON a."x"=b."x" AND a."y"=b."y"', ["a", "b"], rels))
            r = add_example(dbp, "اعرض أول عملاء", sql + " LIMIT 5", schema, embedder=emb)
            check("LIMIT بلا رقم في السؤال يُرفض", r["reason"] == "limit_without_request")
            r = add_example(dbp, "إجمالي السليم للعميل روفا",
                            'SELECT SUM("السليم") FROM brass WHERE "العميل" = \'ROVA\'', schema, embedder=emb)
            check("مثال بقيمة نصية يُقبل", r["ok"])
            r = add_example(dbp, "إجمالي السليم في 2026",
                            'SELECT SUM("السليم") FROM brass WHERE "الهالك" > 100', schema, embedder=emb)
            check("literal رقمي يُقبل مخزَّناً", r["ok"])

            import pandas as pd
            df = pd.DataFrame({"العميل": ["ROVA", "X"], "السليم": [1, 2]})
            getter = lambda alias: df if alias == "brass" else None
            getter2 = lambda alias: df[df["العميل"] != "ROVA"] if alias == "brass" else None

            def sqls_for(q, g):
                found = retrieve(dbp, q, ("example",), schema=schema, table_getter=g, min_score=0.2, k=10)
                return [h.payload["sql"] for h in found]

            # كل فحص يستعمل سؤالاً قريباً من نص المثال المقصود (القاعدة النسبية تُسقط
            # الأمثلة البعيدة عن أعلى درجة)، وكل فحص "رفض" له نظير "قبول" حتى لا يمرّ فارغاً
            check("مثال بلا literals يُسترجع", sql in sqls_for("اعرض إجمالي القطع السليمة لكل عميل", getter))
            check("مثال بقيمة نصية موجودة يمر", any("ROVA" in x for x in sqls_for("إجمالي السليم للعميل روفا", getter)))
            check("قيمة خارج فلتر اللوحة تُسقط المثال",
                  not any("ROVA" in x for x in sqls_for("إجمالي السليم للعميل روفا", getter2)))
            old_flag = config.RAG_EXAMPLES_ALLOW_LITERALS
            try:
                config.RAG_EXAMPLES_ALLOW_LITERALS = True
                check("literal رقمي يمر عند ALLOW_LITERALS=True",
                      any("> 100" in x for x in sqls_for("إجمالي السليم في 2026", getter)))
                config.RAG_EXAMPLES_ALLOW_LITERALS = False
                check("literal رقمي يُرفض عند ALLOW_LITERALS=False",
                      not any("> 100" in x for x in sqls_for("إجمالي السليم في 2026", getter)))
            finally:
                config.RAG_EXAMPLES_ALLOW_LITERALS = old_flag
            # عتبة الأمثلة مستقلة، ولا يُؤهِّل التطابق اللفظي مثالاً وحده
            qq = "إجمالي القطع السليمة عميل"
            old_min, had_ex = config.RAG_MIN_SCORE, hasattr(config, "RAG_EXAMPLE_MIN_SCORE")
            old_ex = getattr(config, "RAG_EXAMPLE_MIN_SCORE", None)
            try:
                config.RAG_MIN_SCORE, config.RAG_EXAMPLE_MIN_SCORE = 0.2, 0.2
                both = retrieve(dbp, qq, ("column", "example"), schema=schema, table_getter=getter)
                config.RAG_EXAMPLE_MIN_SCORE = 0.999
                strict = retrieve(dbp, qq, ("column", "example"), schema=schema, table_getter=getter)
            finally:
                config.RAG_MIN_SCORE = old_min
                if had_ex:
                    config.RAG_EXAMPLE_MIN_SCORE = old_ex
                else:
                    del config.RAG_EXAMPLE_MIN_SCORE
            check("عتبة الأمثلة مستقلة: عالية فتسقط الأمثلة وتبقى الأعمدة",
                  any(h.kind == "example" for h in both) and any(h.kind == "column" for h in both)
                  and not any(h.kind == "example" for h in strict) and any(h.kind == "column" for h in strict))
            check("build_column_text: الوصف قبل الاسم وبلا الدور",
                  build_column_text("اجمالي_وزن_السليم", description="وزن القطع", role="measure", unit="كجم")
                  == "وزن القطع | اجمالي وزن السليم | كجم")
            ph = _query_phrases(sanitize_question("ما إجمالي الإنتاج الجيد لكل عميل؟ 2026"), 8)
            check("_query_phrases: الثنائية أولاً بلا كلمات وقف", ph[:1] == ["الإنتاج الجيد"] and "عميل" in ph and "إجمالي" not in ph)
            config.RAG_PHRASE_QUERIES = False
            try:
                off = retrieve(dbp, "وزن القطع السليمة", ("column",), schema=schema, min_score=0.2)
            finally:
                del config.RAG_PHRASE_QUERIES
            check("RAG_PHRASE_QUERIES=False يعمل", bool(off) and off[0].column == "اجمالي_وزن_السليم")

            changed = {"brass": {"columns": {"السليم": "REAL", "العميل": "TEXT", "الهالك": "REAL"}, "sample": []}}
            hits = retrieve(dbp, "إجمالي القطع السليمة لكل عميل", ("example",), schema=changed,
                            table_getter=getter, min_score=0.2, k=10)
            check("تغيّر نوع العمود يُسقط الأمثلة", not hits)
            check("purge يحذف غير الصالح", purge_invalid_examples(dbp, changed) >= 1)

            set_override(False)
            check("RAG معطَّل ← retrieve فارغة", retrieve(dbp, "السليم", schema=schema) == [])
            set_override(True)
            _rag_path(dbp).write_bytes(b"garbage" * 100)
            _discard_ready = _READY.discard(str(_rag_path(dbp)))
            st = sync_columns(dbp, "brass", docs, embedder=emb)
            check("rag.db تالف يُعاد بناؤه تلقائياً", st["added"] == 3 and not st["error"])
        finally:
            set_override(None)
    print("\nالنتيجة:", "PASS" if not failures else f"FAIL ({len(failures)})")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(_selftest() if "--selftest" in sys.argv else 0)
