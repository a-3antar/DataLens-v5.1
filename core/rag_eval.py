"""
core/rag_eval.py
================
أداة قياس وحماية لطبقة RAG الدلالية — سكربت سطر أوامر (لا يستورد streamlit
ولا يُستدعى من الواجهة). وظيفتان مستقلتان:

١) golden prompts (حماية التراجع):
   - golden : يلتقط الـ prompts الحالية (مسارا lite والسحابي × مراحل SQL وخطة
              Story وخطة QA وإجابة QA وملخص QA) ويحفظها JSON. تُشغَّل مرة واحدة
              على الكود قبل أي تعديل لـ RAG.
   - check  : يعيد توليدها مع إجبار RAG على الإيقاف ويقارنها حرفياً بالملف
              المحفوظ. أي فرق = سلوك تغيّر رغم RAG_ENABLED=False (يخرج بكود 1).
   كل شيء هنا بلا أي استدعاء لنموذج لغوي ولا شبكة: المحرك المُمرَّر إلى
   AIManager وهمي (Ollama غير متصل للمسار lite، وكائن بسيط للسحابي)، فالمطلوب
   فقط مسار بناء السياق والـ prompt نفسه (_make_builder/_knowledge_context).

٢) eval (قياس الأثر قبل/بعد):
   يشغّل مجموعة أسئلة (حوالي 20) عبر AIManager.ask مرتين (RAG off ثم on) على
   مشروع حقيقي، ويقارن: نسبة نجاح SQL، نسبة النتائج الفارغة فعلياً، تطابق
   الأرقام مع SQL مرجعي، متوسط المحاولات والزمن، وتوزيع درجات الاسترجاع
   (لمعايرة RAG_MIN_SCORE). يُخرج تقرير Markdown.

تطابق الأرقام مع المرجعي (numbers_match)
-----------------------------------------
تُستخرج الخلايا الرقمية من نتيجة SQL المرجعي ومن نتيجة AI؛ يُعدّ التطابق
صحيحاً حين يتساوى عدد الصفوف وتوجد في نتيجة AI كل قيمة رقمية من المرجعي
(بتسامح _NUM_ABS_TOL لاختلاف التقريب)، بغض النظر عن ترتيب الأعمدة والصفوف
وعن أعمدة إضافية. لو خلا المرجعي من الأرقام تُقارَن النصوص بنفس المنطق.

ما تفترضه هذه الأداة من وحدات RAG القادمة (لا تعتمد عليها في golden/check)
-----------------------------------------------------------------------------
  • core.rag_index.set_override(value: Optional[bool]) : تجاوز مؤقت داخل العملية
    لتشغيل التركيبتين دون تعديل config.py؛ None يرجع للثابت.
  • AIManager.ask يُضيف result["rag"] عند التفعيل فقط، بالشكل
    {"columns": [{"ref","score"}...], "examples": [{"ref","score"}...]} —
    تُقرأ منه الدرجات لتقرير التوزيع (غيابه لا يكسر شيئاً).

🆕 النسخة 2: بناء الفهرس والمعايرة وقياس لا يتلوّث
----------------------------------------------------
  • index : يبني فهرس RAG للمشروع من سطر الأوامر (أوصاف الأعمدة + أمثلة من السجل وخلايا
            اللوحات) عبر core.knowledge_manager._layer_rag مباشرة، دون المرور بزر تحديث
            المعرفة في الواجهة (فلا يُعاد توليد أوصاف الأعمدة بالـ AI ولا تتغير معرفة المشروع).
            --columns-only يتخطى استعادة الأمثلة (لقياس أثر الأعمدة وحدها).
  • probe : بلا أي استدعاء LLM: لكل سؤال أعلى الأعمدة والأمثلة المسترجَعة بدرجاتها (حد
            أدنى 0 وبلا قاعدة نسبية)، ولو للسؤال reference_sql تُحسب نسبة الأعمدة المرجعية
            التي ظهرت (recall@k) ويُقارَن توزيع درجات الصحيح بغير الصحيح — الأساس لاختيار
            RAG_MIN_SCORE وRAG_REL_MARGIN.
  • eval  : نمط on صار: (١) يُسخِّن المضمِّن بحجب قبل أول سؤال (وإلا يُتخطى RAG للأسئلة
            الأولى لأن retrieve لا ينتظر تحميل النموذج)، (٢) يمنع التقاط أمثلة جديدة أثناء
            القياس (وإلا تتحول أسئلة القياس نفسها وأخطاؤها إلى أمثلة فتتلوّث النتيجة)،
            (٣) يرفض العمل لو الفهرس فارغ، (٤) يقبل --min-score و--rel-margin و--kinds
            (column,example) لتجربة عتبات وأنواع مختلفة بلا تعديل config.py ولا إعادة فهرسة،
            وتُسجَّل في التقرير مع نموذج التضمين وعدد عناصر الفهرس.

🆕 النسخة 3: تجربة نموذج تضمين آخر، وتكرار القياس
----------------------------------------------------
  • probe --embed-model : يجرّب نموذج تضمين مختلفاً دون لمس rag.db: تُنسخ نصوص الأعمدة
            والأمثلة المفهرسة حالياً إلى فهرس مؤقت وتُضمَّن بالنموذج الجديد ثم يُحذف. فتكون
            النصوص متطابقة والفرق الوحيد هو النموذج. (الفهرسة المباشرة بنموذج آخر كانت
            ستستبدل متجهات النموذج الحالي لأن مفتاح الجدول لا يشمل اسم النموذج.)
            يُطبع أيضاً زمن الاسترجاع لكل سؤال للمقارنة بـ RAG_QUERY_BUDGET_SECONDS.
  • eval --repeat N : يشغّل كل نمط N مرات: متوسط ومدى تطابق الأرقام، وعدد المرات الصحيحة
            لكل سؤال، وقائمة الأسئلة غير المستقرة. التكرار يقيس الثبات ولا يوسّع العينة.

الاستخدام (من جذر المشروع)
--------------------------
  python -m core.rag_eval golden --user U --project P [--questions q.json]
  python -m core.rag_eval check  --user U --project P [--questions q.json]
  python -m core.rag_eval init-questions --out rag_questions.json
  python -m core.rag_eval index  --user U --project P [--columns-only]
  python -m core.rag_eval probe  --user U --project P --questions rag_questions.json [--top 8] [--out probe.md] \
                                 [--embed-model st:intfloat/multilingual-e5-base]
  python -m core.rag_eval eval   --user U --project P --questions rag_questions.json \
                                 [--modes off,on] [--out report.md] [--raw raw.json] [--repeat 3] \
                                 [--min-score 0.8] [--rel-margin 0.08] [--kinds column,example]
  (الخيار -v قبل اسم الأمر يفعّل سجلات INFO: python -m core.rag_eval -v index ...)

ملف الأسئلة: قائمة JSON عناصرها {"id","question","result_type","reference_sql",
"dashboard_id"} (كلها اختيارية عدا question). مهم: golden وcheck يجب أن يستعملا
نفس الأسئلة والمشروع ونفس dashboard_id حتى تكون المقارنة عادلة.
"""

