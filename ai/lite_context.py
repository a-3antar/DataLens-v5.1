"""
ai/lite_context.py
==================
سياق مصغَّر ومؤسَّس على البيانات الفعلية لـ prompts محرك Ollama (lite).

لماذا؟ النماذج المحلية الصغيرة (num_ctx≈4096) تهلوس لسببين: (١) الـ prompt
الطويل يُقتطع من بدايته فتضيع القواعد، (٢) تخمّن أسماء أعمدة وقيماً لا
وجود لها. هذه الوحدة تعالج الاثنين بدون أي استدعاء AI وبدون streamlit:

  select_schema   : تقليص الـ schema إلى أقل جداول/أعمدة تلزم السؤال.
  filter_relations: إبقاء العلاقات التي يغطيها الـ schema المقلَّص فقط.
  ground_values   : تأريض عبارات السؤال بقيم فعلية موجودة في أعمدة
                    تصنيفية (فلا يضطر النموذج لتخمين 'سانا جاز' أو 'SANA - GAS').
  question_hints  : كلمات السؤال ← تلميحات SQL (SUM/AVG/COUNT/ORDER BY/DATE_TRUNC).
  build_example   : مثال SQL واحد صحيح من الجداول/الأعمدة المختارة وبقيمة
                    حقيقية مؤسَّسة إن وُجدت (يحل محل PromptBuilder._sql_example في lite).

عقد الاستخدام من ai/ai_manager.py (الملف 6):
    sub   = select_schema(schema, question, relations, knowledge_profile)
    rels  = filter_relations(relations, sub)
    vals  = ground_values(question, lambda a: qe.get_table(a, dashboard_id),
                          list(sub), db_path=db.db_path, scope=dashboard_id or "")
    hints = question_hints(question, {t: i["columns"] for t, i in sub.items()})
    ex    = build_example(sub, vals)
  knowledge_profile (اختياري): {"semantic": KnowledgeManager.get_semantic(),
  "profile": KnowledgeManager.get_profile()} — ويُقبل أيضاً ناتج أي منهما خاماً.

🆕 تعزيز RAG الدلالي (المرحلة 1 — core/rag_index.py):
-------------------------------------------------------
معاملان اختياريان يستقبلان نتيجة rag_index.retrieve(kind="column") بعد تحققها من وجود
الأعمدة في الـ schema، فيلتقط الاسترجاع الدلالي المرادفات واختلاف اللغة (مثل «إيراد» ↔
net_amount) حيث تفشل المطابقة اللفظية:
  - select_schema(..., rag_scores={table: {column: score}}): العمود المسترجَع يأخذ
    _RAG_COLUMN_BONUS نقطة (نفس وزن مطابقة اسم العمود) فيدخل في حساب مطابقة الجدول
    وفي أولوية الأعمدة عند القص. يبقى اللفظي أساساً والدلالي معزِّزاً، وعمود/جدول
    غير موجود في الـ schema لا أثر له (الحلقات على الـ schema لا على المسترجَع).
  - question_hints(..., rag_columns=[...]): سطر "Likely related columns" لأعمدة
    استرجعها RAG ولم يلتقطها اللفظي (أسماؤها من الأعمدة المعروفة فقط).
بدون هذين المعاملين (الافتراضي) السلوك كما كان بالضبط. ground_values وbuild_example لم
تتغيّرا: تأريض القيم الدلالي مؤجَّل للمرحلة الثانية.

ground_values — كيف تعمل
--------------------------
لكل عمود تصنيفي (core.value_resolver.is_categorical_column؛ تُستبعد
الأعمدة الرقمية والتاريخية والأكواد) يُبنى فهرس مرة واحدة: القيم الفريدة
(حتى RESOLVER_MAX_DISTINCT_SCANNED الأكثر تكراراً) + فهرس مقلوب بالكلمات
المطبَّعة (normalize_text) وببادئة 3 أحرف (لالتقاط الأخطاء الإملائية) +
مفتاح صوتي. عبارات السؤال (n-grams من 1 إلى 3 كلمات داخل مقاطع خالية من
كلمات الوقف) تُجلب لها مرشحات من الفهرس ثم تُقيَّم بـ
core.value_resolver._score_value ويُقبل ما بلغ ≥ 0.8. النتيجة دائماً
قيم موجودة فعلاً في العمود — لا قيمة مخترعة.
المطابقة الصوتية (heuristic): الكتابة العربية واللاتينية للاسم نفسه
(«سانا جاز» ↔ SANA - GAS) لا يجمعها تشابه إملائي، فيُحوَّل النصان إلى
هيكل ساكنيّ موحَّد (نقل حرفي عربي→لاتيني ثم طيّ فئات ساكنة متقاربة
g/j/k/q وs/z وd/t... وحذف الحروف المتحركة) وتُقبل تساوي المفتاحين بدرجة
0.8 — فقط حين تختلف كتابة العبارة عن كتابة القيمة (عربي مقابل لاتيني)،
وبطول مفتاح ≥ 3. هذه أضعف درجات المطابقة عمداً.

كاش الفهارس: مفتاحه (db_path, file_signature, scope, table, column) —
أضفنا scope (= dashboard_id أو "") لأن فلتر اللوحة (view) يغيّر القيم
المرئية دون أن تتغير بصمة الملف بين لوحتين. يُبطَل بتغيّر بصمة الملف
(نفس مبدأ كاش core/query_engine.py)، وبحد أقصى _INDEX_CACHE_MAX_ENTRIES
فهرساً و_INDEX_CACHE_MAX_VALUES قيمة مفهرسة إجمالاً (LRU). بدون db_path
لا كاش (يُبنى الفهرس لكل استدعاء).

ملاحظة أداء: دوال الحلقات الساخنة (_phonetic_key, _tok_match...) بلا
trace_calls عمداً (تُستدعى آلاف المرات لكل سؤال)؛ الدوال العامة وبناة
الفهارس مزيَّنة كبقية المشروع.
"""


