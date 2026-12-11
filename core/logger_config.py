"""
core/logger_config.py
=====================
إعداد التسجيل المركزي لـ DataLens:
- كتابة السجلات إلى ملف دوّار.
- دعم مستويات INFO وDEBUG عبر DATALENS_LOG_LEVEL.
- قناة اختيارية لعرض تنبيهات مختارة داخل Streamlit (opt-in فقط).
- ربط اسم المستخدم بسياق التنفيذ.
- تتبّع الدوال (trace_calls) بأسلوب هادئ: يسجل الدوال البطيئة والأخطاء
  فقط افتراضياً، ويمكن تفعيل التتبع الكامل عند الحاجة.
- منع تكرار رسائل التهيئة الدورية في ملف اللوج (_OnceFilter).

سياسة عرض السجلات في الواجهة:
--------------------------------
اللوج الكامل (WARNING/ERROR وغيرها) يذهب دائماً إلى الملف فقط. كثير
من التحذيرات داخلية وعابرة (مثل فشل اتصال مؤقت بمحرك AI يُعاد
تلقائياً، أو تصحيح تلقائي لاسم عمود) ولا تهم المستخدم، فعرضها كلها
كان يُغرق الواجهة برسائل خطأ رغم نجاح العملية في النهاية. لذلك لا
يدخل طابور الواجهة إلا سجل يحمل صراحةً extra={"ui_notify": True}:

    logger.warning("تعذر حفظ الإعداد", extra={"ui_notify": True})

أخطاء الصفحات غير المعالجة تُعرض أصلاً من main.py برسالة عامة، فلا
حاجة لتمريرها من هنا.

التحكم في حجم رسائل DEBUG (متغيرات بيئة):
-------------------------------------------
DATALENS_TRACE_CALLS = "0" (الافتراضي) | "1"
    "0": لا يُسجَّل بدء/انتهاء كل دالة. يُسجَّل فقط ما تجاوز زمنه
         الذاتي DATALENS_TRACE_SLOW_MS، وأي استثناء.
    "1": تتبع كامل (start/complete لكل دالة) — لتشخيص مشكلة محددة فقط.
DATALENS_TRACE_SLOW_MS = 500 (الافتراضي)
    حد الزمن بالميلي ثانية لاعتبار الدالة "بطيئة" في الوضع الهادئ.

الزمن الذاتي (self time) في trace_calls:
-----------------------------------------
الدوال المزينة تتداخل عادةً (صفحة ← تخطيط ← خلية ← رسم)، وكانت كل
دالة في السلسلة تُسجَّل "بطيئة" بزمنها الكلي لمجرد أن الدالة الأعمق
بطيئة، فيتكرر نفس التأخير في 5-7 أسطر. الآن تُقاس لكل دالة:
  - total_ms: الزمن الكلي (شامل الدوال المزينة التي استدعتها).
  - self_ms : الكلي ناقص زمن الدوال المزينة التي استدعتها مباشرة.
ويُسجَّل "CALL slow" بحسب self_ms فقط، فيظهر سطر واحد عند الدالة
الفعلية البطيئة. عند التنفيذ المتوازي (ThreadPoolExecutor مع
copy_context) قد يتجاوز مجموع أزمنة الأبناء زمن الأب فيُقصّ self_ms
عند صفر. الدوال async والمولّدات تبقى بزمنها الكلي (self = total)
لأن ContextVar لا تتتبع حدود الاستئناف فيها بشكل موثوق.

منع تكرار رسائل التهيئة (_OnceFilter):
-----------------------------------------
Streamlit يعيد تشغيل main.py مع كل تفاعل، وكل AuthManager()/ProjectDB()
جديد يكتب سطر "initialized"؛ فتتكرر عشرات المرات بنفس النص. الفلتر
يُطبَّق على ملف اللوج فقط ويسمح بظهور كل رسالة مطابقة لأحد
_ONCE_PREFIXES مرة واحدة كل _ONCE_TTL_SECONDS (النص الكامل مفتاحاً، فيظهر
سطر لكل مشروع). التحذيرات والأخطاء لا تُفلتر أبداً. لإضافة رسالة دورية
أخرى يكفي إضافة بدايتها إلى _ONCE_PREFIXES.

تكرار الاستثناءات:
--------------------
الاستثناء الواحد يمر عادةً عبر عدة دوال مزينة بـ trace_calls متداخلة،
وكانت كل واحدة تطبع نفس الـ Stack Trace. الآن يُطبع مرة واحدة عند أول
دالة تلتقطه، ويُوسَم الاستثناء كمسجَّل فلا تكرره بقية السلسلة.
"""