import sys
from pathlib import Path

# يسمح بالتشغيل المباشر (python core/rag_eval.py) إضافةً إلى -m من جذر المشروع
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.logger_config import trace_calls

import argparse
import contextlib
import difflib
import hashlib
import json
import logging
import os
import sqlite3
import statistics
import time
from datetime import datetime
from typing import Optional

import pandas as pd

import config as _config
from config import PROJECTS_DIR
from core.project_db import ProjectDB
from core.query_engine import QueryEngine
from ai.ollama import OllamaEngine
from ai.prompt_builder import PromptBuilder
from ai.ai_manager import AIManager, build_ai_manager, _is_effectively_empty

logger = logging.getLogger(__name__)

# مسار golden الافتراضي (داخل جذر المشروع)
_DEFAULT_GOLDEN = _ROOT / "tests" / "golden_prompts.json"

# تسامح رقمي مطلق عند مطابقة الأرقام (اختلاف تقريب ROUND في SQL لا يُعدّ خطأ)
_NUM_ABS_TOL = 0.005
_NUM_REL_TOL = 1e-6

# مهلة استرجاع موسَّعة أثناء probe: نموذج أبطأ يجب ألا تسقط أمثلته بصمت
_PROBE_BUDGET_SECONDS = 60.0

# أسئلة عامة تُستعمل في golden عند عدم تمرير ملف أسئلة
_DEFAULT_QUESTIONS = [
    "ما إجمالي المبيعات؟",
    "اعرض أعلى 5 عملاء حسب القيمة",
    "متوسط القيمة لكل شهر",
    "كم عدد الصفوف؟",
]

# DataFrame ثابت لمرحلة الإجابة في golden (مراحل الإجابة يجب ألا تتأثر بـ RAG أبداً)
_FIXED_DF = pd.DataFrame({"الفئة": ["أ", "ب", "ج"], "القيمة": [120.5, 80.25, 40.0]})


# ══════════════════════════════════════════════════════════════
#  أدوات مشتركة
# ══════════════════════════════════════════════════════════════

@trace_calls
def _load_questions(path: Optional[str]) -> list:
    """قراءة الأسئلة من JSON (أو الافتراضية). كل عنصر يُضمَن فيه id وquestion."""
    if not path:
        return [{"id": f"d{i:02d}", "question": q} for i, q in enumerate(_DEFAULT_QUESTIONS, 1)]
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("ملف الأسئلة يجب أن يكون قائمة JSON")
    out = []
    for i, item in enumerate(data, 1):
        if isinstance(item, str):
            item = {"question": item}
        if not isinstance(item, dict):
            continue
        question = str(item.get("question", "")).strip()
        if not question:
            continue
        item = dict(item)
        item["question"] = question
        item.setdefault("id", f"q{i:02d}")
        out.append(item)
    if not out:
        raise ValueError("لا توجد أسئلة صالحة في الملف")
    return out


@trace_calls
def _open_project(user: str, project: str) -> ProjectDB:
    """فتح مشروع موجود فقط (ProjectDB ينشئ المجلد لو غاب، فنتحقق قبلها)."""
    if not (PROJECTS_DIR / user / project / "project.db").exists():
        raise FileNotFoundError(f"المشروع غير موجود: {user}/{project}")
    return ProjectDB(user, project)


def _rag_supported() -> bool:
    """هل وحدة rag_index متوفرة وتدعم التجاوز المؤقت؟ (لم تُسلَّم بعد في أول الخطة)."""
    try:
        from core import rag_index
        return callable(getattr(rag_index, "set_override", None))
    except Exception:
        return False


@contextlib.contextmanager
def _rag_override(value: Optional[bool]):
    """
    تجاوز مؤقت لحالة RAG داخل العملية فقط. قبل تسليم rag_index يعني "off" عدم
    وجود شيء يُجبَر (فالسلوك الحالي هو off أصلاً)، أما طلب "on" بدونها فخطأ صريح.
    """
    if not _rag_supported():
        if value:
            raise RuntimeError("core/rag_index.py غير متوفر بعد — لا يمكن تشغيل وضع on")
        yield
        return
    from core import rag_index
    rag_index.set_override(value)
    try:
        yield
    finally:
        rag_index.set_override(None)


class _StubCloudEngine:
    """محرك سحابي وهمي: يكفي ليرى AIManager أنه ليس Ollama (لا يُرسَل به شيء أبداً)."""
    model = "golden-cloud"
    api_key = ""


@contextlib.contextmanager
def _no_capture(ai):
    """
    منع AIManager من التقاط أمثلة RAG أثناء القياس: لو التُقطت أسئلة القياس وأخطاؤها لصارت
    أمثلة تُسترجَع للأسئلة التالية فتتلوّث النتيجة. السمة على الـ instance تحجب دالة الكلاس.
    """
    ai._capture_example = lambda *a, **k: None
    try:
        yield
    finally:
        ai.__dict__.pop("_capture_example", None)


@contextlib.contextmanager
def _config_override(**values):
    """تجاوز مؤقت لثوابت config (تُقرأ وقت الاستدعاء في rag_index)؛ القيمة None تُتجاهل."""
    old = {}
    try:
        for key, value in values.items():
            if value is None:
                continue
            old[key] = getattr(_config, key)
            setattr(_config, key, value)
        yield
    finally:
        for key, value in old.items():
            setattr(_config, key, value)


