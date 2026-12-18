"""
ui/data.py
==========
تنظيف البيانات: تغيير الأنواع، تصفية الصفوف، معالجة النصوص والفراغات،
حذف الصفوف الفارغة، والعلاقات بين الجداول.

العلاقات:
----------
اختيار أسماء الأعمدة يتم الآن عبر قوائم منسدلة (selectbox) مبنية من
أعمدة الجدول الفعلية بدل كتابة الاسم يدوياً — يمنع أخطاء الطباعة
ويضمن أن العمود المختار موجود فعلاً في الجدول.

🆕 تصفية الصفوف:
------------------
القيمة المُدخلة (نصية دائماً من st.text_input) تُحوَّل الآن في
core.data_manager.DataManager._coerce_filter_value إلى نوع العمود
الفعلي (رقمي/تاريخ/منطقي) قبل المقارنة — يمنع خطأ
"Invalid comparison between dtype=int64 and str" على الأعمدة الرقمية
وأعمدة التاريخ.

🆕 القيم الفارغة:
-------------------
بالإضافة لتعبئة القيم الفارغة لعمود واحد، أصبح بالإمكان حذف الصفوف
الفارغة كاملة (كل الأعمدة فارغة معاً، أو أي عمود فارغ، أو عمود محدد
فقط) عبر core.data_manager.DataManager.drop_empty_rows.

🆕 إحصاءات العمود:
--------------------
تُعرض الآن حسب نوع العمود الفعلي (رقمي/تاريخ/نصي) بدل فرض إحصاءات
رقمية على كل الأعمدة (كانت تُظهر أرقاماً وهمية/فارغة على الأعمدة
النصية وأعمدة التاريخ).

🆕 تبويب واحد = عنصر إدخال واحد + زر بارز واحد:
--------------------------------------------------
كل تبويب من الخمسة أصبح يعرض حقل الإدخال الرئيسي وزر التنفيذ البارز
(type="primary") فقط في المستوى الأول، وأي إعدادات ثانوية (استراتيجية
تعبئة الفراغات، خيارات حذف الصفوف الفارغة) انتقلت إلى expander صغير
قابل للطي. حقلا "القيمة" (تصفية الصفوف) و"القيمة البديلة" (تعبئة
الفراغات) أصبحا داخل st.form محلي لكل تبويب — فيعمل Enter في الحقل
كتنفيذ مباشر للعملية، مع بقاء منطق dm.filter_rows/dm.fill_nulls كما
هو دون أي تغيير.

🆕 معاينة الجدول العلوية:
----------------------------
هذه المعاينة عرض فقط (٥ أو ١٠ صفوف من جدول قد يحتوي عشرات الأعمدة)
وليست بحاجة فرز/تصفية تفاعلية من المستخدم أثناء تنظيف البيانات —
فاستُبدلت بـ render_themed_table المتوافقة بصرياً مع الثيم الحالي،
اتساقاً مع معيار الاستخدام الموصوف في common.py (التفاعل الكامل
لـ st.dataframe يُحفظ للحالات التي يحتاجها المستخدم فعلاً كفرز/بحث
داخل الجدول، وهذه ليست إحداها).

🆕 تحويل النوع إلى int والتحذيرات:
------------------------------------
لو تعذّر التحويل إلى int (قيم عشرية) يبقى العمود float وتظهر رسالة
تحذير بدل "تم التطبيق بنجاح" — الرسالة تأتي من نتيجة
DataManager.change_dtype ("message")، وكذلك تنبيه القيم غير الرقمية
التي صارت فارغة.

🆕 خطوات التنظيف المحفوظة:
-----------------------------
expander "📜 خطوات التنظيف المحفوظة" لكل جدول: كل عملية تنظيف ناجحة
تُسجَّل تلقائياً (راجع core/data_manager.py) وتُعاد عند تحديث الملف
من صفحة الملفات. هنا يستطيع المستخدم تعطيل أي خطوة (تبقى محفوظة ولا
تُعاد) أو حذفها نهائياً أو مسح السجل كاملاً (بتأكيد من ضغطتين).
"""


from core.logger_config import trace_calls

import pandas as pd
import streamlit as st

from ui.common import (
    apply_rtl, apply_theme_css, require_login, require_project, sidebar_header,
    notify, render_themed_table,
)
from core.file_manager import FileManager
from core.data_manager import DataManager