from core.logger_config import trace_calls

import re
import logging
import threading
import unicodedata
from collections import Counter, OrderedDict
from typing import Callable, Iterable, Optional

from config import (
    OLLAMA_MAX_TABLES, OLLAMA_MAX_COLUMNS_PER_TABLE, RESOLVER_MAX_DISTINCT_SCANNED,
)
from core.project_db import file_signature
from core.value_resolver import normalize_text, is_categorical_column, _score_value

logger = logging.getLogger(__name__)

__all__ = [
    "select_schema", "filter_relations", "ground_values",
    "question_hints", "build_example",
]

# أدنى درجة لقبول قيمة مؤسَّسة (نفس عتبة مواصفات الطبقة الخفيفة)
_GROUND_MIN_SCORE = 0.8
# درجة المطابقة الصوتية عبر اختلاف الكتابة (أضعف من كل مستويات _score_value الجيدة)
_PHONETIC_SCORE = 0.8
# أقصى قيم لكل عمود تُعاد (الافتراضي)
_MAX_VALUES_PER_COLUMN = 3
# حدود البحث لكل عبارة
_MAX_NGRAM = 3
_MAX_NGRAMS = 60
_MAX_CANDIDATES = 60
_MAX_POSTING = 2000          # قائمة فهرس أطول من هذا غير مميِّزة فتُتجاهل
_MAX_PHONETIC_CANDIDATES = 20
_PHONETIC_MIN_LEN = 3

# حدود كاش الفهارس
_INDEX_CACHE_MAX_ENTRIES = 128
_INDEX_CACHE_MAX_VALUES = 300_000

# 🆕 نقاط إضافية لعمود استرجعه RAG دلالياً: نفس وزن مطابقة اسم العمود في select_schema
# (2 لكل كلمة مطابقة)، فيبقى اللفظي أساساً والدلالي معزِّزاً
_RAG_COLUMN_BONUS = 2


# ══════════════════════════════════════════════════════════════
#  كلمات الوقف + تقطيع السؤال
# ══════════════════════════════════════════════════════════════

_STOP_RAW = """
في من الى إلى على عن كم ما ماذا هو هي هل لكل حسب كل مع او أو و ثم عند هذا هذه ذلك تلك
التي الذي الذين بين خلال فقط اي أي كيف لماذا اين أين متى هناك لدي لدينا عندي انا نحن ان أن كان كانت يكون
اعرض اظهر أظهر اعطني أعطني احسب اوجد أوجد اريد أريد ابحث هات جدول بيانات
اجمالي إجمالي مجموع جملة متوسط معدل عدد اعلى أعلى اكبر أكبر اكثر أكثر اقل أقل ادنى أدنى
شهري شهريا شهرياً سنوي سنوياً يومي يومياً اسبوعي نسبة مقارنة
the a an of in on for by to and or what whats how many much show me give list total sum
average avg mean count top highest lowest most least min max per each is are was were
with from all it its their my our please number
"""
_STOPWORDS = {normalize_text(w) for w in _STOP_RAW.split() if normalize_text(w)}

_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)   # كلمات بلا شرطة سفلية (وزن_المنتج → كلمتان)


def _question_words(question: str) -> list:
    """[(الكلمة كما كُتبت, الكلمة المطبَّعة)] — المطبَّعة قد تكون '' (تُعامل كفاصل)."""
    return [(w, normalize_text(w)) for w in _WORD_RE.findall(question or "")]


def _question_tokens(question: str) -> set:
    """كلمات السؤال المطبَّعة غير الوقفية (طول ≥ 2) — لمطابقة الجداول/الأعمدة."""
    return {n for _, n in _question_words(question) if len(n) >= 2 and n not in _STOPWORDS}


