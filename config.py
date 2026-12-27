"""
config.py
=========
كل الثوابت والإعدادات العامة للتطبيق.
لا يستورد من أي ملف داخلي آخر.

🧹 تنظيف: حُذفت APP_HOST/APP_PORT (Streamlit Community Cloud لا يقرأ
أياً منهما — التشغيل السحابي يتحكم بالمنفذ/العنوان خارج كود التطبيق)
وSTORY_MAX_ROWS (غير مستخدم في أي مكان؛ الثابت الفعلي المستخدَم لتحديد
عدد الصفوف المُرسَلة لـ AI في نص السرد هو STORY_SAMPLE_ROWS_IN_PROMPT).

🆕 نوع نتيجة جديد "qa" (سؤال وجواب / رؤى):
---------------------------------------------
أُضيف "qa" إلى RESULT_TYPES مع ثوابت قسم "سؤال وجواب" أدناه
(QA_MAX_QUERIES, QA_HISTORY_TURNS, QA_SUMMARY_MAX_CHARS,
QA_ANSWER_LENGTHS, QA_DEFAULT_ANSWER_LENGTH) — كلها قابلة للتعديل من
هذا الملف فقط.

🆕 ذاكرة سؤال وجواب داخلية (آخر 10 أسئلة + ملخص تراكمي):
------------------------------------------------------------
QA_HISTORY_TURNS رُفع إلى 10، وأُضيف QA_SUMMARY_MAX_CHARS لتحديد
أقصى طول للملخص التراكمي الذي يحفظ ما سبق الأسئلة العشرة. الذاكرة
والملخص داخليان بالكامل (لا يُعرضان ولا يُعدَّلان من المستخدم) —
يُرسَلان للذكاء الاصطناعي فقط لتكون الردود متابعة للمحادثة.

🆕 Smart Value Resolver (قسم RESOLVER_* أدناه):
------------------------------------------------
ثوابت core/value_resolver.py: حدود عدد المرشحين والعناصر، عتبات
الثقة والتصحيح التلقائي والتشابه الإملائي، وسقف القيم الفريدة التي
تُفحص لعمود واحد. كلها قابلة للتعديل من هذا الملف فقط.

🆕 جودة الـ prompt والمخرجات (قسم PROMPT_* / AI_* أدناه — المرحلة 2):
------------------------------------------------------------------------
درجات حرارة ثابتة للخطة/SQL (0 = حتمي) ولسقف الإجابة النصية، سقف توكنات
ومهلة مستقلان لطلبات الخطة (JSON متعدد الاستعلامات)، تفعيل وضع JSON الأصلي
للمحركات، وأعلام تفعيل قسم FACTS والتحقق من أرقام الإجابة والمثال الآلي
(few-shot) وقائمة الأعمدة البيضاء. كل علم يعيد السلوك السابق لتلك الميزة
عند ضبطه على False.

🆕 أداء محرك الاستعلامات (قسم QUERY_* أدناه):
------------------------------------------------
ثوابت core/query_engine.py: كاش الجداول المحمَّلة (تفعيل/سقف ذاكرة/
مهلة) والتصحيح الاستباقي لأسماء الأعمدة قبل التنفيذ. كل ميزة منها
تُعطَّل بقيمة واحدة هنا للرجوع للسلوك السابق بالضبط.

🆕 وضع Ollama الخفيف (قسم OLLAMA_* / SQL_PREVALIDATE_VALUES أدناه):
--------------------------------------------------------------------
النماذج المحلية الصغيرة (num_ctx≈4096) تهلوس عند طول الـ prompt لأن
Ollama يقتطع بدايته (حيث القواعد). ثوابت هذا القسم تضبط ميزانية الـ
prompt والمخرجات وعدد الجداول/الأعمدة/الصفوف/الاستعلامات لمحرك Ollama
فقط (lite = المحرك OllamaEngine)، وتُستهلك في ai/prompt_builder.py
وai/lite_context.py وai/ai_manager.py وai/ollama.py وcore/knowledge_manager.py.
المحركات السحابية لا تتأثر بها، عدا:
  - SQL_PREVALIDATE_VALUES (فحص القيم قبل التنفيذ — لكل المحركات)
  - VALUE_AUTOPICK_MIN_SCORE (عتبة الاختيار التلقائي في ذلك الفحص)

🆕 طبقة RAG الدلالية (قسم RAG_* أدناه):
------------------------------------------
استرجاع دلالي (Embeddings + بحث لفظي بدمج RRF) يلتقط المرادفات واختلاف
اللغة بين السؤال وأسماء الأعمدة، ويقدّم أمثلة SQL ناجحة مشابهة. RAG
للسياق والفهم فقط: كل رقم في الإجابة يأتي من DuckDB، وكل عمود/قيمة تُسترجَع
يُتحقق من وجودها فعلاً قبل دخول الـ prompt (راجع core/rag_index.py).
  - RAG_ENABLED مفتاح عام للتطبيق، ومعه إعداد المشروع use_rag (متوقف
    افتراضياً). توقُّف أيٍّ منهما يعيد مسار البحث اللفظي وحده.
    تقرأه وحدة rag_index وقت الاستدعاء (لا عند الاستيراد) ليعمل التجاوز
    المؤقت الذي تستعمله أداة القياس core/rag_eval.py.
  - الفهرس يُخزَّن في ملف منفصل (RAG_DB_FILENAME) داخل مجلد المشروع وليس
    في project.db: كل كتابة في project.db تغيّر بصمة file_signature فتُبطل
    كاشات الجداول والفهارس والإعدادات، أما rag.db فلا تراقبه تلك البصمة.
    يُعاد بناؤه تلقائياً إن فُقد ولا يلزم تصديره.
  - التنفيذ على مرحلتين: الأولى أوصاف الأعمدة + أمثلة SQL، والثانية القيم
    الدلالية (ثوابتها RAG_MAX_INDEXED_VALUES وRAG_VALUE_* معرَّفة هنا من الآن
    لكنها لا تُستعمل قبل المرحلة الثانية).
  - عتبات التشابه (RAG_MIN_SCORE وRAG_EXAMPLE_MIN_SCORE وRAG_REL_MARGIN)
    تعتمد على نموذج التضمين: درجات e5 مضغوطة، فالقيم الافتراضية مبدئية
    وتُعايَر من تقرير core/rag_eval.py.
  - RAG_PHRASE_QUERIES/RAG_PHRASE_MAX: تضمين عبارات قصيرة من السؤال بجانب
    السؤال كاملاً (للأعمدة فقط) حتى لا تطغى كلمة شائعة على المقصود.
"""