@trace_calls
def show_data():
    apply_rtl()
    require_login()
    db = require_project()
    settings = db.get_settings()
    apply_theme_css(settings)
    sidebar_header()

    fm = FileManager(st.session_state.user_id, st.session_state.project_id)
    dm = DataManager(db, fm)

    st.title("🧹 تنظيف البيانات")

    files = db.get_files()
    if not files:
        st.info("لا توجد جداول بعد. ارفع ملفاً أولاً من صفحة الملفات.")
        return

    aliases = [f["table_alias"] for f in files]
    table = st.selectbox("اختر الجدول", aliases)

    preview = dm.get_preview(table, rows=10)
    if not preview["ok"]:
        st.error(preview["error"])
        return

    st.markdown(f"عدد الصفوف الكلي: **{preview['total']}**")
    # 🆕 preview["data"] قد يعود كـ list[dict] من DataManager.get_preview بدل
    # DataFrame مباشرة — render_themed_table تتوقع DataFrame تحديداً
    # (تستدعي .empty/.columns/.iterrows)، فنحوّلها هنا فقط عند الحاجة
    # بدل تعديل توقيع render_themed_table المستخدم في أماكن أخرى بقيم
    # DataFrame فعلية أصلاً.
    preview_df = preview["data"] if isinstance(preview["data"], pd.DataFrame) else pd.DataFrame(preview["data"])
    render_themed_table(preview_df, settings, key="data_preview")

    column = st.selectbox("اختر العمود", preview["columns"])

    tab_type, tab_filter, tab_text, tab_nulls, tab_relations = st.tabs(
        ["🔢 نوع البيانات", "🔍 تصفية الصفوف", "🔤 تنظيف النصوص", "🕳️ القيم الفارغة", "🔗 العلاقات"]
    )

    with tab_type:
        _render_type_tab(dm, table, column)

    with tab_filter:
        _render_filter_tab(dm, table, column)

    with tab_text:
        _render_text_tab(dm, table, column)

    with tab_nulls:
        _render_nulls_tab(dm, table, column)

    with tab_relations:
        _render_relations_tab(db, dm, aliases)

    _render_steps_panel(db, dm, table)

    st.divider()
    st.subheader("📊 إحصاءات العمود")
    stats = dm.get_stats(table, column)
    if not stats["ok"]:
        st.error(stats["error"])
    else:
        _render_column_stats(stats)


@trace_calls
def _render_type_tab(dm: DataManager, table: str, column: str) -> None:
    """عنصر إدخال واحد (النوع الجديد) + زر تنفيذ بارز واحد."""
    new_type = st.selectbox("النوع الجديد", ["int", "float", "str", "date", "bool"])
    if st.button("تطبيق تغيير النوع", type="primary", key="apply_dtype"):
        r = dm.change_dtype(table, column, new_type)
        _report(r)


@trace_calls
def _render_filter_tab(dm: DataManager, table: str, column: str) -> None:
    """
    العملية (== / != ...) إعداد ثانوي داخل expander صغير، والحقل
    الرئيسي "القيمة" داخل st.form محلي — Enter فيه يُنفّذ التصفية
    مباشرة بنفس استدعاء dm.filter_rows كما كان.
    """
    with st.expander("⚙️ العملية", expanded=False):
        op = st.selectbox("العملية", ["==", "!=", ">", "<", ">=", "<=", "contains"], key="filter_op")

    with st.form(key="filter_form", clear_on_submit=False):
        value = st.text_input("القيمة", help="تُحوَّل تلقائياً لنوع العمود (رقم/تاريخ) قبل المقارنة.")
        submitted = st.form_submit_button("تطبيق التصفية", type="primary", width='stretch')

    if submitted:
        r = dm.filter_rows(table, column, st.session_state.get("filter_op", "=="), value)
        _report(r, extra=lambda r: st.caption(f"{r['before']} → {r['after']} صف"))


@trace_calls
def _render_text_tab(dm: DataManager, table: str, column: str) -> None:
    """أربعة أفعال متكافئة القيمة (Strip/Capitalize/UPPER/lower) — تبقى صفاً واحداً من الأزرار."""
    c1, c2, c3, c4 = st.columns(4)
    if c1.button("Strip"):
        _report(dm.strip_text(table, column))
    if c2.button("Capitalize"):
        _report(dm.capitalize_text(table, column))
    if c3.button("UPPER"):
        _report(dm.uppercase_text(table, column))
    if c4.button("lower"):
        _report(dm.lowercase_text(table, column))


