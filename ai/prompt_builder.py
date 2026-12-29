"""
ai/prompt_builder.py
====================
بناء الـ Prompt الكامل للـ AI:
  - AI Rules (system prompt)
  - Schema: الجداول + الأعمدة + الأنواع
  - Relations: علاقات الجداول
  - Sample Data: عينة بيانات
  - User Question: سؤال المستخدم
  - Error Context: سياق الخطأ عند إعادة المحاولة

سؤال وجواب (Q&A / رؤى):
-----------------------------
build_qa_plan / build_qa_answer (في نهاية الكلاس) — مرحلتان مثل
Story Telling (خطة استعلامات ثم كتابة). الإجابة تُكتب بأسلوب محلل
بيانات يرد بشكل طبيعي ومباشر: يبدأ بالجواب مسنوداً بالأرقام الفعلية،
ثم ما يلزم من سياق (إجمالي، نسب، مقارنات). صفوف البيانات المُرسَلة في
مرحلة الإجابة لها سقف عالٍ لكل مجموعة (_QA_DATA_MAX_ROWS_PER_DATASET)،
ويُطلب من AI في مرحلة التخطيط استخدام التجميع (Aggregate) كلما كانت
النتيجة كبيرة. الفلاتر يحددها
المستخدم داخل نص السؤال نفسه (لا Slicers في المحادثة).

🆕 جودة الإجابة (تحديث):
----------------------------
- خطة الاستعلامات (_qa_plan_rules): لا يكتفي AI باستعلام واحد حتى
  للسؤال البسيط — يضيف دائماً استعلام سياق (إجمالي/توزيع/مقارنة)
  حتى تحتوي الإجابة على أرقام كافية وليس رقماً معزولاً.
- قواعد الإجابة (_qa_answer_rules): أقصر وأوضح، تصف الأسلوب المطلوب
  (محلل يتحدث بشكل طبيعي، الأرقام أولاً، بلا مقدمات أو حشو) بدل قائمة
  طويلة من النواهي التي كانت تربك النماذج الأضعف. حتى الإجابة
  "المختصرة" تذكر الأرقام الأساسية المرتبطة بالسؤال.
- الإجابة تمر بقسم STYLE EXAMPLE قصير يوضح الشكل المطلوب بدل الاكتفاء
  بالتعليمات المجردة.

🆕 اختلاف لغة/كتابة القيم النصية (مثل «سانا جاز» مقابل SANA - GAS):
------------------------------------------------------------------------
- خطة الاستعلامات (_qa_plan_rules قاعدة 12): القيمة المخزَّنة قد تكون
  بلغة أو كتابة مختلفة عن السؤال؛ تُستخدم القيمة حرفياً كما في DATA
  CONTEXT/SAMPLE DATA لو ظهرت، وإلا يُضاف استعلام بحث SELECT DISTINCT.
- مرحلة الإجابة تستقبل notes (اختياري) → قسم [NOTES]: ملاحظات من
  النظام عن استعلامات رجعت بصفر صفوف بسبب عدم تطابق كتابة، مع أقرب
  القيم الموجودة فعلاً. قاعدة الدقة رقم 2 في _qa_answer_rules تمنع
  استنتاج "لا توجد بيانات" لكيان ظهر في استعلام آخر.

ذاكرة المحادثة الداخلية (آخر أسئلة config.QA_HISTORY_TURNS + ملخص تراكمي):
------------------------------------------------------------------------------
- build_qa_plan وbuild_qa_answer تستقبلان summary (اختياري) — ملخص
  تراكمي للمحادثة كلها يُوضَع في قسم [CONVERSATION SUMMARY] قبل قسم
  [PREVIOUS Q&A]، فلا ينسى AI ما سبق الأسئلة الأخيرة المرسَلة.
- الأسئلة السابقة تُرسَل مع أجوبتها، لكن بعد حذف جداول Markdown منها
  (_strip_tables) ثم اقتطاع الجواب عند _QA_HISTORY_ANSWER_MAX_CHARS.
  السبب: الجداول تضخّم الـ prompt وتنقل أخطاء الصياغة القديمة للجواب
  الجديد، والأرقام الجوهرية محفوظة أصلاً في الملخص التراكمي، والأرقام
  الجديدة تؤخذ دائماً من DATA وليس من السجل.
- build_qa_summary: prompt مستقل لتحديث الملخص (استدعاء AI منفصل يعمل
  بعد عرض نتيجة السؤال الأخير — راجع ui/chat.py).
- الذاكرة والملخص داخليان بالكامل: لا يُعرضان ولا يُعدَّلان من المستخدم.

ذاكرة أنواع الجدول والرسم البياني والتحليل النصي:
-----------------------------------------------------
تُمرَّر من ui/chat.py عبر conversation_context، فيقرؤها الـ builder دون
معاملات إضافية في AIManager. خارج هذا السياق (لوحات المعلومات مثلاً) لا
يتغير أي prompt.
- SQL (build): السؤال، واستعلام SQL الناتج، وأول _MEMORY_ROWS صفوف من
  النتيجة، ليُفهم سؤال مثل «وماذا عن الشهر السابق؟» أو «فصّل الأول منهم».
- التحليل النصي (الخطة والكتابة): الأسئلة السابقة فقط.
- lite: الأسئلة السابقة وآخر SQL فقط (بلا صفوف) في مسار الجدول والرسم.
- عدد الأسئلة المتذكَّرة QA_HISTORY_TURNS.
- تعريفات المستخدم (مثل «باقي الخطة = خطة الشهر - السليم») تُستخرج من كل
  أسئلة الجلسة وتدخل قسم USER DEFINITIONS المُلزِم قبل السؤال مباشرة، في
  prompts SQL والخطة. لا تسقط بميزانية lite ولا بقدم السؤال.

🆕 تخفيف حجم الـ prompt (مرحلة الإجابة):
----------------------------------------------
- الأعداد العشرية في DATA تُقرَّب إلى _NUM_DECIMALS خانات (_fmt_cell)؛
  الأرقام الخام الطويلة (مثل 0.027334025286370783) تستهلك توكنات كثيرة
  وتدفع النموذج لنسخ أرقام مشوهة.
- سقف _QA_DATA_MAX_ROWS_PER_DATASET صفاً لكل مجموعة بيانات يقرؤها
  النموذج مع ذكر الإجمالي الفعلي؛ الجداول الكاملة تبقى ظاهرة للمستخدم
  في الواجهة (ui/chat.py) ولا تتأثر بهذا السقف.
- سطر تذكير قبل [QUESTION] يثبّت أن DATA الحالية هي مصدر الأرقام وأن
  السجل لفهم السياق فقط (لأسئلة المتابعة مثل «لآخر يوم فقط»).

🆕 تخفيف مرحلة الخطة (build_qa_plan):
------------------------------------------
- السجل في مرحلة الخطة مضغوط (compact): نص كل سؤال سابق + أول سطر فقط من
  جوابه (_compact_answer). الخطة تحتاج فهم المقصود ووراثة الفلاتر فقط، وهذا
  يغطيه الملخص التراكمي؛ قوائم الأصناف الطويلة في الأجوبة لا تفيد كتابة SQL.
- سياق المعرفة يُقتطع عند _QA_PLAN_KNOWLEDGE_MAX_CHARS (القيم الفعلية
  للأعمدة الفئوية في أوله فتبقى).
- قواعد الخطة (_qa_plan_rules) مدموجة (9 قواعد بدل 12) مع قاعدة صريحة: إن
  ذكر السؤال الجديد كياناً مختلفاً (عميل/منتج آخر) فلا يُورَّث فلتر الكيان
  السابق.

🆕 وضع Ollama الخفيف (lite=True) — إعادة تصميم كاملة:
-------------------------------------------------------
lite = المحرك OllamaEngine. النماذج المحلية لها نافذة سياق صغيرة
(num_ctx≈4096) وتقتطع بداية الـ prompt (حيث القواعد) إذا تجاوزته، فتهلوس
(أعمدة خطأ، فلاتر على قيم غير موجودة). لذلك كل prompts مسار lite
(ask/build، خطة Story، سرد Story، خطة QA، إجابة QA، ملخص QA، إعادة
المحاولة) تُبنى بقواعد إنجليزية قصيرة (المخرجات بالعربية) وبـ:

  ترتيب أقسام prompts SQL والخطة:
    RULES ← SCHEMA ← [DATA CONTEXT] ← VALUES ← HINTS
    ← EXAMPLE ← SUMMARY ← PREVIOUS QUESTIONS ← QUESTION ← REMINDER
  - SCHEMA: الجداول/الأعمدة المقلَّصة التي يمرّرها المستدعي (ai/lite_context.
    select_schema) مع علاقاتها؛ بلا SAMPLE DATA.
  - SCHEMA: سطر لكل جدول بأسماء مقتبسة (PROMPT_COLUMN_WHITELIST) وأنواعها.
  - VALUES: القيم الفعلية المؤسَّسة من السؤال (lite_context.ground_values)
    تُمرَّر عبر grounded في المُنشئ.
  - HINTS: lite_context.question_hints. EXAMPLE: lite_context.build_example
    (PROMPT_FEWSHOT_ENABLED؛ لمرحلة الخطة فقط كخطة JSON وبلا WHERE).
  - REMINDER: 3 أسطر (PROMPT_RULES_REMINDER) آخر الـ prompt.
  - DATA CONTEXT (المعرفة) بحد OLLAMA_KNOWLEDGE_MAX_CHARS، موضعه بعد
    SCHEMA (الترتيب المحدد لا يذكره؛ وُضع هنا لأن القيم والسؤال
    يجب أن يبقيا أقرب ما يمكن لنهاية الـ prompt).
  - لا حدود "─" بين الأقسام في lite ([TITLE] ثم المحتوى مباشرة): الحرف
    المربّع يستهلك توكنات كثيرة بلا فائدة.

  ميزانية الأحرف: (num_ctx - num_predict المرحلة) × OLLAMA_CHARS_PER_TOKEN
  × 0.85، مع سقف إضافي 74% من num_ctx×OLLAMA_CHARS_PER_TOKEN (لأن الصيغة
  وحدها تعطي ≈79% لمرحلة SQL، ومعيار القبول < 75%). عند التجاوز يُسقط
  بالترتيب: EXAMPLE ← HINTS ← SUMMARY ← PREVIOUS ← وكملاذ أخير تقليص/إسقاط
  سياق المعرفة. الأعمدة لا تُحذف أبداً، ولا يُسقط RULES وSCHEMA
  وVALUES وQUESTION وREMINDER؛ لو بقي الـ prompt فوق الميزانية يُسجَّل
  WARNING ويُرسَل كما هو.
  مرحلتا الإجابة والسرد: يُسقط المعرفة ← الأسئلة السابقة ← الملخص، ثم
  تُقلَّص صفوف كل مجموعة بيانات (حتى 5 صفوف كحد أدنى).

  الذاكرة في lite: أسئلة المستخدم فقط بلا أجوبة (آخر OLLAMA_HISTORY_QUESTIONS،
  كل سؤال مقتطع إلى OLLAMA_HISTORY_QUESTION_CHARS) + الملخص التراكمي.
  الإجابة: OLLAMA_ANSWER_ROWS صفاً لكل مجموعة + قسم [FACTS] محسوب بـ pandas
  على كل الصفوف (QA_FACTS_ENABLED). السرد: OLLAMA_STORY_ROWS صفاً.

  المُنشئ يقبل num_ctx (لحساب الميزانية؛ الافتراضي 4096) وgrounded
  ({table: {column: [قيم]}}). لا تغيير في أي سلوك لـ lite=False.

🆕 أمثلة RAG — قسم [EXAMPLES] (core/rag_index.py):
----------------------------------------------------
المُنشئ يقبل examples (اختياري): قائمة {"question","sql","tables","columns"} من أمثلة SQL
نجحت سابقاً واسترجعها rag_index.retrieve بعد تحققها (جداولها وأعمدتها بأنواعها وقيمها
النصية). هنا تُرشَّح مرة أخرى بحسب الـ schema الذي يراه هذا الـ builder فقط (في lite:
المقلَّص) فلا يُحقن مثال يشير إلى جدول/عمود غائب عن الـ prompt، ثم تُحقن في prompts مرحلتي
SQL والخطة (بما فيها خطتا QA وStory) فقط — لا في الإجابة ولا السرد ولا الملخص: لا يدخل
RAG أي مرحلة تكتب أرقاماً للمستخدم.
  - lite: قسم [EXAMPLES] يحلّ محل [EXAMPLE] (مثال build_example العام) في الخانة نفسها
    من الترتيب عند توفر أمثلة صالحة؛ وعند غيابها يبقى build_example كما كان. في الخطة
    يُلفّ كل مثال كخطة JSON بهروب صحيح. الإسقاط تدريجي: يقلّ عدد الأمثلة مثالاً مثالاً
    (حتى واحد) قبل أن تسقط الخانة كلها (EXAMPLES ← HINTS ← ...)، وتسقط الأمثلة دائماً قبل
    قص الأعمدة فلا يتعايش مثال مع schema مقصوص. لا يُقتطع SQL مثال أبداً: يدخل كاملاً أو يسقط.
  - السحابي: قسم [EXAMPLES] بعد DATA CONTEXT (الـ schema كامل فلا ترشيح إضافي).
  - rag_columns (lite): أسماء الأعمدة المسترجَعة دلالياً تصل إلى lite_context.question_hints
    فتُضاف كسطر في قسم HINTS (يسقط مع HINTS عند ضيق الميزانية)؛ وهي الإشارة المباشرة
    للنموذج حين يحوي الـ schema عمودين متقاربين المعنى (مثل السليم واجمالي_وزن_السليم).
  - بدون examples/rag_columns (الافتراضي) كل prompt مطابق حرفياً لما قبل هذه الإضافة.
"""


from core.logger_config import trace_calls

import re
import json
import math
import logging
from contextlib import contextmanager
from datetime import date
from contextvars import ContextVar
from typing import Optional

import pandas as pd

from config import (
    SAMPLE_ROWS, STORY_MAX_QUERIES, QA_MAX_QUERIES, QA_ANSWER_LENGTHS,
    QA_SUMMARY_MAX_CHARS, QA_HISTORY_TURNS,
    OLLAMA_CHARS_PER_TOKEN, OLLAMA_NUM_PREDICT_SQL, OLLAMA_NUM_PREDICT_PLAN,
    OLLAMA_NUM_PREDICT_ANSWER, OLLAMA_NUM_PREDICT_SUMMARY,
    OLLAMA_QA_MAX_QUERIES, OLLAMA_STORY_MAX_QUERIES, OLLAMA_STORY_ROWS,
    OLLAMA_ANSWER_ROWS, OLLAMA_HISTORY_QUESTIONS, OLLAMA_HISTORY_QUESTION_CHARS,
    OLLAMA_SUMMARY_MAX_CHARS, OLLAMA_KNOWLEDGE_MAX_CHARS,
    PROMPT_COLUMN_WHITELIST, PROMPT_FEWSHOT_ENABLED, PROMPT_RULES_REMINDER,
    QA_FACTS_ENABLED, RAG_EXAMPLES_K, RAG_EXAMPLE_MAX_CHARS,
)
from ai.lite_context import (
    select_schema, filter_relations, question_hints, build_example,
)

logger = logging.getLogger(__name__)

# أقصى طول لجواب سابق يُضمَّن كسياق في prompt سؤال وجواب (بعد حذف
# الجداول منه). النص المتبقي جمل قصيرة تكفي لفهم أسئلة المتابعة، بينما
# الملخص التراكمي يغطي ما قبلها وما اقتُطع منها.
_QA_HISTORY_ANSWER_MAX_CHARS = 1000

# عدد الخانات العشرية القصوى للأعداد العشرية المرسَلة للنموذج في DATA
_NUM_DECIMALS = 3

# أقصى عدد صفوف لكل مجموعة بيانات تُرسَل للنموذج في مرحلة الإجابة.
# النتائج الأكبر عادةً لا تُقرأ صفاً صفاً؛ والخطة تُطلب منها التجميع.
_QA_DATA_MAX_ROWS_PER_DATASET = 150

