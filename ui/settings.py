"""
ui/settings.py
==============
إعدادات المشروع: محرك AI، النموذج، مفتاح API، الثيم، auto-run،
عدد المحاولات، مهلة الاتصال (عامة + مستقلة لـ Story Telling)،
مدة الانتظار، المنطقة الزمنية، والحد الزمني الشامل الاختياري.

مفتاح API:
------------
يبقى مخزَّناً في project.db لكل مشروع تحديداً (api_key_{engine}),
تماماً كالسابق — كل مشروع يحتفظ بمفتاحه الخاص وقابل للتغيير بحرية.
بالإضافة لذلك، عند كل حفظ نُخزِّن نسخة "آخر مفتاح استُخدم" في
users.db (عبر core.auth.AuthManager) — تُستخدم فقط كقيمة افتراضية
تُقترح تلقائياً عند إنشاء مشروع جديد (راجع ui/projects.py)، ولا تحل
محل مفتاح المشروع أو تفرض عليه أي شيء.

محركات AI:
-----------
"gemini" و"ollama" لهما معالجة خاصة (بروتوكول مختلف). أي محرك آخر في
config.AI_ENGINES (حالياً "groq" و"openrouter") يُبنى تلقائياً عبر
ai.engine_registry + OpenAICompatibleEngine — لا حاجة لأي كود إضافي
هنا عند إضافة محرك جديد للسجل مستقبلاً.

الذاكرة المعرفية للمشروع:
----------------------------
قسم في تبويب "⚙️ عام"، وكل مفاتيحه تُحفظ لكل مشروع على حدة:
  - use_knowledge: إضافة ملخص معرفة المشروع إلى الـ prompts.
  - knowledge_auto_refresh: تحديث الطبقتين ب وج بعد رفع الملفات.
  - knowledge_send_values_to_ai: السماح بإرسال قيم فعلية للمحرك.
  - use_rag: البحث الدلالي (RAG) عن الأعمدة وأمثلة SQL المشابهة.
    متوقف افتراضياً. config.RAG_ENABLED هو المفتاح العام على مستوى
    التطبيق: حين يكون False يظهر مفتاح المشروع معطَّلاً ولا يُكتب،
    فتبقى القيمة المحفوظة سابقاً كما هي.

الثيم المخصص (custom):
----------------------------
بالإضافة إلى الثيمات الجاهزة، يمكن للمستخدم اختيار "🎨 مخصص" وتحديد
الألوان الخمسة بحرّية كاملة عبر color_picker (أساسي، تمييز، خلفية،
نص، بطاقة) — تُحفظ في project settings تحت مفتاح "custom_theme_colors"
وتُستخدم تلقائياً في كل صفحات المشروع (الجداول، الرسوم البيانية،
عناصر الإدخال، Story Telling...) بمجرد اختيار "مخصص" كثيم نشط.

بذر الألوان تلقائياً من آخر ثيم نشط:
--------------------------------------------
عند فتح تبويب "🎨 مخصص" لأول مرة (أو عند التبديل إليه من ثيم جاهز لم
يُخصَّص بعد)، تُملأ منتقيات الألوان تلقائياً بنفس ألوان الثيم الذي
كان نشطاً قبل ذلك مباشرة (مثلاً Ocean Dark)، بدل البدء من قيم افتراضية
غير ذات صلة — بحيث يبدأ المستخدم من مظهر مألوف ويُعدّل عليه بدل
البدء من الصفر. راجع _seed_custom_color_pickers أدناه للتفاصيل.

تبويب "🔊 الصوت":
----------------------
إعدادات على مستوى المستخدم (users.db) لا المشروع: تفعيل الصوت، اللغة،
اللهجة، نوع الصوت، السرعة، مزودا STT/TTS ومفاتيحهما، وزر تجربة.
المفاتيح المحفوظة لا تُعرض في الحقول أبداً.

تبويب "🗑️ الحساب":
-----------------------
تبويب مستقل تماماً عن إعدادات المشروع (لا علاقة له بـ project.db)
— يتعامل مباشرة مع core.auth.AuthManager على مستوى المستخدم نفسه:
  - تغيير كلمة المرور: يتطلب كلمة المرور الحالية الصحيحة.
  - حذف الحساب: تأكيد مزدوج (كتابة اسم المستخدم حرفياً + كلمة المرور
    الحالية) قبل تنفيذ AuthManager.delete_account() — عملية لا رجعة
    فيها من واجهة المستخدم (البيانات تُؤرشف مؤقتاً 30 يوماً على مستوى
    الخادم فقط، وليست ميزة استرجاع ذاتية من التطبيق — راجع core/auth.py).
"""


from core.logger_config import trace_calls

import streamlit as st