import os
from pathlib import Path

# ─── مسارات ───────────────────────────────────────────────
BASE_DIR = Path(__file__).parent.resolve()

# يمكن تجاوز مسار التخزين بالكامل عبر متغير بيئة DATALENS_DATA_DIR
# (مفيد لو تم ربط قرص دائم لاحقاً على أي منصة استضافة). افتراضياً
# يبقى السلوك كما هو (مجلد "data" داخل مجلد التطبيق نفسه).
DATA_DIR     = Path(os.environ.get("DATALENS_DATA_DIR", str(BASE_DIR / "data")))
PROJECTS_DIR = DATA_DIR / "projects"
USERS_DB     = DATA_DIR / "users.db"

# إنشاء المجلدات عند الاستيراد
DATA_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

# ─── التطبيق ───────────────────────────────────────────────
APP_NAME    = "DataLens"
APP_ICON    = "📊"
APP_VERSION = "5.1"

# ─── الأمان ────────────────────────────────────────────────
SESSION_EXPIRE_HOURS = 24
BCRYPT_ROUNDS        = 12

# ─── الذكاء الاصطناعي — إعادة المحاولة عند فشل الاتصال ─────
# مدة الانتظار (بالثواني) قبل إعادة المحاولة عند خطأ اتصال بمحرك AI
# نفسه (وليس عند خطأ SQL أو رد فارغ). قابلة للتخصيص لكل مشروع من
# صفحة الإعدادات (تُخزَّن في project settings كـ "retry_delay").
AI_RETRY_DELAY_SECONDS = 5

STORY_TIMEOUT_SECONDS = 45
# مهلة طلبات خطة الاستعلامات (راجع قسم جودة الـ prompt أدناه) — تُعرَّف هنا
# لأن DEFAULT_SETTINGS يحتاجها قبل ذلك القسم
AI_PLAN_TIMEOUT_SECONDS = 120

