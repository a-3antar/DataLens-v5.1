"""
ai/ai_manager.py
================
المدير المركزي للـ AI:
- اختيار المحرك المناسب
- بناء الـ Prompt
- إرسال السؤال مع retry loop عند الخطأ
- استخراج SQL من الرد
- تنفيذ SQL عبر QueryEngine

🆕 سؤال وجواب (answer_question):
-----------------------------------
نوع نتيجة جديد "qa" — راجع توثيق الدالة أدناه. لا تغيير على ask()
ولا tell_story(): _parse_story_queries فقط حصلت على معامل اختياري
max_queries (افتراضيه STORY_MAX_QUERIES = السلوك القديم بالضبط).

🆕 ذاكرة المحادثة الداخلية (ملخص تراكمي):
-------------------------------------------
- answer_question تستقبل summary (اختياري) — ملخص تراكمي لكل المحادثة
  السابقة، يُمرَّر لمرحلتي الخطة والإجابة مع آخر _qa_window()
  سؤال/جواب، فيكون كل رد متابعة لما سبق حتى لو خرجت الأسئلة القديمة
  من النافذة.
- summarize_qa_memory: استفسار AI منفصل تماماً عن answer_question —
  تُستدعى من ui/chat.py بعد عرض نتيجة السؤال الأخير. فشلها لا يؤثر
  على أي إجابة: تُسجَّل في اللوج وتُرجع {"ok": False}.
- الذاكرة والملخص داخليان بالكامل: لا يُعرضان ولا يُعدَّلان من المستخدم.

🆕 الذاكرة المعرفية (core/knowledge_manager.py):
-------------------------------------------------
ask/tell_story/answer_question تضيف سياق المعرفة المخزَّن للمشروع إلى الـ prompt
(قسم DATA CONTEXT) عبر _knowledge_context — صامت: لا معرفة أو أي فشل = سلوك
سابق بلا تغيير. طبقتا المعرفة ب وج تستدعيان _run_planned_query بحرارة 0.0 صريحة
(معامل temperature) بدل self.temperature.

🆕 Smart Value Resolver (القيم النصية التي لا تطابق البيانات):
------------------------------------------------------------------
ask(resolve_values=True) — يُفعَّل من صفحة المحادثة فقط — إن نجح تنفيذ
SQL وكانت النتيجة "فارغة فعلياً" (راجع _is_effectively_empty)، يُمرَّر
الـ SQL إلى core.value_resolver.ValueResolver (راجع ذلك الملف للمنطق
الكامل) لاكتشاف شرط نصي على عمود تصنيفي لا تطابق قيمته البيانات
الفعلية:
  - تصحيح تلقائي مؤكد → يُعاد تنفيذ الـ SQL المصحَّح مرة واحدة،
    وتُضاف للنتيجة "value_fixes" لإظهار التصحيح للمستخدم.
  - أكثر من احتمال → تبقى النتيجة فارغة وتُضاف "value_resolution"
    (status/items/sql الأصلي) ليعرض ui/chat.py قائمة الاختيار.
    بعد اختيار المستخدم تُنفِّذ apply_value_choices الـ SQL المعدَّل
    (تعديل مواضع الـ literals فقط) دون أي استدعاء AI جديد لتوليد SQL.
  - لا مرشح → "value_resolution" بحالة not_found لإبلاغ المستخدم.
خطأ تنفيذ SQL لا يمر بهذا المسار إطلاقاً (يبقى خطأً كما هو)، وأي
استثناء داخل الـ Resolver يُسجَّل فقط ولا يكسر ask(). الافتراضي
resolve_values=False فلا يتغير سلوك لوحات المعلومات.
الوحيد المستخدم من AI هنا: _suggest_value_variants — استدعاء واحد
قصير عند الحاجة فقط لاقتراح كتابات بديلة (ترجمة/تحويل حروف) تُتحقق
لاحقاً من وجودها فعلاً في العمود.

🆕 "فارغ فعلياً" وليس 0 صف فقط (_is_effectively_empty):
-----------------------------------------------------------
استعلام تجميعي بلا GROUP BY (SUM/AVG/COUNT...) لا يرجع صفر صفوف أبداً:
يرجع صفاً واحداً قيمته NULL (أو 0 لـ COUNT) حتى لو لم يطابق شرط WHERE أي
صف — مثل WHERE "العميل" = 'جيك' والمخزَّن JAKE. لذلك يُعدّ الاستعلام
فارغاً فعلياً عند: 0 صف، أو صف واحد كل قيمه NULL/صفر. الـ Resolver آمن
في الحالة الأخيرة لأنه يفحص كل شرط نصي على حدة، فإن كانت كل الشروط
تطابق البيانات فعلاً (والصفر نتيجة حقيقية) رجع not_applicable ولم يتغير شيء.

🆕 Value Resolver داخل خطط الاستعلامات (سؤال وجواب + Story):
-----------------------------------------------------------------
الاستعلامات الفرعية في خطة answer_question/tell_story (تُنفَّذ عبر
_run_planned_query) كانت لا تمر بالـ Resolver، فشرط مثل
ILIKE '%سانا جاز%' على قيمة مخزَّنة "SANA - GAS" يرجع نتيجة فارغة بصمت
ويُنتج إجابة متناقضة ("لا توجد بيانات" مع أرقام العميل من استعلام آخر).
الآن _run_planned_query(resolve_values=True) تعالج النتيجة الفارغة عبر
_resolve_planned_zero_rows، وبما أنه لا يوجد مستخدم ليختار وسط خطة
متعددة الاستعلامات:
  - تصحيح مؤكد → يُطبَّق ويُعاد التنفيذ، وتُجمَّع "value_fixes" في
    نتيجة العملية (يعرضها ui/chat.py كسطر ملاحظة).
  - غير مؤكد → لا استبدال، بل "value_hint" نصي بأقرب القيم الموجودة
    يُمرَّر لمرحلة كتابة الإجابة (قسم NOTES) كي لا تُبنى خلاصة
    "لا توجد بيانات" على عدم تطابق كتابة لا أكثر.

🆕 إصلاح "تعذر تحليل خطة الاستعلامات كـ JSON":
------------------------------------------------
سبب الخطأ الشائع: النموذج يكتب أسماء الأعمدة العربية بين علامتي اقتباس
مزدوجتين داخل قيمة "sql" في JSON دون تهريبها (\"), أو يُقطع الرد بسقف
التوكنات. المعالجة على مستويين:
  ١) طلبات الخطة (tell_story / answer_question) تُرسَل بـ json_mode=True
     وسقف max_output_tokens (AI_PLAN_MAX_OUTPUT_TOKENS للسحابي، وللمحلي
     OLLAMA_NUM_PREDICT_PLAN) — المحركات التي لا تدعم الوضع تتجاهله بصمت
     (راجع ai/base_engine.py).
  ٢) _parse_story_queries متسامحة: json.loads ثم repair_truncated_json
     (للرد المقطوع) ثم استخراج أزواج title/sql بـ regex (للاقتباسات غير
     المهرَّبة). لا تغيير في شكل المخرجات.
     كما تحذف الاستعلامات المكررة (نفس الـ SQL بعد توحيد المسافات
     وحالة الأحرف) لأن النماذج الصغيرة تكرر أحياناً نفس الاستعلام عدة
     مرات في الخطة، فيُهدر تنفيذاً ويضلّل مرحلة كتابة الإجابة.

🆕 وضع Ollama الخفيف (lite) — الربط (المرحلة 3):
---------------------------------------------------
lite = المحرك OllamaEngine (_is_local()). النماذج المحلية الصغيرة
(num_ctx≈4096) تهلوس مع الـ prompts الطويلة والحرارة العالية، لذلك مع Ollama فقط:
  - _make_builder: يُقلَّص الـ schema والعلاقات (ai/lite_context.select_schema
    + filter_relations)، وتُؤسَّس قيم السؤال في بيانات الأعمدة التصنيفية
    (ground_values؛ القراءة عبر QueryEngine.get_table فترى بيانات اللوحة
    بعد فلاترها)، ويُنشأ PromptBuilder(lite=True, num_ctx=محرك, grounded=...).
    فشل بناء السياق المقلَّص يُسجَّل ويرجع للـ schema الكامل (بلا كسر).
  - الحرارة: _plan_temperature (SQL/الخطة/تصحيح SQL/بدائل القيم) =
    AI_PLAN_TEMPERATURE؛ _answer_temperature (إجابة/سرد/ملخص) =
    min(حرارة المشروع, AI_ANSWER_TEMPERATURE_MAX). مع ثابت seed في
    ai/ollama.py تعطي نفس الـ prompt نفس الناتج. السحابي يبقى على حرارة
    المشروع (ما عدا بدائل القيم التي بقيت min(حرارة المشروع, 0.2) كما كانت).
  - سقوف الرد: OLLAMA_NUM_PREDICT_SQL/PLAN/ANSWER/SUMMARY بدل 2048/4096،
    وعدد استعلامات الخطة OLLAMA_QA_MAX_QUERIES/OLLAMA_STORY_MAX_QUERIES.
  - نافذة الذاكرة (_qa_window): OLLAMA_HISTORY_QUESTIONS (آخر سؤال فقط)
    بدل QA_HISTORY_TURNS.
  - إعادة محاولة SQL فاشل: prompt قصير جديد (builder.build_error_retry
    مع question) بدل الأصلي + ERROR CONTEXT؛ وفشل تحليل الخطة kind="plan".
  - سياق المعرفة يُبنى بسقف OLLAMA_KNOWLEDGE_MAX_CHARS ولجداول الـ schema
    المقلَّص فقط (للـ SQL والخطة).

🆕 فحص القيم قبل التنفيذ (كل المحركات — SQL_PREVALIDATE_VALUES):
-------------------------------------------------------------------
_prevalidate_values يمرّر كل SQL (من ask، ومن كل استعلام في خطة QA/Story بما
فيه SQL المُعاد من AI بعد خطأ) إلى ValueResolver (بلا AI) قبل qe.run:
  - auto_fixed → يُنفَّذ الـ SQL المصحَّح.
  - needs_choice/not_found وغير تفاعلي (لوحات المعلومات، وخطط QA/Story) →
    أفضل مرشح لكل عنصر بدرجة ≥ VALUE_AUTOPICK_MIN_SCORE يُختار تلقائياً
    (ValueResolver.apply_choices على العناصر المحسومة فقط)، والبقية تُترك.
  - تفاعلي (ask مع resolve_values=True، أي صفحة المحادثة) → auto_fixed فقط،
    ويبقى مسار value_resolution بعد النتيجة الفارغة لعرض الاختيار للمستخدم.
كل التصحيحات تُضاف إلى value_fixes (وتُدمج مع تصحيحات ما بعد النتيجة
الفارغة). ⚠️ SQL المصحَّح هو الذي يُعاد في "sql" فيُحفظ كـ base_sql لخلية لوحة
(لو لم يكن لها base_sql بعد). أي استثناء يُسجَّل ولا يكسر العملية.

🆕 تصحيح أسماء الأعمدة من الـ Schema (_try_schema_column_fix):
-------------------------------------------------------------------
نفس قواعد الثقة في core/query_engine._try_auto_fix_column: أفضل مرشح بنسبة
SequenceMatcher (≥ 0.8) لا أول مقبول، تعادل مرشحين → لا تصحيح، الاحتواء
(≥ 3 أحرف) يُقبل لمرشح وحيد فقط، والاستبدال على أجزاء الكود فقط (لا يمس
النصوص الحرفية '...').

🆕 توقيت تحديث الملخص (summarize_qa_memory(history=...)):
-----------------------------------------------------------
ما دام السؤال لا يزال داخل نافذة الذاكرة (_qa_window) فلا حاجة لتلخيصه.
عند تمرير كل الأدوار (بما فيها الأخير) يُلخَّص فقط الدور الذي خرج لتوّه من
النافذة (الفهرس n − W − 1)؛ وقبل أن يخرج أي دور يُرجع {"skipped": True}
بلا استدعاء AI. Ollama (W=1): يتخطى بعد الجواب الأول ويدمج الدور الأول بعد
الثاني. السحابي (W=10): يتخطى حتى الجواب الحادي عشر.

🆕 طبقة RAG الدلالية (core/rag_index.py) — الربط:
---------------------------------------------------
_rag_context(question, schema, dashboard_id) يسترجع أوصاف أعمدة وأمثلة SQL مشابهة
(rag_index.retrieve، وقد تحققت من وجود الأعمدة والأمثلة وقيمها بحسب بيانات اللوحة)
ويُمرَّر ناتجه إلى:
  - _lite_context → select_schema(rag_scores): الأعمدة المسترجَعة تُقدَّم في الـ schema المقلَّص.
  - PromptBuilder(examples, rag_columns): قسم [EXAMPLES] وسطر "Likely related columns".
  - _knowledge_context → KnowledgeManager.build_context(rag_scores): تعزيز أعمدة السياق
    (لمرحلتي sql/plan فقط).
حدود صارمة: RAG يدخل prompts مرحلتي SQL والخطة فقط — لا الإجابة ولا السرد ولا الملخص
(استدعاءات _knowledge_context بوضع "answer" لا تمرّر rag أبداً) — فكل رقم في أي إجابة يأتي
من DuckDB. و_rag_context ترجع {} عند الإيقاف (المفتاح العام RAG_ENABLED أو التجاوز المؤقت، أو إعداد المشروع use_rag) أو عند
أي خلل (يُسجَّل) فيبقى المسار القديم بالضبط.
الالتقاط: _capture_example(...) بعد نجاح استعلام بنتيجة غير فارغة (ask؛ والاستعلام الأول
من answer_question لأنه الذي يجيب السؤال مباشرة) يُرسَل إلى خيط خلفية مستقل (executor بعامل
واحد مع copy_context) فلا يتأخر الرد بسبب التضمين. أخطاؤه تُسجَّل فقط.
أسئلة المتابعة المعتمدة على ذاكرة المحادثة (depends_on_memory) لا تُلتقط، وفي
answer_question لا يُلتقط أيضاً ما يفلتر بقيمة نصية لم ترد في السؤال مع وجود محادثة سابقة.
التتبّع: result["rag"] (عند الاستخدام فقط) = {"columns": [{"ref","score","ambiguous"}],
"examples": [{"ref","score","question","sql"}]} — ما استُرجع لهذا السؤال (قد يستبعد
PromptBuilder منه ما لا يتسع له schema الـ prompt)، وهو ما تقرؤه الواجهة وأداة القياس،
وكذلك self.last_rag_trace.
"""