def _tok_match(q: str, t: str) -> bool:
    """تطابق كلمتين مطبَّعتين: تساوٍ، أو احتواء متبادل لكلمتين طولهما ≥ 4."""
    return q == t or (len(q) >= 4 and len(t) >= 4 and (q in t or t in q))


def _overlap(qtok: set, text) -> int:
    """عدد كلمات السؤال التي تطابق كلمة في النص."""
    if not qtok or not text:
        return 0
    toks = set(normalize_text(text, keep_spaces=True).split())
    return sum(1 for q in qtok if q in toks or any(_tok_match(q, t) for t in toks))


def _ngrams(words: list) -> list:
    """
    عبارات السؤال المرشَّحة للتأريض: n-grams (1–3 كلمات) داخل مقاطع متصلة
    من كلمات غير وقفية. كل عنصر: (n, start, positions, raw_phrase, norm_tokens)
    مرتبة من الأطول للأقصر. عبارات الأرقام وحدها تُهمل.
    """
    runs, cur = [], []
    for i, (_, norm) in enumerate(words):
        if norm and norm not in _STOPWORDS:
            cur.append(i)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)

    out = []
    for run in runs:
        for n in range(1, _MAX_NGRAM + 1):
            for s in range(0, len(run) - n + 1):
                pos = run[s:s + n]
                norms = [words[p][1] for p in pos]
                if all(t.isdigit() for t in norms) or sum(len(t) for t in norms) < 2:
                    continue
                out.append((n, pos[0], frozenset(pos), " ".join(words[p][0] for p in pos), norms))
    out.sort(key=lambda g: (-g[0], g[1]))
    return out[:_MAX_NGRAMS]


# ══════════════════════════════════════════════════════════════
#  المفتاح الصوتي (عربي ↔ لاتيني)
# ══════════════════════════════════════════════════════════════

_AR2LAT = {
    "ا": "a", "أ": "a", "إ": "a", "آ": "a", "ٱ": "a", "ى": "a",
    "ب": "b", "ت": "t", "ث": "s", "ج": "j", "ح": "h", "خ": "h",
    "د": "d", "ذ": "z", "ر": "r", "ز": "z", "س": "s", "ش": "s",
    "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "", "غ": "g",
    "ف": "f", "ق": "k", "ك": "k", "ل": "l", "م": "m", "ن": "n",
    "ه": "h", "ة": "", "و": "w", "ي": "y", "ؤ": "w", "ئ": "y", "ء": "",
    "پ": "b", "چ": "j", "گ": "g", "ڤ": "f",
}
_DIGRAPHS = (("sh", "s"), ("kh", "h"), ("th", "t"), ("ph", "f"), ("gh", "k"), ("ch", "k"))
_FOLD = str.maketrans({"c": "k", "q": "k", "g": "k", "j": "k", "x": "s",
                       "z": "s", "p": "b", "v": "f", "d": "t"})
_VOWELS = set("aeiouyw")
_REPEAT_RE = re.compile(r"([^\W\d_])\1+", re.UNICODE)
_AR_LETTER_RE = re.compile(r"[\u0600-\u06FF]")
_LAT_LETTER_RE = re.compile(r"[A-Za-z]")


def _phonetic_key(text) -> str:
    """
    هيكل ساكنيّ تقريبي للنص: نقل حرفي عربي→لاتيني، طيّ فئات ساكنة متقاربة،
    حذف الحروف المتحركة والفواصل. «سانا جاز» و«SANA - GAS» ← "snks" معاً.
    تقريب heuristic: يُستعمل فقط لاقتراح قيمة موجودة فعلاً (راجع توثيق الوحدة).
    """
    t = unicodedata.normalize("NFKD", str(text)).casefold()
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    out = []
    for ch in t:
        if ch in _AR2LAT:
            out.append(_AR2LAT[ch])
        elif ch.isalnum():
            out.append(ch)
    s = "".join(out)
    for a, b in _DIGRAPHS:
        s = s.replace(a, b)
    s = s.translate(_FOLD)
    s = "".join(ch for ch in s if ch not in _VOWELS)
    return _REPEAT_RE.sub(r"\1", s)


def _script_of(text: str) -> str:
    """'ar' | 'lat' | 'other' — الكتابة الغالبة في النص."""
    ar = len(_AR_LETTER_RE.findall(text))
    la = len(_LAT_LETTER_RE.findall(text))
    if ar == 0 and la == 0:
        return "other"
    return "ar" if ar >= la else "lat"


# ══════════════════════════════════════════════════════════════
#  فهرس الأعمدة التصنيفية + كاشه
# ══════════════════════════════════════════════════════════════

class _ColumnIndex:
    """فهرس عمود تصنيفي واحد: القيم + فهرس مقلوب (كلمة/بادئة) + فهرس صوتي."""
    __slots__ = ("values", "postings", "phon", "weight")

    def __init__(self, values, postings, phon):
        self.values = values
        self.postings = postings
        self.phon = phon
        self.weight = len(values)