@contextlib.contextmanager
def _kinds_override(kinds):
    """
    تقييد أنواع الاسترجاع (column/example) أثناء القياس لعزل أثر كل نوع دون إعادة فهرسة:
    AIManager يستدعي rag_index.retrieve عبر خاصية الوحدة وقت الاستدعاء فيعمل الغلاف.
    """
    if not kinds or not _rag_supported():
        yield
        return
    from core import rag_index
    original, allowed = rag_index.retrieve, tuple(kinds)

    def wrapper(db_path, question, kinds_arg=None, *args, **kwargs):
        wanted = tuple(k for k in (kinds_arg or ("column", "example")) if k in allowed)
        return original(db_path, question, wanted, *args, **kwargs)

    rag_index.retrieve = wrapper
    try:
        yield
    finally:
        rag_index.retrieve = original


def _ensure_embedder() -> None:
    """تحميل مضمِّن RAG بحجب (يُطبع تنبيه لأن أول مرة تنزّل النموذج) أو رفض واضح لو تعذّر."""
    from core import rag_index
    emb = rag_index.get_embedder()
    if emb is None:
        raise RuntimeError("قيمة RAG_EMBED_MODEL غير مفهومة")
    if not emb.ready():
        print("▶ تحميل نموذج التضمين (قد يستغرق دقائق في أول مرة لأنه يُنزَّل)...")
        emb.warmup()
    if emb.failed:
        raise RuntimeError(
            "تعذّر تحميل المضمِّن — غالباً مكتبة sentence-transformers غير مثبَّتة أو لا يوجد إنترنت "
            "لتنزيل النموذج (شغّل الأمر بـ -v لرؤية السبب)")


@trace_calls
def _read_index_items(path: Path) -> list:
    """نصوص عناصر الفهرس الحالي (بلا متجهات)، الأقدم أولاً."""
    with contextlib.closing(sqlite3.connect(str(path))) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT kind, scope, table_alias, column_name, text, payload FROM rag_index "
            "WHERE kind IN ('column', 'example') ORDER BY updated_at").fetchall()
    return [dict(r) for r in rows]


@contextlib.contextmanager
def _temp_index(db: ProjectDB, spec: str, schema: dict):
    """
    فهرس مؤقت بنموذج تضمين آخر: نفس نصوص rag.db الحالي، مُضمَّنة من جديد في ملف منفصل.
    داخل الـ with يشير config (RAG_EMBED_MODEL وRAG_DB_FILENAME) إلى النموذج والملف
    المؤقتين، ثم يُحذف الملف. rag.db الأصلي يُقرأ فقط.
    """
    from core import rag_index
    spec = spec.strip()
    if ":" not in spec:
        spec = "st:" + spec
    items = _read_index_items(rag_index._rag_path(db.db_path))
    tmp_name = f"rag_probe_{hashlib.sha1(spec.encode('utf-8')).hexdigest()[:8]}_{os.getpid()}.db"

    with _config_override(RAG_EMBED_MODEL=spec, RAG_DB_FILENAME=tmp_name):
        try:
            with _rag_override(True):
                _ensure_embedder()
                print(f"▶ بناء فهرس مؤقت بالنموذج {spec} ({len(items)} عنصر)...")
                columns: dict = {}
                for it in items:
                    if it["kind"] == "column":
                        columns.setdefault((it["scope"], it["table_alias"]), []).append(
                            {"column": it["column_name"], "text": it["text"]})
                for (scope, alias), docs in columns.items():
                    st = rag_index.sync_columns(db.db_path, alias, docs, scope=scope)
                    if st["error"]:
                        raise RuntimeError(f"فشل تضمين أعمدة {alias}: {st['error']}")

                skipped: dict = {}
                for it in items:
                    if it["kind"] != "example":
                        continue
                    payload = json.loads(it["payload"])
                    res = rag_index.add_example(
                        db.db_path, payload.get("question", ""), payload.get("sql", ""), schema,
                        scope=it["scope"], source=payload.get("source", "live"))
                    if not res["ok"]:
                        skipped[res["reason"]] = skipped.get(res["reason"], 0) + 1
                if skipped:
                    print(f"⚠ أمثلة لم تُنسخ للفهرس المؤقت: {skipped}")
            yield spec
        finally:
            rag_index._discard(rag_index._rag_path(db.db_path))


# ══════════════════════════════════════════════════════════════
#  golden prompts
# ══════════════════════════════════════════════════════════════

@trace_calls
def _capture_prompts(db: ProjectDB, questions: list, dashboard_id: Optional[str]) -> dict:
    """
    بناء كل prompts المراحل للمسارين بلا أي استدعاء نموذج. يمر على نفس نقاط
    الدمج التي سيعدّلها RAG (_make_builder و_knowledge_context) فيكشف أي
    انحراف فيها. أي استثناء يُسجَّل كنص "ERROR: ..." كي يظهر في المقارنة بدل
    أن يوقف الالتقاط.
    """
    managers = (
        ("cloud", AIManager(db, _StubCloudEngine())),
        ("lite", AIManager(db, OllamaEngine(model="golden-local", num_ctx=4096))),
    )
    schema = managers[0][1]._schema(dashboard_id)
    relations = db.get_relations()
    prompts: dict = {}

    for mode, mgr in managers:
        lite = mode == "lite"
        for item in questions:
            qid, question = item["id"], item["question"]

            def put(stage: str, fn) -> None:
                try:
                    prompts[f"{mode}/{stage}/{qid}"] = fn()
                except Exception as e:
                    prompts[f"{mode}/{stage}/{qid}"] = f"ERROR: {type(e).__name__}: {e}"

            builder = mgr._make_builder(question, schema, relations, None, dashboard_id)
            kn_sql = mgr._knowledge_context(
                question, mgr._kn_schema(builder, schema), "sql", dashboard_id)
            put("sql", lambda: builder.build(question, item.get("result_type"),
                                              knowledge_context=kn_sql))
            put("story_plan", lambda: builder.build_story_plan(question, knowledge_context=kn_sql))
            put("qa_plan", lambda: builder.build_qa_plan(
                question, history=None, summary=None, knowledge_context=kn_sql))

            # مراحل الإجابة والملخص: بلا schema، ويجب ألا تدخلها أي إضافة RAG
            ans_builder = PromptBuilder(
                schema={}, relations=[], ai_rules=None, lite=lite, num_ctx=mgr._num_ctx())
            kn_ans = mgr._knowledge_context(question, schema, "answer", dashboard_id)
            put("qa_answer", lambda: ans_builder.build_qa_answer(
                question, [{"title": "بيانات", "df": _FIXED_DF}], "short",
                None, None, None, kn_ans, None))
            put("qa_summary", lambda: ans_builder.build_qa_summary(None, question, "جواب تجريبي ثابت"))
    return prompts


