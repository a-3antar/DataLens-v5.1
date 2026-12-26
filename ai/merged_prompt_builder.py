"""
ai/merged_prompt_builder.py
===========================
PromptBuilder يدمج معرفة الأعمدة (core/knowledge_manager.py) داخل قسم SCHEMA،
فيظهر كل جدول وعمود مرة واحدة فقط في prompts مرحلتي SQL والخطة، ومنها خطة
الـ insights للمحركات المحلية والسحابية:

    TABLE sales — غرض الجدول | الحبيبة: ... | 1200 صف
      "amount" REAL (measure, EGP): قيمة البيع | مرادفات: ... | تجميع: SUM

- نوع البيانات من الـ schema، والوصف من نص KnowledgeManager.build_context.
  صيغة ذلك النص عقد بين الملفين (يحرسه tests/test_merged_prompt_builder.py).
- ما ليس خاصاً بعمود أو جدول (ملخص المشروع، تنبيه الفلترة) يبقى في DATA CONTEXT.
- حدود طول المعرفة تُطبَّق قبل توزيعها على الأعمدة، حتى تشمل الأوصاف أيضاً.
- السحابي: قيم العينة تُلحق بسطر العمود الذي لا قيم له ولا مدى، فلا حاجة
  لقسم SAMPLE DATA الذي يكرر أسماء الأعمدة.
- lite (Ollama): أسماء الأعمدة وأنواعها لا تُحذف أبداً، ويُضاف الوصف بقدر ما
  تسمح به ميزانية الأحرف، بأولوية صلة العمود بالسؤال. وقواعد الفلترة تقبل
  القيم المذكورة في SCHEMA بعد «قيم:» كما تقبل قسم VALUES.
- مرحلتا الإجابة والسرد لا تحويان SCHEMA، فتبقيان كما في PromptBuilder.
- بدون معرفة مخزَّنة يكون الناتج مطابقاً لـ PromptBuilder.
"""

import logging

from core.logger_config import trace_calls
from config import (
    SAMPLE_ROWS, OLLAMA_INSIGHT_QUERIES, OLLAMA_KNOWLEDGE_MAX_CHARS,
    KNOWLEDGE_CONTEXT_MAX_CHARS, KNOWLEDGE_INSIGHT_QUERIES,
)
from ai.lite_context import select_schema, filter_relations, _question_tokens, _overlap
from ai.prompt_builder import (
    PromptBuilder, SQL_COMMON_CONSTRAINTS, _QA_PLAN_KNOWLEDGE_MAX_CHARS,
)

logger = logging.getLogger(__name__)

# بداية سطر الجدول وسطر العلاقات كما يكتبهما KnowledgeManager._table_block
_TABLE_PREFIX = "جدول "
_RELATIONS_PREFIX = "علاقات:"
# علامة القيم الفعلية في وصف العمود، وكل العلامات التي تغني عن قيم العينة
_VALUES_MARK = "| قيم:"
_RANGE_MARKS = (_VALUES_MARK, "| المدى ", "| من ")
_NOTES_HINT = "(الوصف بعد كل عمود للفهم فقط؛ الأرقام تأتي من نتيجة الاستعلام.)"
_SAMPLE_CELL_CHARS = 30
# مصدر القيم المسموح بالفلترة عليها في قواعد lite، قبل الدمج وبعده
_VALUES_SOURCE = "in VALUES or in the question"
_VALUES_SOURCE_MERGED = "in VALUES, in SCHEMA after قيم:, or in the question"
# خطة الـ insights بلا سؤال من المستخدم، فيُوضَع هدفها مكانه
_INSIGHT_GOAL = "Find useful patterns in the data."