_MISS = object()
_INDEX_CACHE: "OrderedDict[tuple, Optional[_ColumnIndex]]" = OrderedDict()
_INDEX_CACHE_LOCK = threading.Lock()


@trace_calls
def _build_index(series) -> Optional[_ColumnIndex]:
    """فهرس عمود، أو None لو العمود غير تصنيفي (رقم/تاريخ/كود/منطقي...)."""
    if not is_categorical_column(series):
        return None
    counts = series.dropna().astype(str).value_counts()
    values = [v for v in counts.index[:RESOLVER_MAX_DISTINCT_SCANNED] if v and v.strip()]
    if not values:
        return None

    postings: dict = {}
    phon: dict = {}
    for i, v in enumerate(values):
        for tok in set(normalize_text(v, keep_spaces=True).split()):
            postings.setdefault(tok, []).append(i)
            if len(tok) >= 3:
                postings.setdefault("p:" + tok[:3], []).append(i)
        key = _phonetic_key(v)
        if len(key) >= _PHONETIC_MIN_LEN:
            phon.setdefault(key, []).append(i)
    return _ColumnIndex(values, postings, phon)


@trace_calls
def _cache_lookup(key: tuple):
    with _INDEX_CACHE_LOCK:
        if key not in _INDEX_CACHE:
            return _MISS
        _INDEX_CACHE.move_to_end(key)
        return _INDEX_CACHE[key]


@trace_calls
def _cache_store(key: tuple, idx: Optional[_ColumnIndex]) -> None:
    with _INDEX_CACHE_LOCK:
        # فهارس نفس المشروع ببصمة أقدم صارت باطلة — تُحذف فوراً
        for k in [k for k in _INDEX_CACHE if k[0] == key[0] and k[1] != key[1]]:
            del _INDEX_CACHE[k]
        _INDEX_CACHE[key] = idx
        _INDEX_CACHE.move_to_end(key)
        total = sum(e.weight for e in _INDEX_CACHE.values() if e is not None)
        while len(_INDEX_CACHE) > 1 and (
            len(_INDEX_CACHE) > _INDEX_CACHE_MAX_ENTRIES or total > _INDEX_CACHE_MAX_VALUES
        ):
            _, old = _INDEX_CACHE.popitem(last=False)
            if old is not None:
                total -= old.weight


@trace_calls
def _get_index(series, alias: str, column, db_path, sig, scope: str) -> Optional[_ColumnIndex]:
    if db_path is None:
        return _build_index(series)
    key = (str(db_path), sig, scope or "", alias, str(column))
    hit = _cache_lookup(key)
    if hit is not _MISS:
        return hit
    idx = _build_index(series)
    _cache_store(key, idx)
    return idx


# ══════════════════════════════════════════════════════════════
#  ground_values
# ══════════════════════════════════════════════════════════════

def _candidates(idx: _ColumnIndex, norm_tokens: list, phon_key: str) -> tuple:
    """(فهارس القيم المرشحة من الكلمات/البوادئ, فهارس المرشحة صوتياً)."""
    hits: Counter = Counter()
    for tok in norm_tokens:
        exact = idx.postings.get(tok)
        if exact and len(exact) <= _MAX_POSTING:
            for i in exact:
                hits[i] += 2
        if len(tok) >= 3:
            pref = idx.postings.get("p:" + tok[:3])
            if pref and len(pref) <= _MAX_POSTING:
                for i in pref:
                    hits[i] += 1
    cand = [i for i, _ in hits.most_common(_MAX_CANDIDATES)]
    phon = []
    if len(phon_key) >= _PHONETIC_MIN_LEN:
        phon = idx.phon.get(phon_key, [])[:_MAX_PHONETIC_CANDIDATES]
    return cand, phon


def _match_column(idx: _ColumnIndex, ngrams: list) -> list:
    """
    قيم العمود المطابقة لعبارات السؤال: [(score, value)] مرتبة بالدرجة ثم
    الأقصر. عبارة أطول طابقت بثقة ≥ 0.9 تُغطّي كلماتها فلا تُفحص العبارات
    الأقصر الداخلة فيها.
    """
    covered: set = set()
    found: dict = {}
    for _n, _start, positions, raw_phrase, norm_tokens in ngrams:
        if positions & covered:
            continue
        phon_key = _phonetic_key(raw_phrase)
        cand, phon = _candidates(idx, norm_tokens, phon_key)

        scored: dict = {}
        for i in cand:
            sc = _score_value(idx.values[i], raw_phrase, [])
            if sc is not None:
                scored[i] = sc[0]
        if phon:
            phrase_script = _script_of(raw_phrase)
            for i in phon:
                if scored.get(i, 0.0) >= _PHONETIC_SCORE:
                    continue
                value_script = _script_of(idx.values[i])
                if {phrase_script, value_script} == {"ar", "lat"}:
                    scored[i] = max(scored.get(i, 0.0), _PHONETIC_SCORE)

        good = [(s, idx.values[i]) for i, s in scored.items() if s >= _GROUND_MIN_SCORE]
        if not good:
            continue
        for s, v in good:
            if v not in found or s > found[v]:
                found[v] = s
        if max(s for s, _ in good) >= 0.9:
            covered |= positions
    return sorted(((s, v) for v, s in found.items()), key=lambda x: (-x[0], len(x[1]), x[1]))