@trace_calls
def cmd_golden(args) -> int:
    """التقاط golden prompts وحفظها (تُشغَّل على الكود قبل أي تعديل لـ RAG)."""
    db = _open_project(args.user, args.project)
    questions = _load_questions(args.questions)
    with _rag_override(False):
        prompts = _capture_prompts(db, questions, args.dashboard)
    payload = {
        "meta": {
            "created_at": datetime.utcnow().isoformat(),
            "user": args.user, "project": args.project, "dashboard": args.dashboard,
            "questions": [{"id": q["id"], "question": q["question"],
                           "result_type": q.get("result_type")} for q in questions],
        },
        "prompts": {k: {"sha256": hashlib.sha256(v.encode("utf-8")).hexdigest(), "text": v}
                    for k, v in prompts.items()},
    }
    out = Path(args.out or _DEFAULT_GOLDEN)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    errors = [k for k, v in prompts.items() if v.startswith("ERROR:")]
    print(f"✔ حُفظ {len(prompts)} prompt في {out}")
    if errors:
        print(f"⚠ {len(errors)} مفتاح فشل بناؤه (محفوظ كنص ERROR):")
        for k in errors[:10]:
            print(f"  • {k}: {prompts[k][:120]}")
    return 0


@trace_calls
def cmd_check(args) -> int:
    """مقارنة prompts الحالية (مع إيقاف RAG) بالمحفوظة حرفياً؛ كود 1 عند أي فرق."""
    golden_path = Path(args.golden or _DEFAULT_GOLDEN)
    if not golden_path.exists():
        print(f"✘ ملف golden غير موجود: {golden_path} (شغّل golden أولاً)")
        return 2
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    meta = golden.get("meta", {})
    dashboard = args.dashboard if args.dashboard is not None else meta.get("dashboard")
    if args.questions:
        questions = _load_questions(args.questions)
    else:
        questions = [{"id": q["id"], "question": q["question"], "result_type": q.get("result_type")}
                     for q in meta.get("questions", [])] or _load_questions(None)

    db = _open_project(args.user or meta.get("user"), args.project or meta.get("project"))
    with _rag_override(False):
        current = _capture_prompts(db, questions, dashboard)

    saved = golden.get("prompts", {})
    missing = sorted(set(saved) - set(current))
    extra = sorted(set(current) - set(saved))
    changed = [k for k in sorted(set(saved) & set(current))
               if hashlib.sha256(current[k].encode("utf-8")).hexdigest() != saved[k]["sha256"]]

    print(f"المقارنة: {len(saved)} محفوظ / {len(current)} حالي")
    for label, keys in (("مفقود", missing), ("زائد", extra), ("متغيّر", changed)):
        if keys:
            print(f"✘ {label}: {len(keys)}")
            for k in keys[:10]:
                print(f"  • {k}")
    for k in changed[:3]:
        diff = difflib.unified_diff(
            saved[k]["text"].splitlines(), current[k].splitlines(),
            "golden", "current", lineterm="", n=1)
        print(f"\n--- فرق {k} ---")
        print("\n".join(list(diff)[:40]))

    if missing or extra or changed:
        print("\n✘ FAIL: السلوك تغيّر رغم إيقاف RAG")
        return 1
    print("✔ PASS: الـ prompts مطابقة حرفياً")
    return 0


# ══════════════════════════════════════════════════════════════
#  قياس الأثر (eval)
# ══════════════════════════════════════════════════════════════

@trace_calls
def _cells(df: pd.DataFrame) -> tuple:
    """(قيم رقمية, قيم نصية مطبَّعة) لكل خلايا DataFrame — لمقارنة غير حساسة للترتيب."""
    nums, strs = [], []
    for col in df.columns:
        series = df[col].dropna()
        if pd.api.types.is_bool_dtype(series.dtype):
            continue
        if pd.api.types.is_numeric_dtype(series.dtype):
            nums.extend(float(v) for v in series)
        else:
            strs.extend(str(v).strip().casefold() for v in series)
    return nums, strs


def _contains_numbers(ref: list, got: list) -> bool:
    """هل كل قيمة في ref موجودة في got (بتسامح) — مجموعتان مرتبتان ومؤشر واحد."""
    ref, got = sorted(ref), sorted(got)
    j = 0
    for r in ref:
        tol = max(_NUM_ABS_TOL, _NUM_REL_TOL * abs(r))
        while j < len(got) and got[j] < r - tol:
            j += 1
        if j >= len(got) or abs(got[j] - r) > tol:
            return False
        j += 1
    return True


def _contains_strings(ref: list, got: list) -> bool:
    """احتواء متعدد المجموعات (multiset) للنصوص."""
    pool: dict = {}
    for s in got:
        pool[s] = pool.get(s, 0) + 1
    for s in ref:
        if pool.get(s, 0) <= 0:
            return False
        pool[s] -= 1
    return True


@trace_calls
def _compare(ref: pd.DataFrame, got: pd.DataFrame) -> dict:
    """مقارنة نتيجة AI بالمرجعي: rows_equal وnumbers_match (راجع توثيق الوحدة)."""
    rows_equal = len(ref) == len(got)
    ref_nums, ref_strs = _cells(ref)
    got_nums, got_strs = _cells(got)
    if ref_nums:
        content = _contains_numbers(ref_nums, got_nums)
    else:
        content = _contains_strings(ref_strs, got_strs)
    return {"rows_equal": rows_equal, "numbers_match": bool(rows_equal and content)}