@trace_calls
def _render_nulls_tab(dm: DataManager, table: str, column: str) -> None:
    """
    الاستراتيجية إعداد ثانوي داخل expander؛ حقل "القيمة البديلة" (يظهر
    فقط عند اختيار strategy == value) داخل st.form محلي فيعمل معه
    Enter — نفس استدعاء dm.fill_nulls كما هو. حذف الصفوف الفارغة
    (إعداد ثانوي بحد ذاته) بقي في expander منفصل تحت الفعل الرئيسي.
    """
    with st.expander("⚙️ استراتيجية تعبئة القيم الفارغة", expanded=False):
        strategy = st.selectbox("الاستراتيجية", ["mean", "median", "mode", "zero", "value"], key="null_strategy")

    with st.form(key="fill_nulls_form", clear_on_submit=False):
        value = None
        if strategy == "value":
            value = st.text_input("القيمة البديلة")
        else:
            st.caption(f"سيتم استخدام استراتيجية: **{strategy}**")
        submitted = st.form_submit_button("معالجة القيم الفارغة", type="primary", width='stretch')

    if submitted:
        r = dm.fill_nulls(table, column, strategy, value)
        _report(r, extra=lambda r: st.caption(f"تم ملء {r.get('filled', 0)} قيمة"))

    with st.expander("🗑️ حذف الصفوف الفارغة", expanded=False):
        drop_mode = st.selectbox(
            "طريقة الحذف",
            ["all", "any", "column"],
            format_func=lambda m: {
                "all": "حذف الصف فقط لو كل أعمدته فارغة معاً",
                "any": "حذف الصف لو أي عمود فيه فارغ (أكثر صرامة)",
                "column": f"حذف الصف لو العمود المختار «{column}» فارغ فقط",
            }[m],
            key="drop_empty_mode",
        )
        if st.button("حذف الصفوف الفارغة", key="drop_empty_btn", width='stretch'):
            r = dm.drop_empty_rows(table, mode=drop_mode, column=column if drop_mode == "column" else None)
            _report(r, extra=lambda r: st.caption(f"{r['before']} → {r['after']} صف"))


@trace_calls
def _render_column_stats(stats: dict):
    """
    عرض إحصاءات مناسبة لنوع العمود الفعلي بدل قالب رقمي واحد يُفرض
    على كل الأعمدة — راجع DataManager.get_stats للتفاصيل.
    """
    kind = stats.get("kind", "numeric")

    if kind == "numeric":
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric("عدد القيم", stats["count"])
        c2.metric("فارغ", stats["nulls"])
        c3.metric("أدنى", stats["min"])
        c4.metric("أعلى", stats["max"])
        c5.metric("متوسط", round(stats["mean"], 2) if stats["mean"] is not None else None)
        c6.metric("وسيط", round(stats["median"], 2) if stats["median"] is not None else None)

    elif kind == "date":
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("عدد القيم", stats["count"])
        c2.metric("فارغ", stats["nulls"])
        c3.metric("أقدم تاريخ", stats["min"] or "—")
        c4.metric("أحدث تاريخ", stats["max"] or "—")

    else:  # text
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("عدد القيم", stats["count"])
        c2.metric("فارغ", stats["nulls"])
        c3.metric("قيم فريدة", stats["unique"])
        c4.metric("الأكثر تكراراً", stats["most_common"] or "—")


@trace_calls
def _render_steps_panel(db, dm: DataManager, table: str) -> None:
    """
    خطوات التنظيف المسجَّلة للجدول المختار: تعطيل/تفعيل كل خطوة، حذفها،
    أو مسح السجل كاملاً. الخطوات المفعّلة هي ما يُعاد تطبيقه تلقائياً عند
    تحديث الملف من صفحة الملفات (الخطوة المعطّلة تبقى محفوظة ولا تُعاد).
    """
    steps = db.get_cleaning_steps(table)
    with st.expander(f"📜 خطوات التنظيف المحفوظة ({len(steps)})", expanded=False):
        if not steps:
            st.caption("لا توجد خطوات مسجَّلة لهذا الجدول بعد — تُسجَّل كل عملية تنظيف تُطبّقها تلقائياً.")
            return

        st.caption("الخطوات المفعّلة تُعاد تلقائياً بالترتيب عند تحديث الملف.")
        for i, step in enumerate(steps, 1):
            c1, c2, c3 = st.columns([6, 2, 1])
            c1.markdown(f"**{i}.** {dm.describe_step(step)}")
            enabled = c2.checkbox("مفعّلة", value=step["enabled"], key=f"step_en_{step['id']}")
            if enabled != step["enabled"]:
                db.set_cleaning_step_enabled(step["id"], enabled)
                st.rerun()
            if c3.button("🗑️", key=f"danger_del_step_{step['id']}", help="حذف الخطوة نهائياً"):
                db.delete_cleaning_step(step["id"])
                st.rerun()

        st.divider()
        confirm_key = f"confirm_clear_steps_{table}"
        if st.session_state.get(confirm_key):
            st.caption("⚠️ سيُمسح سجل الخطوات كاملاً لهذا الجدول (البيانات الحالية لا تتأثر).")
            if st.button("⚠️ تأكيد مسح السجل", key=f"danger_confirm_clear_steps_{table}", width='stretch'):
                db.clear_cleaning_steps(table)
                st.session_state.pop(confirm_key, None)
                notify("تم مسح سجل خطوات التنظيف", kind="success")
                st.rerun()
            if st.button("إلغاء", key=f"cancel_clear_steps_{table}", width='stretch'):
                st.session_state.pop(confirm_key, None)
                st.rerun()
        else:
            if st.button("🧹 مسح سجل الخطوات", key=f"clear_steps_{table}", width='stretch'):
                st.session_state[confirm_key] = True
                st.rerun()