# مهلة افتراضية أطول للنماذج المحلية؛ تحميل النموذج والتوليد الأول أبطأ عادةً.
OLLAMA_TIMEOUT_SECONDS = 300

# ─── المشروع — قيم افتراضية ────────────────────────────────
DEFAULT_SETTINGS = {
    "ai_engine"  : "gemini",
    "model"      : "gemini-2.5-flash",
    "temperature": 0.1,
    "auto_run"   : True,
    "max_tries"  : 3,
    "timeout"    : 30,
    "ollama_timeout": OLLAMA_TIMEOUT_SECONDS,
    # نافذة سياق Ollama (num_ctx). None = تلقائي (4096، و6144 للنماذج 3b)؛
    # رقم صريح يتغلّب على التلقائي.
    "ollama_num_ctx": None,
    "retry_delay": 10,
    "theme"      : "arctic_light",
    "language"   : "ar",
    "timezone"   : "Africa/Cairo",
    "max_total_wait_seconds": 0,
    "story_max_total_wait_seconds": 0,
    "story_timeout": STORY_TIMEOUT_SECONDS,
    "plan_timeout": AI_PLAN_TIMEOUT_SECONDS,
    "use_knowledge": True,
    "knowledge_auto_refresh": True,
    "knowledge_send_values_to_ai": True,
    "use_rag": False,
    "custom_theme_colors": {
        "primary": "#1E3A5F",
        "accent" : "#2563EB",
        "bg"     : "#0F172A",
        "text"   : "#F8FAFC",
        "card"   : "#1E293B",
    },
}

AI_ENGINES = ["gemini", "groq", "openrouter", "ollama"]

OLLAMA_DEFAULT_URL = "http://localhost:11434"

# ─── أنواع الملفات المقبولة ────────────────────────────────
ALLOWED_EXTENSIONS = [".xlsx", ".xls", ".csv"]

# 🆕 "qa" = سؤال وجواب (رؤى) — راجع قسم QA أدناه.
RESULT_TYPES = [ "qa", "table", "chart", "gauge", "kpi", "story"]
CHART_TYPES = {
    "bar"    : "أعمدة",
    "line"   : "خطي",
    "pie"    : "دائري",
    "area"   : "مساحي",
    "scatter": "متفرق (Scatter)",
}

# ─── سرد قصصي (Story Telling) ──────────────────────────────
STORY_SAMPLE_ROWS_IN_PROMPT = 500  # عدد الصفوف الفعلي المضمّن نصياً في الـ prompt
STORY_MAX_QUERIES = 10 # أقصى عدد استعلام SQL يمكن إنشاؤه

# 🆕 خفض الافتراضي من 6 إلى 4: كل استعلام زائد يطيل توليد الخطة ويزيد فرص
# الخطأ، والمطلوب استعلام يجيب السؤال + واحد/اثنان داعمان فقط.
QA_MAX_QUERIES = 4
QA_SUPPORT_QUERIES_MAX = 2   # أقصى عدد استعلامات داعمة بعد الاستعلام المباشر

QA_HISTORY_TURNS = 10
QA_SUMMARY_MAX_CHARS = 2400
QA_ANSWER_LENGTHS = {
    "short": "مختصرة",
    "long" : "مفصّلة",
}
QA_DEFAULT_ANSWER_LENGTH = "short"

RESOLVER_MAX_CANDIDATES = 8          # أقصى عدد مرشحين يُعرضون لكل قيمة
RESOLVER_MAX_ITEMS = 5               # أقصى عدد قيم يُصحَّحها استعلام واحد
RESOLVER_MIN_SCORE = 0.55            # أدنى درجة ثقة لظهور مرشح (0-1)
RESOLVER_AUTO_SCORE = 0.95           # أدنى درجة للتصحيح التلقائي دون سؤال المستخدم
RESOLVER_FUZZY_MIN = 0.82            # أدنى نسبة تشابه إملائي (SequenceMatcher)
RESOLVER_PARTIAL_MIN_LEN = 3         # أدنى طول للنص حتى يُعتد بالتطابق الجزئي
# إن كان لأفضل مرشح محلي درجة >= هذه القيمة لا يُستدعى AI لاقتراح كتابات بديلة
RESOLVER_LOCAL_SUFFICIENT_SCORE = 0.9
RESOLVER_MAX_AI_ITEMS = 3            # أقصى عدد قيم يُطلب لها كتابات بديلة من AI
RESOLVER_AI_SAMPLE_VALUES = 5        # عدد قيم العمود النموذجية المرسلة لـ AI (لا يُرسل غيرها)
# أقصى عدد قيم فريدة تُقيَّم لعمود واحد؛ الأكبر منه يُقلَّص بفلترة مسبقة
RESOLVER_MAX_DISTINCT_SCANNED = 20000