@trace_calls
def _extract_scores(result: dict) -> dict:
    """درجات الاسترجاع من result["rag"] (إن وُجد) مجمَّعة حسب النوع."""
    rag = result.get("rag")
    scores: dict = {}
    if not isinstance(rag, dict):
        return scores
    for kind, items in rag.items():
        if not isinstance(items, list):
            continue
        for it in items:
            if isinstance(it, dict) and isinstance(it.get("score"), (int, float)):
                scores.setdefault(kind, []).append(float(it["score"]))
    return scores


@trace_calls
def _load_references(qe: QueryEngine, questions: list) -> tuple:
    """تنفيذ SQL المرجعي مرة واحدة لكل سؤال → ({id: DataFrame}, {id: خطأ})."""
    refs, errors = {}, {}
    for q in questions:
        sql = (q.get("reference_sql") or "").strip()
        if not sql:
            continue
        run = qe.run(sql, dashboard_id=q.get("dashboard_id"))
        if run["ok"]:
            refs[q["id"]] = run["df"]
        else:
            errors[q["id"]] = run.get("error", "")
    return refs, errors


@trace_calls
def _run_mode(ai: AIManager, questions: list, refs: dict, override: bool) -> list:
    """
    تشغيل كل الأسئلة عبر ask() تحت حالة RAG محددة وتسجيل نتيجة كل سؤال.
    نمط on: المضمِّن يُسخَّن بحجب أولاً، والتقاط الأمثلة معطَّل في النمطين (راجع _no_capture).
    """
    records = []
    with _rag_override(override), _no_capture(ai):
        if override:
            _ensure_embedder()
        for q in questions:
            start = time.monotonic()
            try:
                res = ai.ask(q["question"], result_type=q.get("result_type"),
                             dashboard_id=q.get("dashboard_id"), resolve_values=False)
            except Exception as e:
                logger.exception("eval question failed: %s", q["id"])
                res = {"ok": False, "error": f"exception: {e}", "tries": 0}
            rec = {
                "id": q["id"], "question": q["question"], "ok": bool(res.get("ok")),
                "error": res.get("error", ""), "sql": res.get("sql", ""),
                "tries": res.get("tries", 0), "seconds": round(time.monotonic() - start, 2),
                "rows": None, "empty": None, "numbers_match": None, "rows_equal": None,
                "scores": _extract_scores(res),
            }
            if res.get("ok"):
                df = res["df"]
                rec["rows"] = len(df)
                rec["empty"] = _is_effectively_empty(df)
                if q["id"] in refs:
                    rec.update(_compare(refs[q["id"]], df))
            records.append(rec)
    return records


def _pct(part: int, total: int) -> str:
    return f"{100 * part / total:.0f}% ({part}/{total})" if total else "—"


@trace_calls
def _summarize(records: list) -> dict:
    """مقاييس نمط واحد."""
    n = len(records)
    ok = [r for r in records if r["ok"]]
    with_ref = [r for r in records if r["numbers_match"] is not None]
    return {
        "n": n,
        "sql_ok": _pct(len(ok), n),
        "empty": _pct(sum(1 for r in ok if r["empty"]), len(ok)),
        "numbers": _pct(sum(1 for r in with_ref if r["numbers_match"]), len(with_ref)),
        "tries": f"{statistics.mean(r['tries'] for r in records):.2f}" if n else "—",
        "seconds": f"{statistics.mean(r['seconds'] for r in records):.1f}" if n else "—",
    }


def _is_good(r: dict) -> bool:
    """ناجح وأرقامه مطابقة (أو بلا مرجع)."""
    return bool(r["ok"] and r["numbers_match"] is not False)


@trace_calls
def _by_question(runs: list) -> dict:
    """قائمة تشغيلات → {id: [سجل كل تشغيل]} بترتيب الأسئلة."""
    out: dict = {}
    for records in runs:
        for r in records:
            out.setdefault(r["id"], []).append(r)
    return out


@trace_calls
def _unstable(runs: list) -> list:
    """أسئلة اختلف حكمها (نجاح/تطابق) أو عدد صفوفها بين التشغيلات."""
    return [qid for qid, recs in _by_question(runs).items()
            if len({(r["ok"], r["numbers_match"], r["rows"]) for r in recs}) > 1]


@trace_calls
def _numbers_range(runs: list) -> str:
    """متوسط ومدى نسبة تطابق الأرقام عبر التشغيلات."""
    pcts = []
    for records in runs:
        with_ref = [r for r in records if r["numbers_match"] is not None]
        if with_ref:
            pcts.append(100 * sum(1 for r in with_ref if r["numbers_match"]) / len(with_ref))
    if not pcts:
        return "—"
    return f"{statistics.mean(pcts):.0f}% (المدى {min(pcts):.0f}–{max(pcts):.0f}%)"