from core.logger_config import trace_calls

import re
import json
import time
import logging
import contextvars
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from typing import Optional
from core.markdown_utils import fix_story_result   # مع الاستيرادات أعلى الملف

from ai.base_engine               import BaseEngine
from ai.gemini                    import GeminiEngine
from ai.ollama                    import OllamaEngine
from ai.openai_compatible_engine  import OpenAICompatibleEngine, get_registry_entry
from ai.merged_prompt_builder import MergedPromptBuilder as PromptBuilder
from ai.prompt_builder import depends_on_memory
from ai.lite_context              import select_schema, filter_relations, ground_values
from ai.lite_guard import ensure_year, add_breakdown, guard_answer
from core.project_db              import ProjectDB
from core.query_engine            import QueryEngine, _STRING_LITERAL_SPLIT
from core.dashboard_views import DashboardViews
from core.value_resolver import ValueResolver, build_variants_prompt, parse_variants_response
from core.knowledge_manager import KnowledgeManager
from config import (
    OLLAMA_DEFAULT_URL, OLLAMA_TIMEOUT_SECONDS, STORY_SAMPLE_ROWS_IN_PROMPT, AI_RETRY_DELAY_SECONDS,
    STORY_TIMEOUT_SECONDS, STORY_MAX_QUERIES, QA_MAX_QUERIES, QA_HISTORY_TURNS,
    QA_SUMMARY_MAX_CHARS, AI_PLAN_MAX_OUTPUT_TOKENS, AI_JSON_MODE_ENABLED,
    AI_PLAN_TEMPERATURE, AI_ANSWER_TEMPERATURE_MAX,
    OLLAMA_NUM_PREDICT_SQL, OLLAMA_NUM_PREDICT_PLAN, OLLAMA_NUM_PREDICT_ANSWER,
    OLLAMA_NUM_PREDICT_SUMMARY, OLLAMA_QA_MAX_QUERIES, OLLAMA_STORY_MAX_QUERIES,
    OLLAMA_HISTORY_QUESTIONS, OLLAMA_SUMMARY_MAX_CHARS, OLLAMA_KNOWLEDGE_MAX_CHARS,
    SQL_PREVALIDATE_VALUES, VALUE_AUTOPICK_MIN_SCORE,
    AI_ANSWER_MAX_OUTPUT_TOKENS,
)

logger = logging.getLogger(__name__)

_PERMANENT_ERROR_TYPES = {"auth"}

# 🆕 أقصى عدد محاولات لتحديث الملخص التراكمي — عمداً أقل من max_tries:
# التلخيص عملية مساندة تأتي بعد ظهور الإجابة، ولا يجب أن تُطيل انتظار
# المستخدم بإعادة محاولات كثيرة.
_QA_SUMMARY_MAX_ATTEMPTS = 2

# 🆕 أقصى عدد قيم مرشحة تُذكر في تلميح value_hint لكل شرط (يُرسَل للـ AI)
_HINT_MAX_CANDIDATES = 5

# 🆕 تصحيح أسماء الأعمدة تلقائياً من الـ Schema (راجع _try_schema_column_fix).
# رسالة DuckDB 'Table "t1" does not have a column named "X"' لا تحتوي
# Candidate bindings فلا يلتقطها تصحيح QueryEngine — فنطابق الاسم الخاطئ
# مع أعمدة الـ Schema الفعلية هنا بعد توحيد الإملاء العربي (ه/ة، أ/ا...).
_MISSING_COL_NAMED_RE = re.compile(r'does not have a column named "([^"]+)"', re.IGNORECASE)
_AR_NORMALIZE = str.maketrans({"ة": "ه", "أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ؤ": "و", "ئ": "ي"})
# 🆕 نفس قواعد الثقة في core/query_engine (راجع توثيق الوحدة)
_SCHEMA_FIX_MIN_RATIO = 0.8
_SCHEMA_FIX_TIE_EPS = 1e-9
_SCHEMA_FIX_CONTAIN_MIN_LEN = 3
_MAX_SCHEMA_FIX_STEPS = 3

# 🆕 عمود مفقود (بأي صيغة رسالة DuckDB) — لتلميح JOIN عندما يكون العمود في جدول آخر
_MISSING_COL_FROM_RE = re.compile(r'Referenced column "([^"]+)" not found', re.IGNORECASE)

# 🆕 استخراج احتياطي لأزواج title/sql من رد خطة JSON غير صالح
# (اقتباسات مزدوجة غير مهرَّبة داخل SQL) — راجع _parse_story_queries.
_PLAN_ITEM_RE = re.compile(
    r'"title"\s*:\s*"(.*?)"\s*,\s*"sql"\s*:\s*"(.*?)"\s*\}', re.DOTALL
)

# 🆕 خيط خلفية واحد لالتقاط أمثلة RAG بعد نجاح الاستعلامات (التضمين حاجب فلا يُنفَّذ في
# مسار الرد). عامل واحد يكفي: الالتقاط خفيف ومتسلسل، ولا يزاحم مهام knowledge_manager.
_RAG_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rag-capture")


@trace_calls
def _is_effectively_empty(df) -> bool:
    """
    هل نتيجة الاستعلام "فارغة فعلياً"؟ (راجع توثيق الوحدة)
    - 0 صف، أو
    - صف واحد كل قيمه NULL أو صفر رقمي: هذا ما يرجعه استعلام تجميعي
      بلا GROUP BY (SUM/COUNT/AVG...) عندما لا يطابق شرط WHERE أي صف.
    تُستخدم فقط لتقرير هل يُجرَّب Smart Value Resolver؛ والـ Resolver
    نفسه يرفض التصحيح لو كانت كل الشروط تطابق البيانات فعلاً، فالخطأ
    الإيجابي هنا (صفر حقيقي) غير ضار.
    """
    if df is None or len(df) == 0:
        return True
    if len(df) != 1:
        return False
    for value in df.iloc[0].tolist():
        if value is None:
            continue
        try:
            if value != value:          # NaN
                continue
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
                continue
        except Exception:
            pass
        return False
    return True


@trace_calls
def _parse_num_ctx(raw) -> Optional[int]:
    """ollama_num_ctx من إعدادات المشروع: رقم موجب → int، وأي شيء آخر (None/""/نص) → None = تلقائي."""
    if raw is None or raw == "":
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


@trace_calls
def get_engine(
    engine_name: str,
    api_key    : str = "",
    model      : str = "",
    timeout    : int = 30,
    ollama_url : str = OLLAMA_DEFAULT_URL,
    num_ctx    : Optional[int] = None,
) -> Optional[BaseEngine]:
    """
    إرجاع محرك AI بناءً على الاسم.
    "gemini" و"ollama": كلاس مخصص لكل منهما (بروتوكول مختلف).
    أي اسم آخر: يُبحث عنه في OPENAI_COMPATIBLE_ENGINES ويُبنى عبر
    OpenAICompatibleEngine — يشمل هذا "groq" و"openrouter" حالياً،
    وأي محرك يُضاف مستقبلاً للسجل بدون تعديل هذه الدالة.
    يرجع None لو الاسم غير معروف في أي من المسارين.

    num_ctx (🆕): نافذة سياق Ollama من إعداد المشروع ollama_num_ctx؛ None =
    تلقائي (4096، و6144 لنماذج 3b). تُتجاهل للمحركات السحابية.
    """
    name = engine_name.lower().strip()
    if name == "gemini":
        return GeminiEngine(api_key=api_key, model=model, timeout=timeout)
    if name == "ollama":
        return OllamaEngine(base_url=ollama_url, model=model, timeout=timeout, num_ctx=num_ctx)

    entry = get_registry_entry(name)
    if entry:
        return OpenAICompatibleEngine(
            base_url    =entry["base_url"],
            api_key     =api_key,
            model       =model or entry.get("default_model", ""),
            timeout     =timeout,
            display_name=entry.get("display_name", name),
            supports_json_mode=bool(entry.get("json_mode", False)),
        )

    logger.error("Unknown engine: %s", engine_name)
    return None