@trace_calls
def _render_relations_tab(db, dm: DataManager, aliases: list[str]):
    """
    تبويب العلاقات: عرض العلاقات الحالية + إضافة علاقة جديدة عبر قوائم
    منسدلة (جدول + عمود) بدل كتابة اسم العمود يدوياً. هذا التبويب
    يحتوي أربعة عناصر اختيار مترابطة (من جدول/من عمود/إلى جدول/إلى
    عمود) فأُبقيت كما هي بلا تغيير — لا معنى لطيّها في expander لأنها
    كلها ضرورية لتكوين العلاقة نفسها، وزر "إضافة علاقة" يبقى الفعل
    البارز الوحيد أسفلها.
    """
    st.caption("العلاقات الحالية:")
    relations = db.get_relations()
    for rel in relations:
        c1, c2 = st.columns([4, 1])
        c1.write(f"{rel['from_table']}.{rel['from_col']} = {rel['to_table']}.{rel['to_col']}")
        if c2.button("حذف", key=f"danger_del_rel_{rel['id']}"):
            db.remove_relation(rel["id"])
            st.rerun()

    st.divider()
    c1, c2, c3, c4 = st.columns(4)

    from_table = c1.selectbox("من جدول", aliases, key="rel_from_t")
    from_preview = dm.get_preview(from_table, rows=1) if from_table else {"ok": False}
    from_columns = from_preview["columns"] if from_preview.get("ok") else []
    from_col = c2.selectbox(
        "من عمود",
        ["(اختر عموداً)"] + from_columns,
        key="rel_from_c",
    )

    to_table_options = [t for t in aliases if t != from_table] or aliases
    to_table = c3.selectbox("إلى جدول", to_table_options, key="rel_to_t")
    to_preview = dm.get_preview(to_table, rows=1) if to_table else {"ok": False}
    to_columns = to_preview["columns"] if to_preview.get("ok") else []
    to_col = c4.selectbox(
        "إلى عمود",
        ["(اختر عموداً)"] + to_columns,
        key="rel_to_c",
    )

    if from_col != "(اختر عموداً)" and to_col != "(اختر عموداً)":
        from_stats = dm.get_stats(from_table, from_col)
        to_stats = dm.get_stats(to_table, to_col)
        from_is_numeric = from_stats.get("ok") and from_stats.get("kind") == "numeric"
        to_is_numeric = to_stats.get("ok") and to_stats.get("kind") == "numeric"
        if from_is_numeric != to_is_numeric:
            st.warning(
                "⚠️ يبدو أن نوعي العمودين مختلفان (رقمي مقابل نصي) — "
                "تحقق من أن الربط صحيح قبل الإضافة."
            )

    if st.button("➕ إضافة علاقة", type="primary"):
        if from_col != "(اختر عموداً)" and to_col != "(اختر عموداً)":
            db.add_relation(from_table, from_col, to_table, to_col)
            notify("تمت إضافة العلاقة", kind="success")
            st.rerun()
        else:
            st.error("الرجاء اختيار عمود من كل جدول")


@trace_calls
def _report(r: dict, extra=None):
    """
    عرض نتيجة عملية تنظيف. لو حملت النتيجة "message" (مثل الإبقاء على
    float بدل int، أو قيم لم تُحوَّل لأرقام) يظهر كتحذير بدل رسالة النجاح
    العادية — العملية نفسها نجحت وحُفظت.
    """
    if r["ok"]:
        if r.get("message"):
            notify(r["message"], kind="warning")
        else:
            notify("تم التطبيق بنجاح", kind="success")
        if extra:
            extra(r)
        st.rerun()
    else:
        st.error(r["error"])