@trace_calls
def _build_report(meta: dict, results: dict, ref_errors: dict) -> str:
    """
    تقرير Markdown: المقاييس، المقارنة لكل سؤال، التراجعات/التحسينات، توزيع الدرجات.
    results: {النمط: [تشغيل١, تشغيل٢, ...]} وكل تشغيل قائمة سجلات.
    """
    repeat = max(len(runs) for runs in results.values())
    lines = [f"# تقرير قياس RAG — {meta['created_at']}", "",
             f"• المشروع: {meta['user']}/{meta['project']}  • الأسئلة: {meta['n']}  • الأنماط: {', '.join(results)}"
             + (f"  • التكرار: {repeat}" if repeat > 1 else ""), ""]
    rag_meta = meta.get("rag")
    if rag_meta and "on" in results:
        lines += [f"• RAG: النموذج {rag_meta.get('model')} • الفهرس: {rag_meta.get('counts')} • "
                  f"RAG_MIN_SCORE={rag_meta.get('min_score')} • RAG_REL_MARGIN={rag_meta.get('rel_margin')} • "
                  f"الأنواع: {', '.join(rag_meta.get('kinds') or [])}", ""]
    lines += ["## المقاييس", "",
              "| النمط | نجاح SQL | نتائج فارغة | تطابق الأرقام | متوسط المحاولات | متوسط الزمن (ث) |",
              "| :--- | :---: | :---: | :---: | :---: | :---: |"]
    for mode, runs in results.items():
        # عند التكرار: العدّادات على مجموع كل التشغيلات، وتطابق الأرقام متوسط ومدى
        s = _summarize([r for records in runs for r in records])
        numbers = _numbers_range(runs) if repeat > 1 else s["numbers"]
        lines.append(f"| {mode} | {s['sql_ok']} | {s['empty']} | {numbers} | {s['tries']} | {s['seconds']} |")

    modes = list(results)
    lines += ["", "## لكل سؤال", "",
              "| id | " + " | ".join(modes) + " |",
              "| :--- | " + " | ".join(":---:" for _ in modes) + " |"]

    @trace_calls
    def cell(recs: list) -> str:
        r = recs[0]
        if len(recs) > 1:
            judged = [x for x in recs if x["numbers_match"] is not None or not x["ok"]]
            if not judged:
                return f"{sum(1 for x in recs if x['ok'])}/{len(recs)} نجاح"
            good = sum(1 for x in recs if _is_good(x))
            mark = "✔" if good == len(recs) else ("✘" if good == 0 else "⚠")
            return f"{mark} {good}/{len(recs)}"
        if not r["ok"]:
            return "✘ فشل"
        flag = "فارغ" if r["empty"] else f"{r['rows']} صف"
        if r["numbers_match"] is None:
            return flag
        return f"{flag} / {'✔' if r['numbers_match'] else '✘'} أرقام"

    by_id = {m: _by_question(runs) for m, runs in results.items()}
    for qid in by_id[modes[0]]:
        lines.append(f"| {qid} | " + " | ".join(cell(by_id[m][qid]) for m in modes) + " |")

    if repeat > 1:
        lines += ["", "## الأسئلة غير المستقرة", ""]
        lines += [f"• {mode}: {', '.join(_unstable(runs)) or 'لا يوجد'}" for mode, runs in results.items()]

    if "off" in by_id and "on" in by_id:
        regress, improve = [], []
        for qid, off in by_id["off"].items():
            on = by_id["on"].get(qid)
            if on is None:
                continue
            # صحيح = صحيح في أغلب التشغيلات
            was_good = 2 * sum(map(_is_good, off)) > len(off)
            now_good = 2 * sum(map(_is_good, on)) > len(on)
            if was_good and not now_good:
                regress.append(qid)
            elif now_good and not was_good:
                improve.append(qid)
        lines += ["", "## التراجعات والتحسينات", "",
                  f"• تراجعات (off ✔ ← on ✘): {', '.join(regress) or 'لا يوجد'}",
                  f"• تحسينات (off ✘ ← on ✔): {', '.join(improve) or 'لا يوجد'}"]

    dist: dict = {}
    # الاسترجاع حتمي فيكفي التشغيل الأول للتوزيع
    for r in (results["on"][0] if results.get("on") else []):
        for kind, vals in r["scores"].items():
            dist.setdefault(kind, []).extend(vals)
    if dist:
        lines += ["", "## توزيع درجات الاسترجاع (لمعايرة RAG_MIN_SCORE)", "",
                  "| النوع | العدد | الأدنى | الوسيط | الأعلى |", "| :--- | :---: | :---: | :---: | :---: |"]
        for kind, vals in sorted(dist.items()):
            lines.append(f"| {kind} | {len(vals)} | {min(vals):.3f} | {statistics.median(vals):.3f} | {max(vals):.3f} |")

    if ref_errors:
        lines += ["", "## تنبيه: مراجع فشل تنفيذها (استُبعدت من تطابق الأرقام)", ""]
        lines += [f"• {qid}: {err[:160]}" for qid, err in ref_errors.items()]
    return "\n".join(lines) + "\n"


@trace_calls
def cmd_eval(args) -> int:
    """تشغيل القياس بين الأنماط المطلوبة وكتابة التقرير (راجع توثيق النسختين 2 و3)."""
    modes = [m.strip().lower() for m in args.modes.split(",") if m.strip()]
    if any(m not in ("off", "on") for m in modes) or not modes:
        print("✘ --modes يقبل off وon فقط (مثال: off,on)")
        return 2
    kinds = tuple(k.strip() for k in args.kinds.split(",") if k.strip())
    if not kinds or any(k not in ("column", "example") for k in kinds):
        print("✘ --kinds يقبل column وexample فقط (مثال: column,example)")
        return 2
    if args.repeat < 1:
        print("✘ --repeat يجب أن يكون 1 أو أكثر")
        return 2
    if "on" in modes and not _rag_supported():
        print("✘ وضع on غير متاح: core/rag_index.py غير موجود. شغّل --modes off للحصول على خط الأساس.")
        return 2

    db = _open_project(args.user, args.project)
    questions = _load_questions(args.questions)

    rag_meta = None
    if "on" in modes:
        from core import rag_index
        status = rag_index.status(db.db_path)
        if not status["counts"].get("column") and not args.allow_empty:
            print("✘ فهرس RAG فارغ لهذا المشروع — ابنِه أولاً:\n"
                  f"  python -m core.rag_eval index --user {args.user} --project {args.project}")
            return 2
        rag_meta = {
            "model": status.get("model"), "counts": status["counts"], "kinds": list(kinds),
            "min_score": args.min_score if args.min_score is not None else _config.RAG_MIN_SCORE,
            "rel_margin": args.rel_margin if args.rel_margin is not None else _config.RAG_REL_MARGIN,
        }

    ai, _ = build_ai_manager(db)
    qe = QueryEngine(db)
    refs, ref_errors = _load_references(qe, questions)

    results: dict = {mode: [] for mode in modes}
    for run_no in range(1, args.repeat + 1):
        # الأنماط تتناوب داخل كل تكرار كي لا يقع تغيّر ظروف الجهاز على نمط واحد
        for mode in modes:
            label = f" — التكرار {run_no}/{args.repeat}" if args.repeat > 1 else ""
            print(f"▶ تشغيل النمط {mode} ({len(questions)} سؤال){label}...")
            if mode == "on":
                with _config_override(RAG_MIN_SCORE=args.min_score, RAG_REL_MARGIN=args.rel_margin), \
                        _kinds_override(kinds):
                    results[mode].append(_run_mode(ai, questions, refs, override=True))
            else:
                results[mode].append(_run_mode(ai, questions, refs, override=False))

    meta = {"created_at": datetime.utcnow().isoformat(timespec="seconds"),
            "user": args.user, "project": args.project, "n": len(questions), "rag": rag_meta,
            "repeat": args.repeat}
    report = _build_report(meta, results, ref_errors)
    print("\n" + report)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print(f"✔ التقرير: {args.out}")
    if args.raw:
        # تشغيل واحد: نفس الشكل السابق. مع التكرار: "results" أول تشغيل و"runs" الكل
        raw = {"meta": meta, "results": {m: runs[0] for m, runs in results.items()}}
        if args.repeat > 1:
            raw["runs"] = results
        Path(args.raw).write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"✔ النتائج الخام: {args.raw}")
    return 0