from ui.common import (
    apply_rtl, apply_theme_css, require_login, require_project, sidebar_header,
    THEME_COLORS, get_chart_theme, apply_plotly_theme, notify,
)
from ai.ai_manager import get_engine
from ai import speech_manager as speech
from core.auth import AuthManager
from config import AI_ENGINES, THEMES, COMMON_TIMEZONES, DEFAULT_SETTINGS, RAG_ENABLED


@trace_calls
def show_settings():
    apply_rtl()
    require_login()
    db = require_project()
    settings = db.get_settings()
    apply_theme_css(settings)
    sidebar_header()

    st.title("⚙️ الإعدادات")
    auth = AuthManager()
    user_id = st.session_state.user_id

    tab_ai, tab_general, tab_theme, tab_voice, tab_account = st.tabs(
        ["🤖 محرك AI", "⚙️ عام", "🎨 الثيم", "🔊 الصوت", "🗑️ الحساب"]
    )

    with tab_ai:
        engine_name = st.selectbox(
            "محرك AI", AI_ENGINES,
            index=AI_ENGINES.index(settings.get("ai_engine", "gemini")) if settings.get("ai_engine", "gemini") in AI_ENGINES else 0,
        )

        if engine_name == "ollama":
            st.warning(
                "⚠️ Ollama محرك محلي يتصل بسيرفر يعمل على جهازك أو شبكتك "
                "المحلية فقط. لن يعمل هذا الخيار إطلاقاً لو كان التطبيق "
                "منشوراً على Streamlit Community Cloud أو أي استضافة "
                "سحابية أخرى — استخدمه فقط عند تشغيل التطبيق محلياً على "
                "جهازك."
            )

        api_key = ""
        ollama_url = settings.get("ollama_url", "http://localhost:11434")
        ollama_timeout = int(settings.get("ollama_timeout", 300))
        if engine_name == "ollama":
            ollama_url = st.text_input("عنوان سيرفر Ollama", value=ollama_url)
            ollama_timeout = st.number_input(
                "مهلة توليد Ollama (ثانية)", 30, 900, ollama_timeout, step=30,
                help="مهلة مستقلة للنماذج المحلية. ابدأ بـ 180 ثانية، وارفعها إذا كان النموذج كبيراً أو يعمل على CPU.",
            )
        else:
            api_key = st.text_input(
                f"مفتاح API لـ {engine_name}",
                value=settings.get(f"api_key_{engine_name}", ""),
                type="password",
                help="خاص بهذا المشروع فقط ويمكن تغييره بحرية. آخر مفتاح "
                     "تحفظه يُقترح تلقائياً كافتراضي عند إنشاء مشروع جديد.",
            )

        c1, c2 = st.columns([3, 1])
        with c2:
            fetch_models = st.button("🔄 جلب النماذج")

        models = []
        if fetch_models:
            engine = get_engine(engine_name, api_key=api_key, ollama_url=ollama_url)
            if engine:
                r = engine.get_models()
                if r["ok"]:
                    models = r["models"]
                    st.session_state["_fetched_models"] = models
                    st.success(f"تم جلب {len(models)} نموذج")
                else:
                    st.error(r["error"])

        models = st.session_state.get("_fetched_models", [])
        current_model = settings.get("model", "")
        if models:
            idx = models.index(current_model) if current_model in models else 0
            model = st.selectbox("النموذج", models, index=idx)
        else:
            model = st.text_input("النموذج (اكتب الاسم يدوياً)", value=current_model)

        temperature = st.slider("درجة الحرارة (Temperature)", 0.0, 2.0, float(settings.get("temperature", 0.1)), 0.05)

        st.markdown("**قواعد AI العامة (System Prompt مخصص، اختياري)**")
        ai_rules = st.text_area("اترك فارغاً لاستخدام القواعد الافتراضية", value=settings.get("ai_rules", "") or "")

        if st.button("💾 حفظ إعدادات AI"):
            updates = {
                "ai_engine": engine_name,
                "model": model,
                "temperature": temperature,
                "ai_rules": ai_rules or None,
            }
            if engine_name == "ollama":
                updates["ollama_url"] = ollama_url
                updates["ollama_timeout"] = ollama_timeout
            else:
                updates[f"api_key_{engine_name}"] = api_key
            db.save_settings(updates)

            # مزامنة نسخة "آخر مفتاح استُخدم" في users.db — فقط
            # كاقتراح افتراضي لمشاريع جديدة مستقبلاً، لا يمس هذا المشروع
            if engine_name != "ollama" and api_key:
                auth.save_api_key(user_id, engine_name, api_key, model)

            st.success("تم الحفظ")

    with tab_general:
        auto_run = st.toggle("تشغيل الكود تلقائياً (Auto Run)", value=bool(settings.get("auto_run", True)))
        max_tries = st.number_input("عدد المحاولات عند الخطأ", 1, 10, int(settings.get("max_tries", 3)))
        timeout = st.number_input("مهلة الاتصال لتوليد SQL (ثانية)", 5, 300, int(settings.get("timeout", 30)))

        # مهلة منفصلة لمرحلة السرد — مستقلة تماماً عن مهلة SQL أعلاه.
        # الافتراضي أقل عمداً حتى يفشل الاستدعاء الأول بسرعة ويُعاد
        # المحاولة، بدل انتظار طويل قبل الفشل ثم النجاح في المحاولة
        # الثانية (وهو ما كان يجعل Story Telling يبدو معطّلاً عملياً).
        story_timeout = st.number_input(
            "مهلة الاتصال لمرحلة التحليل النصي — Story Telling (ثانية)",
            5, 300, int(settings.get("story_timeout", 45)),
            help="مستقلة تماماً عن مهلة توليد SQL أعلاه. لو كانت مهلة SQL "
                 "مضبوطة على قيمة كبيرة (مثلاً 100 ثانية)، فإن استخدام نفس "
                 "القيمة لمرحلة السرد يجعل أي استدعاء بطيء يبدو متجمداً "
                 "لفترة طويلة قبل إعادة المحاولة تلقائياً. قيمة أصغر هنا "
                 "(30-45 ثانية) تجعل الفشل والمحاولة التالية أسرع بكثير.",
        )

        retry_delay = st.number_input(
            "مدة الانتظار قبل إعادة المحاولة عند فشل الاتصال (ثانية)",
            0, 120, int(settings.get("retry_delay", 10)),
            help="يُستخدم فقط عند فشل الاتصال بمحرك AI نفسه (وليس عند خطأ SQL). "
                 "مع كل محاولة فاشلة يُنتظر هذا القدر من الوقت قبل إعادة المحاولة. "
                 "يُطبَّق على مرحلتي SQL والسرد معاً.",
        )

        st.markdown("**⏱️ حد زمني إجمالي (اختياري)**")
        st.caption(
            "0 = بدون حد (السلوك الافتراضي: تُستهلك كل المحاولات مع كامل مدة "
            "الانتظار بينها). لو ضُبط بقيمة أكبر من صفر، تتوقف إعادة المحاولة "
            "فوراً عند تجاوز هذا الحد الكلي حتى لو تبقّت محاولات ضمن الحد "
            "الأقصى للمحاولات أعلاه."
        )
        max_total_wait = st.number_input(
            "الحد الزمني الإجمالي لتوليد SQL (ثانية، 0 = بدون حد)",
            0, 3600, int(settings.get("max_total_wait_seconds", 0)),
        )
        story_max_total_wait = st.number_input(
            "الحد الزمني الإجمالي للتحليل النصي — Story Telling (ثانية، 0 = بدون حد)",
            0, 3600, int(settings.get("story_max_total_wait_seconds", 0)),
            help="مستقل عن الحد أعلاه لأن السرد النصي يحتاج استدعاءين "
                 "متتاليين (توليد SQL ثم توليد النص) وطبيعته الزمنية مختلفة.",
        )

        st.markdown("**🧠 الذاكرة المعرفية للمشروع**")
        use_knowledge = st.toggle(
            "استخدام الذاكرة المعرفية في الـ prompts", value=bool(settings.get("use_knowledge", True)),
            help="يُضاف ملخص معرفة المشروع (أوصاف الأعمدة، المرادفات، طرق التجميع) إلى أسئلة SQL والتحليل.",
        )
        knowledge_auto_refresh = st.toggle(
            "تحديث الذاكرة (الطبقتين ب وج) تلقائياً بعد رفع/تحديث الملفات",
            value=bool(settings.get("knowledge_auto_refresh", True)),
            help="الطبقة الإحصائية (أ) تعمل دائماً بدون AI. الطبقتان ب وج تستهلكان استدعاءات AI.",
        )
        knowledge_send_values = st.toggle(
            "السماح بإرسال قيم فعلية من بياناتك للذكاء الاصطناعي",
            value=bool(settings.get("knowledge_send_values_to_ai", True)),
        )
        # مفتاح المشروع لا يعمل إلا مع المفتاح العام في config، فيُعطَّل بدونه
        use_rag = st.toggle(
            "تفعيل البحث الدلالي (RAG)",
            value=bool(RAG_ENABLED and settings.get("use_rag", False)),
            disabled=not RAG_ENABLED,
            help="يربط كلمات السؤال بالأعمدة المقصودة حتى لو اختلف اللفظ أو اللغة، ويستفيد من "
                 "استعلامات ناجحة مشابهة. يعمل على كتابة SQL فقط؛ الأرقام تأتي من بياناتك. "
                 "يحتاج مكتبة sentence-transformers أو نموذج تضمين في Ollama.",
        )
        if not RAG_ENABLED:
            st.caption("البحث الدلالي متوقف على مستوى التطبيق (RAG_ENABLED = False في config.py).")
        st.warning(
            "🔒 خصوصية: عند التفعيل تُرسَل للمحرك الخارجي عيّنات صفوف وقيم فئوية وأكثر القيم تكراراً ولقطات "
            "من نتائج الاستعلامات لبناء الذاكرة. عند الإيقاف تُرسَل أسماء الأعمدة والإحصاءات فقط، وتُعطَّل "
            "طبقة الـ Insights (ج) كلياً."
        )
        st.markdown("**🌍 المنطقة الزمنية**")
        current_tz = settings.get("timezone", "Asia/Riyadh")
        tz_options = COMMON_TIMEZONES if current_tz in COMMON_TIMEZONES else [current_tz] + COMMON_TIMEZONES
        timezone_choice = st.selectbox(
            "تُستخدم لعرض كل التواريخ والأوقات في التطبيق (آخر تحديث للوحات، "
            "سجل المحادثة...). التخزين الداخلي يبقى UTC دائماً.",
            tz_options, index=tz_options.index(current_tz),
        )

        if st.button("💾 حفظ الإعدادات العامة"):
            general = {
                "auto_run": auto_run,
                "max_tries": max_tries,
                "timeout": timeout,
                "story_timeout": story_timeout,
                "retry_delay": retry_delay,
                "max_total_wait_seconds": max_total_wait,
                "story_max_total_wait_seconds": story_max_total_wait,
                "timezone": timezone_choice,
                "use_knowledge": use_knowledge,
                "knowledge_auto_refresh": knowledge_auto_refresh,
                "knowledge_send_values_to_ai": knowledge_send_values,
            }
            # المفتاح المعطَّل لا يُكتب حتى لا يمحو اختيار المشروع المحفوظ
            if RAG_ENABLED:
                general["use_rag"] = use_rag
            db.save_settings(general)
            st.success("تم الحفظ")

    with tab_theme:
        _render_theme_tab(db, settings)

    with tab_voice:
        _render_voice_tab(auth, user_id)

    with tab_account:
        _render_account_tab(auth, user_id)