@trace_calls
def ground_values(
    question: str,
    table_getter: Callable,
    tables: Iterable,
    db_path=None,
    scope: str = "",
    max_values: int = _MAX_VALUES_PER_COLUMN,
) -> dict:
    """
    تأريض عبارات السؤال بقيم فعلية من أعمدة تصنيفية في الجداول المختارة.

    table_getter(alias) → DataFrame أو None (عملياً QueryEngine.get_table
        مربوطة بـ dashboard_id — فيرى التأريض البيانات نفسها التي سيراها
        الـ SQL، بما فيها فلتر اللوحة). يُستدعى مرة لكل جدول (رخيص: كاش).
    tables: أسماء الجداول المراد فحصها (أو dict/schema تُؤخذ مفاتيحه).
    db_path: مسار project.db لبصمة الكاش (None = بلا كاش).
    scope: dashboard_id أو "" — جزء من مفتاح الكاش (راجع توثيق الوحدة).

    يرجع {table: {column: [قيم فعلية (≤ max_values)]}} — الجداول والأعمدة
    بلا مطابقة لا تظهر. لا يرمي استثناءً: عمود أو جدول فشل يُتخطّى.
    """
    ngrams = _ngrams(_question_words(question))
    if not ngrams:
        return {}

    sig = file_signature(db_path) if db_path is not None else None
    result: dict = {}
    for alias in list(tables or []):
        try:
            df = table_getter(alias)
        except Exception as e:
            logger.warning("ground_values: table getter failed for '%s': %s", alias, e)
            continue
        if df is None or len(df) == 0:
            continue
        for col in df.columns:
            try:
                idx = _get_index(df[col], alias, col, db_path, sig, scope)
                if idx is None:
                    continue
                matched = _match_column(idx, ngrams)
            except Exception as e:
                logger.warning("ground_values: column '%s.%s' skipped: %s", alias, col, e)
                continue
            if matched:
                result.setdefault(alias, {})[str(col)] = [v for _, v in matched[:max_values]]

    if result:
        logger.debug("ground_values: %s", {t: list(c) for t, c in result.items()})
    return result


# ══════════════════════════════════════════════════════════════
#  select_schema / filter_relations
# ══════════════════════════════════════════════════════════════

_ID_NAME_RE = re.compile(r"(^|_)(id|code|no|num|key|uuid)$|^(id|code)(_|$)|كود|معرف|رقم", re.I)
_NUMERIC_PREFIXES = ("INT", "REAL", "FLOAT", "DOUB", "NUM", "DEC", "BIGINT", "SMALLINT")


def _is_numeric_type(ctype) -> bool:
    return str(ctype or "").upper().startswith(_NUMERIC_PREFIXES)


def _is_date_type(ctype) -> bool:
    t = str(ctype or "").upper()
    return "DATE" in t or "TIME" in t


def _knowledge_view(kp) -> tuple:
    """(semantic_tables, profile) من أي من الأشكال المقبولة لـ knowledge_profile."""
    if not isinstance(kp, dict) or not kp:
        return {}, {}
    sem, prof = {}, {}
    if "semantic" in kp or "profile" in kp:
        s = kp.get("semantic") or {}
        sem = s.get("tables", {}) if isinstance(s, dict) else {}
        p = kp.get("profile") or {}
        prof = p if isinstance(p, dict) else {}
    elif "tables" in kp:        # ناتج get_semantic() خاماً
        sem = kp.get("tables") or {}
    else:                       # ناتج get_profile() خاماً
        prof = kp
    return (sem if isinstance(sem, dict) else {}), (prof if isinstance(prof, dict) else {})


def _fallback_role(name: str, ctype) -> str:
    if _is_date_type(ctype):
        return "date"
    if _is_numeric_type(ctype):
        return "id" if _ID_NAME_RE.search(str(name)) else "measure"
    return "category"


# ترتيب أولوية الأعمدة عند القص: مطابقة السؤال ← مفاتيح الربط ← measure/date ← category ← الباقي
_ROLE_TIER = {"measure": 2, "date": 2, "category": 3, "boolean": 3}