# ─── جودة الـ prompt والمخرجات (ai/prompt_builder.py + ai/ai_manager.py) ───
# حرارة توليد SQL وخطط الاستعلامات (JSON). 0 = حتمي (أقل هلوسة).
# ⚠️ تُطبَّق على محرك Ollama فقط (المحلي)؛ المحركات السحابية تبقى على حرارة
# المشروع من الإعدادات. None = استخدام حرارة المشروع حتى مع Ollama.
AI_PLAN_TEMPERATURE = 0.0
# سقف حرارة الإجابة النصية (QA/Story/الملخص): الأقل بين حرارة المشروع وهذا
# السقف. ⚠️ يُطبَّق على Ollama فقط؛ السحابي يستخدم حرارة المشروع كما هي.
# None = بلا سقف (حرارة المشروع كما هي).
AI_ANSWER_TEMPERATURE_MAX = 0.2

# سقف توكنات الرد: العادي (SQL/إجابة) وخطط الاستعلامات (JSON أطول وأكثر عرضة للقطع)
AI_DEFAULT_MAX_OUTPUT_TOKENS = 2048
AI_PLAN_MAX_OUTPUT_TOKENS = 4096
# مهلة طلبات الخطة (AI_PLAN_TIMEOUT_SECONDS) معرَّفة أعلى بجوار STORY_TIMEOUT_SECONDS.

# طلب وضع JSON الأصلي من المحرك لطلبات الخطة (Gemini/Groq/OpenAI/Ollama).
# False = الاعتماد على تحليل الرد نصياً فقط كما كان.
AI_JSON_MODE_ENABLED = True

# قسم [COLUMN NAMES] (قائمة بيضاء بأسماء الأعمدة المقتبسة) في prompts SQL والخطة
PROMPT_COLUMN_WHITELIST = True
# مثال few-shot يُولَّد آلياً من schema المشروع نفسه (أول جدول + عمود رقمي + فئوي)
PROMPT_FEWSHOT_ENABLED = True
# تكرار أهم القواعد في سطر أخير بآخر الـ prompt (النماذج تتأثر بآخر ما تقرأ)
PROMPT_RULES_REMINDER = True
# حساب أرقام جاهزة بـ pandas (إجمالي/نسب/أعلى/أدنى) وتمريرها في قسم [FACTS]
# لإجابة سؤال وجواب بدل اعتماد النموذج على الحساب
QA_FACTS_ENABLED = True
# فحص أرقام نص الإجابة مقابل البيانات بعد التوليد؛ عند رقم غير مدعوم تُعاد
# الكتابة مرة واحدة بتنبيه، ثم يُضاف سطر تحذير للمستخدم إن بقي الخلل
QA_ANSWER_VALIDATION_ENABLED = True

# ─── وضع Ollama الخفيف (lite = المحرك OllamaEngine) ─────────
# تقدير عدد الأحرف لكل توكن للنصوص العربية/المختلطة (محافِظ: العربية
# تستهلك توكنات أكثر من الإنجليزية). يُستخدم لحساب ميزانية الـ prompt
# وسقف num_predict قبل الإرسال (لا tokenizer مطابق للنموذج متاح).
OLLAMA_CHARS_PER_TOKEN = 2.2

# سقف توكنات الرد حسب المرحلة (يحل محل AI_PLAN_MAX_OUTPUT_TOKENS=4096 مع Ollama
# كي لا يساوي سقف الرد نافذة السياق كلها)
OLLAMA_NUM_PREDICT_SQL = 300        # استعلام SQL واحد
OLLAMA_NUM_PREDICT_PLAN = 600       # خطة استعلامات (JSON)
OLLAMA_NUM_PREDICT_ANSWER = 700     # إجابة سؤال وجواب / سرد
OLLAMA_NUM_PREDICT_SUMMARY = 350    # تحديث الملخص التراكمي
OLLAMA_NUM_PREDICT_KNOWLEDGE = 900  # طبقتا المعرفة ب وج (JSON)