# ──────────────────────────────────────────────────────────────
#  تبويب الصوت — على مستوى المستخدم (users.db)
# ──────────────────────────────────────────────────────────────

@trace_calls
def _voice_select(label: str, options: dict, current: str, key: str, **kwargs) -> str:
    keys = list(options)
    return st.selectbox(label, keys, index=keys.index(current),
                        format_func=lambda k: options[k], key=key, **kwargs)


def _voice_key_input(auth: AuthManager, user_id: str, provider: str, label: str):
    """
    حقل مفتاح لا يعرض المحفوظ. يرجع: None (لا تغيير) أو "" (مسح) أو
    المفتاح الجديد. بلا trace_calls لأنه يُرجع مفتاحاً.
    """
    saved = bool(auth.get_voice_key(user_id, provider, fallback=False))
    typed = st.text_input(
        label, type="password", key=f"voice_key_{provider}",
        placeholder="يوجد مفتاح محفوظ — اتركه فارغاً للإبقاء عليه" if saved else "",
    ).strip()
    if not saved and provider != "azure":
        if auth.get_voice_key(user_id, provider):
            st.caption("سيُستخدم مفتاح محرك AI المحفوظ لديك ما لم تُدخل مفتاحاً هنا.")
    if saved and st.checkbox("حذف المفتاح المحفوظ", key=f"voice_del_{provider}"):
        return ""
    return typed or None