@trace_calls
def select_schema(
    schema: dict,
    question: str,
    relations: Optional[list] = None,
    knowledge_profile: Optional[dict] = None,
    max_tables: Optional[int] = None,
    max_columns: Optional[int] = None,
    rag_scores: Optional[dict] = None,
) -> dict:
    """
    schema مقلَّص بنفس شكل db.get_schema(): {alias: {"columns", "sample"}}.

    الجداول (حتى OLLAMA_MAX_TABLES): الأعلى مطابقة للسؤال (اسم الجدول 3
    نقاط، وكل عمود مطابق — اسماً أو مرادفاً من المعرفة — نقطتان، ووصف/غرض
    المعرفة نقطة)، ثم الجداول المرتبطة بعلاقة بالمختار إن بقي مكان. لو لا
    مطابقة أصلاً: أول جداول المشروع. لو عدد جداول المشروع أصلاً ≤ الحد
    تبقى كلها (لا فائدة من إسقاط جدول يتسع له الحد).
    الأعمدة (حتى OLLAMA_MAX_COLUMNS_PER_TABLE لكل جدول): مطابقة السؤال،
    ثم مفاتيح الربط مع الجداول المختارة، ثم measure/date، ثم category، ثم
    الباقي — ويُستعاد ترتيبها الأصلي. العينة تُقتصر على الأعمدة المختارة.

    🆕 rag_scores (اختياري): {table: {column: score}} — أعمدة استرجعها RAG دلالياً
    (core/rag_index.retrieve بعد تحققها). كل عمود فيها يأخذ _RAG_COLUMN_BONUS نقطة
    فوق المطابقة اللفظية، فيُحتسب مطابقاً في درجة جدوله ويتقدم عند قص الأعمدة. الحلقات
    هنا على الـ schema الفعلي، فأي عمود/جدول غير موجود فيه لا أثر له. بدونه السلوك كما كان.
    """
    if not schema:
        return {}
    max_tables = max_tables or OLLAMA_MAX_TABLES
    max_columns = max_columns or OLLAMA_MAX_COLUMNS_PER_TABLE
    relations = relations or []

    qtok = _question_tokens(question)
    sem_tables, prof = _knowledge_view(knowledge_profile)
    aliases = list(schema)
    order = {a: i for i, a in enumerate(aliases)}

    col_meta: dict = {}      # alias → {col: (score, role)}
    table_score: dict = {}
    for alias in aliases:
        cols = (schema[alias] or {}).get("columns") or {}
        sem_cols = (sem_tables.get(alias) or {}).get("columns") or {}
        prof_cols = (prof.get(alias) or {}).get("columns") or {}
        sem_table = (sem_tables.get(alias) or {}).get("table") or {}
        rag_for_table = (rag_scores or {}).get(alias) or {}

        per_col, matched = {}, 0
        for col, ctype in cols.items():
            s = sem_cols.get(col) or {}
            score = (
                2 * _overlap(qtok, col)
                + 2 * _overlap(qtok, " ".join(s.get("synonyms") or []))
                + _overlap(qtok, s.get("description", ""))
                + (_RAG_COLUMN_BONUS if col in rag_for_table else 0)
            )
            role = s.get("role") or (prof_cols.get(col) or {}).get("role") or _fallback_role(col, ctype)
            per_col[col] = (score, role)
            if score > 0:
                matched += 1
        col_meta[alias] = per_col
        table_score[alias] = (
            3 * _overlap(qtok, alias) + 2 * min(matched, 6) + _overlap(qtok, sem_table.get("purpose", ""))
        )

    # ── اختيار الجداول ──
    ranked = sorted(aliases, key=lambda a: (-table_score[a], order[a]))
    if len(aliases) <= max_tables:
        chosen = list(aliases)
    else:
        chosen = [a for a in ranked if table_score[a] > 0][:max_tables]
        if not chosen:
            chosen = aliases[:max_tables]
        if len(chosen) < max_tables and relations:
            linked = set()
            for r in relations:
                if r.get("from_table") in chosen:
                    linked.add(r.get("to_table"))
                if r.get("to_table") in chosen:
                    linked.add(r.get("from_table"))
            for a in ranked:
                if len(chosen) >= max_tables:
                    break
                if a in linked and a not in chosen and a in schema:
                    chosen.append(a)
    chosen.sort(key=lambda a: order[a])

    # ── اختيار الأعمدة ──
    chosen_set = set(chosen)
    join_cols: dict = {a: set() for a in chosen}
    for r in relations:
        ft, tt = r.get("from_table"), r.get("to_table")
        if ft in chosen_set and tt in chosen_set:
            join_cols[ft].add(r.get("from_col"))
            join_cols[tt].add(r.get("to_col"))

    subset: dict = {}
    for alias in chosen:
        info = schema[alias] or {}
        cols = info.get("columns") or {}
        names = list(cols)
        if len(names) > max_columns:
            def tier(i_name):
                i, name = i_name
                score, role = col_meta[alias][name]
                if score > 0:
                    t = 0
                elif name in join_cols[alias]:
                    t = 1
                else:
                    t = _ROLE_TIER.get(role, 4)
                return (t, -score, i)
            top = sorted(enumerate(names), key=tier)[:max_columns]
            keep = {n for _, n in top}
            names = [n for n in names if n in keep]
        keep_set = set(names)
        subset[alias] = {
            "columns": {n: cols[n] for n in names},
            "sample": [
                {k: v for k, v in row.items() if k in keep_set}
                for row in (info.get("sample") or [])
            ],
        }

    logger.debug(
        "select_schema: tables=%s columns=%s",
        list(subset), {a: len(s["columns"]) for a, s in subset.items()},
    )
    return subset