class MergedPromptBuilder(PromptBuilder):
    """واجهة PromptBuilder نفسها، مع schema موحَّد يحمل معرفة كل عمود."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # تُملأ أثناء بناء prompt واحد ثم تُفرَّغ (prompt إعادة المحاولة بلا وصف)
        self._heads: dict = {}
        self._notes: dict = {}

    # ── تحليل سياق المعرفة ──

    @trace_calls
    def _split_knowledge(self, context) -> tuple:
        """(رؤوس الجداول, {(جدول, عمود): وصف} بترتيب السياق, النص العام المتبقي)."""
        heads, notes, other = {}, {}, []
        aliases = sorted(self.schema or {}, key=len, reverse=True)

        for block in (context or "").split("\n\n"):
            block = block.strip()
            if not block.startswith(_TABLE_PREFIX):
                if block:
                    other.append(block)
                continue
            lines = block.split("\n")
            first = lines[0][len(_TABLE_PREFIX):]
            alias = next((a for a in aliases if first == a or first.startswith(
                (a + ":", a + " |", a + " ["))), None)
            if alias is None:
                continue   # جدول غير موجود في هذا الـ schema

            head = [first[len(alias):].lstrip(" :|")]
            columns = sorted(self.schema[alias].get("columns", {}), key=len, reverse=True)
            last = None
            unmatched = 0
            for line in lines[1:]:
                col = next((c for c in columns if line.startswith(f"- {c} (")), None)
                if col is not None:
                    last = (alias, col)
                    notes[last] = line[len(col) + 3:]
                elif line.startswith(_RELATIONS_PREFIX):
                    if not self.relations:
                        head.append(line)
                elif line.startswith("- "):
                    unmatched += 1
                elif last:
                    notes[last] += " " + line.strip()
            # أسطر أعمدة لا نتعرف عليها تعني غالباً تغيّر صيغة _table_block
            if unmatched and not any(key[0] == alias for key in notes):
                logger.warning("Knowledge format not recognised for table '%s'", alias)
            heads[alias] = " | ".join(h for h in head if h)

        # مقدمة الملف تكرر قواعد DATA CONTEXT؛ يبقى منها تنبيه الفلترة فقط
        if other and other[0].startswith("ملف معرفة المشروع"):
            other[0] = "\n".join(l for l in other[0].split("\n") if l.startswith("تنبيه"))
            other = [b for b in other if b]
        return heads, notes, "\n\n".join(other)

    @trace_calls
    def _rank_notes(self, question: str, notes: dict) -> list:
        """
        الأوصاف مرتبة بصلة العمود بالسؤال: اسمه (وزن مضاعف) ثم وصفه ومرادفاته
        وقيمه، مع تقديم ما استرجعه RAG. المتساوية تحتفظ بترتيب سياق المعرفة.
        """
        tokens = _question_tokens(question)
        related = set(self.rag_columns)

        def score(item) -> int:
            (_, column), note = item
            return (2 * _overlap(tokens, column) + _overlap(tokens, note)
                    + (2 if column in related else 0))

        return sorted(notes.items(), key=score, reverse=True)

    @trace_calls
    def _merged_schema(self, schema: dict, with_samples: bool) -> str:
        """سطر لكل جدول ثم سطر لكل عمود: الاسم والنوع والوصف."""
        lines = [_NOTES_HINT] if self._notes else []
        for alias, info in schema.items():
            head = self._heads.get(alias)
            lines.append(f"TABLE {alias}" + (f" — {head}" if head else ""))
            for col, ctype in (info or {}).get("columns", {}).items():
                note = self._notes.get((alias, col), "")
                line = f"  {self._qi(col)} {ctype}" + (f" {note}" if note else "")
                if with_samples and not any(m in note for m in _RANGE_MARKS):
                    values = dict.fromkeys(
                        " ".join(str(row[col]).split())[:_SAMPLE_CELL_CHARS]
                        for row in (info.get("sample") or [])[:SAMPLE_ROWS]
                        if row.get(col) is not None)
                    if values:
                        line += " | مثال: " + "، ".join(values)
                lines.append(line)
        return "\n".join(lines)

    # ── المسار السحابي ──

    def _build_schema(self) -> str:
        if not self.lite and (self._heads or self._notes):
            return self._merged_schema(self.schema, with_samples=True)
        return super()._build_schema()

    def _build_samples(self) -> str:
        if self._heads or self._notes:
            return ""   # العينات مدموجة في أسطر الأعمدة
        return super()._build_samples()

    @trace_calls
    def _with_merged(self, builder_method, context, *args):
        """تشغيل دالة بناء بعد توزيع المعرفة على الـ schema (lite يوزّعها لاحقاً)."""
        if self.lite:
            return builder_method(*args, knowledge_context=context)
        self._heads, self._notes, rest = self._split_knowledge(context)
        try:
            return builder_method(*args, knowledge_context=rest)
        finally:
            self._heads, self._notes = {}, {}

    def build(self, question, result_type=None, knowledge_context=None) -> str:
        return self._with_merged(super().build, knowledge_context, question, result_type)

    def build_story_plan(self, question, knowledge_context=None) -> str:
        return self._with_merged(super().build_story_plan, knowledge_context, question)

    def build_qa_plan(self, question, history=None, summary=None, knowledge_context=None) -> str:
        # سقف معرفة الخطة يُطبَّق هنا على النص كاملاً؛ بعد التوزيع لا يطال الأوصاف
        if not self.lite:
            knowledge_context = self._limit_text(knowledge_context, _QA_PLAN_KNOWLEDGE_MAX_CHARS)
        return self._with_merged(
            super().build_qa_plan, knowledge_context, question, history, summary)

    # ── مسار lite (Ollama) ──

    def _lite_schema_text(self, schema: dict) -> str:
        if not (self._heads or self._notes):
            return super()._lite_schema_text(schema)
        text = self._merged_schema(schema, with_samples=False)
        # أسطر JOIN من الأصل (بعد سطر واحد لكل جدول)
        joins = [l for l in super()._lite_schema_text(schema).split("\n")
                 if l.startswith("JOIN ")]
        return "\n".join([text, *joins])

    @trace_calls
    def _lite_assemble(self, question, *, stage, rules, cue, reminder,
                       knowledge_context=None, summary=None, history=None) -> str:
        heads, notes, rest = self._split_knowledge(knowledge_context)
        if any(_VALUES_MARK in note for note in notes.values()):
            rules = rules.replace(_VALUES_SOURCE, _VALUES_SOURCE_MERGED)
            reminder = reminder.replace(_VALUES_SOURCE, _VALUES_SOURCE_MERGED)

        def assemble() -> str:
            return PromptBuilder._lite_assemble(
                self, question, stage=stage, rules=rules, cue=cue, reminder=reminder,
                knowledge_context=rest, summary=summary, history=history)

        if not (heads or notes):
            return assemble()
        try:
            # أولاً بلا أوصاف لمعرفة المساحة المتبقية، ثم تُملأ بالأكثر صلة
            self._heads, self._notes = heads, {}
            room = self._lite_budget_chars(stage) - len(assemble()) - len(_NOTES_HINT) - 1
            fitted = {}
            for key, note in self._rank_notes(question, notes):
                if len(note) + 1 <= room:
                    fitted[key] = note
                    room -= len(note) + 1
            self._notes = fitted
            return assemble()
        finally:
            self._heads, self._notes = {}, {}


@trace_calls
def build_insight_plan_prompt(km, ai, schema: dict, relations: list) -> tuple:
    """
    prompt خطة الـ insights لـ Ollama بنفس الدمج والميزانية المستخدمين في المحادثة.
    يرجع (prompt, builder) كما تنتظر knowledge_manager._layer_c.
    """
    # استيراد متأخر: knowledge_manager يستدعي هذه الدالة
    from core.knowledge_manager import _INSIGHT_PLAN_RULES_LITE

    profile = {"semantic": km.get_semantic(), "profile": km.get_profile()}
    sub = select_schema(schema, "", relations, profile)
    builder = MergedPromptBuilder(
        schema=sub, relations=filter_relations(relations, sub), ai_rules=None,
        lite=True, num_ctx=getattr(ai.engine, "num_ctx", None),
    )
    context = km.build_context(
        "", sub, OLLAMA_KNOWLEDGE_MAX_CHARS, mode="plan", ignore_setting=True)
    prompt = builder._lite_assemble(
        _INSIGHT_GOAL, stage="plan",
        rules=_INSIGHT_PLAN_RULES_LITE.replace("__K__", str(OLLAMA_INSIGHT_QUERIES)),
        cue="JSON PLAN:", reminder="", knowledge_context=context)
    return prompt, builder


@trace_calls
def merged_cloud_insight_plan(km, lite: bool, prompt: str, builder,
                              schema: dict, relations: list) -> tuple:
    """
    prompt خطة الـ insights السحابية بالـ schema المدموج. في lite يرجع
    (prompt, builder) كما وصلا لأن build_insight_plan_prompt تكفّلت بهما.
    """
    if lite:
        return prompt, builder
    from core.knowledge_manager import _INSIGHT_PLAN_RULES

    builder = MergedPromptBuilder(schema=schema, relations=relations, ai_rules=None)
    context = km.build_context(
        "", schema, KNOWLEDGE_CONTEXT_MAX_CHARS, mode="plan", ignore_setting=True)
    builder._heads, builder._notes, rest = builder._split_knowledge(context)
    try:
        merged = bool(builder._heads or builder._notes)
        parts = [
            builder._section("RULES", _INSIGHT_PLAN_RULES.replace(
                "__K__", str(KNOWLEDGE_INSIGHT_QUERIES))),
            builder._section("SQL CONSTRAINTS", SQL_COMMON_CONSTRAINTS),
            builder._section("SCHEMA", builder._merged_schema(schema, with_samples=False)
                             if merged else builder._build_schema()),
        ]
        if relations:
            parts.append(builder._section("RELATIONS", builder._build_relations()))
        parts.extend(builder._knowledge_parts(rest))
        parts.append("JSON PLAN:")
        return "\n\n".join(parts), builder
    finally:
        builder._heads, builder._notes = {}, {}