@trace_calls
def _render_voice_tab(auth: AuthManager, user_id: str):
    saved = speech.normalize_settings(auth.get_voice_settings(user_id))
    st.caption("هذه الإعدادات خاصة بحسابك وتسري على كل مشروعاتك.")

    enabled = st.toggle("تفعيل التفاعل الصوتي في المحادثة", value=saved["enabled"], key="voice_enabled")

    c1, c2, c3 = st.columns(3)
    with c1:
        language = _voice_select("اللغة", speech.LANGUAGES, saved["language"], "voice_language")
    with c2:
        dialect = _voice_select("اللهجة العربية", speech.DIALECTS, saved["dialect"],
                                "voice_dialect", disabled=language != "ar")
    with c3:
        gender = _voice_select("نوع الصوت", speech.GENDERS, saved["gender"], "voice_gender")
    if language == "ar" and dialect == "egyptian":
        st.caption("اللهجة تغيّر نطق الصوت فقط، ولا تحوّل نص الإجابة إلى العامية.")
    speed = st.slider("سرعة النطق", speech.MIN_SPEED, speech.MAX_SPEED,
                      saved["speed"], 0.05, key="voice_speed")

    st.markdown("**🎙️ تحويل الصوت إلى نص**")
    stt_provider = _voice_select("المزود", speech.STT_PROVIDERS, saved["stt_provider"], "voice_stt")
    stt_model = st.text_input(
        "النموذج (اختياري)",
        value=saved["stt_model"] if stt_provider == saved["stt_provider"] else "",
        placeholder=speech.DEFAULT_STT_MODELS[stt_provider],
        key=f"voice_model_{stt_provider}",
    ).strip()
    keys = {stt_provider: _voice_key_input(
        auth, user_id, stt_provider, f"مفتاح {speech.STT_PROVIDERS[stt_provider]}")}

    st.markdown("**🔊 تحويل النص إلى صوت**")
    tts_provider = _voice_select("المزود", speech.TTS_PROVIDERS, saved["tts_provider"], "voice_tts")
    azure_region = saved["azure_region"]
    if tts_provider == "azure":
        azure_region = st.text_input("منطقة Azure (مثل westeurope)", value=azure_region,
                                     key="voice_region").strip().lower()
        keys["azure"] = _voice_key_input(auth, user_id, "azure", "مفتاح Azure Speech")
    else:
        st.caption("مجاني بلا مفتاح، لكنه خدمة غير رسمية قد تتوقف مؤقتاً. البديل الرسمي: Azure Speech.")

    st.info("🔒 عند استخدام الصوت يُرسَل تسجيلك إلى مزود التحويل إلى نص، ونص الملخص "
            "(وقد يتضمن أرقاماً من بياناتك) إلى مزود النطق.")

    current = speech.normalize_settings({
        "enabled": enabled, "language": language, "dialect": dialect, "gender": gender,
        "speed": speed, "stt_provider": stt_provider, "stt_model": stt_model,
        "tts_provider": tts_provider, "azure_region": azure_region,
    })

    b1, b2 = st.columns(2)
    with b1:
        test = st.button("▶️ تجربة الصوت", key="voice_test", width="stretch")
    with b2:
        save = st.button("💾 حفظ إعدادات الصوت", key="voice_save", type="primary", width="stretch")

    if test:
        api_key = ""
        if tts_provider == "azure":
            api_key = keys.get("azure") or auth.get_voice_key(user_id, "azure")
        with st.spinner("جاري توليد الصوت..."):
            r = speech.synthesize(speech.sample_text(current), current, api_key)
        if r["ok"]:
            st.audio(r["audio"], format=r["mime"], autoplay=True)
        else:
            st.error(r["error"])

    if save:
        r = auth.save_voice_settings(user_id, current, keys)
        if r["ok"]:
            st.success("تم حفظ إعدادات الصوت")
        else:
            st.error(r["error"])