import inspect
import logging
import logging.handlers
import os
import re
from collections import deque
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
from threading import Lock
from time import monotonic, perf_counter
from typing import Optional
from warnings import filterwarnings

from config import DATA_DIR


LOG_DIR = DATA_DIR / "logs"
LOG_FILE = LOG_DIR / "app.log"
LOG_MAX_BYTES = 5 * 1024 * 1024
LOG_BACKUP_COUNT = 5
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(username)-15s | %(name)15s | %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# ── إعدادات تتبع الدوال (تُقرأ مرة واحدة عند الاستيراد) ──────────
TRACE_ALL_CALLS = os.getenv("DATALENS_TRACE_CALLS", "0").strip() == "1"
try:
    TRACE_SLOW_MS = float(os.getenv("DATALENS_TRACE_SLOW_MS", "500"))
except ValueError:
    TRACE_SLOW_MS = 500.0

# ── منع تكرار رسائل التهيئة الدورية (راجع _OnceFilter) ──────────
# بدايات الرسائل التي تتكرر مع كل rerun في Streamlit دون قيمة تشخيصية
# عند تكرارها. المقارنة على بداية نص الرسالة بعد التنسيق.
_ONCE_PREFIXES = (
    "Application startup",
    "RTL layout applied",
    "users.db initialized",
    "ProjectDB initialized",
)
# أقل فاصل (ثوانٍ) بين ظهورين لنفس الرسالة؛ بعده تظهر من جديد
_ONCE_TTL_SECONDS = 600

_DEFAULT_USERNAME = "-"
_current_username: ContextVar[str] = ContextVar(
    "current_username", default=_DEFAULT_USERNAME
)

# مُجمِّع زمن الأبناء للدالة المزينة الجارية (لحساب self_ms في trace_calls).
# القيمة: قائمة من عنصر واحد [مجموع أزمنة الدوال المزينة التي استدعتها هذه الدالة]
_child_time: ContextVar[Optional[list]] = ContextVar("trace_child_time", default=None)

# طابور رسائل الواجهة: لا يُملأ إلا بسجلات opt-in (راجع _UIQueueHandler)
_UI_MESSAGES = deque(maxlen=100)
_UI_MESSAGES_LOCK = Lock()
_is_configured = False

# وسم يوضع على الاستثناء بعد تسجيله لمنع تكرار الـ Stack Trace
_LOGGED_FLAG = "_datalens_logged"