# تقليص السياق المُرسَل
OLLAMA_MAX_TABLES = 3               # أقصى عدد جداول في schema الـ prompt
OLLAMA_MAX_COLUMNS_PER_TABLE = 10_000   # عملياً بلا حد: كل الأعمدة تُرسَل (لا تحذف عموداً يحتاجه السؤال)
OLLAMA_QA_MAX_QUERIES = 2           # أقصى استعلامات خطة سؤال وجواب
OLLAMA_STORY_MAX_QUERIES = 3        # أقصى استعلامات خطة السرد
OLLAMA_STORY_ROWS = 25              # صفوف كل مجموعة بيانات في prompt السرد
OLLAMA_ANSWER_ROWS = 20             # صفوف كل مجموعة بيانات في prompt الإجابة

# ذاكرة المحادثة في نافذة Ollama: آخر سؤال فقط (أسئلة بلا أجوبة) + الملخص
OLLAMA_HISTORY_QUESTIONS = 1
OLLAMA_HISTORY_QUESTION_CHARS = 150
OLLAMA_SUMMARY_MAX_CHARS = 1000     # أقصى طول للملخص التراكمي مع Ollama
OLLAMA_KNOWLEDGE_MAX_CHARS = 1200   # أقصى طول لقسم DATA CONTEXT مع Ollama

# بذرة توليد ثابتة (مع حرارة 0.0 تعطي نفس الناتج لنفس الـ prompt)
OLLAMA_SEED = 42

# طبقتا المعرفة مع Ollama
OLLAMA_INSIGHT_QUERIES = 2          # استعلامات تخطيط الـ insights (بدل KNOWLEDGE_INSIGHT_QUERIES)
OLLAMA_SEMANTIC_CHUNK_COLUMNS = 6   # أعمدة الجدول في استدعاء الطبقة ب الواحد

# ─── فحص القيم قبل التنفيذ (لكل المحركات) ───────────────────
# تشغيل ValueResolver على الـ SQL قبل تنفيذه لتصحيح قيم نصية لا تطابق
# البيانات (مثل 'سانا جاز' مقابل 'SANA - GAS'). False = الفحص بعد النتيجة
# الفارغة فقط كما كان.
SQL_PREVALIDATE_VALUES = True
# أدنى درجة لاختيار أفضل مرشح تلقائياً في السياقات غير التفاعلية
# (لوحات المعلومات وخطط QA/Story) حين لا يحسم الـ Resolver الاختيار.
VALUE_AUTOPICK_MIN_SCORE = 0.7

# ─── صيانة وأداء project.db (core/project_db.py) ───────────
# كاش get_settings مرتبط ببصمة ملف القاعدة (يُبطَل تلقائياً بأي كتابة).
# False = قراءة الإعدادات من SQLite في كل استدعاء كما كان.
SETTINGS_CACHE_ENABLED = True

# ─── أداء محرك الاستعلامات (core/query_engine.py) ──────────
# كاش الجداول المحمَّلة: خطة QA/Story تنفّذ عدة استعلامات متتالية على
# نفس البيانات، فيُقرأ كل جدول من SQLite مرة واحدة ويُعاد استخدامه ما دام
# project.db لم يتغيّر (يُبطَل تلقائياً ببصمة الملف). False = قراءة كل
# جدول في كل استعلام كما كان قبل التحسين.
QUERY_TABLE_CACHE_ENABLED = True
# سقف ذاكرة الكاش الكلي (ميغابايت) — عند تجاوزه يُخلى الأقدم استخداماً.
# جدول أكبر من السقف وحده لا يُخزَّن أصلاً.
QUERY_TABLE_CACHE_MAX_MB = 256
# مهلة أمان لإدخال الكاش (ثوانٍ) فوق بصمة الملف؛ 0 = بلا مهلة زمنية.
QUERY_TABLE_CACHE_TTL_SECONDS = 600