@trace_calls
def filter_relations(relations: Optional[list], schema_subset: dict) -> list:
    """العلاقات التي يغطيها الـ schema المقلَّص كاملةً (الجدولان والعمودان)."""
    out = []
    for r in relations or []:
        ft, tt = r.get("from_table"), r.get("to_table")
        if ft in schema_subset and tt in schema_subset \
                and r.get("from_col") in schema_subset[ft]["columns"] \
                and r.get("to_col") in schema_subset[tt]["columns"]:
            out.append(r)
    return out


# ══════════════════════════════════════════════════════════════
#  question_hints
# ══════════════════════════════════════════════════════════════

# أحرف الجر/العطف الملتصقة بالكلمة العربية (بعد التطبيع): والمجموع، للمتوسط، بالشهر...
_ATTACHED_PREFIXES = {"و", "ب", "ل", "ف", "ك", "وب", "بال", "وال", "لل", "فال", "ولل", "كال"}


def _kw_eq(token: str, kw: str) -> bool:
    if token == kw:
        return True
    return token.endswith(kw) and token[: -len(kw)] in _ATTACHED_PREFIXES


def _has_phrase(tokens: list, phrase: tuple) -> bool:
    n = len(phrase)
    for i in range(len(tokens) - n + 1):
        if all(_kw_eq(tokens[i + j], phrase[j]) for j in range(n)):
            return True
    return False


def _P(*phrases):
    """تطبيع كل كلمات العبارات مرة واحدة عند الاستيراد."""
    return tuple(tuple(normalize_text(w) for w in p.split()) for p in phrases)


# (عبارات مفتاحية, نص التلميح) — الأفعال الظرفية فقط (شهري/سنوي/لكل شهر) لا
# كلمة "شهر"/"سنة" وحدها لأنها غالباً فلتر لا تجميع
_HINT_RULES = (
    (_P("اجمالي", "مجموع", "جملة", "total", "totals", "sum"),
     'Total/sum asked → SUM("measure column") with GROUP BY for the requested breakdown (not COUNT).'),
    (_P("متوسط", "معدل", "average", "avg", "mean"),
     'Average asked → AVG("measure column").'),
    (_P("عدد", "count", "many", "number"),
     'Count asked → COUNT(*) (or COUNT(DISTINCT "column") for distinct items).'),
    (_P("اعلى", "اكبر", "اكثر", "افضل", "top", "highest", "most", "best", "max"),
     "Highest/top asked → GROUP BY then ORDER BY the aggregate DESC; add LIMIT only if the question gives a number."),
    (_P("اقل", "ادنى", "اصغر", "lowest", "least", "min", "worst"),
     "Lowest asked → GROUP BY then ORDER BY the aggregate ASC; add LIMIT only if the question gives a number."),
    (_P("شهري", "شهريا", "monthly", "لكل شهر", "حسب شهر", "by month", "per month"),
     "By month asked → DATE_TRUNC('month', \"date column\") in SELECT and GROUP BY."),
    (_P("سنوي", "سنويا", "yearly", "annual", "annually", "لكل سنه", "حسب سنه", "by year", "per year"),
     "By year asked → DATE_TRUNC('year', \"date column\") in SELECT and GROUP BY."),
    (_P("يومي", "يوميا", "daily", "لكل يوم", "by day", "per day"),
     "By day asked → DATE_TRUNC('day', \"date column\") in SELECT and GROUP BY."),
    (_P("اسبوعي", "اسبوعيا", "weekly", "لكل اسبوع", "by week", "per week"),
     "By week asked → DATE_TRUNC('week', \"date column\") in SELECT and GROUP BY."),
    (_P("ربع سنوي", "quarterly", "لكل ربع", "by quarter", "per quarter"),
     "By quarter asked → DATE_TRUNC('quarter', \"date column\") in SELECT and GROUP BY."),
    (_P("نسبة", "نسبه", "percentage", "percent", "share", "proportion"),
     'Percentage/share asked → 100.0 * SUM("x") / SUM(SUM("x")) OVER () per group.'),
)

_MAX_MENTIONED_COLUMNS = 6


def _iter_columns(columns) -> list:
    """أسماء الأعمدة من list أو dict {table: أعمدة} أو dict {col: type} — بلا تكرار وبالترتيب."""
    names: list = []
    if isinstance(columns, dict):
        for v in columns.values():
            if isinstance(v, dict) or isinstance(v, (list, tuple, set)):
                names.extend(str(c) for c in v)
            else:
                names.extend(str(k) for k in columns)
                break
    else:
        names.extend(str(c) for c in (columns or []))
    return list(dict.fromkeys(names))