_SECRET_PATTERNS = (
    # Authorization headers may contain a scheme and credential; redact the full value first.
    (re.compile(r"(?i)(authorization\s*[:=]\s*)[^\r\n]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\bBearer\s+[^\s,;]+"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)(api[_ -]?key|token|password|secret)(\s*[:=]\s*)([^\s,;]+)"), r"\1\2[REDACTED]"),
)


def _redact_text(value) -> str:
    text = str(value)
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class _SecretRedactionFilter(logging.Filter):
    """تنقيح الأسرار من نص السجل ورسالة الاستثناء قبل كتابتهما."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = _redact_text(record.getMessage())
            record.args = ()
            if record.exc_info:
                formatter = logging.Formatter()
                record.exc_text = _redact_text(formatter.formatException(record.exc_info))
                record.exc_info = None
        except Exception:
            # لا ينبغي أن يؤدي فشل التنقيح إلى تعطيل التسجيل.
            pass
        return True


def set_log_username(username: str = None) -> None:
    """ضبط اسم المستخدم لسياق التنفيذ الحالي دون الوصول إلى session_state من threads."""
    _current_username.set(username.strip() if username else _DEFAULT_USERNAME)


def clear_log_username() -> None:
    """إعادة اسم المستخدم إلى القيمة الافتراضية."""
    _current_username.set(_DEFAULT_USERNAME)


class _UsernameFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.username = _current_username.get()
        return True


class _OnceFilter(logging.Filter):
    """
    يسمح بظهور رسائل التهيئة الدورية (_ONCE_PREFIXES) مرة واحدة كل
    _ONCE_TTL_SECONDS في ملف اللوج، ويمنع تكرارها مع كل rerun.
    لا يمس WARNING فأعلى ولا أي رسالة لا تبدأ بأحد المقاطع المعرَّفة.
    """

    def __init__(self) -> None:
        super().__init__()
        self._last_seen: dict = {}
        self._lock = Lock()

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING:
            return True
        try:
            message = record.getMessage()
        except Exception:
            return True
        if not message.startswith(_ONCE_PREFIXES):
            return True

        key = (record.name, message)
        now = monotonic()
        with self._lock:
            last = self._last_seen.get(key)
            if last is not None and now - last < _ONCE_TTL_SECONDS:
                return False
            self._last_seen[key] = now
        return True


def _safe_ui_message(record: logging.LogRecord) -> str:
    """تنقيح الأنماط الشائعة للأسرار قبل إظهار نص التحذير/الخطأ في الواجهة."""
    try:
        message = record.getMessage()
    except Exception:
        message = "تعذر قراءة تفاصيل رسالة السجل"

    message = _redact_text(message)
    message = " ".join(str(message).split())
    return message[:500]


class _UIQueueHandler(logging.Handler):
    """
    قناة تمرير تنبيهات مختارة إلى دورة Streamlit الحالية.

    لا تلتقط إلا سجلات WARNING فأعلى التي تحمل صراحةً
    extra={"ui_notify": True}؛ كل ما عداها يبقى في ملف اللوج فقط.
    كما تتجاهل التكرار المتتالي لنفس الرسالة حتى لا تتراكم بطاقات
    متطابقة في الواجهة.
    """

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno < logging.WARNING:
            return
        if not getattr(record, "ui_notify", False):
            return
        try:
            item = {
                "level": record.levelname,
                "logger": record.name,
                "message": _safe_ui_message(record),
            }
            with _UI_MESSAGES_LOCK:
                if _UI_MESSAGES and _UI_MESSAGES[-1] == item:
                    return
                _UI_MESSAGES.append(item)
        except Exception:
            self.handleError(record)


def drain_ui_log_messages() -> list:
    """إرجاع التنبيهات المتراكمة ثم تفريغها؛ تُستدعى من main.py على thread الواجهة."""
    with _UI_MESSAGES_LOCK:
        messages = list(_UI_MESSAGES)
        _UI_MESSAGES.clear()
    return messages


# ══════════════════════════════════════════════════════════════
#  trace_calls — تتبع الدوال
# ══════════════════════════════════════════════════════════════

def _log_failure(log: logging.Logger, function_name: str, exc: BaseException) -> None:
    """
    تسجيل فشل دالة: الـ Stack Trace كاملاً مرة واحدة فقط (عند أول دالة
    في السلسلة تلتقط الاستثناء)، وبقية الدوال المتداخلة التي يمر بها
    نفس الاستثناء لا تكرره (سطر DEBUG مختصر فقط في وضع التتبع الكامل).
    """
    if getattr(exc, _LOGGED_FLAG, False):
        if TRACE_ALL_CALLS:
            log.debug("CALL failed (propagated) | function=%s", function_name)
        return
    log.error("CALL failed | function=%s", function_name, exc_info=exc)
    try:
        setattr(exc, _LOGGED_FLAG, True)
    except Exception:
        pass  # بعض الاستثناءات المدمجة لا تقبل إضافة خصائص — نتجاوز الوسم


def _report_timing(log: logging.Logger, function_name: str,
                   total_s: float, self_s: float) -> None:
    """
    تسجيل زمن دالة عند DEBUG: كل الدوال في وضع التتبع الكامل، وإلا فقط
    ما تجاوز زمنه الذاتي (self) الحد TRACE_SLOW_MS — فلا تتكرر نفس
    الحالة البطيئة عند كل دالة تحتها في سلسلة الاستدعاء.
    """
    if not log.isEnabledFor(logging.DEBUG):
        return
    total_ms, self_ms = total_s * 1000, self_s * 1000
    if TRACE_ALL_CALLS:
        log.debug(
            "CALL complete | function=%s | total_ms=%.2f | self_ms=%.2f",
            function_name, total_ms, self_ms,
        )
    elif self_ms >= TRACE_SLOW_MS:
        log.debug(
            "CALL slow | function=%s | self_ms=%.2f | total_ms=%.2f",
            function_name, self_ms, total_ms,
        )


def _enter_call() -> tuple:
    """بدء قياس دالة متزامنة: تسجيل مُجمِّع أبنائها كسياق جارٍ."""
    parent = _child_time.get()
    acc = [0.0]
    token = _child_time.set(acc)
    return perf_counter(), parent, acc, token


def _leave_call(state: tuple) -> tuple:
    """
    إنهاء القياس واسترجاع سياق الأب. يرجع (الزمن الكلي، الزمن الذاتي)
    بالثواني، ويضيف الزمن الكلي لمُجمِّع الأب ليخصمه من زمنه الذاتي.
    """
    started, parent, acc, token = state
    try:
        _child_time.reset(token)
    except ValueError:
        pass  # السياق تغيّر (thread مختلف) — القياس يبقى صالحاً دون استرجاع
    total = perf_counter() - started
    if parent is not None:
        parent[0] += total
    return total, max(0.0, total - acc[0])


def trace_calls(func):
    """
    Decorator لتتبع الدوال بأسلوب هادئ (راجع توثيق الوحدة أعلاه):
    - افتراضياً: يسجل عند DEBUG فقط الدوال التي تجاوز زمنها الذاتي
      TRACE_SLOW_MS، بالإضافة إلى الاستثناءات (Stack Trace مرة واحدة
      لكل استثناء).
    - مع DATALENS_TRACE_CALLS=1: start/complete لكل دالة.
    لا يسجل args أو kwargs أو قيم الإرجاع منعاً لتسريب بيانات المستخدم.
    يعيد رفع الاستثناءات كما هي، وكلها تُكتب في ملف اللوج فقط.
    """
    if getattr(func, "__datalens_trace_calls__", False):
        return func

    log = logging.getLogger(func.__module__)
    function_name = func.__qualname__

    def _log_start():
        if TRACE_ALL_CALLS and log.isEnabledFor(logging.DEBUG):
            log.debug("CALL start | function=%s", function_name)

    # ── async / generators: زمن كلي فقط (self = total) ──
    if inspect.isasyncgenfunction(func):
        @wraps(func)
        async def async_generator_wrapper(*args, **kwargs):
            _log_start()
            started = perf_counter()
            try:
                async for item in func(*args, **kwargs):
                    yield item
            except Exception as exc:
                _log_failure(log, function_name, exc)
                raise
            else:
                elapsed = perf_counter() - started
                _report_timing(log, function_name, elapsed, elapsed)
        wrapper = async_generator_wrapper

    elif inspect.iscoroutinefunction(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            _log_start()
            started = perf_counter()
            try:
                result = await func(*args, **kwargs)
            except Exception as exc:
                _log_failure(log, function_name, exc)
                raise
            elapsed = perf_counter() - started
            _report_timing(log, function_name, elapsed, elapsed)
            return result
        wrapper = async_wrapper

    elif inspect.isgeneratorfunction(func):
        @wraps(func)
        def generator_wrapper(*args, **kwargs):
            _log_start()
            started = perf_counter()
            try:
                yield from func(*args, **kwargs)
            except Exception as exc:
                _log_failure(log, function_name, exc)
                raise
            else:
                elapsed = perf_counter() - started
                _report_timing(log, function_name, elapsed, elapsed)
        wrapper = generator_wrapper

    # ── الدوال العادية: زمن كلي + ذاتي ──
    else:
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            _log_start()
            state = _enter_call()
            try:
                result = func(*args, **kwargs)
            except Exception as exc:
                _leave_call(state)
                _log_failure(log, function_name, exc)
                raise
            total, self_time = _leave_call(state)
            _report_timing(log, function_name, total, self_time)
            return result
        wrapper = sync_wrapper

    wrapper.__datalens_trace_calls__ = True
    return wrapper


def setup_logging(level: int = logging.INFO) -> None:
    """
    تهيئة التسجيل مرة واحدة. يمكن استدعاؤها مجدداً لتغيير مستوى التسجيل
    دون إضافة handlers مكررة أثناء Streamlit reruns.
    """
    global _is_configured

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    if _is_configured:
        for handler in root_logger.handlers:
            if getattr(handler, "_datalens_handler", False):
                handler.setLevel(
                    logging.WARNING if isinstance(handler, _UIQueueHandler) else level
                )
        return

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)

    file_handler = logging.handlers.RotatingFileHandler(
        str(LOG_FILE),
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(_UsernameFilter())
    file_handler.addFilter(_SecretRedactionFilter())
    file_handler.addFilter(_OnceFilter())
    file_handler._datalens_handler = True
    root_logger.addHandler(file_handler)

    ui_handler = _UIQueueHandler()
    ui_handler.setLevel(logging.WARNING)
    ui_handler.addFilter(_SecretRedactionFilter())
    ui_handler._datalens_handler = True
    root_logger.addHandler(ui_handler)

    filterwarnings("ignore", message="Unknown extension is not supported")
    logging.captureWarnings(True)
    logging.getLogger("py.warnings").setLevel(level)

    # مكتبات خارجية كثيرة الثرثرة عند DEBUG — نُبقيها عند WARNING
    for noisy_logger in ("httpx", "httpcore", "urllib3", "PIL", "watchdog",
                         "matplotlib", "fsevents", "asyncio"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)

    _is_configured = True
    logging.getLogger(__name__).info(
        "Logging initialized | file=%s | level=%s | trace_all=%s | slow_ms=%.0f | "
        "max_bytes=%d | backups=%d",
        LOG_FILE,
        logging.getLevelName(level),
        TRACE_ALL_CALLS,
        TRACE_SLOW_MS,
        LOG_MAX_BYTES,
        LOG_BACKUP_COUNT,
    )