# ──────────────────────────────────────────────────────────────
#  تبويب الحساب — أربعة أقسام: كلمة المرور / البريد الإلكتروني /
#  بيانات المستخدم / حذف الحساب. لا يلمس project.db إطلاقاً — يتعامل
#  مباشرة مع core.auth.AuthManager على مستوى الحساب نفسه.
# ──────────────────────────────────────────────────────────────

_ACCOUNT_SECTIONS = [
    "🔑 تعديل كلمة السر",
    "📧 تعديل البريد الإلكتروني",
    "👤 تعديل بيانات المستخدم",
    "🗑️ حذف الحساب",
]


@trace_calls
def _render_account_tab(auth: AuthManager, user_id: str):
    """قائمة أقسام الحساب — راديو أفقي بدل تبويبات متداخلة (Streamlit
    لا يدعم تداخل st.tabs داخل st.tabs بشكل موثوق)."""
    section = st.radio(
        "قسم الحساب", _ACCOUNT_SECTIONS,
        horizontal=True, label_visibility="collapsed",
        key="_account_section_choice",
    )
    st.divider()

    if section == "🔑 تعديل كلمة السر":
        _render_change_password_section(auth, user_id)
    elif section == "📧 تعديل البريد الإلكتروني":
        _render_email_section(auth, user_id)
    elif section == "👤 تعديل بيانات المستخدم":
        _render_profile_section(auth, user_id)
    else:
        _render_delete_account_section(auth, user_id)


@trace_calls
def _render_change_password_section(auth: AuthManager, user_id: str):
    st.subheader("🔑 تغيير كلمة المرور")
    with st.form("change_password_form"):
        old_password = st.text_input("كلمة المرور الحالية", type="password")
        new_password = st.text_input("كلمة المرور الجديدة", type="password")
        confirm_password = st.text_input("تأكيد كلمة المرور الجديدة", type="password")
        submitted = st.form_submit_button("💾 تغيير كلمة المرور")
        if submitted:
            if new_password != confirm_password:
                st.error("كلمتا المرور الجديدتان غير متطابقتين")
            else:
                r = auth.change_password(user_id, old_password, new_password)
                if r["ok"]:
                    notify("تم تغيير كلمة المرور بنجاح", kind="success")
                else:
                    st.error(r["error"])