@trace_calls
def cmd_index(args) -> int:
    """
    بناء فهرس RAG للمشروع من سطر الأوامر: أوصاف الأعمدة (من الطبقة الدلالية للمعرفة الموجودة)
    + أمثلة من السجل وخلايا اللوحات. لا يستدعي أي AI ولا يغيّر معرفة المشروع. تدريجي: إعادة
    التشغيل لا تعيد تضمين ما لم يتغير نصه.
    """
    if not _rag_supported():
        raise RuntimeError("core/rag_index.py غير موجود")
    from core import rag_index
    from core.knowledge_manager import KnowledgeManager, _layer_rag

    db = _open_project(args.user, args.project)
    send_values = bool(db.get_settings().get("knowledge_send_values_to_ai", True))
    tables = [f["table_alias"] for f in db.get_files()]
    km = KnowledgeManager(db)
    print(f"▶ بناء فهرس RAG لـ {len(tables)} جدول (أول مرة: يُنزَّل النموذج ثم تُضمَّن الأعمدة)...")

    original_backfill = rag_index.backfill_examples
    if args.columns_only:
        rag_index.backfill_examples = lambda *a, **k: {"added": 0, "existing": 0, "skipped": {}}
    start = time.monotonic()
    try:
        with _rag_override(True):
            res = _layer_rag(db, km, tables, send_values)
            status = rag_index.status(db.db_path)
    finally:
        rag_index.backfill_examples = original_backfill

    print(f"{'✔' if res['ok'] else '✘'} انتهى خلال {time.monotonic() - start:.1f} ثانية")
    print(f"  النموذج: {status.get('model')} | العناصر: {status['counts']}")
    print(f"  الملف: {rag_index._rag_path(db.db_path)}")
    if res["error"]:
        print(f"  ملاحظات: {res['error']}")
    if not status["counts"].get("column"):
        print("⚠ لا أعمدة مفهرسة — تحقق من أن المضمِّن يعمل (شغّل الأمر بـ -v).")
        return 1
    return 0 if res["ok"] else 1


@trace_calls
def _probe_report(db: ProjectDB, mgr: AIManager, schema: dict, questions: list, args) -> str:
    """تنفيذ probe على الفهرس والنموذج الحاليين في config وإرجاع تقرير Markdown."""
    from core import rag_index

    lines: list = []
    right, wrong, expected_total, found_total, times = [], [], 0, 0, []
    with _rag_override(True), \
            _config_override(RAG_REL_MARGIN=1.0, RAG_QUERY_BUDGET_SECONDS=_PROBE_BUDGET_SECONDS):
        _ensure_embedder()
        model = rag_index.status()["model"]
        for q in questions:
            start = time.monotonic()
            hits = rag_index.retrieve(
                db.db_path, q["question"], ("column", "example"), k=args.top, schema=schema,
                table_getter=lambda alias, d=args.dashboard: mgr.qe.get_table(alias, d),
                min_score=0.0)
            times.append(time.monotonic() - start)
            cols = [(h.table, h.column, h.score) for h in hits if h.kind == "column"]
            exs = [h for h in hits if h.kind == "example"]

            expected = set()
            if q.get("reference_sql"):
                refs = rag_index.extract_sql_refs(q["reference_sql"], schema)
                if refs:
                    expected = {(t, c) for t, cs in refs["columns"].items() for c in cs}
            got = {(t, c) for t, c, _ in cols}
            found = expected & got
            expected_total += len(expected)
            found_total += len(found)
            if expected:
                for t, c, sc in cols:
                    (right if (t, c) in expected else wrong).append(sc)

            lines.append(f"## {q['id']} — {q['question']}")
            if expected:
                missing = sorted(f"{t}.{c}" for t, c in expected - got)
                lines.append(f"• الأعمدة المرجعية: {len(found)}/{len(expected)}"
                             + (f" — غائب: {', '.join(missing)}" if missing else ""))
            lines.append("• أعمدة: " + (" | ".join(
                f"{'✔' if (t, c) in expected else ''}{t}.{c} ({sc:.2f})" for t, c, sc in cols) or "—"))
            if exs:
                lines.append("• أمثلة: " + " | ".join(f"«{h.payload.get('question', '')[:40]}» ({h.score:.2f})" for h in exs))
            lines.append("")

    head = ["# تقرير probe — ما يسترجعه RAG", "",
            f"• النموذج: {model}  • زمن الاسترجاع للسؤال: وسيط {statistics.median(times):.2f}ث، "
            f"أقصى {max(times):.2f}ث (الميزانية الفعلية {_config.RAG_QUERY_BUDGET_SECONDS}ث)", ""]

    if expected_total:
        lines += ["## الخلاصة", "",
                  f"• recall@{args.top} للأعمدة المرجعية: {found_total}/{expected_total} "
                  f"({100 * found_total / expected_total:.0f}%)"]
        if right and wrong:
            lines += [
                f"• درجات الأعمدة المرجعية: أدنى {min(right):.3f} | وسيط {statistics.median(right):.3f}",
                f"• درجات الأعمدة غير المرجعية: وسيط {statistics.median(wrong):.3f} | أعلى {max(wrong):.3f}",
                "• العتبة المقترحة RAG_MIN_SCORE: بين وسيط غير المرجعي وأدنى المرجعي "
                "(ملاحظة: الأعمدة المرجعية تشمل كل ما يظهر في SQL مثل أعمدة التجميع، وقد لا يكون "
                "بعضها مرتبطاً بمعنى السؤال، فالأدنى يُقرأ بحذر)."]
    return "\n".join(head + lines) + "\n"


