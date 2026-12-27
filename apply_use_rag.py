"""
apply_use_rag.py
================
يربط مفتاح المشروع use_rag (تبويب الإعدادات) بمحرك DataLens: يعدّل
ai/ai_manager.py وcore/knowledge_manager.py وconfig.py في مكانها.

الاستخدام (من مجلد المشروع):
    python apply_use_rag.py

الضمانات:
  - كل موضع يجب أن يوجد مرة واحدة بالضبط، وإلا لا يُكتب أي ملف.
  - تُفحص صياغة الملفات الثلاثة قبل الكتابة (الكل أو لا شيء).
  - تُحفظ نسخة .bak من كل ملف يتغيّر، وتبقى نهايات الأسطر كما هي.
  - إعادة التشغيل آمنة: الموضع المطبَّق سابقاً يُتخطّى.
"""

import sys
from pathlib import Path

EDITS = {
    # ── المحرك: لا استرجاع ولا التقاط أمثلة إلا للمشروع المفعِّل ──
    "ai/ai_manager.py": [
        (
            "(RAG_ENABLED=False أو التجاوز المؤقت)",
            "(المفتاح العام RAG_ENABLED أو التجاوز المؤقت، أو إعداد المشروع use_rag)",
        ),
        (
            '''        """هل RAG مفعَّل الآن؟ الاستيراد كسول وأي خلل = معطَّل (لا يتأثر أي مسار عند غياب الوحدة)."""
        try:
            from core import rag_index
            return bool(rag_index.is_enabled())
''',
            '''        """
        هل RAG مفعَّل لهذا المشروع؟ يلزم المفتاح العام (rag_index.is_enabled) وإعداد
        المشروع use_rag معاً. الاستيراد كسول وأي خلل = معطَّل.
        """
        try:
            from core import rag_index
            return bool(rag_index.is_enabled() and self.db.get_settings().get("use_rag", False))
''',
        ),
        (
            '''            if not rag_index.is_enabled():
                return {}
            hits = rag_index.retrieve(
''',
            '''            if not self._rag_on():
                return {}
            hits = rag_index.retrieve(
''',
        ),
    ],
    # ── الذاكرة المعرفية: لا فهرسة للمشروع المتوقف فيه RAG ──
    "core/knowledge_manager.py": [
        (
            "(rag_index.is_enabled()) وتُطلب أي",
            "(المفتاح العام وإعداد المشروع use_rag معاً) وتُطلب أي",
        ),
        (
            '''def _rag_enabled() -> bool:
    """
    هل RAG مفعَّل الآن؟ (core.rag_index.is_enabled: التجاوز المؤقت ثم config.RAG_ENABLED).
''',
            '''def _rag_enabled(db) -> bool:
    """
    هل RAG مفعَّل لهذا المشروع؟ يلزم core.rag_index.is_enabled (التجاوز المؤقت ثم
    config.RAG_ENABLED) وإعداد المشروع use_rag معاً.
''',
        ),
        (
            '''        return bool(rag_index.is_enabled())
    except Exception as e:
''',
            '''        return bool(rag_index.is_enabled() and db.get_settings().get("use_rag", False))
    except Exception as e:
''',
        ),
        (
            "    rag_on = _rag_enabled()\n",
            "    rag_on = _rag_enabled(db)\n",
        ),
        (
            "    want_rag = LAYER_RAG in layers and _rag_enabled()\n",
            "    want_rag = LAYER_RAG in layers and _rag_enabled(db)\n",
        ),
    ],
    # ── الثوابت: المفتاح العام مفعَّل، والاختيار الفعلي لكل مشروع ──
    "config.py": [
        (
            "  - RAG_ENABLED=False افتراضياً: يعيد السلوك السابق بالضبط بلا أي فرق.\n",
            "  - RAG_ENABLED مفتاح عام للتطبيق، ومعه إعداد المشروع use_rag (متوقف\n"
            "    افتراضياً). توقُّف أيٍّ منهما يعيد مسار البحث اللفظي وحده.\n",
        ),
        (
            '''# المفتاح العام: False = السلوك السابق بالضبط بلا أي فرق (كل مسارات RAG
# محروسة به، وأي فشل داخل RAG يُسجَّل ويرجع للمسار القديم بلا كسر).
RAG_ENABLED = False
''',
            '''# المفتاح العام: False = إيقاف RAG لكل المشاريع. True = يقرّر كل مشروع عبر
# إعداد use_rag. أي فشل داخل RAG يُسجَّل ويرجع للمسار اللفظي بلا كسر.
RAG_ENABLED = True
''',
        ),
        (
            '    "knowledge_send_values_to_ai": True,\n',
            '    "knowledge_send_values_to_ai": True,\n'
            '    "use_rag": False,\n',
        ),
    ],
}


def patch(text: str, edits: list, name: str) -> str:
    """تطبيق استبدالات ملف واحد على نصه؛ يرفع ValueError عند موضع مفقود أو مكرر."""
    for number, (old, new) in enumerate(edits, 1):
        if new in text:
            continue
        found = text.count(old)
        if found != 1:
            raise ValueError(f"{name}: الموضع {number} وُجد {found} مرة (المطلوب 1)")
        text = text.replace(old, new)
    return text


def main(root: Path = Path(".")) -> int:
    pending = []
    try:
        for name, edits in EDITS.items():
            path = root / name
            raw = path.read_bytes()
            bom = raw.startswith(b"\xef\xbb\xbf")
            crlf = b"\r\n" in raw
            text = raw.decode("utf-8-sig").replace("\r\n", "\n")
            updated = patch(text, edits, name)
            if updated == text:
                print(f"• {name}: مطبّق مسبقاً")
                continue
            compile(updated, str(path), "exec")
            if crlf:
                updated = updated.replace("\n", "\r\n")
            pending.append((path, raw, updated.encode("utf-8-sig" if bom else "utf-8")))
    except (OSError, ValueError, SyntaxError) as e:
        print(f"توقّف دون تعديل أي ملف — {e}")
        return 1

    for path, raw, data in pending:
        path.with_name(path.name + ".bak").write_bytes(raw)
        path.write_bytes(data)
        print(f"• {path.as_posix()}: تم التعديل")
    return 0


if __name__ == "__main__":
    sys.exit(main())