@trace_calls
def _render_email_section(auth: AuthManager, user_id: str):
    """
    عرض البريد الحالي وحالة توثيقه + إرسال/إدخال رمز تأكيد للبريد
    الحالي (لو غير موثّق)، بالإضافة إلى نموذج مستقل لطلب تغيير البريد
    إلى عنوان جديد (يتطلب تأكيد الرمز المُرسَل للعنوان الجديد نفسه).
    """
    st.subheader("📧 البريد الإلكتروني")

    if not auth.is_email_configured():
        st.warning(
            "⚠️ خادم البريد (SMTP) غير مضبوط على هذا السيرفر حالياً — "
            "إرسال رموز التحقق لن يعمل حتى يُضبط من مدير النظام. "
            "يمكنك تعديل البريد لاحقاً بمجرد تفعيل الخادم."
        )

    info = auth.get_user_info(user_id) or {}
    current_email = info.get("email", "")
    is_verified = info.get("email_verified", False)

    if current_email:
        badge = "✅ موثّق" if is_verified else "⚠️ غير موثّق"
        st.caption(f"البريد الحالي: **{current_email}** — {badge}")

        if not is_verified:
            c1, c2 = st.columns([1, 2])
            with c1:
                if st.button("📩 إرسال رمز تأكيد", key="send_verify_current_email"):
                    r = auth.send_verification_code(user_id)
                    if r["ok"]:
                        notify("تم إرسال رمز التأكيد إلى بريدك", kind="success")
                    else:
                        st.error(r["error"])
            with c2:
                with st.form("verify_current_email_form"):
                    code = st.text_input("رمز التأكيد (6 أرقام)")
                    if st.form_submit_button("✅ تأكيد"):
                        r = auth.verify_email(user_id, code)
                        if r["ok"]:
                            notify("تم توثيق البريد الإلكتروني بنجاح", kind="success")
                            st.rerun()
                        else:
                            st.error(r["error"])
    else:
        st.caption("لا يوجد بريد إلكتروني مسجَّل بعد على هذا الحساب.")

    st.divider()
    st.markdown("**تغيير البريد الإلكتروني**" if current_email else "**إضافة بريد إلكتروني**")
    st.caption("يُرسَل رمز تأكيد إلى العنوان الجديد؛ لا يتغيّر البريد فعلياً إلا بعد إدخال الرمز الصحيح.")

    c1, c2 = st.columns([2, 1])
    with c1:
        new_email = st.text_input("البريد الإلكتروني الجديد", key="new_email_input")
    with c2:
        st.write("")
        st.write("")
        if st.button("📩 إرسال رمز إلى البريد الجديد", key="send_change_email_code"):
            if not new_email.strip():
                notify("الرجاء إدخال البريد الإلكتروني الجديد", kind="warning")
            else:
                r = auth.request_email_change(user_id, new_email)
                if r["ok"]:
                    notify("تم إرسال رمز التأكيد إلى البريد الجديد", kind="success")
                else:
                    st.error(r["error"])

    with st.form("confirm_change_email_form"):
        confirm_code = st.text_input("رمز تأكيد البريد الجديد")
        if st.form_submit_button("✅ تأكيد وتغيير البريد"):
            r = auth.confirm_email_change(user_id, confirm_code)
            if r["ok"]:
                notify(f"تم تغيير البريد الإلكتروني إلى {r['email']}", kind="success")
                st.rerun()
            else:
                st.error(r["error"])


@trace_calls
def _render_profile_section(auth: AuthManager, user_id: str):
    """تعديل بيانات المستخدم — حالياً اسم المستخدم فقط."""
    st.subheader("👤 بيانات المستخدم")
    current_username = st.session_state.get("username", "")

    with st.form("update_username_form"):
        st.caption(f"اسم المستخدم الحالي: **{current_username}**")
        new_username = st.text_input("اسم المستخدم الجديد", value=current_username)
        submitted = st.form_submit_button("💾 حفظ")
        if submitted:
            if new_username.strip().lower() == current_username:
                notify("لم يتغيّر اسم المستخدم", kind="info")
            else:
                r = auth.update_username(user_id, new_username)
                if r["ok"]:
                    st.session_state.username = r["username"]
                    notify("تم تحديث اسم المستخدم بنجاح", kind="success")
                    st.rerun()
                else:
                    st.error(r["error"])