class AIManager:
    """
    المدير المركزي لعمليات الـ AI.

    الاستخدام:
        ai = AIManager(
            db, engine, temperature=0.1, max_tries=3, retry_delay=10,
            max_total_wait_seconds=0, story_max_total_wait_seconds=0,
            story_timeout=45,
        )
        result = ai.ask("ما إجمالي المبيعات؟", result_type="chart")

    max_total_wait_seconds       : 0/None = بدون حد. خلاف ذلك، ميزانية
                                    زمنية كلية لعملية ask() الواحدة.
    story_max_total_wait_seconds : نفس الفكرة لكن مستقلة لعملية
                                    tell_story() الكاملة (وتُستخدم أيضاً
                                    لعملية answer_question()).
    story_timeout                 : مهلة اتصال (بالثواني) لمرحلة توليد
                                    نص السرد فقط، مستقلة عن "timeout"
                                    الممرَّر للمحرك (المستخدم في SQL)،
                                    وتُستخدم أيضاً لمرحلة كتابة إجابة
                                    answer_question() ولاقتراح الكتابات
                                    البديلة في Smart Value Resolver.
    """

    @trace_calls
    def __init__(
        self,
        db         : ProjectDB,
        engine     : BaseEngine,
        temperature: float = 0.1,
        max_tries  : int   = 3,
        retry_delay: int   = AI_RETRY_DELAY_SECONDS,
        max_total_wait_seconds: Optional[int] = 0,
        story_max_total_wait_seconds: Optional[int] = 0,
        story_timeout: Optional[int] = None,
    ):
        self.db          = db
        self.engine      = engine
        self.temperature = temperature
        self.max_tries   = max(1, max_tries)
        self.retry_delay = max(0, retry_delay)
        self.max_total_wait_seconds = max_total_wait_seconds or None
        self.story_max_total_wait_seconds = story_max_total_wait_seconds or None
        self.story_timeout = story_timeout or STORY_TIMEOUT_SECONDS
        self.qe          = QueryEngine(db)
        # 🆕 آخر ما استرجعه RAG لآخر سؤال (None عند الإيقاف/عدم وجود شيء) — راجع _rag_context
        self.last_rag_trace: Optional[dict] = None

    # ──────────────────────────────────────────────────────────
    #  🆕 وضع Ollama المحلي: مساعدات الحرارة والسقوف والنافذة
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _is_local(self) -> bool:
        """lite = المحرك OllamaEngine (راجع توثيق الوحدة)."""
        return isinstance(self.engine, OllamaEngine)

    @trace_calls
    def _plan_temperature(self) -> float:
        """حرارة SQL/الخطة/تصحيح SQL: محلي → AI_PLAN_TEMPERATURE (إن لم تكن None)، وإلا حرارة المشروع."""
        if self._is_local() and AI_PLAN_TEMPERATURE is not None:
            return AI_PLAN_TEMPERATURE
        return self.temperature

    @trace_calls
    def _answer_temperature(self) -> float:
        """حرارة الإجابة/السرد/الملخص: محلي → min(حرارة المشروع, السقف)، وإلا حرارة المشروع."""
        if self._is_local() and AI_ANSWER_TEMPERATURE_MAX is not None:
            return min(self.temperature, AI_ANSWER_TEMPERATURE_MAX)
        return self.temperature

    @trace_calls
    def _qa_window(self) -> int:
        """عدد الأسئلة الأخيرة في نافذة الذاكرة: محلي → OLLAMA_HISTORY_QUESTIONS، وسحابي → QA_HISTORY_TURNS."""
        return OLLAMA_HISTORY_QUESTIONS if self._is_local() else QA_HISTORY_TURNS

    @trace_calls
    def _sql_send_kwargs(self) -> dict:
        """معاملات send لطلب SQL واحد: سقف الرد لـ Ollama فقط (السحابي بلا تغيير)."""
        return {"max_output_tokens": OLLAMA_NUM_PREDICT_SQL} if self._is_local() else {}
    @trace_calls
    def _answer_send_kwargs(self) -> dict:
        """
        معاملات send للإجابة/السرد: Ollama له سقفه الخاص، والسحابي يرفع السقف
        إلى AI_ANSWER_MAX_OUTPUT_TOKENS كي لا تُقطع الإجابة (نماذج التفكير
        تستهلك جزءاً من السقف الافتراضي 2048 قبل كتابة الرد).
        """
        if self._is_local():
            return {"max_output_tokens": OLLAMA_NUM_PREDICT_ANSWER}
        return {"max_output_tokens": AI_ANSWER_MAX_OUTPUT_TOKENS}

    @trace_calls
    def _qa_max_queries(self) -> int:
        return OLLAMA_QA_MAX_QUERIES if self._is_local() else QA_MAX_QUERIES

    @trace_calls
    def _story_max_queries(self) -> int:
        return OLLAMA_STORY_MAX_QUERIES if self._is_local() else STORY_MAX_QUERIES

    @trace_calls
    def _num_ctx(self) -> Optional[int]:
        return getattr(self.engine, "num_ctx", None)

    @trace_calls
    def _knowledge_profile(self) -> Optional[dict]:
        """معرفة المشروع (مرادفات/أدوار) لاختيار الجداول والأعمدة؛ None لو معطَّلة أو فشلت."""
        try:
            if not self.db.get_settings().get("use_knowledge", True):
                return None
            km = KnowledgeManager(self.db)
            return {"semantic": km.get_semantic(), "profile": km.get_profile()}
        except Exception as e:
            logger.debug("knowledge profile skipped: %s", e)
            return None

    # ──────────────────────────────────────────────────────────
    #  🆕 طبقة RAG الدلالية: الاسترجاع والالتقاط (راجع توثيق الوحدة)
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _rag_on(self) -> bool:
        """
        هل RAG مفعَّل لهذا المشروع؟ يلزم المفتاح العام (rag_index.is_enabled) وإعداد
        المشروع use_rag معاً. الاستيراد كسول وأي خلل = معطَّل.
        """
        try:
            from core import rag_index
            return bool(rag_index.is_enabled() and self.db.get_settings().get("use_rag", False))
        except Exception as e:
            logger.debug("rag unavailable: %s", e)
            return False

    @trace_calls
    def _rag_send_values(self) -> bool:
        """knowledge_send_values_to_ai: لو False لا تُحقن أمثلة فيها قيم ولا تُلتقط."""
        try:
            return bool(self.db.get_settings().get("knowledge_send_values_to_ai", True))
        except Exception:
            return True

    @trace_calls
    def _rag_context(self, question: str, schema: dict, dashboard_id: Optional[str] = None) -> dict:
        """
        استرجاع RAG لسؤال (أعمدة + أمثلة SQL، متحقَّق منها) أو {} عند الإيقاف/عدم وجود شيء/أي خلل
        (يُسجَّل ولا يكسر العملية). المفاتيح:
          column_scores : {table: {column: score}} — لـ select_schema وbuild_context
          columns       : [أسماء الأعمدة بترتيب الاسترجاع بلا تكرار] — لتلميح question_hints
          examples      : [{"question","sql","tables","columns"}] — لـ PromptBuilder
          trace         : ما تعرضه الواجهة وأداة القياس (راجع توثيق الوحدة)
        الاسترجاع يرى بيانات اللوحة عبر table_getter (فلا تظهر قيمة خارج فلتر اللوحة في الأمثلة).
        """
        self.last_rag_trace = None
        try:
            from core import rag_index
            if not self._rag_on():
                return {}
            hits = rag_index.retrieve(
                self.db.db_path, question, ("column", "example"), schema=schema,
                table_getter=lambda alias: self.qe.get_table(alias, dashboard_id),
                send_values=self._rag_send_values(),
            )
            if not hits:
                return {}

            column_scores: dict = {}
            columns: list = []
            examples: list = []
            trace = {"columns": [], "examples": []}
            for h in hits:
                if h.kind == "column":
                    column_scores.setdefault(h.table, {})[h.column] = h.score
                    if h.column not in columns:
                        columns.append(h.column)
                    trace["columns"].append({
                        "ref": f"{h.table}.{h.column}", "score": round(h.score, 3),
                        "ambiguous": bool(h.ambiguous)})
                elif h.kind == "example":
                    p = h.payload
                    examples.append({
                        "question": p.get("question", ""), "sql": p.get("sql", ""),
                        "tables": p.get("tables") or [], "columns": p.get("columns") or {}})
                    trace["examples"].append({
                        "ref": h.ref, "score": round(h.score, 3),
                        "question": p.get("question", ""), "sql": p.get("sql", "")})
            self.last_rag_trace = trace
            return {"column_scores": column_scores, "columns": columns,
                    "examples": examples, "trace": trace}
        except Exception as e:
            logger.warning("RAG context failed — using the lexical path only: %s", e)
            self.last_rag_trace = None
            return {}

    @trace_calls
    def _capture_example(self, question: str, sql: str, df, schema: dict,
                         dashboard_id: Optional[str] = None) -> None:
        """
        التقاط (سؤال → SQL) نجح بنتيجة غير فارغة كمثال RAG مستقبلي، في خيط خلفية مستقل
        (التضمين حاجب). لا يرمي استثناءً أبداً. النتيجة الفارغة فعلياً لا تُلتقط (غالباً
        استعلام خاطئ نجح تنفيذه فقط).
        """
        try:
            if not sql or not self._rag_on() or _is_effectively_empty(df):
                return
            send_values = self._rag_send_values()
            db_path = self.db.db_path
            relations = self.db.get_relations()
            _RAG_EXECUTOR.submit(
                contextvars.copy_context().run, self._capture_job,
                db_path, question, sql, schema, send_values, relations)
        except Exception as e:
            logger.debug("rag capture skipped: %s", e)

    @staticmethod
    def _capture_job(db_path, question: str, sql: str, schema: dict, send_values: bool,
                     relations: Optional[list] = None) -> None:
        """جسم مهمة الالتقاط في الخلفية (يحمّل المضمِّن بحجب عند أول استخدام)."""
        try:
            from core import rag_index
            r = rag_index.add_example(db_path, question, sql, schema, source="live",
                                      send_values=send_values, relations=relations)
            logger.debug("rag capture: %s", r)
        except Exception as e:
            logger.warning("rag capture failed: %s", e)

    @staticmethod
    @trace_calls
    def _filters_unasked_value(question: str, sql: str, schema: dict) -> bool:
        """
        هل يفلتر SQL بقيمة نصية لم ترد في السؤال؟ مع وجود محادثة سابقة يعني ذلك غالباً
        فلتراً موروثاً. تقدير محافظ: عند أي خلل يُعدّ كذلك فلا يُلتقط المثال.
        """
        try:
            from core import rag_index
            refs = rag_index.extract_sql_refs(sql, schema) or {}
            asked = question.casefold()
            return any(
                str(v).strip("% ").casefold() not in asked
                for lit in refs.get("string_literals") or [] for v in lit["values"])
        except Exception as e:
            logger.debug("rag literal inheritance check failed: %s", e)
            return True

    @trace_calls
    def _lite_context(self, question: str, schema: dict, relations: list,
                      dashboard_id: Optional[str] = None, rag: Optional[dict] = None) -> tuple:
        """
        (schema_مقلَّص, علاقات_مقلَّصة, قيم_مؤسَّسة) لمسار lite. فشل أي جزء
        يُسجَّل ويرجع للـ schema الكامل بلا تأريض — لا يكسر العملية.
        rag (اختياري): ناتج _rag_context — أعمدته المسترجَعة دلالياً تتقدم في select_schema.
        """
        try:
            sub = select_schema(
                schema, question, relations, self._knowledge_profile(),
                rag_scores=(rag or {}).get("column_scores"))
            rels = filter_relations(relations, sub)
            grounded = ground_values(
                question,
                lambda alias: self.qe.get_table(alias, dashboard_id),
                list(sub),
                db_path=self.db.db_path,
                scope=dashboard_id or "",
            )
            return sub, rels, grounded
        except Exception as e:
            logger.warning("Lite context failed — using the full schema: %s", e)
            return schema, relations, {}

    @trace_calls
    def _make_builder(self, question: str, schema: dict, relations: list,
                      ai_rules: Optional[str], dashboard_id: Optional[str] = None,
                      rag: Optional[dict] = None) -> PromptBuilder:
        """
        PromptBuilder للمحرك الحالي: عادي للسحابي، وlite مقلَّص ومؤسَّس لـ Ollama.
        rag (اختياري): ناتج _rag_context — أمثلته تدخل قسم EXAMPLES، وأعمدته المسترجَعة
        سطر Likely related columns (lite). بدونه (أو {}) السلوك السابق بالضبط.
        """
        examples = (rag or {}).get("examples") or None
        if not self._is_local():
            return PromptBuilder(schema=schema, relations=relations, ai_rules=ai_rules,
                                 examples=examples)
        sub, rels, grounded = self._lite_context(question, schema, relations, dashboard_id, rag)
        return PromptBuilder(
            schema=sub, relations=rels, ai_rules=ai_rules,
            lite=True, num_ctx=self._num_ctx(), grounded=grounded,
            examples=examples, rag_columns=(rag or {}).get("columns") or None,
        )

    @staticmethod
    @trace_calls
    def _kn_schema(builder: PromptBuilder, schema: dict) -> dict:
        """schema سياق المعرفة لـ SQL/الخطة: المقلَّص في lite (لا جداول لا تلزم)، وإلا الكامل."""
        return builder.schema if builder.lite else schema

    # ──────────────────────────────────────────────────────────
    #  ميزانية الوقت الإجمالية
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _budget_exceeded(self, start_time: float, budget: Optional[int]) -> bool:
        """
        هل تجاوزنا (أو سنتجاوز بعد الانتظار القادم) الميزانية الزمنية
        الكلية لهذه العملية؟ بدون budget (None) دائماً False.
        """
        if not budget:
            return False
        elapsed = time.monotonic() - start_time
        return (elapsed + self.retry_delay) > budget

    @trace_calls
    def _knowledge_context(self, question: str, schema: Optional[dict], mode: str,
                           dashboard_id: Optional[str] = None,
                           rag: Optional[dict] = None) -> Optional[str]:
        """
        سياق معرفة المشروع للـ prompt (None بصمت عند غيابه أو أي فشل).
        rag (اختياري): أعمدته المسترجَعة دلالياً تتقدم في السياق — لمرحلتي sql/plan فقط؛
        وضع "answer" لا يتأثر بـ RAG أبداً (راجع توثيق الوحدة).
        """
        try:
            kwargs = {"mode": mode, "filtered": bool(dashboard_id)}
            if self._is_local():
                kwargs["max_chars"] = OLLAMA_KNOWLEDGE_MAX_CHARS
            if rag and mode in ("sql", "plan") and rag.get("column_scores"):
                kwargs["rag_scores"] = rag["column_scores"]
            return KnowledgeManager(self.db).build_context(question, schema, **kwargs) or None
        except Exception as e:
            logger.debug("knowledge context skipped: %s", e)
            return None

    @trace_calls
    def _send_plan(self, prompt: str) -> dict:
        """
        🆕 إرسال طلب "خطة استعلامات" (JSON): حرارة الخطة، سقف رد (أكبر للسحابي،
        OLLAMA_NUM_PREDICT_PLAN لـ Ollama) + وضع JSON الأصلي للمحرك لو يدعمه.
        المحرك الذي لا يدعم json_mode يتجاهله بصمت.
        """
        return self.engine.send(
            prompt, self._plan_temperature(),
            max_output_tokens=OLLAMA_NUM_PREDICT_PLAN if self._is_local() else AI_PLAN_MAX_OUTPUT_TOKENS,
            json_mode=AI_JSON_MODE_ENABLED,
        )

    # ──────────────────────────────────────────────────────────
    #  الدالة الرئيسية
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def ask(
        self,
        question   : str,
        result_type: Optional[str] = None,
        ai_rules   : Optional[str] = None,
        dashboard_id: Optional[str] = None,
        resolve_values: bool = False,
    ) -> dict:
        """
        إرسال سؤال → SQL → تنفيذ → نتيجة.

        dashboard_id: معرّف لوحة المعلومات (اختياري). عند تمريره يعمل
                 الاستعلام على بيانات اللوحة بعد تطبيق فلاترها (views في
                 core/dashboard_views.py). فلاتر اللوحة لا تُرسَل للذكاء
                 الاصطناعي إطلاقاً ولا تظهر في الـ SQL؛ هو يكتب WHERE فقط
                 لشروط ذكرها المستخدم في سؤال الخلية نفسه.

        resolve_values: 🆕 وضع التفاعل مع Smart Value Resolver. True (صفحة
                 المحادثة): فحص القيم قبل التنفيذ يطبّق التصحيح المؤكد فقط،
                 وتبقى النتيجة الفارغة تمر بالـ Resolver لعرض الاختيار على
                 المستخدم (راجع توثيق الوحدة). False (الافتراضي، لوحات
                 المعلومات): بلا مسار value_resolution، لكن فحص القيم قبل
                 التنفيذ يختار تلقائياً أفضل مرشح بدرجة >= VALUE_AUTOPICK_MIN_SCORE.

        يرجع:
        {
            "ok"         : True/False,
            "sql"        : "SELECT ...",
            "df"         : DataFrame,          ← عند النجاح
            "rows"       : N,
            "tries"      : عدد المحاولات الفعلي,
            "value_fixes"     : [...]  ← (اختياري) قيم صُحّحت تلقائياً (قبل التنفيذ و/أو بعد نتيجة فارغة),
            "value_resolution": {...}  ← (اختياري) اقتراحات تنتظر اختيار المستخدم,
            "rag"        : {...}       ← (اختياري، عند استخدام RAG) ما استُرجع: columns/examples,
            "error"      : "...",              ← عند الفشل
            "error_type" : "auth"|"rate_limit"|"transient"|"other",
        }
        """
        question = question.strip()
        if not question:
            return {"ok": False, "error": "السؤال فارغ", "tries": 0}

        schema    = self._schema(dashboard_id)
        relations = self.db.get_relations()

        if not schema:
            return {
                "ok"   : False,
                "error": "لا توجد جداول محملة في المشروع",
                "tries": 0,
            }

        rag = self._rag_context(question, schema, dashboard_id)
        builder = self._make_builder(question, schema, relations, ai_rules, dashboard_id, rag)
        prompt = builder.build(
            question, result_type,
            knowledge_context=self._knowledge_context(
                question, self._kn_schema(builder, schema), "sql", dashboard_id, rag),
        )
        # نحتفظ بالـ prompt الأساسي؛ كل محاولة تصحيح تبدأ منه ولا تراكم
        # رسائل الأخطاء السابقة داخل سياق يتضخم مع كل محاولة.
        base_prompt = prompt

        last_error = ""
        last_error_type = None
        last_sql   = ""
        attempt    = 0
        start_time = time.monotonic()

        for attempt in range(1, self.max_tries + 1):
            logger.info("AI attempt %d/%d", attempt, self.max_tries)

            send_result = self.engine.send(prompt, self._plan_temperature(), **self._sql_send_kwargs())
            if not send_result["ok"]:
                last_error = send_result["error"]
                last_error_type = send_result.get("error_type")
                logger.warning("Engine send failed (attempt %d): %s", attempt, last_error)

                if last_error_type in _PERMANENT_ERROR_TYPES:
                    logger.error(
                        "Permanent error (%s) — stopping without further retries",
                        last_error_type
                    )
                    break

                if attempt < self.max_tries:
                    if self._budget_exceeded(start_time, self.max_total_wait_seconds):
                        logger.warning(
                            "Total wait budget (%ds) exceeded — stopping retries early",
                            self.max_total_wait_seconds
                        )
                        last_error = (
                            f"{last_error} "
                            f"(تم إيقاف إعادة المحاولة بسبب تجاوز الحد الزمني الإجمالي "
                            f"المحدد: {self.max_total_wait_seconds} ثانية)"
                        )
                        break

                    logger.info(
                        "Waiting %ds before retry due to %s error...",
                        self.retry_delay, last_error_type or "connection"
                    )
                    if self.retry_delay > 0:
                        time.sleep(self.retry_delay)
                    continue
                else:
                    break

            extract_result = self.engine.extract_sql(send_result["text"])
            if not extract_result["ok"]:
                last_error = extract_result["error"]
                last_error_type = None
                logger.warning("SQL extraction failed (attempt %d): %s", attempt, last_error)
                if attempt < self.max_tries:
                    prompt = builder.build_error_retry(
                        original_prompt=base_prompt,
                        failed_sql=send_result.get("text", "")[:(800 if builder.lite else 4000)],
                        error_message=last_error,
                        question=question,
                    )
                continue

            last_sql = extract_result["sql"]
            logger.info("SQL extracted (attempt %d): %s...", attempt, last_sql[:60])
            # النماذج المحلية تغفل السنة مع اسم الشهر؛ لا يُطبق على اللوحات كي لا تثبت السنة في SQL المحفوظ
            if self._is_local() and not dashboard_id: last_sql = ensure_year(last_sql, question)

            # 🆕 فحص القيم النصية قبل التنفيذ (راجع توثيق الوحدة)
            last_sql, pre_fixes = self._prevalidate_values(
                last_sql, dashboard_id, interactive=resolve_values,
            )

            # الفلترة تحدث في طبقة البيانات (views اللوحة) وليس في الـ SQL.
            run_result = self.qe.run(last_sql, dashboard_id=dashboard_id)
            if run_result["ok"]:
                logger.info(
                    "Query succeeded on attempt %d: %d rows",
                    attempt, run_result["rows"]
                )
                executed_sql = run_result.get("sql", last_sql)
                result = {
                    "ok"        : True,
                    "sql"       : executed_sql,
                    "df"        : run_result["df"],
                    "rows"      : run_result["rows"],
                    "tries"     : attempt,
                    "auto_fixes": run_result.get("auto_fixes"),
                }
                if pre_fixes:
                    result["value_fixes"] = list(pre_fixes)
                # 🆕 نجاح التنفيذ بنتيجة فارغة فعلياً (0 صف، أو تجميع كله NULL/صفر
                # — وليس خطأ SQL) → Smart Value Resolver
                if resolve_values and _is_effectively_empty(run_result["df"]):
                    result = self._resolve_zero_rows(result, dashboard_id)
                if rag:
                    result["rag"] = rag["trace"]
                # 🆕 التقاط المثال بعد استقرار النتيجة النهائية (قد يكون SQL صُحّح فعلاً)؛
                # الفارغ فعلياً لا يُلتقط ولا ما ينتظر اختيار المستخدم
                # سؤال المتابعة لا يُفهم خارج محادثته، فلا يصلح مثالاً
                if ("value_resolution" not in result
                        and not depends_on_memory(question, result["sql"])):
                    self._capture_example(question, result["sql"], result["df"], schema, dashboard_id)
                return result

            last_error = run_result["error"]
            last_error_type = None
            logger.warning("SQL execution failed (attempt %d): %s", attempt, last_error)

            if attempt < self.max_tries:
                hint = self._cross_table_hint(last_error, schema)
                prompt = builder.build_error_retry(
                    original_prompt = base_prompt,
                    failed_sql      = last_sql,
                    error_message   = (hint + "\n" + last_error) if hint else last_error,
                    question        = question,
                )

        logger.error("All attempts failed (%d/%d). Last error: %s", attempt, self.max_tries, last_error)
        result = {
            "ok"   : False,
            "sql"  : last_sql,
            "error": last_error,
            "tries": attempt,
        }
        if last_error_type:
            result["error_type"] = last_error_type
        return result

    # ──────────────────────────────────────────────────────────
    #  Smart Value Resolver — التكامل مع ask()
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _resolver_table_loader(self, dashboard_id: Optional[str] = None):
        """
        دالة تحميل الجداول التي يستهلكها ValueResolver: تقرأ الجدول بنفس
        الطريقة التي يراه بها QueryEngine (QueryEngine.get_table: الكاش +
        views اللوحة إن وُجد dashboard_id)، وتقتصر على جداول المشروع الفعلية
        فقط — أي اسم آخر وارد في SQL (عمود، CTE...) يُرجع None دون أي قراءة
        أو لوج خطأ. الـ DataFrame المُعاد مشترك مع الكاش (الـ Resolver يقرأ فقط).
        """
        aliases = {f["table_alias"].lower(): f["table_alias"] for f in self.db.get_files()}

        @trace_calls
        def loader(name: str):
            real = aliases.get(str(name).lower())
            if real is None:
                return None
            return self.qe.get_table(real, dashboard_id)

        return loader

    @trace_calls
    def _suggest_value_variants(self, wanted: str, table: str, column: str, samples: list) -> list:
        """
        اقتراح كتابات بديلة لقيمة (ترجمة/تحويل حروف) عبر استدعاء AI واحد
        قصير بلا إعادة محاولة: الفشل غير مؤثر (يبقى الـ Resolver على
        نتائجه المحلية). يُرسَل فقط النص المطلوب واسم الجدول/العمود وبضع
        قيم نموذجية — راجع core.value_resolver.build_variants_prompt.

        الحرارة: محلي → حرارة الخطة (حتمية)؛ السحابي بلا تغيير: min(حرارة المشروع, 0.2).
        """
        prompt = build_variants_prompt(wanted, table, column, samples)
        temperature = self._plan_temperature() if self._is_local() else min(self.temperature, 0.2)
        r = self.engine.send(prompt, temperature, timeout_override=self.story_timeout)
        if not r["ok"]:
            logger.warning("Value variants request failed: %s", r.get("error"))
            return []
        return parse_variants_response(r["text"])

    @trace_calls
    def _prevalidate_values(
        self, sql: str, dashboard_id: Optional[str] = None, interactive: bool = False,
    ) -> tuple:
        """
        🆕 فحص القيم النصية في SQL قبل تنفيذه (كل المحركات؛ يُعطَّل بـ
        config.SQL_PREVALIDATE_VALUES). يستدعي ValueResolver بلا AI
        (variant_provider=None) — وهو لا يقترح إلا لشرط نصي على عمود
        تصنيفي لا تطابق قيمته أي صف في عمودها (راجع core/value_resolver).

        - auto_fixed → يرجع SQL المصحَّح.
        - needs_choice/not_found:
            • interactive → لا تغيير (يُترك مسار value_resolution بعد النتيجة).
            • غير تفاعلي → لكل عنصر أفضل مرشح بدرجة >= VALUE_AUTOPICK_MIN_SCORE
              (أو المختار تلقائياً أصلاً) يُطبَّق عبر ValueResolver.apply_choices
              على العناصر المحسومة فقط؛ والبقية تُترك.
        لا يرمي استثناءً أبداً: أي خلل يُسجَّل ويُرجَع الـ SQL كما هو.

        يرجع (sql, fixes) — fixes: [{"table","column","from","to"}].
        """
        if not SQL_PREVALIDATE_VALUES or not sql:
            return sql, []
        try:
            resolver = ValueResolver(self._resolver_table_loader(dashboard_id), None)
            res = resolver.resolve(sql)
            status = res["status"]

            if status == "auto_fixed":
                logger.info("Values pre-validated (auto-fixed): %s", res["fixes"])
                return res["sql"], list(res["fixes"])
            if interactive or status not in ("needs_choice", "not_found"):
                return sql, []

            decided, choices = [], {}
            for item in res["items"]:
                value = item.get("chosen")
                cands = item.get("candidates") or []
                if not value and cands and cands[0]["score"] >= VALUE_AUTOPICK_MIN_SCORE:
                    value = cands[0]["value"]
                if value:
                    decided.append(item)
                    choices[item["id"]] = value
            if not decided:
                return sql, []

            applied = ValueResolver.apply_choices(sql, decided, choices)
            if not applied["ok"]:
                logger.warning("Values pre-validation apply failed: %s", applied["error"])
                return sql, []
            logger.info("Values pre-validated (auto-picked): %s", applied["fixes"])
            return applied["sql"], list(applied["fixes"])
        except Exception as e:
            logger.warning("Values pre-validation failed (ignored): %s", e)
            return sql, []

    @trace_calls
    def _resolve_zero_rows(self, result: dict, dashboard_id: Optional[str] = None) -> dict:
        """
        معالجة نتيجة ناجحة فارغة فعلياً عبر ValueResolver (راجع توثيق الوحدة).
        لا ترمي استثناءً أبداً: أي خلل يُسجَّل وتُرجع النتيجة الأصلية كما هي.
        """
        try:
            resolver = ValueResolver(
                self._resolver_table_loader(dashboard_id), self._suggest_value_variants,
            )
            res = resolver.resolve(result["sql"])
            status = res["status"]

            if status == "auto_fixed":
                rerun = self.qe.run(res["sql"], dashboard_id=dashboard_id)
                if rerun["ok"]:
                    logger.info("Value auto-fixed: %s", res["fixes"])
                    result.update({
                        "sql": rerun.get("sql", res["sql"]),
                        "df": rerun["df"],
                        "rows": rerun["rows"],
                        "value_fixes": list(result.get("value_fixes") or []) + list(res["fixes"]),
                    })
                else:
                    logger.warning("Re-run after value auto-fix failed: %s", rerun["error"])
            elif status in ("needs_choice", "not_found"):
                result["value_resolution"] = {
                    "status": status,
                    "items": res["items"],
                    "sql": result["sql"],
                    "message": res.get("message", ""),
                }
        except Exception as e:
            logger.warning("Smart Value Resolver failed (ignored): %s", e)
        return result

    @staticmethod
    @trace_calls
    def _format_value_hint(items: list) -> str:
        """
        🆕 صياغة تلميح نصي (للـ AI فقط) من عناصر ValueResolver غير المحسومة:
        لكل شرط لم يطابق البيانات تُذكر القيمة المكتوبة وأقرب القيم الموجودة
        فعلاً في العمود. يُستخدم في قسم NOTES بمرحلة كتابة الإجابة.
        """
        lines = []
        for it in items:
            cands = [c["value"] for c in (it.get("candidates") or [])[:_HINT_MAX_CANDIDATES]]
            if cands:
                lines.append(
                    f"الشرط «{it['wanted']}» على العمود {it['column']} لم يطابق أي صف حرفياً؛ "
                    f"أقرب قيم موجودة فعلاً في العمود: " + "، ".join(f"«{c}»" for c in cands)
                )
            else:
                lines.append(
                    f"الشرط «{it['wanted']}» على العمود {it['column']} لم يطابق أي صف "
                    f"ولا توجد قيمة قريبة منه في العمود"
                )
        return "؛ ".join(lines)

    @trace_calls
    def _resolve_planned_zero_rows(self, out: dict, sql: str, dashboard_id: Optional[str] = None) -> dict:
        """
        🆕 معالجة استعلام فرعي (من خطة QA/Story) نتيجته فارغة فعلياً عبر
        ValueResolver. على عكس ask() لا يوجد مستخدم ليختار وسط خطة
        متعددة الاستعلامات، لذا:
          - تصحيح مؤكد → إعادة تنفيذ الـ SQL المصحَّح واستبدال النتيجة
            وإضافة "value_fixes" (تُدمج مع تصحيحات ما قبل التنفيذ).
          - غير ذلك → لا استبدال؛ تُضاف "value_hint" نصية بأقرب القيم
            الموجودة لتصل إلى مرحلة كتابة الإجابة.
        لا ترمي استثناءً أبداً: أي خلل يُسجَّل وتُرجع النتيجة كما هي.
        """
        try:
            resolver = ValueResolver(
                self._resolver_table_loader(dashboard_id), self._suggest_value_variants,
            )
            res = resolver.resolve(sql)
            status = res["status"]

            if status == "auto_fixed":
                rerun = self.qe.run(res["sql"], dashboard_id=dashboard_id)
                if rerun["ok"]:
                    logger.info("Planned query value auto-fixed: %s", res["fixes"])
                    out.update({
                        "sql": rerun.get("sql", res["sql"]),
                        "df": rerun["df"],
                        "rows": rerun["rows"],
                        "value_fixes": list(out.get("value_fixes") or []) + list(res["fixes"]),
                    })
                else:
                    logger.warning("Re-run after planned value auto-fix failed: %s", rerun["error"])
            elif status in ("needs_choice", "not_found") and res.get("items"):
                hint = self._format_value_hint(res["items"])
                if hint:
                    out["value_hint"] = hint
        except Exception as e:
            logger.warning("Planned query value resolver failed (ignored): %s", e)
        return out

    @trace_calls
    def apply_value_choices(
        self, sql: str, items: list, choices: dict, dashboard_id: Optional[str] = None,
    ) -> dict:
        """
        تنفيذ SQL الأصلي بعد تطبيق اختيارات المستخدم لقيم الشروط
        (ValueResolver.apply_choices — يغيّر مواضع الـ literals المقصودة
        فقط، فتبقى بقية الشروط كما هي). لا يستدعي AI لتوليد SQL ولا
        يعيد تنفيذ أي استعلام غير الاستعلام المعدَّل نفسه.

        يرجع نفس شكل ask() الناجح: {"ok", "sql", "df", "rows", "value_fixes"}
        أو {"ok": False, "error": ...}.
        """
        applied = ValueResolver.apply_choices(sql, items, choices)
        if not applied["ok"]:
            return {"ok": False, "error": applied["error"]}

        run_result = self.qe.run(applied["sql"], dashboard_id=dashboard_id)
        if not run_result["ok"]:
            return {"ok": False, "sql": applied["sql"], "error": run_result["error"]}

        logger.info("Value choices applied: %s", applied["fixes"])
        return {
            "ok": True,
            "sql": run_result.get("sql", applied["sql"]),
            "df": run_result["df"],
            "rows": run_result["rows"],
            "auto_fixes": run_result.get("auto_fixes"),
            "value_fixes": applied["fixes"],
        }

    # ──────────────────────────────────────────────────────────
    #  السرد القصصي (Story Telling)
    # ──────────────────────────────────────────────────────────
    @trace_calls
    @fix_story_result
    def tell_story(
        self,
        question: str,
        ai_rules: Optional[str] = None,
        dashboard_id: Optional[str] = None,
        base_queries: Optional[list] = None,
    ) -> dict:
        """
        سؤال → خطة استعلامات SQL (عبر AI أو مُعادة استخدام base_queries
        المحفوظة مسبقاً) → تنفيذها كلها → تحليل نصي واحد بالعربية يربط
        بين نتائجها مجتمعة.

        base_queries: قائمة [{"title": "...", "sql": "..."}] محفوظة
        مسبقاً (base_sql لخلية لوحة معلومات من نوع story). لو مُمرَّرة،
        تُتخطّى مرحلة توليد الخطة عبر AI بالكامل — فقط تُنفَّذ الاستعلامات
        مع الفلاتر الحالية، ثم يُطلب من AI كتابة السرد فقط. هذا يجعل
        تحديث خلية Story في لوحة معلومات (بعد أول مرة) أسرع بكثير: AI
        call واحد فقط (السرد) بدل اثنين (خطة + سرد).

        عند تعديل نص السؤال لخلية لوحة معلومات، core.project_db.
        ProjectDB.save_dashboard_cell يُفرغ base_sql تلقائياً (نفس آلية
        بقية الأنواع) — فتُعاد توليد خطة استعلامات جديدة تلقائياً في
        أول تحديث تالٍ، دون أي تعديل إضافي مطلوب هنا.

        🆕 الاستعلامات التي ترجع نتيجة فارغة فعلياً بسبب قيمة نصية لا تطابق
        البيانات تُصحَّح تلقائياً عند التأكد (راجع _run_planned_query)؛
        ما صُحِّح يُعاد في "value_fixes".

        يرجع:
        {
            "ok"      : True/False,
            "queries" : [
                {"title": "...", "sql": "...", "ok": True, "df": DataFrame, "rows": N}
                أو
                {"title": "...", "sql": "...", "ok": False, "error": "..."},
                ...
            ],
            "story"   : "النص التحليلي بالعربية",   ← عند النجاح
            "sql"     : نص تجميعي لكل الاستعلامات الناجحة (للعرض فقط),
            "df"      : DataFrame أول استعلام ناجح (توافق خلفي مع بقية الكود),
            "rows"    : مجموع صفوف الاستعلامات الناجحة,
            "tries"   : عدد محاولات آخر مرحلة AI استُدعيت,
            "value_fixes": [...]  ← (اختياري) قيم صُحّحت تلقائياً,
            "base_queries_json": (فقط لو تم توليد خطة جديدة الآن) — نص
                JSON جاهز للحفظ كـ base_sql لهذه الخلية،
            "error"   : "..."  ← عند الفشل (أي مرحلة)
        }
        """
        story_start = time.monotonic()
        question = question.strip()
        if not question:
            return {"ok": False, "error": "السؤال فارغ", "tries": 0}

        schema = self._schema(dashboard_id)
        if not schema:
            return {"ok": False, "error": "لا توجد جداول محملة في المشروع", "tries": 0}

        generated_plan = False
        tries = 0
        queries_plan = base_queries
        relations = self.db.get_relations()
        # الـ builder يُبنى مرة واحدة: للخطة (لو وُلِّدت الآن) ولتصحيح SQL الفاشل
        builder = None

        # ── المرحلة ١: خطة الاستعلامات (تُتخطّى لو base_queries مُمرَّرة) ──
        if not queries_plan:
            generated_plan = True
            rag = self._rag_context(question, schema, dashboard_id)
            builder = self._make_builder(question, schema, relations, ai_rules, dashboard_id, rag)
            prompt = builder.build_story_plan(
                question,
                knowledge_context=self._knowledge_context(
                    question, self._kn_schema(builder, schema), "sql", dashboard_id, rag),
            )

            last_error = ""
            last_error_type = None

            for attempt in range(1, self.max_tries + 1):
                tries = attempt
                send_result = self._send_plan(prompt)

                if not send_result["ok"]:
                    last_error = send_result["error"]
                    last_error_type = send_result.get("error_type")
                    logger.warning("Story plan send failed (attempt %d): %s", attempt, last_error)

                    if last_error_type in _PERMANENT_ERROR_TYPES:
                        break
                    if attempt < self.max_tries:
                        if self._budget_exceeded(story_start, self.story_max_total_wait_seconds):
                            break
                        if self.retry_delay > 0:
                            time.sleep(self.retry_delay)
                        continue
                    break

                parsed = self._parse_story_queries(
                    send_result["text"], max_queries=self._story_max_queries(),
                )
                if not parsed["ok"]:
                    last_error = parsed["error"]
                    last_error_type = None
                    logger.warning(
                        "Story plan parse failed (attempt %d): %s | raw=%s",
                        attempt, last_error, send_result["text"][:300],
                    )
                    if attempt < self.max_tries:
                        prompt = builder.build_error_retry(
                            original_prompt=prompt,
                            failed_sql=send_result["text"][:800],
                            error_message=last_error,
                            question=question,
                            kind="plan",
                        )
                        continue
                    break

                queries_plan = parsed["queries"]
                break

            if not queries_plan:
                return {
                    "ok": False,
                    "error": last_error or "تعذر توليد خطة استعلامات السرد",
                    "tries": tries,
                    "error_type": last_error_type,
                }

        # ── المرحلة ٢: تنفيذ كل استعلام في الخطة ──
        executed = []
        ok_count = 0
        all_value_fixes = []
        # 🆕 تصحيح موحّد للاستعلامات الفاشلة (راجع _run_planned_query). تصحيح AI
        # فقط لخطة وُلِّدت الآن، لا لـ base_sql محفوظ لخلية لوحة.
        fix_builder = builder or PromptBuilder(
            schema=schema, relations=relations, ai_rules=ai_rules,
        )
        for q in queries_plan:
            sql = str(q.get("sql", "")).strip()
            title = str(q.get("title") or "بيانات").strip()
            if not sql:
                continue
            run_result = self._run_planned_query(
                sql, title, question, fix_builder, schema,
                dashboard_id=dashboard_id, allow_ai_fix=generated_plan,
                start_time=story_start, budget=self.story_max_total_wait_seconds,
                resolve_values=True,
            )
            if run_result["ok"]:
                ok_count += 1
                all_value_fixes.extend(run_result.get("value_fixes") or [])
                executed.append({
                    "title": title, "sql": run_result.get("sql", sql),
                    "ok": True, "df": run_result["df"], "rows": run_result["rows"],
                })
            else:
                executed.append({
                    "title": title, "sql": run_result.get("sql", sql),
                    "ok": False, "error": run_result["error"],
                })

        total = len(executed)
        if total == 0:
            return {"ok": False, "error": "لم يُرجع الذكاء الاصطناعي أي استعلامات صالحة", "tries": tries}

        fail_count = total - ok_count
        # 🆕 فشل العملية بالكامل لو فشل أكثر من نصف الاستعلامات الفعلية
        if fail_count > ok_count:
            errors_text = "؛ ".join(
                f"{e['title']}: {e.get('error', '')}" for e in executed if not e["ok"]
            )
            return {
                "ok": False,
                "error": f"فشل أكثر من نصف الاستعلامات ({fail_count}/{total}): {errors_text}",
                "tries": tries,
                "queries": executed,
            }

        successful = [e for e in executed if e["ok"]]

        # ── المرحلة ٣: السرد النصي المبني على كل نتائج الاستعلامات الناجحة ──
        story_builder = PromptBuilder(
            schema={}, relations=[], ai_rules=ai_rules,
            lite=self._is_local(), num_ctx=self._num_ctx(),
        )
        story_prompt = story_builder.build_story_multi(
            question,
            [{"title": e["title"], "df": e["df"]} for e in successful],
            max_rows=STORY_SAMPLE_ROWS_IN_PROMPT,
            knowledge_context=self._knowledge_context(question, schema, "answer", dashboard_id),
        )

        send_result = None
        for attempt in range(1, self.max_tries + 1):
            tries = attempt
            send_result = self.engine.send(
                story_prompt, self._answer_temperature(), timeout_override=self.story_timeout,
                **self._answer_send_kwargs(),
            )
            if send_result["ok"]:
                break

            error_type = send_result.get("error_type")
            logger.warning(
                "Story narration send failed (attempt %d/%d): %s",
                attempt, self.max_tries, send_result["error"],
            )
            if error_type in _PERMANENT_ERROR_TYPES:
                break
            if attempt < self.max_tries:
                if self._budget_exceeded(story_start, self.story_max_total_wait_seconds):
                    break
                if self.retry_delay > 0:
                    time.sleep(self.retry_delay)

        if not send_result or not send_result["ok"]:
            return {
                "ok": False,
                "error": f"فشل توليد التحليل النصي: {(send_result or {}).get('error', 'unknown')}",
                "tries": tries,
                "queries": executed,
                "error_type": (send_result or {}).get("error_type"),
            }

        story_text = self.engine.clean_response(send_result["text"]).strip()
        if not story_text:
            return {"ok": False, "error": "رد AI فارغ عند توليد التحليل النصي", "tries": tries, "queries": executed}

        result = {
            "ok": True,
            "tries": tries,
            "queries": executed,
            "story": story_text,
            "rows": sum(e["rows"] for e in successful),
            "sql": "\n\n".join(f"-- {e['title']}\n{e['sql']}" for e in successful),
            "df": successful[0]["df"],
        }
        if all_value_fixes:
            result["value_fixes"] = all_value_fixes
        if generated_plan:
            result["base_queries_json"] = json.dumps(
                [{"title": q.get("title") or "بيانات", "sql": str(q.get("sql", "")).strip()}
                 for q in queries_plan if str(q.get("sql", "")).strip()],
                ensure_ascii=False,
            )
            if rag:
                result["rag"] = rag["trace"]
        return result

    # ──────────────────────────────────────────────────────────
    #  schema بعد تطبيق فلاتر لوحة المعلومات (إن وُجدت)
    # ──────────────────────────────────────────────────────────
    @trace_calls
    def _schema(self, dashboard_id: Optional[str] = None) -> dict:
        """
        schema المشروع (الأعمدة والأنواع) مع عينة صفوف مأخوذة من بيانات
        اللوحة بعد فلاترها — حتى لا يرى الذكاء الاصطناعي أي صف خارج
        الفلتر. بدون dashboard_id: مطابق تماماً لـ db.get_schema().
        """
        return DashboardViews(self.db).get_schema(dashboard_id)

    # ──────────────────────────────────────────────────────────
    #  🆕 تنفيذ استعلام خطة (Story / Q&A) مع تصحيح — دالة موحّدة
    # ──────────────────────────────────────────────────────────

    @staticmethod
    @trace_calls
    def _norm_col(name) -> str:
        """توحيد اسم عمود للمقارنة: حروف صغيرة + توحيد الإملاء العربي (ه/ة، أ/ا...)."""
        return str(name).strip().lower().translate(_AR_NORMALIZE)

    @trace_calls
    def _try_schema_column_fix(self, sql: str, error_msg: str, schema: dict) -> Optional[str]:
        """
        تصحيح تلقائي (بدون AI) لاسم عمود غير موجود، بمطابقته مع أعمدة
        الـ Schema الفعلية (الكاملة، لا المقلَّصة). يغطي رسائل DuckDB التي لا
        تحمل Candidate bindings (مثل: Table "t1" does not have a column named
        "الحالة") فلا يلتقطها تصحيح QueryEngine.

        🆕 نفس قواعد الثقة في core/query_engine._try_auto_fix_column:
          ١) أفضل مرشح بنسبة SequenceMatcher (بعد توحيد الإملاء العربي) بحد
             أدنى _SCHEMA_FIX_MIN_RATIO (0.8)؛ تعادل أعلى مرشحين → لا تصحيح.
          ٢) لا مرشح بنسبة كافية: الاحتواء (طول كل اسم ≥ 3) يُقبل فقط إن طابق
             عموداً واحداً بلا منافس.
        الاستبدال على أجزاء كود الـ SQL فقط — النصوص الحرفية '...' لا تُمس.
        يرجع SQL مُصحَّحاً أو None.
        """
        match = _MISSING_COL_NAMED_RE.search(error_msg or "")
        if not match:
            return None
        wrong = match.group(1).strip()

        all_cols = {c for info in schema.values() for c in info.get("columns", {})}
        if not wrong or wrong in all_cols:
            return None

        wrong_norm = self._norm_col(wrong)
        scored = [
            (SequenceMatcher(None, wrong_norm, self._norm_col(c)).ratio(), c)
            for c in sorted(all_cols)
        ]
        strong = sorted((s for s in scored if s[0] >= _SCHEMA_FIX_MIN_RATIO), key=lambda s: -s[0])
        if strong:
            if len(strong) > 1 and abs(strong[0][0] - strong[1][0]) < _SCHEMA_FIX_TIE_EPS:
                logger.info(
                    "Schema column auto-fix skipped for '%s': tie between '%s' and '%s'",
                    wrong, strong[0][1], strong[1][1],
                )
                return None
            best = strong[0][1]
        else:
            contained = [
                c for _, c in scored
                if min(len(wrong_norm), len(self._norm_col(c))) >= _SCHEMA_FIX_CONTAIN_MIN_LEN
                and (wrong_norm in self._norm_col(c) or self._norm_col(c) in wrong_norm)
            ]
            if len(contained) != 1:
                return None
            best = contained[0]

        # مرور واحد (alternation) على أجزاء الكود الزوجية فقط — الفردية نصوص حرفية '...'
        pattern = re.compile(
            r'"' + re.escape(wrong) + r'"'
            r'|(?<!["\w])' + re.escape(wrong) + r'(?!["\w])'
        )
        replacement = '"' + best.replace('"', '""') + '"'
        parts = _STRING_LITERAL_SPLIT.split(sql)
        changed = False
        for i in range(0, len(parts), 2):
            new_seg, count = pattern.subn(lambda _m: replacement, parts[i])
            if count:
                parts[i] = new_seg
                changed = True
        if not changed:
            return None

        logger.info("Schema column auto-fix: '%s' -> '%s'", wrong, best)
        return "".join(parts)

    @trace_calls
    def _cross_table_hint(self, error_msg: str, schema: dict) -> str:
        """
        🆕 تلميح حتمي (بلا AI): لو العمود المفقود غير موجود في الجداول المستخدمة
        لكنه موجود في جدول آخر من المشروع، نُخبر النموذج باسم الجدول وشروط الربط
        (JOIN) من العلاقات المسجَّلة. يُوضع التلميح في بداية رسالة الخطأ كي لا
        يُقتطع في prompt إعادة المحاولة القصير (lite).
        يرجع "" لو لا ينطبق.
        """
        m = _MISSING_COL_FROM_RE.search(error_msg or "")
        if not m:
            return ""
        wrong = m.group(1).strip()
        owners = [t for t, info in (schema or {}).items() if wrong in (info.get("columns") or {})]
        if not owners:
            return ""
        owner = owners[0]
        try:
            rels = [r for r in self.db.get_relations() if owner in (r["from_table"], r["to_table"])]
        except Exception:
            rels = []
        join = " ; ".join(
            f'{r["from_table"]}."{r["from_col"]}" = {r["to_table"]}."{r["to_col"]}"' for r in rels
        )
        return (
            f'HINT: column "{wrong}" does NOT exist in the tables used so far; it exists in table {owner}. '
            f"Add JOIN {owner} ON " + (join or "<matching key columns>") +
            ". Qualify every column as table.\"column\"."
        )

    @trace_calls
    def _run_planned_query(
        self,
        sql          : str,
        title        : str,
        question     : str,
        builder      : PromptBuilder,
        schema       : dict,
        dashboard_id : Optional[str] = None,
        allow_ai_fix : bool = True,
        start_time   : Optional[float] = None,
        budget       : Optional[int] = None,
        temperature  : Optional[float] = None,
        resolve_values: bool = False,
    ) -> dict:
        """
        تنفيذ استعلام واحد من خطة (Story/Q&A) مع نفس مستويات التصحيح
        المستخدمة في ask():
          ٠) 🆕 _prevalidate_values (غير تفاعلي): تصحيح القيم النصية قبل
             التنفيذ — لكل SQL يُنفَّذ هنا، بما فيه SQL المُعاد من AI.
          ١) QueryEngine.run (يوحّد اقتباس المعرّفات ويصحّح أسماء الأعمدة
             تلقائياً من Candidate bindings).
          ٢) _try_schema_column_fix: تصحيح من الـ Schema (حتى
             _MAX_SCHEMA_FIX_STEPS مرات) — مجاني، لا يستهلك محاولة.
          ٣) لو بقي الخطأ وallow_ai_fix: يُعاد الـ SQL الخاطئ مع رسالة الخطأ
             للـ AI (lite: prompt قصير عبر builder.build_error_retry مع
             question؛ السحابي: builder.build + build_error_retry كما كان)،
             ثم يُنفَّذ الناتج. العدد الكلي للتنفيذات = self.max_tries (مثل ask()).
          ٤) 🆕 resolve_values: لو نجح التنفيذ وكانت النتيجة فارغة فعلياً
             (_is_effectively_empty: 0 صف أو تجميع كله NULL/صفر) تُعالَج
             القيم النصية غير المطابقة عبر _resolve_planned_zero_rows
             (تصحيح مؤكد أو value_hint). افتراضياً False (طبقتا المعرفة
             ب وج لا تحتاجانه).

        schema: الـ Schema الكامل (لتصحيح أسماء الأعمدة) حتى في lite.

        يرجع: {"ok", "sql", "df", "rows", "ai_fixes"} عند النجاح
        (+ "value_fixes"/"value_hint" اختيارياً)، أو
        {"ok": False, "sql": آخر SQL جُرِّب, "error", "ai_fixes"}.
        """
        start_time = start_time or time.monotonic()
        current = sql
        executed_sql = None
        run = {"ok": False, "error": ""}
        base_prompt = None
        ai_fixes = 0
        value_fixes: list = []

        for attempt in range(1, self.max_tries + 1):
            if current != executed_sql:
                if self._is_local(): current = ensure_year(current, question)
                current, pre_fixes = self._prevalidate_values(current, dashboard_id, interactive=False)
                value_fixes.extend(pre_fixes)
                run = self.qe.run(current, dashboard_id=dashboard_id)
                for _ in range(_MAX_SCHEMA_FIX_STEPS):
                    if run["ok"]:
                        break
                    fixed = self._try_schema_column_fix(current, run["error"], schema)
                    if not fixed:
                        break
                    current = fixed
                    run = self.qe.run(current, dashboard_id=dashboard_id)
                executed_sql = current

            if run["ok"]:
                out = {
                    "ok": True, "sql": run.get("sql", current),
                    "df": run["df"], "rows": run["rows"], "ai_fixes": ai_fixes,
                }
                if value_fixes:
                    out["value_fixes"] = list(value_fixes)
                if resolve_values and _is_effectively_empty(run["df"]):
                    out = self._resolve_planned_zero_rows(out, out["sql"], dashboard_id)
                return out

            logger.warning(
                "Planned query '%s' failed (attempt %d/%d): %s",
                title, attempt, self.max_tries, run["error"],
            )
            if not allow_ai_fix or attempt >= self.max_tries:
                break
            if self._budget_exceeded(start_time, budget):
                logger.warning("Total wait budget exceeded — skipping AI fix for '%s'", title)
                break

            question_now = f"{question}\n(الاستعلام المطلوب الآن: {title})"
            hint = self._cross_table_hint(run["error"], schema)
            err_for_ai = (hint + "\n" + run["error"]) if hint else run["error"]
            if builder.lite:
                retry_prompt = builder.build_error_retry(
                    original_prompt="", failed_sql=current,
                    error_message=err_for_ai, question=question_now,
                )
            else:
                if base_prompt is None:
                    base_prompt = builder.build(question_now)
                retry_prompt = builder.build_error_retry(
                    original_prompt=base_prompt, failed_sql=current, error_message=err_for_ai,
                )

            send_result = self.engine.send(
                retry_prompt,
                temperature if temperature is not None else self._plan_temperature(),
                **self._sql_send_kwargs(),
            )
            if not send_result["ok"]:
                logger.warning("AI fix send failed for '%s': %s", title, send_result["error"])
                if send_result.get("error_type") in _PERMANENT_ERROR_TYPES:
                    break
                if self.retry_delay > 0:
                    time.sleep(self.retry_delay)
                continue

            extracted = self.engine.extract_sql(send_result["text"])
            if not extracted["ok"]:
                logger.warning("AI fix SQL extraction failed for '%s': %s", title, extracted["error"])
                continue

            current = extracted["sql"]
            ai_fixes += 1
            logger.info("AI fix %d for planned query '%s': %s...", ai_fixes, title, current[:60])

        return {"ok": False, "sql": current, "error": run["error"], "ai_fixes": ai_fixes}


    @trace_calls
    def _parse_story_queries(self, text: str, max_queries: int = STORY_MAX_QUERIES) -> dict:
        """
        تحليل رد AI (خطة الاستعلامات) كـ JSON، مع تقييد العدد بـ max_queries.
        الافتراضي STORY_MAX_QUERIES (سلوك Story Telling القديم بالضبط)؛
        answer_question تمرّر QA_MAX_QUERIES (أو OLLAMA_QA_MAX_QUERIES لـ Ollama).

        🆕 تحليل متسامح بثلاث مراحل (راجع توثيق الوحدة):
          ١) json.loads على أول '{' حتى آخر '}'.
          ٢) engine.repair_truncated_json للرد المقطوع.
          ٣) regex لأزواج title/sql عندما تكون الاقتباسات المزدوجة داخل
             SQL غير مهرَّبة (JSON غير صالح).

        🆕 حذف الاستعلامات المكررة: نفس الـ SQL بعد توحيد المسافات وحالة
        الأحرف يُحتفظ به مرة واحدة فقط (النماذج الصغيرة تكرر أحياناً نفس
        الاستعلام في الخطة)، ثم يُقتطع العدد عند max_queries.
        """
        text = self.engine.clean_response(text)
        queries = None

        # ١) JSON سليم
        try:
            data = json.loads(text[text.index("{"):text.rindex("}") + 1])
            queries = data.get("queries") if isinstance(data, dict) else None
        except Exception:
            # ٢) JSON مقطوع
            try:
                repaired = self.engine.repair_truncated_json(text)
                if repaired:
                    queries = json.loads(repaired).get("queries")
            except Exception:
                queries = None

        # ٣) اقتباسات غير مهرَّبة داخل SQL
        if not isinstance(queries, list) or not queries:
            found = _PLAN_ITEM_RE.findall(text)
            if found:
                logger.warning("Plan JSON invalid — recovered %d query(ies) via regex", len(found))
                queries = [
                    {
                        "title": t.strip(),
                        "sql": s.replace('\\"', '"').replace("\\n", "\n").strip(),
                    }
                    for t, s in found
                ]

        if not isinstance(queries, list) or not queries:
            return {"ok": False, "error": "تعذر تحليل خطة الاستعلامات (JSON غير صالح)"}

        cleaned = []
        seen_sql = set()
        for q in queries:
            if not isinstance(q, dict):
                continue
            sql = str(q.get("sql", "")).strip()
            title = str(q.get("title", "")).strip() or "بيانات"
            if not sql:
                continue
            fingerprint = " ".join(sql.split()).lower()
            if fingerprint in seen_sql:
                logger.info("Duplicate planned query dropped: %s", title)
                continue
            seen_sql.add(fingerprint)
            cleaned.append({"title": title, "sql": sql})
            if len(cleaned) >= max_queries:
                break

        if not cleaned:
            return {"ok": False, "error": "لا يوجد استعلام SQL صالح ضمن الخطة"}

        return {"ok": True, "queries": cleaned}

    # ──────────────────────────────────────────────────────────
    #  🆕 سؤال وجواب (Q&A / رؤى)
    # ──────────────────────────────────────────────────────────
    @trace_calls
    def answer_question(
        self,
        question     : str,
        ai_rules     : Optional[str] = None,
        answer_length: str = "short",
        history      : Optional[list] = None,
        summary      : Optional[str] = None,
    ) -> dict:
        """
        سؤال حر عن البيانات → خطة استعلامات (بحث/فلترة/تجميع) → تنفيذها
        كلها → إجابة مباشرة + رؤى + رأي AI (Markdown).

        الفلاتر يحددها المستخدم داخل نص السؤال نفسه (يترجمها AI إلى
        WHERE) — لا Slicers هنا. لا سقف لعدد صفوف نتائج الاستعلامات
        المُرسَلة لـ AI (تظهر كاملة)؛ الـ prompt يطلب التجميع عند
        الحاجة (راجع PromptBuilder._qa_plan_rules).

        answer_length: "short" | "long" (راجع config.QA_ANSWER_LENGTHS).
        history: [{"question": "...", "answer": "..."}] — يُقتطع هنا
                 إلى آخر _qa_window() عنصر فقط (QA_HISTORY_TURNS للسحابي،
                 OLLAMA_HISTORY_QUESTIONS لـ Ollama)؛ 0 = بدون ذاكرة.
        summary: 🆕 ملخص تراكمي (نص) لكل المحادثة السابقة — يُمرَّر لمرحلتي
                 الخطة والإجابة ليحفظ ما سبق نافذة الأسئلة الأخيرة. داخلي
                 بالكامل (لا يُعرض للمستخدم).

        سياسة الفشل: تفشل العملية فقط لو لم ينجح أي استعلام؛ لو نجح
        بعضها، تُكتب الإجابة من الناجح فقط ويُبلَّغ AI بالفاشل (قسم
        FAILED QUERIES) ليذكره كقيد بدل بناء أرقام عليه.

        🆕 الاستعلامات التي رجعت فارغة فعلياً (0 صف، أو تجميع NULL) بسبب
        قيمة نصية لا تطابق البيانات (مثل «جيك» مقابل JAKE) تمر بالـ Value
        Resolver: التصحيح المؤكد يُطبَّق ويُعاد في "value_fixes"، وغير
        المؤكد يصل كتلميح لقسم NOTES في مرحلة الإجابة.

        يرجع (نفس شكل tell_story مع "answer" بدل "story"):
        {
            "ok", "tries", "queries": [...], "answer": "Markdown",
            "answer_length", "rows", "sql", "df",
            "value_fixes" ← (اختياري),
            "rag" ← (اختياري، عند استخدام RAG في مرحلة الخطة),
            "error"/"error_type" ← عند الفشل
        }
        """
        qa_start = time.monotonic()
        question = question.strip()
        if not question:
            return {"ok": False, "error": "السؤال فارغ", "tries": 0}

        schema = self.db.get_schema()
        if not schema:
            return {"ok": False, "error": "لا توجد جداول محملة في المشروع", "tries": 0}

        window = self._qa_window()
        history_turns = list(history)[-window:] if (window > 0 and history) else []

        relations = self.db.get_relations()
        rag = self._rag_context(question, schema)
        builder = self._make_builder(question, schema, relations, ai_rules, None, rag)

        # ── المرحلة ١: خطة الاستعلامات ──
        prompt = builder.build_qa_plan(
            question, history=history_turns, summary=summary,
            knowledge_context=self._knowledge_context(
                question, self._kn_schema(builder, schema), "sql", None, rag),
        )
        queries_plan = None
        tries = 0
        last_error = ""
        last_error_type = None

        for attempt in range(1, self.max_tries + 1):
            tries = attempt
            send_result = self._send_plan(prompt)

            if not send_result["ok"]:
                last_error = send_result["error"]
                last_error_type = send_result.get("error_type")
                logger.warning("QA plan send failed (attempt %d): %s", attempt, last_error)

                if last_error_type in _PERMANENT_ERROR_TYPES:
                    break
                if attempt < self.max_tries:
                    if self._budget_exceeded(qa_start, self.story_max_total_wait_seconds):
                        break
                    if self.retry_delay > 0:
                        time.sleep(self.retry_delay)
                    continue
                break

            parsed = self._parse_story_queries(send_result["text"], max_queries=self._qa_max_queries())
            if not parsed["ok"]:
                last_error = parsed["error"]
                last_error_type = None
                logger.warning(
                    "QA plan parse failed (attempt %d): %s | raw=%s",
                    attempt, last_error, send_result["text"][:300],
                )
                if attempt < self.max_tries:
                    prompt = builder.build_error_retry(
                        original_prompt=prompt,
                        failed_sql=send_result["text"][:800],
                        error_message=last_error,
                        question=question,
                        kind="plan",
                    )
                    continue
                break

            queries_plan = parsed["queries"]
            break

        if not queries_plan:
            return {
                "ok": False,
                "error": last_error or "تعذر توليد خطة استعلامات الإجابة",
                "tries": tries,
                "error_type": last_error_type,
            }

        # السؤال التحليلي يحتاج توزيعاً لا رقماً إجمالياً فقط
        if self._is_local(): queries_plan = add_breakdown(queries_plan, question, schema)
        # ── المرحلة ٢: تنفيذ كل استعلام (بدون Slicers) ──
        executed = []
        all_value_fixes = []
        value_notes = []
        # 🆕 كل استعلام يمر عبر الدالة الموحّدة _run_planned_query: فحص القيم قبل
        # التنفيذ، تصحيح تلقائي للأعمدة ثم إعادة الـ SQL الفاشل للـ AI (حتى
        # self.max_tries) مثل ask()، ثم Value Resolver لو كانت النتيجة فارغة
        # فعلياً (resolve_values=True).
        for q in queries_plan:
            sql = str(q.get("sql", "")).strip()
            title = str(q.get("title") or "بيانات").strip()
            if not sql:
                continue
            run_result = self._run_planned_query(
                sql, title, question, builder, schema,
                start_time=qa_start, budget=self.story_max_total_wait_seconds,
                resolve_values=True,
            )
            if run_result["ok"]:
                all_value_fixes.extend(run_result.get("value_fixes") or [])
                if run_result.get("value_hint"):
                    value_notes.append(f"استعلام «{title}» رجع فارغاً: {run_result['value_hint']}")
                executed.append({
                    "title": title, "sql": run_result.get("sql", sql),
                    "ok": True, "df": run_result["df"], "rows": run_result["rows"],
                })
            else:
                executed.append({
                    "title": title, "sql": run_result.get("sql", sql),
                    "ok": False, "error": run_result["error"],
                })

        successful = [e for e in executed if e["ok"]]
        failed = [e for e in executed if not e["ok"]]

        if not executed:
            return {"ok": False, "error": "لم يُرجع الذكاء الاصطناعي أي استعلامات صالحة", "tries": tries}
        if not successful:
            errors_text = "؛ ".join(f"{e['title']}: {e.get('error', '')}" for e in failed)
            return {
                "ok": False,
                "error": f"فشلت كل الاستعلامات: {errors_text}",
                "tries": tries,
                "queries": executed,
            }

        # 🆕 التقاط مثال RAG: الاستعلام الأول في الخطة هو الذي يجيب السؤال مباشرة (قاعدة
        # الخطة)، أما الداعمة فلا تصلح مثالاً لهذا السؤال. يُلتقط فقط لو نجح بنتيجة غير فارغة.
        first = executed[0]
        # سؤال المتابعة، أو فلتر موروث من المحادثة، لا يصلح مثالاً مستقلاً
        inherited = bool(history_turns or summary) and first["ok"] \
            and self._filters_unasked_value(question, first["sql"], schema)
        if first["ok"] and not inherited and not depends_on_memory(question, first["sql"]):
            self._capture_example(question, first["sql"], first["df"], schema)

        # ── المرحلة ٣: كتابة الإجابة (بيانات كاملة بلا اقتطاع؛ lite: صفوف أقل + FACTS) ──
        # ⚠️ لا RAG هنا: سياق المعرفة بوضع "answer" بلا rag، وبناة prompts الإجابة بلا أمثلة
        answer_prompt = builder.build_qa_answer(
            question,
            [{"title": e["title"], "df": e["df"]} for e in successful],
            answer_length=answer_length,
            history=history_turns,
            failed=[{"title": e["title"], "error": e.get("error", "")} for e in failed],
            summary=summary,
            knowledge_context=self._knowledge_context(question, schema, "answer"),
            notes=value_notes,
        )

        send_result = None
        for attempt in range(1, self.max_tries + 1):
            tries = attempt
            send_result = self.engine.send(
                answer_prompt, self._answer_temperature(), timeout_override=self.story_timeout,
                **self._answer_send_kwargs(),
            )
            if send_result["ok"]:
                break

            error_type = send_result.get("error_type")
            logger.warning(
                "QA answer send failed (attempt %d/%d): %s",
                attempt, self.max_tries, send_result["error"],
            )
            if error_type in _PERMANENT_ERROR_TYPES:
                break
            if attempt < self.max_tries:
                if self._budget_exceeded(qa_start, self.story_max_total_wait_seconds):
                    break
                if self.retry_delay > 0:
                    time.sleep(self.retry_delay)

        if not send_result or not send_result["ok"]:
            return {
                "ok": False,
                "error": f"فشل توليد الإجابة: {(send_result or {}).get('error', 'unknown')}",
                "tries": tries,
                "queries": executed,
                "error_type": (send_result or {}).get("error_type"),
            }

        answer_text = self.engine.clean_response(send_result["text"]).strip()
        # أرقام الإجابة المحلية تُطابَق مع البيانات قبل عرضها
        if self._is_local(): answer_text = guard_answer(send_result, answer_text, question, successful, answer_length)
        if send_result.get("truncated"):
            # الرد قُطع عند سقف التوكنات: لا نعرضه كأنه كامل
            answer_text += "\n\n⚠️ _قُطعت الإجابة قبل اكتمالها؛ أعد إرسال السؤال أو اطلب إجابة مختصرة._"
        if not answer_text:
            return {"ok": False, "error": "رد AI فارغ عند توليد الإجابة", "tries": tries, "queries": executed}

        result = {
            "ok": True,
            "tries": tries,
            "queries": executed,
            "answer": answer_text,
            "answer_length": answer_length,
            "rows": sum(e["rows"] for e in successful),
            "sql": "\n\n".join(f"-- {e['title']}\n{e['sql']}" for e in successful),
            "df": successful[0]["df"],
        }
        if all_value_fixes:
            result["value_fixes"] = all_value_fixes
        if rag:
            result["rag"] = rag["trace"]
        return result


    # ──────────────────────────────────────────────────────────
    #  🆕 تحديث الملخص التراكمي لمحادثة سؤال وجواب (استفسار منفصل)
    # ──────────────────────────────────────────────────────────
    @trace_calls
    def summarize_qa_memory(
        self,
        old_summary: Optional[str],
        question   : Optional[str] = None,
        answer     : Optional[str] = None,
        history    : Optional[list] = None,
    ) -> dict:
        """
        دمج الملخص التراكمي السابق مع سؤال وجواب في ملخص محدَّث (حد أقصى
        config.QA_SUMMARY_MAX_CHARS حرف للسحابي، OLLAMA_SUMMARY_MAX_CHARS
        لـ Ollama) — استفسار AI منفصل تماماً عن answer_question، يُستدعى من
        ui/chat.py بعد عرض نتيجة السؤال الأخير ويُخزَّن ناتجه في session_state.

        🆕 history (اختياري): قائمة كل أدوار الجلسة بما فيها الأخير
        ([{"question","answer"}, ...]). عند تمريرها يُلخَّص فقط الدور الذي خرج
        لتوّه من نافذة الذاكرة — فهرسه n − W − 1 (n = عدد الأدوار، W =
        _qa_window()). لو الفهرس < 0 (لم يخرج دور بعد) يُرجَع
        {"ok": True, "summary": old_summary or "", "skipped": True} بلا
        استدعاء AI. عند history=None السلوك القديم: دمج question/answer
        المُمرَّرين مباشرة.

        مهلة الاتصال = story_timeout، وعدد المحاولات محدود
        (_QA_SUMMARY_MAX_ATTEMPTS) حتى لا يُطيل الانتظار. الفشل لا يؤثر
        على أي إجابة: يُسجَّل في اللوج ويُرجع {"ok": False} فيبقى
        المستدعي على الملخص القديم دون تغيير.

        يرجع: {"ok": True, "summary": "..."[, "skipped": True]} أو {"ok": False, "error": "..."}
        """
        if history is not None:
            idx = len(history) - self._qa_window() - 1
            if idx < 0:
                return {"ok": True, "summary": old_summary or "", "skipped": True}
            turn = history[idx] or {}
            question = turn.get("question")
            answer = turn.get("answer")

        question = (question or "").strip()
        answer = (answer or "").strip()
        if not question or not answer:
            return {"ok": False, "error": "لا يوجد سؤال/جواب لتلخيصه"}

        builder = PromptBuilder(
            schema={}, relations=[], lite=self._is_local(), num_ctx=self._num_ctx(),
        )
        prompt = builder.build_qa_summary(old_summary, question, answer)

        local = self._is_local()
        max_chars = OLLAMA_SUMMARY_MAX_CHARS if local else QA_SUMMARY_MAX_CHARS
        send_kwargs = {"max_output_tokens": OLLAMA_NUM_PREDICT_SUMMARY} if local else {}

        attempts = min(self.max_tries, _QA_SUMMARY_MAX_ATTEMPTS)
        last_error = ""
        for attempt in range(1, attempts + 1):
            send_result = self.engine.send(
                prompt, self._answer_temperature(), timeout_override=self.story_timeout,
                **send_kwargs,
            )
            if send_result["ok"]:
                text = self.engine.clean_response(send_result["text"]).strip()
                if not text:
                    last_error = "رد AI فارغ عند تحديث الملخص"
                    logger.warning("QA summary empty (attempt %d/%d)", attempt, attempts)
                    continue

                if len(text) > max_chars:
                    # حماية: لو تجاوز النموذج الحد رغم التعليمات نحتفظ
                    # بالنهاية (الأحدث) ونقتطع من البداية (الأقدم)
                    text = text[-max_chars:]
                    newline_pos = text.find("\n")
                    if 0 <= newline_pos < len(text) // 2:
                        text = text[newline_pos + 1:]
                    text = text.strip()

                return {"ok": True, "summary": text}

            last_error = send_result.get("error", "unknown")
            logger.warning(
                "QA summary send failed (attempt %d/%d): %s", attempt, attempts, last_error,
            )
            if send_result.get("error_type") in _PERMANENT_ERROR_TYPES:
                break

        return {"ok": False, "error": last_error}