# تصحيح أسماء الأعمدة المقتبسة قبل التنفيذ الأول (بدل انتظار فشل DuckDB).
# False = الاكتفاء بالتصحيح بعد الفشل فقط (السلوك السابق).
QUERY_PRECORRECT_COLUMNS = True
# أدنى تشابه إملائي (0-1) للثقة بعمود بديل حين لا يوجد تطابق تام بعد
# توحيد الإملاء العربي. أعلى = أحذر (تصحيحات أقل، أمان أكبر).
QUERY_PRECORRECT_MIN_RATIO = 0.85

# ─── طبقة RAG الدلالية (core/rag_index.py) ─────────────────
# المفتاح العام: False = إيقاف RAG لكل المشاريع. True = يقرّر كل مشروع عبر
# إعداد use_rag. أي فشل داخل RAG يُسجَّل ويرجع للمسار اللفظي بلا كسر.
RAG_ENABLED = True

# نموذج التضمين. الصيغة "<backend>:<name>": "st:" = sentence-transformers
# محلي على CPU (الافتراضي؛ لا يزاحم نموذج SQL على ذاكرة كرت الشاشة)،
# و"ollama:" = تضمين عبر Ollama (مثل ollama:bge-m3). تغيير النموذج يُبطل
# المتجهات المخزَّنة تلقائياً ويُعاد تضمينها (يُخزَّن اسم النموذج مع كل صف).
RAG_EMBED_MODEL = "st:intfloat/multilingual-e5-small"

# ملف الفهرس المنفصل داخل مجلد المشروع (بجوار project.db) — راجع توثيق الوحدة.
RAG_DB_FILENAME = "rag.db"

# ── الاسترجاع (المرحلة 1: أوصاف الأعمدة + أمثلة SQL) ──
RAG_TOP_K = 5                    # أقصى أعمدة مسترجعة للسؤال (صغير لنافذة Ollama)
RAG_EXAMPLES_K = 2               # أقصى أمثلة SQL تُحقَن في الـ prompt
# أدنى cosine لقبول عمود دلالياً. ⚠️ درجات e5 مضغوطة (غير المتصل ≈0.70-0.78،
# والمتصل ≥0.80) — الافتراضي مبدئي ويُعايَر من تقرير core/rag_eval.py قبل التفعيل.
RAG_MIN_SCORE = 0.82
# أدنى cosine لقبول مثال SQL. أعلى من عتبة الأعمدة لأن تشابه سؤال بسؤال مرتفع
# بطبيعته (0.78-0.89 حتى لأسئلة غير متصلة).
RAG_EXAMPLE_MIN_SCORE = 0.90
# قاعدة نسبية: لا يُحتفظ إلا بما يقع ضمن هذا الفارق من أعلى درجة
RAG_REL_MARGIN = 0.08
# مرشحان متقاربان (فارقهما أقل من هذا) = غموض: يُدرجان معاً ولا اختيار صامتاً
RAG_AMBIGUITY_MARGIN = 0.03
# ثابت دمج RRF بين الترتيب الدلالي واللفظي
RAG_RRF_K = 60
# أقصى زمن (ثوانٍ) يُسمح به لاسترجاع سؤال واحد؛ بعده يُتخطى RAG لهذا السؤال
RAG_QUERY_BUDGET_SECONDS = 1.5
# تضمين عبارات قصيرة من السؤال (كلمة أو كلمتان) بجانب السؤال كاملاً، ويؤخذ لكل
# عمود أعلى تشابه مع أيٍّ منها. False = السؤال كاملاً فقط.
RAG_PHRASE_QUERIES = True
RAG_PHRASE_MAX = 8               # أقصى عدد عبارات تُضمَّن للسؤال الواحد

# ── الأمثلة (kind=example) ──
RAG_MAX_EXAMPLES_STORED = 300    # سقف الأمثلة المخزَّنة (الأقدم يُخلى أولاً)
RAG_EXAMPLE_MAX_CHARS = 600      # مثال SQL أطول من هذا لا يُحقن (لا يُقتطع SQL أبداً)
RAG_BACKFILL_CHAT_LIMIT = 200    # أقصى سجلات chat_history المقروءة لاستخراج أمثلة سابقة
# False = لا يُقبل مثال فيه literal رقمي/تاريخي (يُراجَع بعد القياس). وعند
# knowledge_send_values_to_ai=False لا تُقبل أمثلة فيها أي قيم نصية أيضاً.
RAG_EXAMPLES_ALLOW_LITERALS = False