@trace_calls
def _render_delete_account_section(auth: AuthManager, user_id: str):
    st.subheader("⚠️ حذف الحساب نهائياً")
    st.error(
        "هذا الإجراء يحذف حسابك وكل مشاريعك المرتبطة به فوراً من إمكانية "
        "الوصول. تُحتفظ نسخة أرشيفية على الخادم لمدة 30 يوماً كشبكة أمان "
        "من الحذف الخاطئ فقط (وليست ميزة استرجاع ذاتية من التطبيق)، ثم "
        "تُحذف نهائياً وبلا رجعة. سيتم تسجيل خروجك فوراً عند التنفيذ."
    )

    username = st.session_state.get("username", "")
    with st.form("delete_account_form"):
        confirm_username = st.text_input(
            f"اكتب اسم المستخدم «{username}» لتأكيد الحذف",
        )
        confirm_password = st.text_input("كلمة المرور الحالية", type="password")
        submitted = st.form_submit_button("🗑️ حذف الحساب نهائياً", type="primary")
        if submitted:
            if confirm_username.strip().lower() != username.strip().lower():
                st.error("اسم المستخدم المكتوب لا يطابق اسم المستخدم الحالي")
            elif not confirm_password:
                st.error("الرجاء إدخال كلمة المرور للتأكيد")
            else:
                r = auth.delete_account(user_id, confirm_password)
                if r["ok"]:
                    for key in list(st.session_state.keys()):
                        del st.session_state[key]
                    st.success("تم حذف الحساب. سيتم تسجيل خروجك الآن.")
                    st.rerun()
                else:
                    st.error(r["error"])

# ──────────────────────────────────────────────────────────────
#  تبويب الثيم — ثيمات جاهزة + ثيم مخصص بالكامل
# ──────────────────────────────────────────────────────────────

_COLOR_FIELDS = [
    ("primary", "اللون الأساسي (العناوين والأزرار الرئيسية)"),
    ("accent", "لون التمييز (الأزرار، الروابط، الرسوم البيانية)"),
    ("bg", "لون الخلفية"),
    ("text", "لون النص"),
    ("card", "لون البطاقات والشريط الجانبي"),
]

_SEED_MARKER_KEY = "_custom_theme_seed_signature"


@trace_calls
def _render_theme_tab(db, settings: dict):
    current_theme = settings.get("theme", "ocean_dark")
    theme_key = st.radio(
        "اختر الثيم",
        list(THEMES.keys()),
        format_func=lambda k: THEMES[k],
        index=list(THEMES.keys()).index(current_theme) if current_theme in THEMES else 0,
    )

    if theme_key == "custom":
        _render_custom_theme_editor(db, settings)
    else:
        _render_preset_theme_preview(db, theme_key)


@trace_calls
def _render_preset_theme_preview(db, theme_key: str):
    """معاينة ثيم جاهز (ألوانه ثابتة — للعرض فقط، غير قابلة للتعديل)."""
    colors = THEME_COLORS.get(theme_key, {})
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.color_picker("الأساسي", colors.get("primary", "#1E3A5F"), disabled=True)
    c2.color_picker("التمييز", colors.get("accent", "#2563EB"), disabled=True)
    c3.color_picker("الخلفية", colors.get("bg", "#0F172A"), disabled=True)
    c4.color_picker("النص", colors.get("text", "#F8FAFC"), disabled=True)
    c5.color_picker("البطاقة", colors.get("card", "#FFFFFF"), disabled=True)

    st.caption("👀 معاينة فورية للثيم المختار قبل الحفظ:")
    apply_theme_css(theme_key)
    _render_theme_preview_sample({"theme": theme_key})

    if st.button("💾 حفظ الثيم"):
        db.save_settings({"theme": theme_key})
        st.success("تم الحفظ وتطبيقه على كل صفحات التطبيق فوراً")
        st.rerun()


@trace_calls
def _seed_custom_color_pickers(settings: dict) -> None:
    """
    بذر منتقيات الألوان الخمسة تلقائياً بألوان الثيم الذي كان نشطاً
    قبل التبديل إلى "مخصص" — بدل تركها بقيم افتراضية غير ذات صلة.

    القاعدة:
    - لو الثيم النشط حالياً هو "custom" فعلاً (المستخدم خصّصه سابقاً
      وحفظه) → نبدأ من custom_theme_colors المحفوظة كما هي.
    - غير ذلك (الثيم النشط حالياً ثيم جاهز، مثل ocean_dark) → نبدأ من
      ألوان ذلك الثيم الجاهز نفسه، حتى يبدأ المستخدم من مظهر مألوف
      يُعدّل عليه بدل البدء من الصفر.

    التنفيذ يعتمد على "توقيع" (signature) نخزّنه في session_state:
    بما أن مفاتيح الـ widgets ثابتة (custom_theme_primary...)،
    Streamlit تتجاهل معامل value بمجرد وجود قيمة سابقة في
    session_state لنفس المفتاح — لذا نفرض القيمة الجديدة يدوياً في
    session_state فقط عند اكتشاف تغيّر فعلي في مصدر البذر (لا نكرر
    الفرض في كل تكرار سكربت، وإلا سيمحو أي تعديل يدوي يجريه المستخدم
    على الألوان).
    """
    current_theme = settings.get("theme", "ocean_dark")
    saved_custom = settings.get("custom_theme_colors")

    if current_theme == "custom" and saved_custom:
        base_colors = {
            key: saved_custom.get(key) or DEFAULT_SETTINGS["custom_theme_colors"][key]
            for key, _label in _COLOR_FIELDS
        }
    else:
        base_key = current_theme if current_theme in THEME_COLORS else "ocean_dark"
        base_colors = dict(THEME_COLORS[base_key])

    signature = (current_theme, tuple(base_colors.get(k, "") for k, _ in _COLOR_FIELDS))
    if st.session_state.get(_SEED_MARKER_KEY) != signature:
        for key, _label in _COLOR_FIELDS:
            st.session_state[f"custom_theme_{key}"] = base_colors[key]
        st.session_state[_SEED_MARKER_KEY] = signature