# صف جدول Markdown (| ... |) — يُحذف من جواب سابق قبل إرساله كسياق
_MD_TABLE_ROW_RE = re.compile(r"^[ \t]*\|.*\|[ \t]*$", re.MULTILINE)

# ── تخفيف مرحلة الخطة (كل المحركات) ──
# أقصى طول لسياق المعرفة في prompt الخطة (الافتراضي العام 6000 في config)
_QA_PLAN_KNOWLEDGE_MAX_CHARS = 3500
# أقصى طول لما يُؤخذ من جواب سابق في السجل المضغوط (أول سطر فقط)
_QA_COMPACT_ANSWER_CHARS = 150

# أقصى طول لجواب يُضمَّن في prompt تحديث الملخص (الجواب الأحدث فقط)
_QA_SUMMARY_ANSWER_MAX_CHARS = 10000

# ── وضع Ollama الخفيف (lite=True) ──
# نافذة السياق الافتراضية لو لم يمرّر المستدعي num_ctx (نفس افتراضي OllamaEngine)
_DEFAULT_LITE_NUM_CTX = 4096
# نسبة الأمان من (نافذة السياق − سقف الرد) المسموح ملؤها بالـ prompt
_LITE_BUDGET_RATIO = 0.85
# سقف إضافي: لا يتجاوز تقدير توكنات الـ prompt هذه النسبة من num_ctx (معيار القبول < 75%)
_LITE_MAX_CTX_FRACTION = 0.74
# أقصى طول لخلية نصية في جداول DATA
_LITE_CELL_MAX_CHARS = 40
# أقصى طول لقواعد المستخدم المخصصة (ai_rules) المضافة لقواعد lite
_LITE_USER_RULES_MAX_CHARS = 300
# تلخيص الذاكرة في lite: حدود المدخلات
_LITE_SUMMARY_ANSWER_MAX_CHARS = 1200
_LITE_SUMMARY_OLD_MAX_CHARS = 800
_LITE_SUMMARY_QUESTION_MAX_CHARS = 400
# أقصى طول لرسالة الخطأ في prompt إعادة المحاولة القصير
_LITE_RETRY_ERROR_MAX_CHARS = 700
# أدنى عدد صفوف لكل مجموعة بيانات عند تقليص الصفوف لضيق الميزانية
_LITE_ROWS_MIN = 5

# قسم [FACTS]: أقصى أعمدة رقمية يُحسب مجموعها، وأعمدة لا يُحسب مجموعها (معرّفات/أجزاء تاريخ)
_FACTS_MAX_SUM_COLUMNS = 6
_FACTS_SKIP_SUM_RE = re.compile(
    r"(^|_)(id|code|no|num|key|uuid|year|month|day|quarter|week)$|^(id|code)(_|$)"
    r"|كود|معرف|رقم|سنه|سنة|شهر|يوم|ربع|اسبوع|أسبوع", re.I)

# ── ذاكرة المحادثة لأنواع الجدول والرسم البياني والتحليل النصي ──
# صفوف النتيجة السابقة وطول الـ SQL المرسَلان مع كل سؤال سابق
_MEMORY_ROWS = 5
_MEMORY_SQL_MAX_CHARS = 800
_MEMORY_CELL_MAX_CHARS = 40
# ContextVar وليس متغيراً عاماً: لكل جلسة Streamlit خيط مستقل فلا تختلط المحادثات
_CONVERSATION: ContextVar = ContextVar("datalens_conversation", default=())
# تعريفات المستخدم منفصلة عن السجل: لا تُقتطع معه بعد QA_HISTORY_TURNS
_DEFINITIONS: ContextVar = ContextVar("datalens_definitions", default=())
_MAX_DEFINITIONS = 5
_DEFINITION_MAX_CHARS = 300
# سؤال يعرّف مصطلحاً: «س = أ - ب»، أو عبارة تعريف صريحة
_DEFINITION_RE = re.compile(
    r"(?<![<>!])=[^=]*?(\s[-+*/×÷−–]\s|\bناقص\b|\bزائد\b)"
    r"|يساو[يى]|عبارة عن|المقصود ب|يعني|تعريف|يُ?حسب (عن طريق|من|بطرح|بقسمة)")


@contextmanager
def conversation_context(history: Optional[list]):
    """
    تفعيل ذاكرة المحادثة أثناء تنفيذ سؤال واحد. كل عنصر:
    {"question", "sql"?, "df"?, "answer"?} — ويُحتفظ بآخر QA_HISTORY_TURNS.
    تُلغى تلقائياً عند الخروج حتى لا تتسرب إلى prompts أخرى.
    """
    turns = tuple(history or ())
    # dict.fromkeys: حذف التكرار مع بقاء الترتيب (الأحدث في النهاية)
    definitions = tuple(dict.fromkeys(
        " ".join(str(t.get("question", "")).split())[:_DEFINITION_MAX_CHARS]
        for t in turns if _DEFINITION_RE.search(str(t.get("question", "")))
    ))[-_MAX_DEFINITIONS:]
    token = _CONVERSATION.set(turns[-QA_HISTORY_TURNS:])
    def_token = _DEFINITIONS.set(definitions)
    try:
        yield
    finally:
        _CONVERSATION.reset(token)
        _DEFINITIONS.reset(def_token)


# عبارات تدل على أن السؤال لا يُفهم وحده
_FOLLOW_UP_RE = re.compile(
    r"^\s*(و(ماذا|كم|ما|من|هل|أيضا|أيضاً)\b|ماذا عن|طب\b|طيب\b|فصّ?ل|اعرضه|نفس)"
    r"|(^|\s)(منهم|منها|لهم|لهذا|لنفس|نفس ال\S+|السابقة?|ذلك|هؤلاء)(\s|$|[؟?])")


def depends_on_memory(question: str, sql: str) -> bool:
    """
    هل اعتمد جواب هذا السؤال على ذاكرة المحادثة؟ يُستعمل لمنع حفظه مثالاً في
    RAG، لأن سؤالاً مثل «وماذا عن الشهر السابق؟» مع SQL كامل الفلاتر يضلل
    أسئلة لاحقة. تقدير محافظ: عبارة متابعة، أو قيمة نصية في SQL منقولة من
    استعلام سابق ولم ترد في السؤال.
    """
    turns = _CONVERSATION.get()
    if not turns:
        return False
    # مع وجود تعريفات قد يعتمد SQL عليها دون أي علامة في السؤال
    if _DEFINITIONS.get():
        return True
    if _FOLLOW_UP_RE.search(question or ""):
        return True
    previous = " ".join(str(t.get("sql") or "") for t in turns)
    return any(
        value not in (question or "") and f"'{value}'" in previous
        for value in re.findall(r"'([^']+)'", sql or ""))


# ── أقسام تُضاف فقط حين يحتاجها السؤال ──
# سؤال يذكر شهراً أو فترة نسبية يحتاج تاريخ اليوم لتحديد السنة
_DATE_QUESTION_RE = re.compile(
    r"يناير|فبراير|مارس|[أا]بريل|مايو|يونيو|يوليو|[أا]غسطس|سبتمبر|[أا]كتوبر|نوفمبر|ديسمبر"
    r"|\b(january|february|march|april|may|june|july|august|september|october|november|december)\b"
    r"|(هذا|هذه) (الشهر|العام|السنة|الأسبوع)|(الشهر|العام|الأسبوع) (الحالي|الماضي|السابق)"
    r"|السنة (الحالية|الماضية|السابقة)|\bاليوم\b|\bأمس\b"
    r"|\b(this|last) (week|month|year)\b|\btoday\b|\byesterday\b",
    re.IGNORECASE)

_ANALYSIS_RE = re.compile(r"حلّ?ل|تحليل|\banaly[sz]|\banalysis\b", re.IGNORECASE)

_QA_ANALYSIS_PLAN_RULES = (
    "هذا سؤال تحليلي. إن وُجد في الـ Schema عمود للخطة أو الهدف مع عمود للمنفَّذ فاجعل الاستعلامات:\n"
    "• الإجمالي: المنفَّذ والخطة والفرق ونسبة التحقيق المئوية محسوبة في SQL (استخدم NULLIF للمقام).\n"
    "• المقارنة: نفس المقاييس للفترة المطلوبة والفترة السابقة المماثلة لها (مع السنة).\n"
    "• التوزيع حسب الفئة الأهم (مثل خط الإنتاج) بنفس المقاييس.\n"
    "• العناصر المتأخرة عن الخطة (HAVING الفرق أكبر من صفر) مرتبة بالعجز تنازلياً.\n"
    "لا تضف توزيعاً لا يفيد القرار (مثل حالة الأمر) إلا إذا سأل عنه المستخدم."
)

_QA_ANALYSIS_ANSWER_HINT = (
    "إن احتوت DATA على منفَّذ وخطة فاذكر في أول الجواب نسبة التحقيق والعجز، ثم المقارنة "
    "بالفترة السابقة إن وُجدت."
)

# صفوف مجموعات البيانات الداعمة (من الثانية فما بعد) في مرحلة الإجابة السحابية
_QA_SUPPORT_MAX_ROWS = 20
# أعمدة لا معنى لجمعها عند تلخيص الصفوف غير المعروضة
_NON_ADDITIVE_RE = re.compile(r"نسب[ةه]|متوسط|وسيط|سعر|percent|pct|ratio|rate|avg|average|median|price|%", re.I)


# ── System Prompt الثابت ──────────────────────────────────────
DEFAULT_AI_RULES = """أنت محلل بيانات محترف ومهمتك إنتاج استعلام SQL صحيح قابل للتنفيذ على DuckDB.

القواعد:
1. أخرج استعلاماً واحداً فقط يبدأ بـ SELECT أو WITH وينتهي كاستعلام قراءة.
2. لا تكتب شرحاً أو Markdown أو JSON أو أكثر من استعلام.
3. استخدم أسماء الجداول والأعمدة كما تظهر حرفياً في SCHEMA؛ لا تخترع أسماء أو أعمدة بديلة.
4. استخدم علاقات RELATIONS المرفقة فقط عند الربط، وحدد شرط الربط صراحةً.
5. استخدم دوال DuckDB وصيغ التاريخ المتوافقة معه.
6. نفّذ التجميع المطلوب مع GROUP BY الصحيح، ولا تجمع أعمدة غير متوافقة.
7. لا تضع أي نص قبل SQL أو بعده."""


# قيود مشتركة مستقلة عن القواعد المخصصة التي قد يضيفها المستخدم.
# قيود مشتركة مستقلة عن القواعد المخصصة التي قد يضيفها المستخدم.
SQL_COMMON_CONSTRAINTS = """- الاستعلام للقراءة فقط: SELECT أو WITH تنتهي بـ SELECT؛ يُمنع أي تعديل أو إنشاء أو حذف للبيانات.
- أنشئ استعلاماً واحداً فقط، ولا تضع عدة أوامر مفصولة بفواصل منقوطة.
- لا تستخدم LIMIT أو TOP أو FETCH FIRST إلا إذا طلب المستخدم صراحةً عدداً محدداً من الصفوف.
- لا تخمّن أسماء الجداول أو الأعمدة أو علاقات الربط. إذا لم تتوفر معلومة لازمة، استخدم أقرب بنية مؤكدة في SCHEMA ولا تختلق حقولاً.
- أسماء الأعمدة العربية أو التي تحتوي مسافات تُكتب كمعرّفات بين علامتي اقتباس مزدوجتين ("العمود")، أما القيم النصية فتُكتب بين علامتي اقتباس مفردتين. يُمنع استخدام backticks (`) إطلاقاً لأن DuckDB لا يقبلها.
- الجداول المتاحة قد تكون مفلترة مسبقاً بفلاتر خارجية؛ لا تعِد تطبيقها ولا تخمّنها. أضف WHERE فقط للشروط التي ذكرها المستخدم صراحةً."""

# قيود prompts الخطة: بلا بند «استعلام واحد» المناقض لقواعد الخطة، وبلا ما تكرره القواعد
SQL_PLAN_CONSTRAINTS = """- كل استعلام للقراءة فقط (SELECT أو WITH) وبلا فواصل منقوطة.
- لا تستخدم LIMIT أو TOP أو FETCH FIRST إلا إذا طلب المستخدم عدداً محدداً من الصفوف.
- لا تخمّن جداول أو أعمدة أو علاقات ربط غير موجودة.
- أسماء الأعمدة بين علامتي اقتباس مزدوجتين والقيم النصية بين مفردتين؛ يُمنع backticks (`).
- الجداول قد تكون مفلترة مسبقاً؛ أضف WHERE فقط لشروط ذكرها المستخدم صراحةً."""

# قيود خطة سؤال وجواب: ما لا تذكره قواعد الخطة فقط
QA_PLAN_CONSTRAINTS = """- بلا فواصل منقوطة، والقيم النصية بين علامتي اقتباس مفردتين؛ يُمنع backticks (`).
- لا تستخدم LIMIT أو TOP أو FETCH FIRST إلا إذا طلب المستخدم عدداً محدداً من الصفوف.
- الجداول قد تكون مفلترة مسبقاً؛ أضف WHERE فقط لشروط ذكرها المستخدم صراحةً."""

KNOWLEDGE_RULES_PLAN = (
    "ملف معرفة مُستخرج مسبقاً عن البيانات (للفهم فقط). "
    "استخدم أسماء الأعمدة والقيم كما وردت حرفياً."
)
KNOWLEDGE_RULES_ANSWER = "وحدات وتحذيرات الأعمدة (للفهم فقط):"

# قسم سياق المعرفة المُضاف للـ prompts (راجع core/knowledge_manager.py::build_context)
KNOWLEDGE_RULES = (
    "هذا القسم ملف معرفة مُستخرج مسبقاً عن البيانات الكاملة للمشروع (غير مفلترة). "
    "استخدمه للفهم والتلميح فقط (معاني الأعمدة، المرادفات، طريقة التجميع، القيم المعروفة). "
    "الأرقام تأتي من DATA أو نتيجة الاستعلام فقط، وعند التعارض تُقدَّم DATA. "
    "استخدم أسماء الأعمدة والقيم كما وردت حرفياً."
)

# ── نسخ إنجليزية مختصرة للوضع الخفيف (Ollama) ─────────────────
# قيود SQL لمسار lite (تُضمَّن داخل قسم RULES) — المخرجات تبقى بالعربية حيث يلزم.
SQL_CONSTRAINTS_LITE = """- Read-only: one single SELECT (or WITH ... SELECT). No data changes. No multiple statements.
- Use table and column names exactly as written in SCHEMA. Never invent any.
- Quote Arabic or spaced column names with double quotes ("col"); text values with single quotes. NEVER use backticks (`).
- Filter on a text value only if it appears in VALUES or in the question; copy it exactly as written in VALUES.
- Use GROUP BY with SUM/AVG/COUNT for totals, averages and counts; give every aggregate an alias (AS).
- No LIMIT unless the user asks for a specific number of rows.
- If the needed columns are in different tables, JOIN them using the JOIN lines in SCHEMA and write columns as table."col".
- Tables may already be filtered externally: do not re-apply that. Add WHERE only for conditions the user stated."""

KNOWLEDGE_RULES_LITE = (
    "Pre-extracted notes about the FULL unfiltered data. Use them only to understand columns, "
    "synonyms, aggregation and known values. Numbers come from DATA only. "
    "Use names and values exactly as written."
)

_LITE_SQL_INTRO = (
    "You write ONE DuckDB SQL query that answers the user's question.\n"
    "Output ONLY the SQL (SELECT or WITH ... SELECT): no explanation, no markdown, no comments."
)

# تلميح شكل النتيجة لمسار lite (يُضاف لقسم RULES لأن نوع الخلية يحدد أعمدة الناتج)
_LITE_RESULT_HINTS = {
    "chart": "RESULT: shown as a chart → one text column (X) first, then one or two numeric columns (Y).",
    "table": "RESULT: shown as a table → return all needed columns with clear aliases, sorted logically.",
    "gauge": "RESULT: shown as a gauge → exactly ONE row with columns current_value, min_value, max_value.",
    "kpi": "RESULT: shown as a KPI card → exactly ONE row with columns actual_value, target_value.",
    "story": "RESULT: used for a written analysis → return detailed data (not a single number unless asked).",
}