@trace_calls
def question_hints(question: str, columns=None, rag_columns=None) -> list:
    """
    تلميحات SQL قصيرة (إنجليزية، سطر لكل تلميح) من كلمات السؤال، تليها
    أسماء الأعمدة التي تطابق كلمات السؤال (لتُنسخ حرفياً).
    columns: قائمة أسماء، أو dict {table: أعمدة}، أو dict {col: type}.

    🆕 rag_columns (اختياري): أسماء أعمدة استرجعها RAG دلالياً (من rag_index.retrieve بعد
    تحققها). تُضاف في سطر منفصل "Likely related columns" لما لم يلتقطه اللفظي، وللأعمدة
    الموجودة في columns فقط (لا اسم مخترَع)، فيقتنص النموذج مثل «إيراد» ← net_amount.
    بدونه السلوك كما كان.
    """
    tokens = [n for _, n in _question_words(question) if n]
    hints = []
    for phrases, text in _HINT_RULES:
        if any(_has_phrase(tokens, p) for p in phrases):
            hints.append(text)

    qtok = _question_tokens(question)
    scored = []
    for pos, name in enumerate(_iter_columns(columns)):
        col_toks = [t for t in normalize_text(name, keep_spaces=True).split() if len(t) >= 2]
        if not col_toks:
            continue
        hit = sum(1 for t in col_toks if any(_tok_match(q, t) for q in qtok))
        if hit and hit / len(col_toks) >= 0.5:
            scored.append((-hit / len(col_toks), pos, name))
    shown: list = []
    if scored:
        scored.sort()
        shown = [n for _, _, n in scored[:_MAX_MENTIONED_COLUMNS]]
        names = ", ".join('"' + n.replace('"', '""') + '"' for n in shown)
        hints.append(f"Question words match these columns (copy names exactly): {names}")

    if rag_columns:
        known = set(_iter_columns(columns))
        extra = [c for c in dict.fromkeys(str(c) for c in rag_columns)
                 if c in known and c not in shown][:_MAX_MENTIONED_COLUMNS]
        if extra:
            names = ", ".join('"' + n.replace('"', '""') + '"' for n in extra)
            hints.append(
                "Likely related columns by meaning (use one only if it fits the question; "
                f"copy names exactly): {names}")
    return hints


# ══════════════════════════════════════════════════════════════
#  build_example
# ══════════════════════════════════════════════════════════════

_SIMPLE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _qi(name) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _qt(alias: str) -> str:
    return alias if _SIMPLE_IDENT_RE.match(alias) else _qi(alias)


def _lit(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


@trace_calls
def build_example(schema_subset: dict, grounded: Optional[dict] = None) -> str:
    """
    مثال SQL واحد صحيح من الـ schema المقلَّص (أسماء حقيقية بين علامتي
    اقتباس). لو وُجدت قيمة مؤسَّسة في جدول فيه عمود قيمة (measure) يُبنى
    المثال بشرط WHERE بتلك القيمة الحرفية — فيرى النموذج كيف تُنسخ القيمة
    الفعلية بدل أن يترجم أو يخمّن. لا LIMIT إطلاقاً. فارغ لو لا جدول/أعمدة.
    """
    if not schema_subset:
        return ""
    grounded = grounded or {}
    aliases = [a for a in schema_subset if a in grounded] + \
              [a for a in schema_subset if a not in grounded]

    fallback = ""
    for alias in aliases:
        cols = (schema_subset[alias] or {}).get("columns") or {}
        if not cols:
            continue

        measure = next(
            (c for c, t in cols.items() if _is_numeric_type(t) and not _ID_NAME_RE.search(str(c))),
            None,
        )
        filt = None
        for col, vals in (grounded.get(alias) or {}).items():
            if col in cols and vals and col != measure:
                filt = (col, vals[0])
                break
        group = next(
            (c for c, t in cols.items()
             if not _is_numeric_type(t) and not _is_date_type(t)
             and c != measure and (filt is None or c != filt[0])),
            None,
        )

        where = f" WHERE {_qi(filt[0])} = {_lit(filt[1])}" if filt else ""
        table = _qt(alias)
        if measure and group:
            sql = (f'SELECT {_qi(group)}, SUM({_qi(measure)}) AS "total" '
                   f'FROM {table}{where} GROUP BY {_qi(group)}')
        elif measure:
            sql = f'SELECT SUM({_qi(measure)}) AS "total" FROM {table}{where}'
        elif group:
            sql = f'SELECT {_qi(group)}, COUNT(*) AS "n" FROM {table}{where} GROUP BY {_qi(group)}'
        else:
            sql = f'SELECT COUNT(*) AS "n" FROM {table}{where}'

        if measure:
            return sql
        fallback = fallback or sql
    return fallback