@trace_calls
def _render_custom_theme_editor(db, settings: dict):
    """محرر الثيم المخصص — المستخدم يختار كل الألوان الخمسة بحرّية."""
    st.caption(
        "اختر الألوان الخمسة بحرّية كاملة. تُطبَّق فوراً على كل عناصر "
        "الواجهة (العناوين، الأزرار، الجداول، عناصر الإدخال)، على لوحة "
        "ألوان الرسوم البيانية والـ Gauge، وعلى نص التحليل "
        "(Story Telling) في كل صفحات المشروع بمجرد الحفظ."
    )

    # بذر تلقائي من آخر ثيم نشط (أو من الثيم المخصص المحفوظ سابقاً)
    _seed_custom_color_pickers(settings)

    cols = st.columns(5)
    picked = {}
    for (key, label), col in zip(_COLOR_FIELDS, cols):
        with col:
            # لا نمرر value= هنا عمداً — القيمة الابتدائية تأتي فقط من
            # session_state التي بذرناها في _seed_custom_color_pickers،
            # حتى لا تتضارب مع تعديلات المستخدم اللاحقة على كل تكرار.
            picked[key] = st.color_picker(label, key=f"custom_theme_{key}")

    # معاينة حية بالألوان المختارة الآن (حتى قبل الضغط على "حفظ")
    preview_settings = {"theme": "custom", "custom_theme_colors": picked}
    st.caption("👀 معاينة فورية للثيم المخصص بالألوان المختارة أعلاه:")
    apply_theme_css(preview_settings)
    _render_theme_preview_sample(preview_settings)

    c1, c2 = st.columns([1, 1])
    with c1:
        if st.button("💾 حفظ الثيم المخصص", type="primary", width='stretch'):
            db.save_settings({
                "theme": "custom",
                "custom_theme_colors": picked,
            })
            st.success("تم حفظ الثيم المخصص وتطبيقه على كل صفحات التطبيق فوراً")
            st.rerun()
    with c2:
        if st.button("↺ إعادة تعيين لثيم Ocean Dark", width='stretch'):
            reset_colors = dict(THEME_COLORS["ocean_dark"])
            for key, _label in _COLOR_FIELDS:
                st.session_state[f"custom_theme_{key}"] = reset_colors[key]
            # توقيع فريد يمنع _seed_custom_color_pickers من الكتابة
            # فوقه مباشرة في التكرار التالي للسكربت
            st.session_state[_SEED_MARKER_KEY] = ("__manual_reset__", tuple(reset_colors.items()))
            st.rerun()


@trace_calls
def _render_theme_preview_sample(preview_settings: dict):
    """
    عيّنة معاينة مصغّرة تشمل: نص عادي، جدول، رسم بياني، مقياس (Gauge)،
    ومربع نص (textarea) — حتى يرى المستخدم فوراً أثر الثيم على كل هذه
    العناصر معاً (الرسم البياني والـ Gauge يتبعان لوحة ألوان الثيم
    فعلياً عبر apply_plotly_theme، تماماً كما يظهران في صفحات
    المحادثة ولوحات المعلومات) قبل حفظ أي تعديل.
    """
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go

    sample_df = pd.DataFrame({
        "الفئة": ["أ", "ب", "ج", "د"],
        "القيمة": [40, 65, 30, 80],
    })

    p1, p2 = st.columns([1, 1])
    with p1:
        st.text_area(
            "مثال مربع نص (Story Telling / أسئلة)",
            value="هذا نص تجريبي لمعاينة لون الكتابة داخل مربعات النص.",
            height=90, key="_theme_preview_textarea",
        )
        st.dataframe(sample_df, width='stretch', hide_index=True)
    with p2:
        fig = px.bar(sample_df, x="الفئة", y="القيمة", text_auto=True)
        fig.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=180)
        apply_plotly_theme(fig, preview_settings)
        st.plotly_chart(fig, width='stretch', key="_theme_preview_chart")

        gauge_fig = go.Figure(go.Indicator(
            mode="gauge+number", value=68,
            gauge={"axis": {"range": [0, 100]}},
        ))
        gauge_fig.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=180)
        apply_plotly_theme(gauge_fig, preview_settings)
        st.plotly_chart(gauge_fig, width='stretch', key="_theme_preview_gauge")