@trace_calls
def cmd_probe(args) -> int:
    """
    ما يسترجعه RAG لكل سؤال بلا أي استدعاء LLM (حد أدنى 0 وبلا قاعدة نسبية) — لمعايرة العتبات.
    لو للسؤال reference_sql: الأعمدة المرجعية (من استعلامه) تُقارَن بما ظهر في أعلى args.top.
    --embed-model: نفس الفحص على فهرس مؤقت بنموذج تضمين آخر (راجع _temp_index).
    """
    if not _rag_supported():
        raise RuntimeError("core/rag_index.py غير موجود")
    from core import rag_index

    db = _open_project(args.user, args.project)
    questions = _load_questions(args.questions)
    mgr = AIManager(db, _StubCloudEngine())
    schema = mgr._schema(args.dashboard)
    if not rag_index.status(db.db_path)["counts"].get("column"):
        print("✘ فهرس RAG فارغ — شغّل index أولاً")
        return 2

    if args.embed_model:
        # الفهرس المؤقت يُبنى على schema كامل (بلا فلتر لوحة) كالفهرس الأصلي
        with _temp_index(db, args.embed_model, mgr._schema(None)):
            report = _probe_report(db, mgr, schema, questions, args)
    else:
        report = _probe_report(db, mgr, schema, questions, args)

    print(report)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print(f"✔ التقرير: {args.out}")
    return 0


@trace_calls
def cmd_init_questions(args) -> int:
    """كتابة قالب ملف أسئلة يُعدَّل يدوياً ثم يُمرَّر لـ golden/eval."""
    template = [
        {"id": "q01", "question": "ما إجمالي الإيراد؟", "result_type": "table",
         "reference_sql": "SELECT SUM(\"العمود_الرقمي\") AS total FROM جدول"},
        {"id": "q02", "question": "اعرض إجمالي القيمة لكل فئة", "result_type": "chart",
         "reference_sql": "SELECT \"الفئة\", SUM(\"العمود_الرقمي\") AS total FROM جدول GROUP BY \"الفئة\""},
    ]
    out = Path(args.out)
    out.write_text(json.dumps(template, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"✔ كُتب القالب: {out} — عدّله بأسئلة المشروع وSQL المرجعي (حوالي 20 سؤالاً)")
    return 0


# ══════════════════════════════════════════════════════════════
#  سطر الأوامر
# ══════════════════════════════════════════════════════════════

@trace_calls
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag_eval", description="أداة قياس وحماية طبقة RAG")
    parser.add_argument("-v", "--verbose", action="store_true", help="سجلات INFO (قبل اسم الأمر)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def project_args(p, required: bool = True) -> None:
        p.add_argument("--user", required=required, help="معرّف المستخدم (مجلد المشروع)")
        p.add_argument("--project", required=required, help="معرّف المشروع")
        p.add_argument("--questions", help="ملف أسئلة JSON (اختياري لـ golden/check)")
        p.add_argument("--dashboard", default=None, help="dashboard_id لبناء الـ schema والسياق ضمن لوحة")

    g = sub.add_parser("golden", help="التقاط golden prompts الحالية")
    project_args(g)
    g.add_argument("--out", help=f"مسار الحفظ (الافتراضي {_DEFAULT_GOLDEN})")
    g.set_defaults(func=cmd_golden)

    c = sub.add_parser("check", help="مقارنة prompts الحالية (RAG موقوف) بالمحفوظة")
    project_args(c, required=False)
    c.add_argument("--golden", help=f"ملف golden (الافتراضي {_DEFAULT_GOLDEN})")
    c.set_defaults(func=cmd_check)

    e = sub.add_parser("eval", help="قياس الأثر قبل/بعد")
    project_args(e)
    e.add_argument("--modes", default="off,on", help="الأنماط: off,on (الافتراضي كلاهما)")
    e.add_argument("--out", help="مسار تقرير Markdown")
    e.add_argument("--raw", help="مسار النتائج الخام JSON")
    e.add_argument("--repeat", type=int, default=1, help="عدد مرات تشغيل كل نمط (لقياس الثبات)")
    e.add_argument("--min-score", type=float, default=None,
                   help="تجاوز RAG_MIN_SCORE لنمط on فقط (بدون تعديل config.py)")
    e.add_argument("--rel-margin", type=float, default=None,
                   help="تجاوز RAG_REL_MARGIN لنمط on فقط")
    e.add_argument("--kinds", default="column,example",
                   help="أنواع الاسترجاع في نمط on: column,example (أو أحدهما)")
    e.add_argument("--allow-empty", action="store_true", help="تشغيل on حتى لو الفهرس فارغ")
    e.set_defaults(func=cmd_eval)

    x = sub.add_parser("index", help="بناء فهرس RAG للمشروع (بلا AI)")
    project_args(x)
    x.add_argument("--columns-only", action="store_true", help="أوصاف الأعمدة فقط بلا استعادة أمثلة")
    x.set_defaults(func=cmd_index)

    pr = sub.add_parser("probe", help="ما يسترجعه RAG لكل سؤال بدرجاته (بلا LLM) لمعايرة العتبات")
    project_args(pr)
    pr.add_argument("--top", type=int, default=8, help="عدد العناصر لكل نوع (الافتراضي 8)")
    pr.add_argument("--out", help="مسار تقرير Markdown")
    pr.add_argument("--embed-model", default=None,
                    help="تجربة نموذج تضمين آخر على فهرس مؤقت دون لمس rag.db "
                         "(مثال: st:intfloat/multilingual-e5-base)")
    pr.set_defaults(func=cmd_probe)

    i = sub.add_parser("init-questions", help="كتابة قالب ملف أسئلة")
    i.add_argument("--out", default="rag_questions.json")
    i.set_defaults(func=cmd_init_questions)
    return parser


def main(argv: Optional[list] = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        return int(args.func(args) or 0)
    except (FileNotFoundError, ValueError, RuntimeError) as e:
        print(f"✘ {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