_LITE_SQL_REMINDER = (
    "1. Copy column names exactly as written in SCHEMA.\n"
    "2. Filter only on values that appear in VALUES or in the question.\n"
    "3. Output ONE SELECT query and nothing else."
)
_LITE_PLAN_REMINDER = (
    "1. Copy column names exactly as written in SCHEMA.\n"
    "2. Filter only on values that appear in VALUES or in the question.\n"
    "3. Output the JSON plan only (escape double quotes inside \"sql\" as \\\")."
)

# 🆕 ترويسات قسم [EXAMPLES] (أمثلة RAG) — نسخة SQL ونسخة الخطة (JSON)
_EXAMPLES_HEADER_SQL = (
    "Similar questions already answered correctly on this data "
    "(copy the style, not the content; answer the real question):"
)
_EXAMPLES_HEADER_PLAN = (
    "Similar questions already answered correctly on this data, shown as valid JSON plans "
    "(copy the style, not the content; answer the real question):"
)


class PromptBuilder:
    """
    بناء الـ Prompt الكامل للـ AI.

    الاستخدام:
        pb = PromptBuilder(schema, relations, ai_rules)
        prompt = pb.build("ما إجمالي المبيعات لكل منطقة؟", result_type="chart")
        error_prompt = pb.build_error_retry(prompt, bad_sql, error_msg)

    وضع Ollama الخفيف:
        pb = PromptBuilder(sub_schema, sub_relations, ai_rules, lite=True,
                           num_ctx=engine.num_ctx, grounded=grounded_values)
    """

    @trace_calls
    def __init__(
        self,
        schema   : dict,
        relations: list,
        ai_rules : str = DEFAULT_AI_RULES,
        lite     : bool = False,
        num_ctx  : Optional[int] = None,
        grounded : Optional[dict] = None,
        examples : Optional[list] = None,
        rag_columns: Optional[list] = None,
    ):
        """
        schema    : من db.get_schema() — {alias: {columns, sample}} (في lite: الـ
                    schema المقلَّص من ai/lite_context.select_schema)
        relations : من db.get_relations() — [{from_table, from_col, to_table, to_col}]
        ai_rules  : system prompt مخصص أو الافتراضي
        lite      : وضع خفيف لمحركات النماذج المحلية (Ollama) — راجع توثيق الوحدة.
        num_ctx   : (lite) نافذة سياق النموذج لحساب ميزانية الأحرف (الافتراضي 4096).
        grounded  : (lite) {table: {column: [قيم فعلية]}} من lite_context.ground_values.
        examples  : 🆕 أمثلة SQL ناجحة من RAG — [{"question","sql","tables","columns"}]
                    (راجع توثيق الوحدة). تُرشَّح بحسب الـ schema الذي يراه هذا الـ builder
                    وتدخل prompts مرحلتي SQL والخطة فقط. None = السلوك السابق بالضبط.
        rag_columns: 🆕 (lite) أسماء أعمدة استرجعها RAG دلالياً — تُمرَّر إلى
                    lite_context.question_hints فيظهر سطر "Likely related columns" في HINTS
                    (للأعمدة الموجودة في الـ schema الحالي فقط). None/[] = بلا تغيير.
        """
        self.schema    = schema
        self.relations = relations
        self.ai_rules  = ai_rules or DEFAULT_AI_RULES
        self.lite      = lite
        self.num_ctx   = max(2048, int(num_ctx)) if num_ctx else _DEFAULT_LITE_NUM_CTX
        self.grounded  = grounded or {}
        self.examples  = examples or []
        self.rag_columns = list(rag_columns or [])

    # ──────────────────────────────────────────────────────────
    #  أقسام ذاكرة المحادثة (راجع conversation_context)
    # ──────────────────────────────────────────────────────────

    @staticmethod
    def _date_text(question: str) -> str:
        """تاريخ اليوم وقاعدة السنة، فقط لسؤال يذكر شهراً أو فترة نسبية."""
        if not _DATE_QUESTION_RE.search(question or ""):
            return ""
        return (
            f"تاريخ اليوم: {date.today().isoformat()}. الشهر المذكور بلا سنة هو أحدث شهر بهذا "
            "الاسم لا يتجاوز تاريخ اليوم، فأضف شرط السنة صراحةً، ما لم تُورَّث سنة من "
            "المحادثة أو يطلب المستخدم كل السنوات."
        )

    def _date_parts(self, question: str) -> list:
        text = self._date_text(question)
        return [self._section("CURRENT DATE", text)] if text else []

    @staticmethod
    def _definitions_text() -> str:
        """نص تعريفات المستخدم المُلزِمة (فارغ لو لا يوجد)."""
        definitions = _DEFINITIONS.get()
        if not definitions:
            return ""
        return (
            "عرّف المستخدم ما يلي في أسئلة سابقة، وهو مُلزِم. إن ورد المصطلح في السؤال "
            "الحالي فاحسبه بالمعادلة نفسها وبالأعمدة نفسها، ولا تستبدلها بأي عمود أو "
            "مثال آخر. وإن طُلب بوحدة أخرى (كالوزن) فطبّق المعادلة نفسها على أعمدة تلك "
            "الوحدة المقابلة لكل طرف. عند التعارض يُعتمد الأحدث.\n"
            + "\n".join(f"- {d}" for d in definitions))

    def _definition_parts(self) -> list:
        """قسم USER DEFINITIONS للمسار السحابي."""
        text = self._definitions_text()
        return [self._section("USER DEFINITIONS", text)] if text else []

    def _sql_memory_parts(self) -> list:
        """
        قسم الأسئلة السابقة ونتائجها لمرحلة كتابة SQL (المسار السحابي).
        قائمة فارغة لو لا ذاكرة.
        """
        turns = _CONVERSATION.get()
        if not turns:
            return []

        def clip(value) -> str:
            return " ".join(self._fmt_cell(value).split())[:_MEMORY_CELL_MAX_CHARS]

        lines = [
            "سياق لفهم أسئلة المتابعة فقط. لو كان السؤال الحالي متابعة فورِّث فلاتر "
            "آخر استعلام ذي صلة ومعادلاته الحسابية ما لم يغيّرها المستخدم، ولو ذكر كياناً مختلفاً أو "
            "موضوعاً جديداً فلا تورِّثها."
        ]
        for i, turn in enumerate(turns, 1):
            lines.append(f"[{i}] سؤال: {turn.get('question', '')}")
            sql = str(turn.get("sql") or "").strip()
            df = turn.get("df")
            if sql:
                lines.append("SQL: " + sql[:_MEMORY_SQL_MAX_CHARS])
            if df is not None and not df.empty:
                lines.append(f"النتيجة (أول {min(len(df), _MEMORY_ROWS)} من {len(df)} صف):")
                lines.append(" | ".join(str(c) for c in df.columns))
                lines.extend(
                    " | ".join(clip(v) for v in row)
                    for row in df.head(_MEMORY_ROWS).itertuples(index=False, name=None))
            if turn.get("answer"):
                lines.append("جواب: " + self._compact_answer(str(turn["answer"])))
        return [self._section("PREVIOUS Q&A", "\n".join(lines))]

    def _question_memory_parts(self) -> list:
        """قسم الأسئلة السابقة وحدها للتحليل النصي (الخطة والكتابة)."""
        turns = _CONVERSATION.get()
        if not turns:
            return []
        lines = ["لفهم المقصود من السؤال الحالي فقط، وليست مصدراً لأي رقم:"]
        lines += [f"[{i}] {t.get('question', '')}" for i, t in enumerate(turns, 1)]
        return [self._section("PREVIOUS QUESTIONS", "\n".join(lines))]

    @staticmethod
    def _memory_questions() -> list:
        """الأسئلة السابقة بلا SQL ولا نتائج (لمسار lite)."""
        return [{"question": t.get("question", "")} for t in _CONVERSATION.get()]

    # ──────────────────────────────────────────────────────────
    #  بناء الـ Prompt الأساسي
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def build(
        self,
        question   : str,
        result_type: Optional[str] = None,
        knowledge_context: Optional[str] = None,
    ) -> str:
        """
        بناء Prompt كامل لسؤال المستخدم.

        question    : السؤال بالعربية أو الإنجليزية
        result_type : "chart" | "table" | "gauge" | "kpi" | "story" | None

        ⚠️ لا يوجد معامل filters عمداً: فلاتر لوحات المعلومات تُطبَّق في
        طبقة البيانات (core/dashboard_views.py + QueryEngine) قبل وصول
        البيانات إلى الذكاء الاصطناعي، فلا يراها في الـ prompt ولا يكتبها
        في الـ SQL.
        """
        if self.lite:
            rules = self._lite_sql_rules(result_type)
            turns = list(_CONVERSATION.get())
            if any(t.get("sql") for t in turns):
                rules += ("\nFollow-up questions: you may also reuse the filter values of the "
                          "previous SQL, unless the question names something different.")
            return self._lite_assemble(
                question, stage="sql", rules=rules,
                cue="SQL QUERY:", reminder=_LITE_SQL_REMINDER,
                knowledge_context=knowledge_context, history=turns,
            )

        parts = []

        # 1. AI Rules
        parts.append(self._section("RULES", self.ai_rules))

        # 1b. قيود مشتركة (لا LIMIT، لا إعادة تطبيق فلاتر خارجية)
        parts.append(self._section("SQL CONSTRAINTS", SQL_COMMON_CONSTRAINTS))

        # 2. Schema
        parts.append(self._section("SCHEMA", self._build_schema()))

        # 3. Relations (اختياري)
        if self.relations:
            parts.append(self._section("RELATIONS", self._build_relations()))

        # 4. Sample Data
        sample_text = self._build_samples()
        if sample_text:
            parts.append(self._section("SAMPLE DATA", sample_text))

        parts.extend(self._knowledge_parts(knowledge_context))
        parts.extend(self._examples_parts("sql"))
        # 5. Result Type hint (اختياري)
        if result_type:
            parts.append(self._section("RESULT TYPE", self._build_result_hint(result_type)))

        # 5b. الأسئلة السابقة ونتائجها، قريبة من السؤال الحالي
        parts.extend(self._sql_memory_parts())
        parts.extend(self._definition_parts())
        parts.extend(self._date_parts(question))

        # 6. Question
        parts.append(self._section("QUESTION", question))

        # 7. Output reminder
        parts.append("SQL QUERY:")

        prompt = "\n\n".join(parts)
        logger.debug("Prompt built: %d chars, %d tables", len(prompt), len(self.schema))
        return prompt

    # ──────────────────────────────────────────────────────────
    #  بناء Prompt إعادة المحاولة عند الخطأ
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def build_error_retry(
        self,
        original_prompt: str,
        failed_sql     : str,
        error_message  : str,
        question       : Optional[str] = None,
        kind           : str = "sql",
    ) -> str:
        """
        بناء Prompt خاص لتصحيح SQL فشل.
        يحتوي على الـ prompt الأصلي + الـ SQL الخاطئ + رسالة الخطأ.

        🆕 question/kind (يُستعملان في lite فقط؛ المسار السحابي لا يتأثر):
          - lite + kind="sql" + question: prompt قصير جديد (قواعد + أعمدة الجداول
            المستخدمة في الـ SQL الخاطئ فقط + السؤال + SQL الخاطئ + الخطأ) بدل
            الـ prompt الأصلي + ERROR CONTEXT الذي يتضخم عند كل محاولة.
          - lite + kind="plan": الـ prompt الأصلي (ضمن الميزانية أصلاً) + ملاحظة خطأ
            إنجليزية قصيرة (الناتج غير الصالح مقتطع).
          - lite بدون question: السلوك القديم (الأصلي + ERROR CONTEXT).
        """
        if self.lite and kind == "plan":
            return self._lite_plan_retry(original_prompt, failed_sql, error_message)
        if self.lite and question:
            return self._lite_sql_retry(question, failed_sql, error_message)

        error_context = f"""الـ SQL التالي أنتج خطأ:

```sql
{failed_sql}
```

رسالة الخطأ:
{error_message}

المطلوب: اكتب SQL صحيح يحل هذا الخطأ.
تذكر:
- تحقق من أسماء الجداول والأعمدة في الـ Schema
- استخدم نفس أسماء الأعمدة بالضبط (حروف صغيرة)
- أجب بـ SQL فقط بدون أي شرح"""

        # تلميح إضافي لخطأ شائع مع النماذج الصغيرة: اسم عمود عربي مُقسَّم أو
        # مترجَم (مثل ال.slim) فيفسّره DuckDB كجدول غير موجود
        if "Referenced table" in (error_message or ""):
            error_context += (
                "\n- الخطأ يعني أنك كتبت نقطة داخل اسم عمود (مثل ال.slim) ففُسِّر كاسم جدول. "
                "أسماء الأعمدة عربية: انسخها حرفياً من الـ Schema بين علامتي اقتباس مزدوجتين "
                "مثل \"السليم\" دون ترجمة ودون نقطة قبلها."
            )

        # نضع السياق الجديد في نهاية الـ prompt الأصلي
        retry_prompt = original_prompt + "\n\n" + self._section("ERROR CONTEXT", error_context)
        logger.debug("Error retry prompt built for SQL: %s...", failed_sql[:50])
        return retry_prompt

    # ──────────────────────────────────────────────────────────
    #  بناء أجزاء الـ Prompt
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _build_schema(self) -> str:
        """بناء وصف الجداول والأعمدة."""
        if not self.schema:
            return "لا توجد جداول محملة"

        lines = []
        for alias, info in self.schema.items():
            cols = info.get("columns", {})
            lines.append(f"{alias}(" + ", ".join(
                f"{self._qi(c)} {t}" for c, t in cols.items()) + ")")

        return "\n".join(lines)

    @trace_calls
    def _build_relations(self) -> str:
        """بناء وصف العلاقات بين الجداول."""
        lines = []
        for rel in self.relations:
            lines.append(
                f"{rel['from_table']}.{rel['from_col']} = "
                f"{rel['to_table']}.{rel['to_col']}"
            )
        return "\n".join(lines)

    @trace_calls
    def _build_samples(self) -> str:
        """بناء عينة البيانات لكل جدول."""
        if not self.schema:
            return ""

        parts = []
        for alias, info in self.schema.items():
            sample = info.get("sample", [])
            if not sample:
                continue

            cols = list(sample[0].keys()) if sample else []
            if not cols:
                continue

            # header
            header = " | ".join(cols)
            sep    = "-+-".join("-" * len(c) for c in cols)
            rows   = []
            for row in sample[:SAMPLE_ROWS]:
                values = " | ".join(str(row.get(c, "")) for c in cols)
                rows.append(values)

            parts.append(f"-- {alias} --")
            parts.append(header)
            parts.append(sep)
            parts.extend(rows)
            parts.append("")

        return "\n".join(parts).rstrip()


    @trace_calls
    def _build_result_hint(self, result_type: str) -> str:
        """تلميح للـ AI عن نوع النتيجة المطلوبة (بدون أي سقف لعدد الصفوف)."""
        hints = {
            "chart": (
                "النتيجة ستُعرض كـ chart.\n"
                "- أعد عموداً نصياً للمحور السيني (X)\n"
                "- أعد عموداً رقمياً واحداً أو اثنين للمحور الصادي (Y)"
            ),
            "table": (
                "النتيجة ستُعرض كـ جدول.\n"
                "- أعد كل الأعمدة المطلوبة بأسماء واضحة\n"
                "- رتّب البيانات بشكل منطقي"
            ),
            "gauge": (
                "النتيجة ستُعرض كـ gauge.\n"
                "- أعد صفاً واحداً فقط\n"
                "- أعد ثلاثة أعمدة: current_value, min_value, max_value"
            ),
            "kpi": (
                "النتيجة ستُعرض كـ KPI card.\n"
                "- أعد صفاً واحداً فقط\n"
                "- أعد عمودين: actual_value, target_value"
            ),
            "story": (
                "النتيجة ستُستخدم لكتابة تحليل نصي (سرد قصصي) عن البيانات.\n"
                "- أعد بيانات كافية ومفصّلة تسمح بتحليل حقيقي (وليس رقماً واحداً فقط إلا لو كان السؤال يطلب ذلك تحديداً)\n"
                "- أعد أعمدة بأسماء عربية أو واضحة تساعد على فهم كل رقم"
            ),
        }
        return hints.get(result_type, f"نوع النتيجة: {result_type}")

    @trace_calls
    def _knowledge_parts(self, knowledge_context: Optional[str], rules: Optional[str] = None) -> list:
        """قسم [DATA CONTEXT] (قائمة فارغة لو لا سياق معرفة)."""
        ctx = (knowledge_context or "").strip()
        if not ctx:
            return []
        rules = KNOWLEDGE_RULES_LITE if self.lite else (rules or KNOWLEDGE_RULES)
        return [self._section("DATA CONTEXT", rules + "\n\n" + ctx)]

    @trace_calls
    def _section(self, title: str, content: str) -> str:
        """تنسيق قسم في الـ Prompt."""
        return f"[{title}]\n{content}"

    # ──────────────────────────────────────────────────────────
    #  🆕 أمثلة RAG (قسم [EXAMPLES]) — مشتركة بين المسارين
    # ──────────────────────────────────────────────────────────

    @staticmethod
    def _example_fits(example: dict, schema: dict) -> bool:
        """
        هل كل جداول المثال وأعمدته موجودة في هذا الـ schema (المقلَّص في lite)؟
        مثال يشير إلى ما لا يراه النموذج في SCHEMA يدفعه لتخمين أسماء.
        """
        columns = example.get("columns") or {}
        tables = example.get("tables") or list(columns)
        if not tables:
            return False
        for table in tables:
            if table not in schema:
                return False
        for table, cols in columns.items():
            have = (schema.get(table) or {}).get("columns")
            if have is None or any(c not in have for c in cols):
                return False
        return True

    @trace_calls
    def _rag_examples_for(self, schema: dict) -> list:
        """
        الأمثلة الصالحة للحقن الآن: [{"question","sql"}] بترتيب الاسترجاع، حتى RAG_EXAMPLES_K،
        بعد استبعاد ما لا يتسع له الـ schema أو يتجاوز RAG_EXAMPLE_MAX_CHARS (لا يُقتطع SQL).
        """
        out = []
        limit = max(0, int(RAG_EXAMPLES_K))
        for ex in self.examples or []:
            sql = str(ex.get("sql", "")).strip()
            question = " ".join(str(ex.get("question", "")).split())
            if not sql or not question or len(sql) > int(RAG_EXAMPLE_MAX_CHARS):
                continue
            if not self._example_fits(ex, schema or {}):
                continue
            # السؤال المكرر لا يضيف معلومة ويستهلك نافذة السياق
            if any(o["question"].casefold() == question.casefold() for o in out): continue
            out.append({"question": question, "sql": sql})
            if len(out) >= limit:
                break
        return out

    @staticmethod
    @trace_calls
    def _examples_text(items: list, stage: str) -> str:
        """
        نص قسم الأمثلة: كل مثال «Q: السؤال» ثم SQL (مرحلة SQL) أو خطة JSON بهروب صحيح
        لاقتباس SQL (مرحلة الخطة، بنفس صيغة _lite_example_text).
        """
        if not items:
            return ""
        if stage == "plan":
            blocks = [
                f"Q: {it['question']}\n" + json.dumps(
                    {"queries": [{"title": "عنوان قصير", "sql": it["sql"]}]}, ensure_ascii=False)
                for it in items
            ]
            return _EXAMPLES_HEADER_PLAN + "\n" + "\n".join(blocks)
        blocks = [f"Q: {it['question']}\nSQL: {it['sql']}" for it in items]
        return _EXAMPLES_HEADER_SQL + "\n" + "\n".join(blocks)

    @trace_calls
    def _examples_parts(self, stage: str) -> list:
        """قسم [EXAMPLES] للمسار السحابي (قائمة فارغة لو لا أمثلة صالحة) — الـ schema كامل فلا ترشيح إضافي."""
        items = self._rag_examples_for(self.schema or {})
        if not items:
            return []
        return [self._section("EXAMPLES", self._examples_text(items, stage))]

    # ──────────────────────────────────────────────────────────
    #  قواعد كتابة السرد النصي — مشتركة بين build_story وbuild_story_multi
    # ──────────────────────────────────────────────────────────
    #
    # 🆕 استُبدل الرسم البياني النصي القائم على كتلة كود (```) بجدول
    # Markdown حقيقي (3 أعمدة: العنصر / النسبة / التوزيع النسبي) —
    # كتل الكود تُفرض داخلها اتجاه LTR صراحة في ui/common.py::RTL_CSS
    # (.stMarkdown pre { direction: ltr }), وهو ما كان يكسر محاذاة
    # الأعمدة مع تسميات عربية طويلة أو غير متساوية الطول. الجدول
    # Markdown العادي يمر عبر نفس قواعد تنسيق الجداول في RTL_CSS/
    # apply_theme_css (حدود، رأس بلون الثيم...) ويحافظ على محاذاة
    # الأعمدة تلقائياً بغض النظر عن طول النص العربي المجاور.
    @trace_calls
    def _story_writing_rules(self) -> str:
        return (
            "أنت محلل بيانات محترف تكتب تقارير تحليلية بالعربية الفصحى الواضحة، "
            "بصيغة Markdown منظَّمة (وليس فقرة نصية متصلة).\n\n"
            "القواعد الصارمة:\n"
            "1. اكتب تحليلاً نصياً (سرد قصصي/Storytelling) يشرح ما تدل عليه البيانات — "
            "وليس كوداً أو SQL أو JSON.\n"
            "2. استخدم فقط الأرقام والحقائق الموجودة فعلياً في البيانات أدناه — "
            "لا تخترع أرقاماً أو أسماء غير مذكورة.\n"
            "3. نظّم التحليل تحت عناوين فرعية بصيغة Markdown '### عنوان' "
            "(مثلاً: ### نظرة عامة، ### أبرز الملاحظات، ### الخلاصة) — عنوانان "
            "إلى أربعة عناوين حسب حجم التحليل، وليس عنواناً واحداً فقط.\n"
            "4. ⚠️ مهم جداً: لا تستخدم إطلاقاً صيغة قوائم Markdown القياسية ('- ' أو '* ' أو "
            "أرقام '1. ' في بداية السطر). بدلاً من ذلك، لعرض حقيقة أو رقم منفصل، "
            "اكتب سطراً مستقلاً يبدأ بحرف نقطة '•' متبوعاً بمسافة ثم النص "
            "(مثال: '• بلغ متوسط راتب المدير **25000.0**'). اترك سطراً فارغاً تماماً "
            "بين كل نقطة وأختها حتى تظهر كفقرة منفصلة.\n"
            "5. ضع الأرقام والقيم المهمة داخل '**تنسيق عريض**' لتبرز عن باقي النص.\n"
            "6. عند وجود مقارنة بين عدة فئات (مثل وظائف أو أقسام)، أضف جدول "
            "Markdown حقيقي يلخّص المقارنة (رأس الجدول + صف فاصل '---' + الصفوف)، "
            "مثال:\n"
            "   | الوظيفة | متوسط الراتب |\n"
            "   | :--- | :---: |\n"
            "   | مدير | 25000 |\n"
            "   | فني | 14000 |\n"
            "7. عند مقارنة قيم عددية قليلة (٢-١٠ قيم) وتفاوتها لافت، أضف رسم بياني "
            "نصي داخل جدول Markdown بدلاً من كتل الكود لتجنب مشاكل اتجاه النص "
            "(RTL) في Streamlit.\n"
            "- يتكون الجدول من 3 أعمدة: [العنصر] ، [النسبة] ، [التوزيع النسبي].\n"
            "- يتكون عمود التوزيع النسبي من شريط بطول ثابت (مثلاً 25 رمزاً) "
            "باستعمال '█' للنسبة المحققة و '░' للمتبقي.\n"
            "- ⚠️ اجعل رأس الجدول (الصف الأول) فارغاً تماماً بدون أي عناوين "
            "أعمدة (لا تكتب 'العنصر'/'النسبة'/'التوزيع النسبي' في هذا الصف) — "
            "فقط ثلاث خلايا فارغة مفصولة بـ '|'، حتى لا يظهر رأس جدول مرئي "
            "فوق البيانات، مع الإبقاء على صف الفاصل '---' كما هو (مطلوب "
            "لصحة صيغة Markdown نفسها).\n"
            "مثال لتنسيق الجدول المطلوب:\n\n"
            "|  |  |  |\n"
            "| :--- | :---: | :--- |\n"
            "| محبس بليه | 56.8% | ██████████████░░░░░░░░░░░ |\n"
            "| اكسسوار | 14.3% | ████░░░░░░░░░░░░░░░░░░░░░ |\n"
            "| محبس زاويه تلميع | 12.9% | ███░░░░░░░░░░░░░░░░░░░░░░ |\n\n"
            "لا تستخدم كتل الكود (```) للرسوم البيانية إطلاقاً لضمان سلامة "
            "المحاذاة والعرض.\n"
            "8. اختم بعنوان '### الخلاصة' يحتوي فقرة سردية قصيرة (2-3 جمل) "
            "أو ملاحظة عملية، وليس نقاطاً أو جدولاً.\n"
            "9. لا تذكر أنك 'نموذج' أو تصف عملية التحليل نفسها — اكتب النتيجة مباشرة.\n"
            "10. لا تضع عنواناً رئيسياً بصيغة '#' أو '##' في بداية الرد — ابدأ "
            "مباشرة بأول '### عنوان فرعي'."
        )

    # ──────────────────────────────────────────────────────────
    #  بناء Prompt السرد القصصي (Story Telling)
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def build_story(
        self,
        question: str,
        df,
        max_rows: int = 30,
    ) -> str:
        """
        بناء Prompt لكتابة تحليل نصي (سرد) بالعربية بناءً على بيانات
        فعلية تم الحصول عليها من تنفيذ SQL مسبقاً (وليس Schema فقط).

        🆕 القواعد (_story_writing_rules) تطلب بنية منظَّمة وليست فقرة
        متصلة: عناوين فرعية '### '، نقاط منفصلة بحرف '• ' (وليس صيغة
        قوائم Markdown الرسمية '- '/'* ' — تفادياً لمشاكل محاذاة القوائم
        المتداخلة مع RTL في بعض المتصفحات)، تخصيص أرقام مهمة بـ
        '**bold**'، وعند وجود بيانات مقارَنة مناسبة: جدول Markdown حقيقي
        للمقارنة النصية، وجدول Markdown آخر (3 أعمدة: عنصر/نسبة/توزيع
        نسبي بالحرفين █/░) بدل كتلة كود — لأن كتل الكود تُفرض داخلها LTR
        صراحة في ui/common.py::RTL_CSS، مما يكسر محاذاة الأعمدة مع
        تسميات عربية. طبقة العرض في ui/chat.py وcore/dashboard_cells/
        cells.py|base.py تعرض هذا النص عبر st.markdown مباشرة (بدون لفّه
        داخل <div> خام) حتى تُفسَّر كل هذه العناصر فعلياً — راجع تلك
        الملفات وui/common.py (تنسيق CSS للجداول والفقرات) للتفاصيل.

        question : سؤال المستخدم الأصلي
        df       : pandas.DataFrame — نتيجة الاستعلام الفعلية
        max_rows : أقصى عدد صفوف تُضمّن نصياً في الـ prompt
        """
        rules = self._story_writing_rules()

        rows = df.head(max_rows).to_dict(orient="records")
        cols = list(df.columns)
        lines = [" | ".join(cols)]
        for row in rows:
            lines.append(" | ".join(str(row.get(c, "")) for c in cols))
        data_text = "\n".join(lines)

        note = ""
        if len(df) > max_rows:
            note = f"\n(ملاحظة: تُعرض أول {max_rows} صفاً فقط من إجمالي {len(df)} صفاً)"

        parts = [
            self._section("RULES", rules),
            self._section("DATA", data_text + note),
            *self._question_memory_parts(),
            self._section("QUESTION", question),
            "التحليل النصي (Markdown):",
        ]
        prompt = "\n\n".join(parts)
        logger.debug("Story prompt built: %d chars, %d rows", len(prompt), len(rows))
        return prompt

    # ──────────────────────────────────────────────────────────
    #  🆕 خطة استعلامات السرد (Story Telling متعدد الاستعلامات)
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def build_story_plan(self, question: str, knowledge_context: Optional[str] = None) -> str:
        """
        بناء Prompt يطلب من AI خطة استعلامات SQL (وليس استعلاماً واحداً)
        تجيب مجتمعة على سؤال المستخدم تمهيداً لكتابة سرد شامل. AI هو من
        يقرر عدد الاستعلامات (بحد أقصى STORY_MAX_QUERIES) ونوع كل واحد.

        لا فلاتر هنا عمداً — فلاتر اللوحة تُطبَّق في طبقة البيانات.
        """
        if self.lite:
            return self._lite_assemble(
                question, stage="plan", rules=self._lite_plan_rules("story"),
                cue="JSON PLAN:", reminder=_LITE_PLAN_REMINDER,
                knowledge_context=knowledge_context, history=self._memory_questions(),
            )

        parts = [
            self._section("RULES", self._story_plan_rules()),
            self._section("SQL CONSTRAINTS", SQL_PLAN_CONSTRAINTS),
            self._section("SCHEMA", self._build_schema()),
        ]
        if self.relations:
            parts.append(self._section("RELATIONS", self._build_relations()))
        sample_text = self._build_samples()
        if sample_text:
            parts.append(self._section("SAMPLE DATA", sample_text))
        parts.extend(self._knowledge_parts(knowledge_context))
        parts.extend(self._examples_parts("plan"))
        parts.extend(self._question_memory_parts())
        parts.extend(self._definition_parts())
        parts.extend(self._date_parts(question))
        parts.append(self._section("QUESTION", question))
        parts.append("JSON PLAN:")
        prompt = "\n\n".join(parts)
        logger.debug("Story plan prompt built: %d chars", len(prompt))
        return prompt

    @trace_calls
    def _story_plan_rules(self) -> str:
        return f"""أنت محلل بيانات محترف تخطط لتحليل نصي (Story Telling) شامل بناءً على
سؤال المستخدم. مهمتك: تحديد استعلام SQL واحد أو أكثر تجلب كل البيانات
اللازمة لكتابة تحليل غني ومتعدد الجوانب.

القواعد الصارمة:
1. أجب فقط بصيغة JSON صالحة — بدون أي شرح أو نص إضافي أو Markdown code fences.
2. الشكل المطلوب بالضبط (بدون أي مفاتيح إضافية):
{{"queries": [{{"title": "عنوان قصير يصف البيانات", "sql": "SELECT ..."}}]}}
3. عدد الاستعلامات بين 1 و {STORY_MAX_QUERIES} — اختر العدد المناسب فعلياً
لتغطية السؤال (زاوية واحدة قد تكفي، وأحياناً يحتاج السؤال عدة زوايا:
اتجاه زمني، توزيع حسب فئة، مقارنة بين مجموعات...).
4. كل SQL يجب أن يكون SELECT فقط (ممنوع DROP/DELETE/INSERT/UPDATE/ALTER/
CREATE)، متوافقاً مع DuckDB، ويستخدم فقط الجداول والأعمدة المذكورة في
الـ Schema.
5. لا تكرر نفس الاستعلام بصياغات مختلفة — كل استعلام يجب أن يضيف زاوية
أو تفصيلاً مختلفاً فعلياً عن سؤال المستخدم.
6. إذا لم تكن متأكدًا تماماً من وجود عمود معين، لا تستخدمه في الاستعلام.
7. استخدم فقط أسماء الجداول من غير alias المذكورة في الـ Schema.
"""

    # ──────────────────────────────────────────────────────────
    #  🆕 بناء Prompt السرد من عدة مجموعات بيانات (نتائج عدة استعلامات)
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def build_story_multi(self, question: str, datasets: list, max_rows: int = 30,
                          knowledge_context: Optional[str] = None) -> str:
        """
        نفس فلسفة build_story القديمة (وتشترك معها في نفس نص القواعد
        عبر _story_writing_rules، بما فيها قاعدة الرسم البياني كجدول
        Markdown بدل كتلة كود)، لكن تستقبل datasets: قائمة
        {"title": "...", "df": DataFrame} بدل DataFrame واحد — كل
        مجموعة بيانات تُعرض تحت عنوانها الخاص ضمن قسم DATA، ليبني AI
        سرداً واحداً متكاملاً يربط بينها.

        lite: OLLAMA_STORY_ROWS صفاً كحد أقصى لكل مجموعة (min مع max_rows)
        وقواعد مختصرة، ضمن ميزانية الأحرف.
        """
        if self.lite:
            return self._lite_story_multi(question, datasets, max_rows, knowledge_context)

        rules = self._story_writing_rules() + (
            "\n11. لا تذكر عناوين مجموعات البيانات كما هي حرفياً (مثل '### بيانات المبيعات') "
            "كعناوين فرعية للتحليل — استخدم عناوين تحليلية (نظرة عامة، أبرز الملاحظات...) "
            "تدمج المعلومات من كل المجموعات معاً."
        )

        data_parts = []
        for ds in datasets:
            title = ds["title"]
            df = ds["df"]
            rows = df.head(max_rows).to_dict(orient="records")
            cols = list(df.columns)
            lines = [" | ".join(cols)]
            for row in rows:
                lines.append(" | ".join(str(row.get(c, "")) for c in cols))
            data_text = "\n".join(lines)
            note = ""
            if len(df) > max_rows:
                note = f"\n(ملاحظة: تُعرض أول {max_rows} صفاً فقط من إجمالي {len(df)} صفاً)"
            data_parts.append(f"### {title}\n{data_text}{note}")

        full_data_text = "\n\n".join(data_parts)

        parts = [
            self._section("RULES", rules),
            *self._knowledge_parts(knowledge_context),
            self._section("DATA", full_data_text),
            *self._question_memory_parts(),
            self._section("QUESTION", question),
            "التحليل النصي (Markdown):",
        ]
        prompt = "\n\n".join(parts)
        logger.debug("Story-multi prompt built: %d chars, %d dataset(s)", len(prompt), len(datasets))
        return prompt

    # ══════════════════════════════════════════════════════════
    #  🆕 سؤال وجواب (Q&A / رؤى)
    # ══════════════════════════════════════════════════════════

    @staticmethod
    @trace_calls
    def _strip_tables(answer: str) -> str:
        """
        حذف صفوف جداول Markdown من جواب سابق قبل إدراجه كسياق. الجداول
        تتكرر عادةً بين الأسئلة المتتالية وتحمل أخطاء صياغة قديمة قد
        يقلّدها النموذج، وأرقامها الجوهرية موجودة في الملخص التراكمي.
        الجمل النصية في الجواب تبقى كما هي.
        """
        text = _MD_TABLE_ROW_RE.sub("", answer)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    @staticmethod
    @trace_calls
    def _compact_answer(answer: str) -> str:
        """
        أول سطر نصي من جواب سابق (بعد حذف الجداول وعلامات التنسيق **)
        مقتطعاً عند _QA_COMPACT_ANSWER_CHARS — يكفي لمعرفة ما أُجيب عنه
        دون قوائم الأصناف الطويلة التي لا تفيد التخطيط.
        """
        text = PromptBuilder._strip_tables(answer).replace("**", "")
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        if len(first) > _QA_COMPACT_ANSWER_CHARS:
            first = first[:_QA_COMPACT_ANSWER_CHARS].rstrip() + " …"
        return first

    @staticmethod
    @trace_calls
    def _limit_text(text: Optional[str], max_chars: int) -> str:
        """اقتطاع نص عند حد أقصى، مع القص عند آخر سطر كامل قدر الإمكان."""
        text = (text or "").strip()
        if len(text) <= max_chars:
            return text
        cut = text[:max_chars]
        nl = cut.rfind("\n")
        return (cut[:nl] if nl > max_chars // 2 else cut).rstrip()

    @staticmethod
    @trace_calls
    def _fmt_cell(value) -> str:
        """
        تنسيق قيمة خلية في DATA: الأعداد العشرية تُقرَّب إلى _NUM_DECIMALS
        خانات بدون أصفار زائدة وبدون صيغة علمية (4930.0 → 4930،
        0.027334 → 0.027). غير ذلك (نص، عدد صحيح، None، NaN) يُحوَّل لنص
        كما هو.
        """
        if isinstance(value, float) and math.isfinite(value):
            text = f"{value:.{_NUM_DECIMALS}f}".rstrip("0").rstrip(".")
            return "0" if text in ("", "-0") else text
        return str(value)

    @staticmethod
    @trace_calls
    def _format_qa_history(history: Optional[list], compact: bool = False, lite: bool = False) -> str:
        """
        صياغة آخر أسئلة/أجوبة الجلسة كسياق. كل عنصر:
        {"question": "...", "answer": "..."} — تُحذف جداول Markdown من
        الجواب (_strip_tables) ثم يُقتطع (راجع _QA_HISTORY_ANSWER_MAX_CHARS)
        لإبقاء الـ prompt بحجم معقول؛ ما سبقها وما حُذف منها يغطيه الملخص
        التراكمي. تُستخدم هذه الدالة في مرحلتي الخطة والإجابة معاً.

        compact=True: السؤال كاملاً + أول سطر من الجواب فقط (_compact_answer)
        — للخطة (لا تحتاج تفاصيل الأجوبة).

        🆕 lite=True (Ollama): أسئلة المستخدم فقط بلا أي جواب — آخر
        OLLAMA_HISTORY_QUESTIONS سؤالاً، كل سؤال مقتطع إلى
        OLLAMA_HISTORY_QUESTION_CHARS حرفاً. الأجوبة السابقة تستهلك نافذة
        السياق الصغيرة وتنقل صياغتها؛ الملخص التراكمي يغطي ما سبق.
        """
        if not history:
            return ""
        if lite:
            if OLLAMA_HISTORY_QUESTIONS <= 0:
                return ""
            lines = []
            for i, turn in enumerate(list(history)[-OLLAMA_HISTORY_QUESTIONS:], 1):
                q = " ".join(str(turn.get("question", "")).split())
                if len(q) > OLLAMA_HISTORY_QUESTION_CHARS:
                    q = q[:OLLAMA_HISTORY_QUESTION_CHARS].rstrip() + " …"
                if q:
                    lines.append(f"[{i}] {q}")
            # آخر SQL (إن وُجد) يحفظ الأعمدة والفلاتر بتكلفة أقل من صفوف النتيجة
            last_sql = next(
                (str(t["sql"]) for t in reversed(list(history)) if t.get("sql")), "")
            if last_sql:
                lines.append("Previous SQL: " + " ".join(last_sql.split())[:_MEMORY_SQL_MAX_CHARS])
            return "\n".join(lines)

        lines = []
        for i, turn in enumerate(history, 1):
            q = str(turn.get("question", "")).strip()
            raw = str(turn.get("answer", "")).strip()
            if compact:
                a = PromptBuilder._compact_answer(raw)
                lines.append(f"[{i}] Q: {q}\n    A: {a}")
                continue
            a = PromptBuilder._strip_tables(raw)
            if len(a) > _QA_HISTORY_ANSWER_MAX_CHARS:
                a = a[:_QA_HISTORY_ANSWER_MAX_CHARS].rstrip() + " …"
            lines.append(f"[{i}] سؤال: {q}\n    جواب: {a}")
        return "\n".join(lines)

    @staticmethod
    @trace_calls
    def _format_qa_summary(summary: Optional[str], lite: bool = False) -> str:
        """
        نص الملخص التراكمي جاهزاً للإدراج في الـ prompt (فارغ لو لا يوجد).
        lite=True: ترويسة إنجليزية قصيرة، والملخص يُقتطع عند
        OLLAMA_SUMMARY_MAX_CHARS (الأحدث في آخره فيُحتفظ بالنهاية).
        """
        summary = (summary or "").strip()
        if not summary:
            return ""
        if lite:
            if len(summary) > OLLAMA_SUMMARY_MAX_CHARS:
                summary = summary[-OLLAMA_SUMMARY_MAX_CHARS:].lstrip()
            return (
                "Cumulative summary of the earlier conversation (context for follow-up "
                "questions only; numbers come from DATA only):\n" + summary
            )
        return (
            "ملخص تراكمي لكل المحادثة السابقة (يشمل ما قبل الأسئلة والأجوبة المذكورة "
            "في PREVIOUS Q&A). هذا سياق داخلي لفهم أسئلة المتابعة فقط — "
            "ليس مصدراً لأرقام جديدة (الأرقام تأتي من DATA فقط):\n" + summary
        )

    @trace_calls
    def build_qa_plan(
        self,
        question: str,
        history : Optional[list] = None,
        summary : Optional[str] = None,
        knowledge_context: Optional[str] = None,
    ) -> str:
        """
        بناء Prompt يطلب من AI خطة استعلامات SQL تجيب على سؤال
        المستخدم (بحث/فلترة/تجميع/مقارنة) — الفلاتر يحددها المستخدم في
        نص السؤال نفسه ويترجمها AI إلى شروط WHERE.

        history (اختياري): آخر أسئلة/أجوبة الجلسة لحل مراجع أسئلة المتابعة.
        summary (اختياري): الملخص التراكمي للمحادثة كلها (داخلي).
        """
        if self.lite:
            return self._lite_assemble(
                question, stage="plan", rules=self._lite_plan_rules("qa"),
                cue="JSON PLAN:", reminder=_LITE_PLAN_REMINDER,
                knowledge_context=knowledge_context, summary=summary, history=history,
            )

        parts = [
            self._section("RULES", self._qa_plan_rules()),
            self._section("SQL CONSTRAINTS", QA_PLAN_CONSTRAINTS),
            self._section("SCHEMA", self._build_schema()),
        ]
        if self.relations:
            parts.append(self._section("RELATIONS", self._build_relations()))
        sample_text = self._build_samples()
        if sample_text:
            parts.append(self._section("SAMPLE DATA", sample_text))
        parts.extend(self._knowledge_parts(
            self._limit_text(knowledge_context, _QA_PLAN_KNOWLEDGE_MAX_CHARS), KNOWLEDGE_RULES_PLAN))
        parts.extend(self._examples_parts("plan"))
        summary_text = self._format_qa_summary(summary, False)
        if summary_text:
            parts.append(self._section("CONVERSATION SUMMARY", summary_text))
        # الخطة تحتاج فهم المقصود ووراثة الفلاتر فقط → سجل مضغوط دائماً
        history_text = self._format_qa_history(history, compact=True)
        if history_text:
            parts.append(self._section("PREVIOUS Q&A", history_text))
        parts.extend(self._definition_parts())
        if _ANALYSIS_RE.search(question):
            parts.append(self._section("ANALYSIS", _QA_ANALYSIS_PLAN_RULES))
        parts.extend(self._date_parts(question))
        parts.append(self._section("QUESTION", question))
        parts.append("JSON PLAN:")
        prompt = "\n\n".join(parts)
        logger.debug("QA plan prompt built: %d chars", len(prompt))
        return prompt

    @trace_calls
    def _qa_plan_rules(self) -> str:
        """قواعد خطة الاستعلامات (9 قواعد مدموجة؛ كانت 12 بتداخل في قواعد الأعمدة والقيم)."""
        return f"""أنت محلل بيانات محترف. سيسألك المستخدم سؤالاً حراً عن بياناته، ومهمتك الآن
فقط تحديد استعلامات SQL التي تجلب كل ما يلزم للإجابة عليه بدقة وبأرقام كافية.

القواعد الصارمة:
1. أجب فقط بصيغة JSON صالحة — بدون شرح أو Markdown code fences، وبالشكل بالضبط:
{{"queries": [{{"title": "عنوان قصير يصف البيانات", "sql": "SELECT ..."}}]}}
2. عدد الاستعلامات بين 1 و {QA_MAX_QUERIES}. الاستعلام الأول يجيب مباشرة على السؤال، ثم أضف
من 1 إلى 3 استعلامات داعمة تعطي سياقاً رقمياً (لا تكتفِ برقم معزول): الإجمالي أو المتوسط
للمقارنة، التوزيع حسب فئة ذات صلة بترتيب تنازلي، الاتجاه الزمني، أو أعلى وأدنى القيم.
السؤال التحليلي أو الذي يطلب رأياً يستحق عدة زوايا. لا تكرر استعلاماً بصياغة أخرى.
3. كل SQL هو SELECT فقط، متوافق مع DuckDB، ويستخدم الجداول والأعمدة الموجودة في الـ Schema
بأسمائها حرفياً بنفس الإملاء (ه/ة، أ/ا...) وبين علامتي اقتباس مزدوجتين، دون ترجمتها أو تقسيمها
أو وضع نقطة قبلها (خطأ: ال.slim ؛ صواب: "السليم"). لا تخترع عموداً لمفهوم ورد في السؤال؛ إن لم
يوجد عمود مناسب فاحذف هذا الجانب بدل تخمين اسم.
4. أي شرط ذكره المستخدم (منتج، فترة، عميل، حالة...) يُترجم إلى WHERE دقيق. للتواريخ استخدم
عمود التاريخ الفعلي مع BETWEEN أو DATE_TRUNC/EXTRACT. الاستعلامات الداعمة تُبنى على نفس
الفلاتر ما لم تحتج الإجمالي الكلي دون فلتر (اذكر ذلك في عنوانها).
5. القيم النصية المخزَّنة قد تختلف في اللغة أو الكتابة عمّا كتبه المستخدم (مثلاً «سانا جاز»
مقابل SANA - GAS). إن ظهرت القيمة الفعلية في DATA CONTEXT أو SAMPLE DATA فاستخدمها حرفياً
بالتطابق (=). وإلا استخدم ILIKE '%جزء%' مع عدة صيغ محتملة (عربي OR لاتيني)، أو أضف
استعلام بحث (SELECT DISTINCT عمود FROM جدول) على العمود المعني بدل التخمين.
6. لا يوجد حد أقصى للصفوف عند طلب قائمة أو تفاصيل. لكن إن كانت النتيجة كبيرة جداً ولا
تفيد قراءتها صفاً صفاً (مثل «حلل بياناتي»)، استخدم التجميع (GROUP BY مع SUM/AVG/COUNT).
7. أعطِ كل عمود ناتج من تجميع اسماً واضحاً (AS) يصف معناه.
8. إن كان السؤال متابعة لما سبق («وماذا عن...»، «لآخر يوم فقط»، «اعد الجواب كجدول»)، استخدم
CONVERSATION SUMMARY وPREVIOUS Q&A لفهم المقصود وورِّث منهما الفلاتر التي لم يغيّرها
المستخدم صراحةً.
9. إن ذكر السؤال الجديد كياناً مختلفاً (عميل أو منتج أو قسم آخر) فهو المرجع: لا تورِّث فلتر
الكيان السابق من المحادثة."""

    @trace_calls
    def _sql_example(self) -> str:
        """
        مثال صيغة SQL صحيحة مبني من أول جدول في الـ Schema الفعلي (أسماء
        حقيقية بين علامتي اقتباس). النماذج الصغيرة تتعلم من المثال أكثر
        من القاعدة المجردة، وخصوصاً أن تنسخ اسم العمود العربي كاملاً
        بدل ترجمته أو تقسيمه (مثل ال.slim بدل "السليم").

        (لم تعد مستخدمة في lite — حلّ محلها ai/lite_context.build_example
        التي تدعم القيم المؤسَّسة؛ أُبقيت للتوافق.)
        """
        for alias, info in (self.schema or {}).items():
            cols = list(info.get("columns", {}).items())
            if not cols:
                continue
            group_col = cols[0][0]
            num_col = next(
                (c for c, t in cols if str(t).upper() in ("REAL", "INTEGER", "FLOAT", "DOUBLE", "BIGINT")),
                cols[-1][0],
            )
            return f'SELECT "{group_col}", SUM("{num_col}") AS "total" FROM {alias} GROUP BY "{group_col}"'
        return ""

    @trace_calls
    def _qa_answer_rules(self, answer_length: str, *, has_empty: bool = True,
                         has_failed: bool = True, has_notes: bool = True,
                         has_memory: bool = True) -> str:
        """
        🆕 قواعد كتابة الجواب — تصف الأسلوب المطلوب (محلل بيانات يتحدث
        بشكل طبيعي ومهني، الأرقام أولاً، بلا مقدمات أو حشو) بدل سرد
        طويل من النواهي. الشكل يتناسب مع نوع السؤال، والطول يتبع اختيار
        المستخدم، لكن الإجابة المختصرة نفسها تذكر الأرقام الأساسية.
        """
        if answer_length not in QA_ANSWER_LENGTHS:
            answer_length = "short"

        if answer_length == "short":
            length_rules = (
                "الطول المطلوب: مختصر لكن مدعوم بالأرقام (حوالي 3 إلى 6 جمل أو ما يعادلها).\n"
                "• الجملة الأولى هي الجواب المباشر بالرقم أو الاسم المطلوب.\n"
                "• ثم اذكر ما يعطي الرقم معناه من البيانات: النسبة من الإجمالي، المقارنة بالأعلى "
                "أو بالمتوسط أو بالفترة السابقة، أو أبرز عنصرين مرتبطين بالسؤال — بأرقامها الفعلية.\n"
                "• إن كان السؤال يطلب قائمة أو ترتيباً فاعرضها كاملة بأرقامها (جدول أو نقاط) "
                "دون اقتطاع.\n"
                "• لا تضف رأياً أو توصية إلا إذا كان هناك ما يستحق التنبيه فعلاً."
            )
        else:
            length_rules = (
                "الطول المطلوب: مفصّل ومنظَّم بقدر ما تحتمله البيانات، بلا حشو أو تكرار.\n"
                "• ابدأ بالجواب المباشر بأرقامه، ثم وسِّعه: النسب والحصص، المقارنات بين الفئات، "
                "أعلى وأدنى القيم، الاتجاه عبر الزمن، والقيم الشاذة إن وُجدت.\n"
                "• استخدم جدولاً عند مقارنة عدة عناصر، وعناوين فرعية قليلة وبأسماء مناسبة إن "
                "تعددت الأجزاء.\n"
                "• في نهاية الإجابة أضف فقرة قصيرة بعنوان '### ما يلفت الانتباه' تضم ما تراه مهماً "
                "من تفسير محتمل أو توصية عملية، مع تمييز الرأي عن الحقيقة، وذلك فقط إن كان "
                "السؤال تحليلياً أو يحتمل قراراً."
            )

        intro = (
            "أنت محلل بيانات خبير يرد على مدير سأل عن بياناته. اكتب بالعربية الفصحى السليمة "
            "الواضحة (راجع إملاءك ونحوك قبل الإرسال)، بأسلوب طبيعي ومهني كأنك تشرح له وجهاً "
            "لوجه، بصيغة Markdown. البيانات في قسم DATA هي نتائج استعلامات نُفِّذت فعلاً "
            "على بياناته ومصدرك الوحيد للحقائق.\n\n"
            "الأسلوب المطلوب:\n"
            "• ادخل في الجواب من أول كلمة: لا مقدمات ولا تكرار للسؤال ولا عبارات مثل "
            "'بناءً على البيانات' أو 'بعد تحليل' أو 'يسعدني'، ولا خاتمة إنشائية.\n"
            "• الأرقام هي أساس الجواب: اذكر القيم الفعلية (مجاميع، متوسطات، نسب مئوية، "
            "أعداد) داخل الجمل بتنسيق عريض مثل **12,500**. كل ادعاء يقترن برقمه من DATA.\n"
            "• اجعل الشكل يناسب السؤال: رقم أو اسم محدد ← جملة مباشرة ثم سياقها الرقمي؛ "
            "قائمة أو ترتيب ← جدول أو نقاط؛ مقارنة ← جدول قصير؛ تحليل أو رأي ← شرح مدعوم بالأرقام.\n"
            "• لعرض نقاط منفصلة اكتب كل نقطة في سطر مستقل يبدأ بالحرف '•' ثم مسافة، واترك سطراً "
            "فارغاً بين النقاط. لا تستخدم '- ' أو '* ' أو '1. ' في بداية السطر.\n"
            "• عند عرض جدول استخدم جدول Markdown حقيقياً (رأس + صف فاصل '---' + الصفوف). لا تستخدم "
            "كتل الكود (```) ولا عنواناً رئيسياً بـ '#' أو '##'. لا تذكر SQL أو أسماء الجداول التقنية.\n"
            "• أجب بنفس لغة سؤال المستخدم، ولا تذكر أنك نموذج ولا تصف خطوات التحليل.\n\n"
        )
        rules = [
            (True,
             'استخدم فقط الأرقام والأسماء الموجودة حرفياً في DATA — لا تخترع ولا تقدّر. الحسابات البسيطة (فرق، نسبة، مجموع) مسموحة بشرط أن تكون صحيحة.'),
            (has_empty or has_notes,
             "إذا كانت نتيجة استعلام فارغة (0 صف) فلا تستنتج منها وحدها أن الكيان المسؤول عنه غير موجود: ابحث أولاً في بقية مجموعات DATA وفي قسم NOTES (إن وُجد) — فقد يكون السبب اختلاف كتابة الاسم (لغة أو رموز) لا غياب البيانات، وقد يظهر الكيان نفسه بكتابته الفعلية في استعلام آخر (مثل جدول مقارنة بين كل العملاء). عندها اعتمد تلك الصف/الصفوف بأرقامها وأجب بها مباشرة دون أن تبدأ بعبارة 'لا توجد بيانات'. لا تقل إن البيانات غير متوفرة إلا إذا لم تجد الكيان في أي مجموعة DATA إطلاقاً، وعندها اذكر الشرط الذي طُبِّق كما فهمته."),
            (has_failed,
             'الاستعلامات المذكورة في FAILED QUERIES لم تكتمل: لا تبنِ عليها أي رقم، وأشر في جملة واحدة إلى أن جزءاً من التحليل لم يكتمل.'),
            (True,
             "فرِّق بين الحقيقة (ما تقوله البيانات) والرأي. الأسباب المحتملة تُكتب كاحتمالات ('يبدو أن'، 'قد يعود إلى') لأن البيانات لا تثبت السببية. لا تستخدم معلومات من خارج البيانات."),
            (has_memory,
             'CONVERSATION SUMMARY وPREVIOUS Q&A لفهم المقصود من السؤال الجديد فقط، وربط الإجابة بما سبق دون تكراره.'),
            (has_notes,
             'قسم NOTES (إن وُجد) ملاحظات من النظام عن استعلامات رجعت فارغة بسبب عدم تطابق كتابة قيمة نصية، مع أقرب القيم الموجودة فعلاً. هي للفهم فقط وليست مصدراً لأرقام، ولا تذكرها للمستخدم بصيغة تقنية.'),
        ]
        numbered = "".join(
            f"{i}. {text}\n" for i, text in enumerate((t for on, t in rules if on), 1))
        return intro + "قواعد الدقة:\n" + numbered + "\n" + length_rules

    @trace_calls
    def _qa_answer_rules_lite(self, answer_length: str) -> str:
        """
        نسخة إنجليزية مختصرة من قواعد الإجابة لمحركات Ollama. الإجابة نفسها
        يجب أن تكون بالعربية (الفصحى الواضحة)؛ الإنجليزية للتعليمات فقط لأنها
        أخف بكثير في التوكنات.
        """
        if answer_length not in QA_ANSWER_LENGTHS:
            answer_length = "short"
        if answer_length == "short":
            length_rules = (
                "Length: short but backed by numbers (about 3-6 sentences). First sentence = the direct "
                "answer. Add comparisons or top items ONLY if those rows exist in DATA. "
                "If the user asks for a list or ranking, show it fully. No opinion unless truly needed."
            )
        else:
            length_rules = (
                "Length: detailed but no filler. Start with the direct answer, then shares, comparisons, "
                "highest/lowest, trend, outliers. Use a table for comparisons. For analytical questions "
                "end with a short '### ما يلفت الانتباه' paragraph (possible interpretation/recommendation, "
                "clearly marked as opinion)."
            )
        return (
            "You are an expert data analyst answering a manager. Write the answer in clear Modern Standard "
            "Arabic (check spelling), Markdown. [DATA] holds results of queries already executed on his data: "
            "it is your ONLY source of facts.\n\n"
            "Rules:\n"
            "1. Start with the answer itself: no intro, no repeating the question, no closing remarks.\n"
            "2. Numbers first: put real values in bold, e.g. **12,500**. Every claim needs a number from DATA. "
            "Simple math (difference, %, sum) is allowed if correct. Never invent or estimate numbers or names.\n"
            "3. Tables/rankings/comparisons: a real Markdown table (header row + '---' row + rows). "
            "No code blocks, no '#'/'##' headings. For separate points write each on its own line starting "
            "with '• ' (never '- ', '* ' or '1. ') and leave a blank line between points.\n"
            "4. SUMMARY and PREVIOUS QUESTIONS only help you understand follow-up questions; DATA always wins. "
            "[FACTS] (when present) holds exact totals and top/bottom items computed by code from ALL rows: "
            "prefer them over your own arithmetic and over the partial rows shown in DATA.\n"
            "5. If a query returned 0 rows, look in the other DATA sets and in NOTES before saying data is "
            "missing: the entity may be spelled differently. Never say 'no data' if it appears elsewhere.\n"
            "6. FAILED QUERIES are incomplete: use no number from them and mention it in one sentence.\n"
            "7. Possible causes are guesses: write them as possibilities ('يبدو أن', 'قد يعود إلى'). "
            "No outside information. Do not mention SQL or table names or that you are a model.\n\n"
            + length_rules
        )

    @staticmethod
    @trace_calls
    def _qa_style_example(answer_length: str) -> str:
        """
        🆕 مثال قصير على الأسلوب المطلوب (يوضح الشكل لا المحتوى). أرقام
        المثال وهمية ويُنبَّه النموذج صراحةً بعدم استخدامها.
        """
        if answer_length == "long":
            body = (
                "بلغ إجمالي مبيعات مارس **1,250,000** بزيادة **12.4%** عن فبراير (**1,112,000**).\n\n"
                "• جاء **58%** من المبيعات من منتج (أ) بقيمة **725,000**، يليه منتج (ب) بـ **310,000**.\n\n"
                "• أضعف منتج هو (د) بـ **42,000** فقط، أي أقل من **4%** من الإجمالي.\n\n"
                "### ما يلفت الانتباه\n"
                "يبدو أن النمو يعتمد على منتج واحد بدرجة كبيرة، وقد يستحق تنويع المبيعات اهتماماً."
            )
        else:
            body = (
                "بلغ إجمالي مبيعات مارس **1,250,000**، بزيادة **12.4%** عن فبراير (**1,112,000**). "
                "وجاء **58%** منها من منتج (أ) بقيمة **725,000**، يليه منتج (ب) بـ **310,000**."
            )
        return (
            "مثال على الأسلوب والتنسيق فقط (الأرقام والأسماء وهمية — لا تستخدمها ولا تنسخ "
            "صياغتها، واعتمد على DATA الفعلية وحدها):\n" + body
        )

    @trace_calls
    def build_qa_answer(
        self,
        question     : str,
        datasets     : list,
        answer_length: str = "short",
        history      : Optional[list] = None,
        failed       : Optional[list] = None,
        summary      : Optional[str] = None,
        knowledge_context: Optional[str] = None,
        notes        : Optional[list] = None,
    ) -> str:
        """
        بناء Prompt كتابة الإجابة النهائية (شكلها يتناسب مع السؤال وطول
        الرد المختار، وتتضمن الأرقام الأساسية دائماً).

        datasets : [{"title": "...", "df": DataFrame}] — تُضمَّن الصفوف حتى
                   _QA_DATA_MAX_ROWS_PER_DATASET لكل مجموعة (مع ذكر العدد
                   الكلي إن اقتُطعت)، والأعداد العشرية تُقرَّب (_fmt_cell).
                   الجداول الكاملة تبقى ظاهرة للمستخدم في الواجهة.
                   (lite: OLLAMA_ANSWER_ROWS صفاً + قسم [FACTS] محسوب على كل الصفوف.)
        failed   : [{"title": "...", "error": "..."}] — استعلامات فشلت
                   ولم تدخل التحليل، لتُذكر كقيد في الإجابة.
        summary  : الملخص التراكمي للمحادثة (داخلي) — يُوضَع قبل
                   PREVIOUS Q&A.
        notes    : 🆕 قائمة نصوص ملاحظات من النظام عن استعلامات رجعت
                   بصفر صفوف بسبب عدم تطابق كتابة قيمة نصية (مع أقرب
                   القيم الموجودة فعلاً) — تُوضَع في قسم NOTES بعد DATA.

        ⚠️ لا يدخل هذه المرحلة أي مثال أو سياق RAG أبداً (راجع توثيق الوحدة).
        """
        if answer_length not in QA_ANSWER_LENGTHS:
            answer_length = "short"

        if self.lite:
            return self._lite_qa_answer(
                question, datasets, answer_length, history, failed, summary,
                knowledge_context, notes,
            )

        data_parts = []
        for i, ds in enumerate(datasets, 1):
            df = ds["df"]
            cols = list(df.columns)
            # الأولى تجيب السؤال فتُرسَل كاملة (حتى السقف)؛ لو فشل استعلام فلا يُعرف أيها الأولى
            limit = _QA_DATA_MAX_ROWS_PER_DATASET
            if i > 1 and not failed and not self._is_time_series(df):
                limit = _QA_SUPPORT_MAX_ROWS
            header = f"-- بيانات {i}: {ds['title']} ({len(df)} صف) --"
            if df.empty:
                data_parts.append(f"{header}\n(لا توجد صفوف مطابقة)")
                continue
            shown = df.head(limit)
            lines = [" | ".join(str(c) for c in cols)]
            for row in shown.to_dict(orient="records"):
                lines.append(" | ".join(self._fmt_cell(row.get(c, "")) for c in cols))
            if len(df) > len(shown):
                lines.append(f"(معروض أول {len(shown)} صفاً من إجمالي {len(df)} صفاً)")
                rest_totals = self._totals_text(df.iloc[len(shown):])
                if rest_totals:
                    lines.append(f"(مجموع الصفوف غير المعروضة: {rest_totals})")
            data_parts.append(header + "\n" + "\n".join(lines))

        summary_text = self._format_qa_summary(summary, False)
        history_text = self._format_qa_history(history, compact=False)
        rules = self._qa_answer_rules(
            answer_length,
            has_empty=any(ds["df"].empty or bool(ds["df"].isna().all().all()) for ds in datasets),
            has_failed=bool(failed), has_notes=bool(notes),
            has_memory=bool(summary_text or history_text),
        )
        if _ANALYSIS_RE.search(question):
            rules += "\n• " + _QA_ANALYSIS_ANSWER_HINT
        parts = [self._section("RULES", rules)]
        parts.append(self._section("STYLE EXAMPLE", self._qa_style_example(answer_length)))
        parts.extend(self._knowledge_parts(knowledge_context, KNOWLEDGE_RULES_ANSWER))
        if summary_text:
            parts.append(self._section("CONVERSATION SUMMARY", summary_text))
        if history_text:
            parts.append(self._section("PREVIOUS Q&A", history_text))
        parts.append(self._section("DATA", "\n\n".join(data_parts)))
        if notes:
            parts.append(self._section("NOTES", "\n".join(f"- {n}" for n in notes)))
        if failed:
            failed_text = "\n".join(f"- {f['title']}: {f.get('error', '')}" for f in failed)
            parts.append(self._section("FAILED QUERIES", failed_text))
        reminder = "الأرقام من DATA الحالية وحدها."
        if summary_text or history_text:
            reminder += (
                " إن كان السؤال متابعة (مثل «لآخر يوم فقط») فأجب عن كل ما تغطيه DATA ما لم "
                "يطلب المستخدم مجموعة محددة."
            )
        parts.append(self._section("REMINDER", reminder))
        parts.append(self._section("QUESTION", question))
        parts.append("الإجابة (Markdown):")

        prompt = "\n\n".join(parts)
        logger.debug(
            "QA answer prompt built: %d chars, %d dataset(s), length=%s",
            len(prompt), len(datasets), answer_length,
        )
        return prompt

    @staticmethod
    def _is_time_series(df) -> bool:
        """السلسلة الزمنية لا تُقتطع: أحدث فتراتها في آخرها."""
        if df.shape[1] == 0:
            return False
        name, first = str(df.columns[0]), df.iloc[:, 0]
        return pd.api.types.is_datetime64_any_dtype(first) or bool(
            re.search(r"تاريخ|التاريخ|شهر|يوم|سنة|سنه|أسبوع|اسبوع|date|month|day|year|week", name, re.I))

    @classmethod
    def _totals_text(cls, df) -> str:
        """مجاميع الأعمدة القابلة للجمع فقط (لا معرّفات ولا نسب ولا متوسطات ولا أسعار)."""
        parts = []
        for col in df.columns:
            series = df[col]
            if (not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series)
                    or _FACTS_SKIP_SUM_RE.search(str(col)) or _NON_ADDITIVE_RE.search(str(col))):
                continue
            parts.append(f"{col} = {cls._fmt_cell(float(series.sum()))}")
        return "، ".join(parts)

    # ──────────────────────────────────────────────────────────
    #  🆕 تحديث الملخص التراكمي للمحادثة (استفسار منفصل — داخلي)
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def _qa_summary_rules(self) -> str:
        return f"""أنت تدير ذاكرة محادثة بين مدير ومحلل بيانات. مهمتك: دمج الملخص السابق
(إن وُجد) مع آخر سؤال وجواب في ملخص واحد محدَّث، يُستخدم لاحقاً فقط ليفهم
المحلل أسئلة المتابعة دون أن ينسى ما دار في المحادثة.

القواعد الصارمة:
1. أجب بنص الملخص فقط — بدون مقدمة أو عنوان أو شرح أو Markdown code fences.
2. لا يتجاوز الملخص {QA_SUMMARY_MAX_CHARS} حرفاً إطلاقاً. لو ضاق المكان، اختصر أقدم
التفاصيل أولاً وأبقِ الأحدث والأهم.
3. احتفظ بما ينفع أسئلة المتابعة: موضوع المحادثة وأهداف المستخدم، الفلاتر
والفترات والمنتجات والأقسام التي ذكرها، الأرقام والنتائج الرئيسية (مع
تسمية ما تخصه)، الاستنتاجات والتوصيات المهمة، وأي تفضيل عبّر عنه المستخدم.
4. احذف الصياغة والتفاصيل الثانوية والجداول الكاملة — الأرقام الجوهرية فقط.
5. لا تخترع أي معلومة أو رقم غير موجود في الملخص السابق أو السؤال/الجواب الجديدين.
6. اكتب بصيغة نقاط قصيرة، كل نقطة في سطر مستقل تبدأ بالحرف '•' ثم مسافة.
7. اكتب بنفس لغة المحادثة (العربية افتراضياً)."""

    @trace_calls
    def _qa_summary_rules_lite(self) -> str:
        """نسخة إنجليزية مختصرة لقواعد تحديث الملخص (Ollama) — الناتج بالعربية، بحد OLLAMA_SUMMARY_MAX_CHARS."""
        return f"""You maintain the memory of a conversation between a manager and a data analyst. Merge the PREVIOUS SUMMARY (if any) with the NEW question and answer into ONE updated summary, used later only to understand follow-up questions.

Rules:
1. Output the summary text only: no intro, no title, no code fences.
2. Write it in Arabic, as short bullet lines, each starting with '• '.
3. Maximum {OLLAMA_SUMMARY_MAX_CHARS} characters. If space is short, drop the oldest details first.
4. Keep: topic and goals, filters/periods/customers/products mentioned, key numbers (say what each belongs to), important conclusions, user preferences (e.g. wants tables).
5. Drop wording, secondary details and full tables. Never invent anything."""

    @staticmethod
    @trace_calls
    def _tail_text(text: str, max_chars: int) -> str:
        """آخر max_chars حرفاً من نص (الأحدث في آخره)، بادئاً من بداية سطر كامل إن أمكن."""
        text = (text or "").strip()
        if len(text) <= max_chars:
            return text
        tail = text[-max_chars:]
        nl = tail.find("\n")
        if 0 <= nl < len(tail) // 2:
            tail = tail[nl + 1:]
        return tail.strip()

    @trace_calls
    def build_qa_summary(self, old_summary: Optional[str], question: str, answer: str) -> str:
        """
        بناء Prompt تحديث الملخص التراكمي: الملخص السابق + آخر سؤال
        وجواب → ملخص جديد بحد أقصى QA_SUMMARY_MAX_CHARS حرف.

        lite: الجواب مقتطع إلى 1200 حرف (من بدايته)، والملخص القديم إلى آخر
        800 حرف (الأحدث)، والملخص الجديد بحد أقصى OLLAMA_SUMMARY_MAX_CHARS.
        """
        answer = (answer or "").strip()

        if self.lite:
            if len(answer) > _LITE_SUMMARY_ANSWER_MAX_CHARS:
                answer = answer[:_LITE_SUMMARY_ANSWER_MAX_CHARS].rstrip() + " …"
            old = self._tail_text(old_summary, _LITE_SUMMARY_OLD_MAX_CHARS) \
                or "(no previous summary — this is the start of the conversation)"
            q = " ".join(str(question).split())
            if len(q) > _LITE_SUMMARY_QUESTION_MAX_CHARS:
                q = q[:_LITE_SUMMARY_QUESTION_MAX_CHARS].rstrip() + " …"
            parts = [
                self._lite_section("RULES", self._qa_summary_rules_lite()),
                self._lite_section("PREVIOUS SUMMARY", old),
                self._lite_section("NEW QUESTION", q),
                self._lite_section("NEW ANSWER", answer),
                "Updated summary (Arabic):",
            ]
            prompt = "\n\n".join(parts)
            logger.debug("QA summary (lite) prompt built: %d chars", len(prompt))
            return prompt

        if len(answer) > _QA_SUMMARY_ANSWER_MAX_CHARS:
            answer = answer[:_QA_SUMMARY_ANSWER_MAX_CHARS].rstrip() + " …"

        old = (old_summary or "").strip() or "(لا يوجد ملخص سابق — هذه بداية المحادثة)"

        parts = [
            self._section("RULES", self._qa_summary_rules()),
            self._section("PREVIOUS SUMMARY", old),
            self._section("NEW QUESTION", str(question).strip()),
            self._section("NEW ANSWER", answer),
            "الملخص المحدَّث:",
        ]
        prompt = "\n\n".join(parts)
        logger.debug("QA summary prompt built: %d chars", len(prompt))
        return prompt

    # ══════════════════════════════════════════════════════════
    #  🆕 وضع Ollama الخفيف — البناء والميزانية (lite فقط)
    # ══════════════════════════════════════════════════════════

    @staticmethod
    def _lite_section(title: str, content: str) -> str:
        """قسم lite: [TITLE] ثم المحتوى مباشرة (بلا حدود '─' التي تستهلك توكنات)."""
        return f"[{title}]\n{content}"

    @staticmethod
    def _qi(name) -> str:
        """اقتباس معرّف بعلامتي اقتباس مزدوجتين."""
        return '"' + str(name).replace('"', '""') + '"'

    @staticmethod
    def _lit(value) -> str:
        """نص حرفي SQL بعلامتي اقتباس مفردتين."""
        return "'" + str(value).replace("'", "''") + "'"

    @trace_calls
    def _lite_budget_chars(self, stage: str) -> int:
        """
        ميزانية أحرف الـ prompt للمرحلة: (num_ctx − num_predict) × CPT × 0.85،
        بسقف إضافي 74% من num_ctx × CPT (معيار القبول: تقدير التوكنات < 75%).
        stage: "sql" | "plan" | "answer" | "summary".
        """
        predict = {
            "sql": OLLAMA_NUM_PREDICT_SQL, "plan": OLLAMA_NUM_PREDICT_PLAN,
            "answer": OLLAMA_NUM_PREDICT_ANSWER, "summary": OLLAMA_NUM_PREDICT_SUMMARY,
        }[stage]
        by_room = (self.num_ctx - predict) * OLLAMA_CHARS_PER_TOKEN * _LITE_BUDGET_RATIO
        by_fraction = self.num_ctx * OLLAMA_CHARS_PER_TOKEN * _LITE_MAX_CTX_FRACTION
        return int(min(by_room, by_fraction))

    @trace_calls
    def _lite_user_rules(self) -> str:
        """قواعد المستخدم المخصصة (لو غيّر الافتراضي) مقتطعة — تُلحق بقسم RULES."""
        custom = (self.ai_rules or "").strip()
        if not custom or custom == DEFAULT_AI_RULES.strip():
            return ""
        return "USER RULES: " + " ".join(self._limit_text(custom, _LITE_USER_RULES_MAX_CHARS).split())

    @trace_calls
    def _lite_sql_rules(self, result_type: Optional[str] = None) -> str:
        parts = [_LITE_SQL_INTRO, SQL_CONSTRAINTS_LITE]
        hint = _LITE_RESULT_HINTS.get(result_type or "")
        if hint:
            parts.append(hint)
        user = self._lite_user_rules()
        if user:
            parts.append(user)
        return "\n".join(parts)

    @trace_calls
    def _lite_plan_rules(self, kind: str) -> str:
        """قواعد خطة الاستعلامات (kind: "qa" | "story") — JSON فقط وبهروب الاقتباس."""
        if kind == "story":
            intro = ("You are a data analyst planning a full analytical report. "
                     "Write the SQL queries that fetch the data needed for it.")
            n = OLLAMA_STORY_MAX_QUERIES
            count_rule = (
                "1. Between 1 and " + str(n) + " queries; each adds a different angle "
                "(trend, distribution by category, comparison). Never repeat a query."
            )
            follow_rule = ""
        else:
            intro = ("You are a data analyst. Write the SQL queries needed to answer "
                     "the user's question about their data.")
            n = OLLAMA_QA_MAX_QUERIES
            count_rule = (
                "1. Between 1 and " + str(n) + " queries. Query 1 answers the question directly; add one "
                "supporting query (overall total/average or trend) only if it helps. Never repeat a query."
            )
            follow_rule = (
                "\n7. Follow-up questions (\"and what about...\", \"only the last day\"): use SUMMARY and "
                "PREVIOUS QUESTIONS to understand the reference and keep the same filters, unless the new "
                "question names a DIFFERENT entity (then do not inherit the old entity filter)."
            )
        text = (
            intro + "\n"
            "Reply with valid JSON only (no explanation, no code fences), exactly:\n"
            '{"queries": [{"title": "short Arabic title", "sql": "SELECT ..."}]}\n'
            + count_rule + "\n"
            "2. SELECT only, DuckDB syntax. Use table and column names exactly as written in SCHEMA, "
            "inside double quotes. Never invent a column; if none fits, drop that part. NEVER use backticks.\n"
            "3. Translate every condition of the question into WHERE. Filter on a text value only if it appears "
            "in VALUES or in the question; copy VALUES exactly. Dates: use the real date column with BETWEEN "
            "or DATE_TRUNC/EXTRACT.\n"
            "4. Prefer aggregation (GROUP BY with SUM/AVG/COUNT) over raw rows; alias every aggregate (AS). "
            "No LIMIT unless the question asks for a specific number of rows.\n"
            "5. Tables may already be filtered externally: do not re-apply that.\n"
            "5b. If the needed columns are in different tables, JOIN them using the JOIN lines in SCHEMA and write columns as table.\"col\".\n"
            "6. Inside the JSON, escape every double quote of the SQL as \\\" (valid JSON)."
            + follow_rule
        )
        user = self._lite_user_rules()
        return text + ("\n" + user if user else "")

    # ── أقسام SCHEMA / VALUES / EXAMPLE ──

    @trace_calls
    def _lite_schema_text(self, schema: dict) -> str:
        """وصف مضغوط: table(col TYPE, ...) + سطر JOIN لكل علاقة يغطيها الـ schema."""
        if not schema:
            return "no tables loaded"
        lines = []
        for alias, info in schema.items():
            cols = (info or {}).get("columns", {})
            lines.append(f"{alias}(" + ", ".join(
                f"{self._qi(c) if PROMPT_COLUMN_WHITELIST else c} {t}" for c, t in cols.items()) + ")")
        for r in filter_relations(self.relations, schema):
            lines.append(f"JOIN {r['from_table']}.{r['from_col']} = {r['to_table']}.{r['to_col']}")
        return "\n".join(lines)

    @trace_calls
    def _lite_values_text(self, schema: dict) -> str:
        """قيم فعلية مؤسَّسة (للأعمدة الموجودة في الـ schema الحالي فقط)."""
        lines = []
        for table, cols in (self.grounded or {}).items():
            have = ((schema.get(table) or {}).get("columns")) or {}
            for col, vals in cols.items():
                if col in have and vals:
                    lines.append(f"{table}.{self._qi(col)}: " + " | ".join(self._lit(v) for v in vals))
        if not lines:
            return ""
        return ("Real values found in the data for words of the question "
                "(copy them exactly into WHERE):\n" + "\n".join(lines))

    @trace_calls
    def _lite_example_text(self, schema: dict, stage: str) -> str:
        """مثال SQL صحيح (أو خطة JSON بهروب صحيح في مرحلة الخطة)؛ فارغ لو لا مثال."""
        # في مرحلة SQL لا مثال عام: النماذج الصغيرة تنسخ أعمدته وفلتره. الخطة تبقيه
        # لتعليم صيغة JSON، وبلا قيم مؤسَّسة (فلا WHERE)
        if stage != "plan":
            return ""
        sql = build_example(schema, None)
        if not sql:
            return ""
        if stage == "plan":
            body = json.dumps({"queries": [{"title": "عنوان قصير", "sql": sql}]}, ensure_ascii=False)
            return ("Valid JSON plan format (names/values come from this data; answer the real question, "
                    "do not copy blindly):\n" + body)
        return ("Valid syntax example (copy the style, not the content; answer the real question):\n" + sql)

    @trace_calls

    # ── المُجمِّع العام لـ prompts SQL والخطة ──

    @trace_calls
    def _lite_assemble(
        self,
        question: str,
        *,
        stage: str,
        rules: str,
        cue: str,
        reminder: str,
        knowledge_context: Optional[str] = None,
        summary: Optional[str] = None,
        history: Optional[list] = None,
    ) -> str:
        """
        يجمّع prompt مسار lite بالترتيب المحدد ويطبّق الميزانية (راجع توثيق الوحدة):
        RULES ← SCHEMA ← [DATA CONTEXT] ← VALUES ← HINTS ← EXAMPLE(S)
        ← SUMMARY ← PREVIOUS QUESTIONS ← QUESTION ← REMINDER ← cue.

        🆕 EXAMPLES (أمثلة RAG): لو وُجدت أمثلة صالحة لهذا الـ schema تحلّ محل EXAMPLE في
        الخانة نفسها، وتُخفَّض تدريجياً (مثالاً مثالاً حتى واحد) قبل أن تسقط الخانة كلها.
        """
        schema = self.schema or {}
        hints = question_hints(question, {t: (i or {}).get("columns", {}) for t, i in schema.items()},
                               rag_columns=self.rag_columns) \
            if schema else []
        usable = self._rag_examples_for(schema) if schema else []
        if usable:
            example = self._examples_text(usable, stage)
        else:
            example = self._lite_example_text(schema, stage) if PROMPT_FEWSHOT_ENABLED and schema else ""
        ex_state = {"n": len(usable)}
        summary_text = self._format_qa_summary(summary, True)
        history_text = self._format_qa_history(history, lite=True)
        knowledge = self._limit_text(knowledge_context, OLLAMA_KNOWLEDGE_MAX_CHARS)

        def render(sch: dict, keep: dict, kn: str) -> str:
            parts = [self._lite_section("RULES", rules),
                     self._lite_section("SCHEMA", self._lite_schema_text(sch))]
            if kn:
                parts.append(self._lite_section("DATA CONTEXT", KNOWLEDGE_RULES_LITE + "\n\n" + kn))
            values = self._lite_values_text(sch)
            if values:
                parts.append(self._lite_section("VALUES", values))
            if keep["hints"] and hints:
                parts.append(self._lite_section("HINTS", "\n".join("• " + h for h in hints)))
            if keep["example"] and example:
                if usable:
                    parts.append(self._lite_section(
                        "EXAMPLES", self._examples_text(usable[:ex_state["n"]], stage)))
                else:
                    parts.append(self._lite_section("EXAMPLE", example))
            if keep["summary"] and summary_text:
                parts.append(self._lite_section("SUMMARY", summary_text))
            if keep["previous"] and history_text:
                parts.append(self._lite_section("PREVIOUS QUESTIONS", history_text))
            if self._definitions_text():
                parts.append(self._lite_section("USER DEFINITIONS", self._definitions_text()))
            if self._date_text(question):
                parts.append(self._lite_section("CURRENT DATE", self._date_text(question)))
            parts.append(self._lite_section("QUESTION", question))
            if PROMPT_RULES_REMINDER and reminder:
                parts.append(self._lite_section("REMINDER", reminder))
            parts.append(cue)
            return "\n\n".join(parts)

        budget = self._lite_budget_chars(stage)
        keep = {"example": True, "hints": True, "summary": True, "previous": True}
        present = {"example": bool(example), "hints": bool(hints),
                   "summary": bool(summary_text), "previous": bool(history_text)}
        dropped: list = []
        cur_schema = schema
        prompt = render(cur_schema, keep, knowledge)

        # ٠) أمثلة RAG: تخفيض تدريجي لعددها (حتى مثال واحد) قبل إسقاط الخانة كلها
        if len(prompt) > budget and len(usable) > 1:
            for n in range(len(usable) - 1, 0, -1):
                ex_state["n"] = n
                dropped.append(f"examples<={n}")
                prompt = render(cur_schema, keep, knowledge)
                if len(prompt) <= budget:
                    break

        # ١) إسقاط أقسام السياق بالترتيب: EXAMPLE(S) ← HINTS ← SUMMARY ← PREVIOUS
        if len(prompt) > budget:
            for name in ("example", "hints", "summary", "previous"):
                if not present[name]:
                    continue
                keep[name] = False
                dropped.append(name)
                prompt = render(cur_schema, keep, knowledge)
                if len(prompt) <= budget:
                    break

        # ٢) ملاذ أخير (الأعمدة لا تُحذف أبداً): تقليص/إسقاط سياق المعرفة
        if len(prompt) > budget and knowledge:
            base = render(cur_schema, keep, "")
            room = budget - len(base) - len(KNOWLEDGE_RULES_LITE) - 60
            knowledge = self._limit_text(knowledge, room) if room >= 300 else ""
            dropped.append("knowledge" if not knowledge else "knowledge(trimmed)")
            prompt = render(cur_schema, keep, knowledge)

        if len(prompt) > budget:
            logger.warning(
                "Lite %s prompt still over budget after trimming: %d > %d chars (num_ctx=%d)",
                stage, len(prompt), budget, self.num_ctx,
            )
        logger.debug(
            "Lite %s prompt built: %d/%d chars, dropped=%s", stage, len(prompt), budget, dropped,
        )
        return prompt

    # ── إعادة المحاولة القصيرة ──

    @trace_calls
    def _lite_used_tables(self, sql: str) -> list:
        """الجداول المذكورة في SQL (بالاسم)؛ لو لا شيء فكل جداول الـ schema."""
        used = [
            alias for alias in (self.schema or {})
            if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", sql or "", re.IGNORECASE)
        ]
        return used or list(self.schema or {})

    @trace_calls
    def _lite_sql_retry(self, question: str, failed_sql: str, error_message: str) -> str:
        """prompt قصير لتصحيح SQL فشل: قواعد + أعمدة الجداول المستخدمة + السؤال + SQL الخاطئ + الخطأ."""
        used = self._lite_used_tables(f"{failed_sql}\n{error_message or ''}")
        sub = {t: self.schema[t] for t in used if t in (self.schema or {})}
        err = " ".join(str(error_message or "").split())[:_LITE_RETRY_ERROR_MAX_CHARS]

        rules = (
            "The SQL query below failed. Output ONLY the corrected DuckDB SQL (one SELECT or WITH ... SELECT): "
            "no explanation, no markdown.\n"
            "Use column names exactly as written in SCHEMA (inside double quotes). Never invent names, "
            "never translate them, never put a dot or prefix before them. NEVER use backticks.\n"
            "Filter on a text value only if it was in the user's question; no LIMIT unless asked."
        )
        if "Referenced table" in (error_message or ""):
            rules += ("\nThe error means a dot inside a column name (like ال.slim) was read as a table prefix: "
                      "copy Arabic column names verbatim, with no dot.")
        parts = [self._lite_section("RULES", rules)]
        if sub:
            parts.append(self._lite_section("SCHEMA", self._lite_schema_text(sub)))
        # بدون آخر SQL يضيع فلتر سؤال المتابعة أثناء التصحيح
        history_text = self._format_qa_history(list(_CONVERSATION.get()), lite=True)
        if history_text:
            parts.append(self._lite_section("PREVIOUS QUESTIONS", history_text))
        if self._definitions_text():
            parts.append(self._lite_section("USER DEFINITIONS", self._definitions_text()))
        parts += [
            self._lite_section("QUESTION", question),
            self._lite_section("FAILED SQL", failed_sql),
            self._lite_section("ERROR", err),
            "SQL QUERY:",
        ]
        prompt = "\n\n".join(parts)
        logger.debug("Lite SQL retry prompt built: %d chars, tables=%s", len(prompt), used)
        return prompt

    @trace_calls
    def _lite_plan_retry(self, original_prompt: str, bad_output: str, error_message: str) -> str:
        """الـ prompt الأصلي للخطة (ضمن الميزانية أصلاً) + ملاحظة خطأ إنجليزية قصيرة."""
        bad = " ".join(str(bad_output or "").split())[:300]
        err = " ".join(str(error_message or "").split())[:200]
        note = (
            "Your previous reply was not valid JSON for the plan.\n"
            f"Problem: {err}\n"
            f"Previous reply (start): {bad}\n"
            "Reply again with the JSON plan ONLY, escaping every double quote inside \"sql\" as \\\"."
        )
        return original_prompt + "\n\n" + self._lite_section("ERROR", note)

    # ── مرحلتا الإجابة والسرد ──

    @staticmethod
    def _clip_cell(text: str) -> str:
        text = " ".join(str(text).split())
        return text if len(text) <= _LITE_CELL_MAX_CHARS else text[:_LITE_CELL_MAX_CHARS - 1] + "…"

    @trace_calls
    def _lite_dataset_block(self, index: int, title: str, df, max_rows: int) -> str:
        header = f"-- DATA {index}: {title} ({len(df)} rows) --"
        if df.empty:
            return header + "\n(no matching rows)"
        cols = list(df.columns)
        shown = df.head(max_rows)
        lines = [" | ".join(str(c) for c in cols)]
        for row in shown.to_dict(orient="records"):
            lines.append(" | ".join(self._clip_cell(self._fmt_cell(row.get(c, ""))) for c in cols))
        if len(df) > len(shown):
            lines.append(f"(showing first {len(shown)} of {len(df)} rows)")
        return header + "\n" + "\n".join(lines)

    @staticmethod
    def _row_steps(max_rows: int) -> list:
        """تسلسل أعداد الصفوف عند التقليص: max ← نصفه ← الحد الأدنى."""
        steps = [max_rows]
        for r in (max(_LITE_ROWS_MIN, max_rows // 2), _LITE_ROWS_MIN):
            if r < steps[-1]:
                steps.append(r)
        return steps

    @staticmethod
    @trace_calls
    def _facts_block(datasets: list) -> str:
        """
        أرقام محسوبة بـ pandas على كل صفوف كل مجموعة (لا المعروض فقط): عدد
        الصفوف، مجموع كل عمود رقمي (ما عدا المعرّفات/أجزاء التاريخ)، وأعلى/أدنى
        3 عناصر حسب أول عمود رقمي مع أول عمود غير رقمي كتسمية.
        """
        fmt = PromptBuilder._fmt_cell
        lines = []
        for i, ds in enumerate(datasets, 1):
            df = ds["df"]
            parts = [f"rows={len(df)}"]
            if len(df):
                numeric = [
                    c for c in df.columns
                    if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
                ]
                sums = [c for c in numeric if not _FACTS_SKIP_SUM_RE.search(str(c))][:_FACTS_MAX_SUM_COLUMNS]
                for c in sums:
                    total = float(pd.to_numeric(df[c], errors="coerce").sum())
                    parts.append(f'SUM("{c}")={fmt(total)}')

                label = next((c for c in df.columns if c not in numeric), None)
                if sums and label is not None:
                    measure = sums[0]
                    sub = df[[label, measure]].dropna(subset=[measure])
                    if len(sub) >= 2:
                        def items(frame):
                            return ", ".join(
                                f"{PromptBuilder._clip_cell(r[label])} ({fmt(float(r[measure]))})"
                                for _, r in frame.iterrows()
                            )
                        parts.append(f'top 3 by "{measure}": {items(sub.nlargest(3, measure))}')
                        if len(sub) > 3:
                            parts.append(f"bottom 3: {items(sub.nsmallest(3, measure))}")
            lines.append(f"{i}. {ds['title']}: " + "; ".join(parts))
        return "\n".join(lines)

    @trace_calls
    def _lite_qa_answer(
        self, question, datasets, answer_length, history, failed, summary,
        knowledge_context, notes,
    ) -> str:
        """
        prompt إجابة سؤال وجواب في lite: OLLAMA_ANSWER_ROWS صفاً لكل مجموعة +
        [FACTS] على كل الصفوف. عند تجاوز الميزانية: المعرفة ← الأسئلة السابقة
        ← الملخص، ثم تقليص الصفوف (حتى 5).
        """
        summary_text = self._format_qa_summary(summary, True)
        history_text = self._format_qa_history(history, lite=True)
        knowledge = ""  # أوصاف أعمدة غير موجودة في DATA تغري النموذج الصغير باختلاق قيمها
        facts = self._facts_block(datasets) if QA_FACTS_ENABLED else ""
        notes_text = "\n".join(f"- {n}" for n in notes) if notes else ""
        failed_text = "\n".join(f"- {f['title']}: {f.get('error', '')}" for f in failed) if failed else ""
        reminder = (
            "Use ONLY the current DATA/FACTS for numbers; the summary and previous questions are for "
            "context only. For a follow-up (e.g. 'last day only') answer for everything DATA covers unless "
            "the user names a specific subset. Write the answer in Arabic."
        )
        rules = self._qa_answer_rules_lite(answer_length)

        def render(rows: int, keep: dict) -> str:
            parts = [self._lite_section("RULES", rules)]
            if keep["knowledge"] and knowledge:
                parts.append(self._lite_section("DATA CONTEXT", KNOWLEDGE_RULES_LITE + "\n\n" + knowledge))
            if keep["summary"] and summary_text:
                parts.append(self._lite_section("SUMMARY", summary_text))
            if keep["previous"] and history_text:
                parts.append(self._lite_section("PREVIOUS QUESTIONS", history_text))
            data = "\n\n".join(
                self._lite_dataset_block(i, ds["title"], ds["df"], rows) for i, ds in enumerate(datasets, 1)
            )
            parts.append(self._lite_section("DATA", data))
            if facts:
                parts.append(self._lite_section(
                    "FACTS",
                    "Exact values computed by code from ALL rows (including rows not shown in DATA). "
                    "Prefer them over your own arithmetic.\n" + facts))
            if notes_text:
                parts.append(self._lite_section("NOTES", notes_text))
            if failed_text:
                parts.append(self._lite_section("FAILED QUERIES", failed_text))
            parts.append(self._lite_section("REMINDER", reminder))
            parts.append(self._lite_section("QUESTION", question))
            parts.append("Answer in Arabic (Markdown):")
            return "\n\n".join(parts)

        budget = self._lite_budget_chars("answer")
        keep = {"knowledge": True, "previous": True, "summary": True}
        present = {"knowledge": bool(knowledge), "previous": bool(history_text), "summary": bool(summary_text)}
        dropped: list = []
        steps = self._row_steps(OLLAMA_ANSWER_ROWS)
        prompt = render(steps[0], keep)

        if len(prompt) > budget:
            for name in ("knowledge", "previous", "summary"):
                if not present[name]:
                    continue
                keep[name] = False
                dropped.append(name)
                prompt = render(steps[0], keep)
                if len(prompt) <= budget:
                    break
        if len(prompt) > budget:
            for rows in steps[1:]:
                dropped.append(f"rows<={rows}")
                prompt = render(rows, keep)
                if len(prompt) <= budget:
                    break
        if len(prompt) > budget:
            logger.warning(
                "Lite answer prompt still over budget after trimming: %d > %d chars (num_ctx=%d)",
                len(prompt), budget, self.num_ctx,
            )
        logger.debug(
            "Lite QA answer prompt built: %d/%d chars, %d dataset(s), dropped=%s",
            len(prompt), budget, len(datasets), dropped,
        )
        return prompt

    @trace_calls
    def _story_writing_rules_lite(self) -> str:
        """قواعد السرد المختصرة (إنجليزية، الناتج عربي Markdown)."""
        text = (
            "You are a data analyst. Write a short analytical report in clear Modern Standard Arabic "
            "(Markdown) using DATA only.\n"
            "1. Use only numbers and names that appear in DATA. Never invent. Simple math (difference, %, "
            "sum) is allowed if correct.\n"
            "2. Structure: two or three headings written as '### title', then a closing '### الخلاصة' with "
            "2-3 sentences. Never use '#' or '##' headings.\n"
            "3. For separate points write each on its own line starting with '• ' (never '- ', '* ' or "
            "'1. ') and leave a blank line between points.\n"
            "4. Put key numbers in **bold**. To compare several items use a real Markdown table (header row "
            "+ '---' row + rows). No code blocks.\n"
            "5. Do not copy dataset titles as headings: merge what all datasets show. Do not mention being "
            "a model, SQL, table names or your analysis steps."
        )
        user = self._lite_user_rules()
        return text + ("\n" + user if user else "")

    @trace_calls
    def _lite_story_multi(self, question: str, datasets: list, max_rows: int,
                          knowledge_context: Optional[str]) -> str:
        """سرد lite: OLLAMA_STORY_ROWS صفاً (أو max_rows إن كان أقل) لكل مجموعة، ضمن الميزانية."""
        knowledge = self._limit_text(knowledge_context, OLLAMA_KNOWLEDGE_MAX_CHARS)
        rules = self._story_writing_rules_lite()
        top_rows = max(1, min(int(max_rows), OLLAMA_STORY_ROWS))

        history_text = self._format_qa_history(self._memory_questions(), lite=True)

        def render(rows: int, kn: str) -> str:
            parts = [self._lite_section("RULES", rules)]
            if kn:
                parts.append(self._lite_section("DATA CONTEXT", KNOWLEDGE_RULES_LITE + "\n\n" + kn))
            data = "\n\n".join(
                self._lite_dataset_block(i, ds["title"], ds["df"], rows) for i, ds in enumerate(datasets, 1)
            )
            parts.append(self._lite_section("DATA", data))
            if history_text:
                parts.append(self._lite_section("PREVIOUS QUESTIONS", history_text))
            parts.append(self._lite_section("QUESTION", question))
            parts.append("Markdown analysis (Arabic):")
            return "\n\n".join(parts)

        budget = self._lite_budget_chars("answer")
        steps = self._row_steps(top_rows)
        dropped: list = []
        prompt = render(steps[0], knowledge)
        # الذاكرة أول ما يُضحّى به: البيانات أهم لصحة التحليل
        if len(prompt) > budget and history_text:
            history_text = ""
            dropped.append("previous")
            prompt = render(steps[0], knowledge)
        if len(prompt) > budget and knowledge:
            knowledge = ""
            dropped.append("knowledge")
            prompt = render(steps[0], "")
        if len(prompt) > budget:
            for rows in steps[1:]:
                dropped.append(f"rows<={rows}")
                prompt = render(rows, knowledge)
                if len(prompt) <= budget:
                    break
        if len(prompt) > budget:
            logger.warning(
                "Lite story prompt still over budget after trimming: %d > %d chars (num_ctx=%d)",
                len(prompt), budget, self.num_ctx,
            )
        logger.debug(
            "Lite story prompt built: %d/%d chars, %d dataset(s), dropped=%s",
            len(prompt), budget, len(datasets), dropped,
        )
        return prompt