# ── القيم الدلالية (المرحلة 2 — معرَّفة الآن ولا تُستعمل قبلها) ──
RAG_MAX_INDEXED_VALUES = 5000    # أقصى قيم تصنيفية مفهرسة للمشروع كله
RAG_VALUE_PHRASES_MAX = 12       # أقصى عبارات من السؤال تُضمَّن للبحث عن القيم
RAG_VALUES_OVERFETCH = 3         # يُجلب k×3 ثم يُرشَّح بالتحقق/فلتر اللوحة ثم يُقتطع إلى k

# ─── الثيمات ───────────────────────────────────────────────
THEMES = {
    "ocean_dark"    : "Ocean Dark",
    "arctic_light"  : "Arctic Light",
    "desert_warm"   : "Desert Warm",
    "forest_green"  : "Forest Green",
    "corporate_gray": "Corporate Gray",
    "custom"        : "🎨 مخصص",
}

# ─── SQL — كلمات محظورة للأمان ────────────────────────────
SQL_FORBIDDEN = [
    "DROP", "DELETE", "INSERT", "UPDATE",
    "ALTER", "CREATE", "TRUNCATE", "EXEC",
]

# ─── حجم النموذج للـ Prompt ───────────────────────────────
SAMPLE_ROWS = 3   # عدد صفوف المثال في الـ Prompt

# ─── لوحات المعلومات (Dashboards) ─────────────────────────
DASHBOARD_GAUGE_COUNT = 4    # عدد الـ Gauges الثابت أعلى كل قالب
DASHBOARD_SLICER_COUNT = 4   # عدد شرائح الفلترة (Slicers) — قابل للتعديل هنا فقط
DASHBOARD_SLICER_VALUES_LIMIT = 200  # أقصى عدد قيم فريدة تُعرض في قائمة اختيار Slicer

COMMON_TIMEZONES = [
    "Asia/Riyadh", "Asia/Dubai", "Asia/Kuwait", "Asia/Qatar",
    "Asia/Bahrain", "Asia/Baghdad", "Asia/Amman", "Asia/Beirut",
    "Asia/Damascus", "Africa/Cairo", "Africa/Casablanca",
    "Africa/Tunis", "Africa/Algiers", "Asia/Jerusalem",
    "Europe/London", "Europe/Paris", "Europe/Berlin",
    "America/New_York", "America/Los_Angeles", "Asia/Tokyo", "UTC",
]

# ─── الذاكرة المعرفية للمشروع (core/knowledge_manager.py) ───
KNOWLEDGE_CONTEXT_MAX_CHARS = 6000            # أقصى طول لقسم DATA CONTEXT في الـ prompt
KNOWLEDGE_TOP_VALUES = 15                     # عدد القيم الفئوية الأكثر تكراراً المخزَّنة لكل عمود
KNOWLEDGE_CATEGORICAL_MAX_DISTINCT = 50       # أعلى كاردينالية تُعتبر فئوية وتُخزَّن قيمها
KNOWLEDGE_MAX_INSIGHTS = 12                   # أقصى عدد insights محفوظة
KNOWLEDGE_INSIGHT_QUERIES = 6                 # أقصى عدد استعلامات يخطّط لها AI لاكتشاف الأنماط
KNOWLEDGE_INSIGHT_SNAPSHOT_ROWS = 20          # صفوف لقطة نتيجة الدليل المخزَّنة مع كل insight
KNOWLEDGE_JOB_STALE_MINUTES = 30              # مهمة running أقدم من هذا تُعتبر ميتة
KNOWLEDGE_MAX_CORRELATIONS = 8                # أقصى أزواج ارتباط مخزَّنة لكل جدول
# سقف توكنات الإجابة النصية (QA/Story/الملخص) للمحركات السحابية. أكبر من
# الافتراضي 2048 لأن نماذج "التفكير" (Gemini 2.5) تستهلك جزءاً من السقف
# قبل كتابة الرد فيُقطع بلا خطأ ظاهر.
AI_ANSWER_MAX_OUTPUT_TOKENS = 8192
OLLAMA_KNOWLEDGE_MAX_CHARS = 9000