# ══════════════════════════════════════════════════════════════
#  🆕 بناء AIManager جاهز من إعدادات مشروع مباشرة
# ══════════════════════════════════════════════════════════════

@trace_calls
def build_ai_manager(db: ProjectDB):
    """
    بناء AIManager جاهز من إعدادات مشروع (project.db) مباشرة — نقطة
    مشتركة واحدة يستخدمها كل من ui/dashboards.py (معرض اللوحات،
    الإنشاء التلقائي بالذكاء الاصطناعي)، core/dashboard_cells/base.py
    (زر "اختبار" داخل محرر الخلية)، وui/chat.py (صفحة المحادثة) —
    بدل تكرار نفس منطق قراءة الإعدادات وبناء المحرك في أكثر من مكان.

    🆕 ollama_num_ctx (إعداد المشروع): None/غير صالح = تلقائي، ورقم موجب
    صريح يتغلّب (راجع get_engine). يُتجاهل لغير Ollama.

    يرجع: (ai_manager: AIManager, settings: dict)
    """
    settings = db.get_settings()
    engine_name = settings.get("ai_engine", "gemini")
    # مهلة Ollama مستقلة عن مهلة المحركات السحابية، حتى لا يرث إعداداً
    # قصيراً (30 ثانية) لا يناسب التحميل والتوليد المحلي.
    effective_timeout = (
        settings.get("ollama_timeout", OLLAMA_TIMEOUT_SECONDS)
        if engine_name == "ollama" else settings.get("timeout", 30)
    )
    effective_story_timeout = settings.get("story_timeout", 45)
    if engine_name == "ollama":
        effective_story_timeout = max(effective_story_timeout, effective_timeout)

    engine = get_engine(
        engine_name=engine_name,
        api_key=settings.get(f"api_key_{engine_name}", ""),
        model=settings.get("model", ""),
        timeout=effective_timeout,
        ollama_url=settings.get("ollama_url", "http://localhost:11434"),
        num_ctx=_parse_num_ctx(settings.get("ollama_num_ctx")),
    )
    ai = AIManager(
        db, engine,
        temperature=settings.get("temperature", 0.1),
        max_tries=settings.get("max_tries", 3),
        retry_delay=settings.get("retry_delay", 10),
        max_total_wait_seconds=settings.get("max_total_wait_seconds", 0),
        story_max_total_wait_seconds=settings.get("story_max_total_wait_seconds", 0),
        story_timeout=effective_story_timeout,
    )
    return ai, settings
