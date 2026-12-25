"""
ui/menu.py
==========
الشكل الموحّد للقوائم المنسدلة "⁝" في كل صفحات البرنامج.

الاستخدام:
    with action_menu(f"project_{pid}"):
        with st.expander("✏️ إعادة التسمية"):   # بند يفتح محتوى تحته
            ...
        menu_divider()
        st.button("🧹 ضغط المشروع", ...)         # يظهر كبند قائمة تلقائياً

بند الحذف يظهر بالأحمر لو مفتاح زره يبدأ بـ "danger_".

التنسيق محصور داخل حاوية القائمة (class تبدأ بـ st-key-menu_) فلا
تتأثر أزرار باقي البرنامج. أزرار النماذج (حفظ) وزر تأكيد الحذف
(danger_confirm_) وما داخل menu_action_area تبقى بشكلها المعتاد. الألوان موروثة من الثيم.
"""

from contextlib import contextmanager

import streamlit as st

_M = '[class*="st-key-menu_"]'
_ITEM = (
    f'{_M} [data-testid="stElementContainer"]'
    ':not([class*="st-key-danger_confirm"]):not([class*="st-key-menuact_"] *)'
    ' :is(.stButton, .stDownloadButton) button'
)
_DANGER = (
    f'{_M} [data-testid="stElementContainer"][class*="st-key-danger_"]'
    ':not([class*="st-key-danger_confirm"]) .stButton button'
)
_SUMMARY = f'{_M} [data-testid="stExpander"] summary'
_HOVER = "rgba(128, 128, 128, 0.16)"
_RED = "#e5484d"
# لون نص الثيم الحالي (يعرّفه apply_theme_css في ui/common.py)
_TEXT = "var(--dl-menu-text, inherit)"

_CSS = f"""
<style>
{_M} {{ min-width: 250px; gap: 0.15rem !important; direction: rtl; }}
{_M} [data-testid="stExpander"] details {{ border: none !important; background: transparent !important; }}
{_SUMMARY}, {_SUMMARY} *, {_ITEM}, {_ITEM} * {{ color: {_TEXT} !important; }}
{_SUMMARY} {{ border: none !important; }}
{_SUMMARY}, {_ITEM} {{
    min-height: 2.3rem !important;
    padding: 0.35rem 0.7rem !important;
    border-radius: 6px !important;
    font-weight: 400 !important;
}}
{_ITEM} {{
    border: none !important;
    background: transparent !important;
    box-shadow: none !important;
    justify-content: flex-start !important;
    text-align: start !important;
}}
{_ITEM} > div {{ justify-content: flex-start !important; }}
{_SUMMARY}:hover, {_ITEM}:hover {{ background: {_HOVER} !important; }}
{_DANGER}, {_DANGER} * {{ color: {_RED} !important; }}
{_DANGER}:hover {{ background: rgba(229, 72, 77, 0.14) !important; }}
{_M} hr {{ margin: 0.25rem 0 !important; border-color: rgba(128, 128, 128, 0.3) !important; }}
</style>
"""


@contextmanager
def action_menu(key: str, label: str = "⁝"):
    """قائمة منسدلة بالشكل الموحّد. key يجب أن يكون فريداً في الصفحة."""
    with st.popover(label, width="stretch"):
        st.markdown(_CSS, unsafe_allow_html=True)
        with st.container(key=f"menu_{key}"):
            yield


@contextmanager
def menu_action_area(key: str):
    """أزرار تنفيذ داخل بند (مثل "إرسال") تبقى بشكل الزر لا بشكل بند القائمة."""
    with st.container(key=f"menuact_{key}"):
        yield


def menu_divider() -> None:
    """خط فاصل بين مجموعات البنود."""
    st.markdown("<hr>", unsafe_allow_html=True)
