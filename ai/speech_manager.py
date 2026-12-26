"""
ai/speech_manager.py
====================
طبقة الصوت المستقلة: تحويل الصوت إلى نص (STT) والنص إلى صوت (TTS).

لا تعتمد على Streamlit ولا على project.db ولا على محرك SQL/RAG، ولا تستدعي
أي نموذج لغوي لتلخيص النتائج: الملخص المنطوق يُبنى محلياً من النتيجة نفسها.

المزودون:
- STT: "groq" (Whisper) و"gemini" — كلاهما يحتاج مفتاح API.
- TTS: "edge" (مجاني بلا مفتاح، لكنه خدمة غير رسمية قد تتوقف مؤقتاً)
       و"azure" (رسمي، يحتاج مفتاحاً ومنطقة) — بنفس أسماء الأصوات.

كل الدوال العامة تُرجع dict بنمط المشروع ولا ترفع استثناءات:
    {"ok": True, ...} أو {"ok": False, "error": "..."}

ملاحظة: لا يُستخدم trace_calls هنا عمداً، حتى لا تصل المفاتيح أو بايتات
الصوت إلى ملف اللوج.
"""

import asyncio
import base64
import logging
import re
from xml.sax.saxutils import escape

import httpx

logger = logging.getLogger(__name__)

STT_PROVIDERS = {"groq": "Groq Whisper", "gemini": "Google Gemini"}
TTS_PROVIDERS = {"edge": "Microsoft Edge (بدون مفتاح)", "azure": "Azure Speech"}
LANGUAGES = {"ar": "العربية", "en": "English"}
DIALECTS = {"egyptian": "مصرية", "msa": "فصحى"}
GENDERS = {"female": "نسائي", "male": "رجالي"}

DEFAULT_STT_MODELS = {"groq": "whisper-large-v3", "gemini": "gemini-flash-latest"}

DEFAULT_VOICE_SETTINGS = {
    "enabled": False,          # التجربة الصوتية اختيارية
    "language": "ar",
    "dialect": "egyptian",
    "gender": "female",
    "speed": 1.0,
    "stt_provider": "groq",
    "stt_model": "",           # فارغ = الافتراضي للمزود
    "tts_provider": "edge",
    "azure_region": "",
}

_VOICES = {
    ("ar", "egyptian", "female"): "ar-EG-SalmaNeural",
    ("ar", "egyptian", "male"): "ar-EG-ShakirNeural",
    ("ar", "msa", "female"): "ar-SA-ZariyahNeural",
    ("ar", "msa", "male"): "ar-SA-HamedNeural",
    ("en", None, "female"): "en-US-JennyNeural",
    ("en", None, "male"): "en-US-GuyNeural",
}

SAMPLE_TEXTS = {
    ("ar", "egyptian"): "أهلاً بيك في DataLens. ده مثال للصوت اللي اخترته.",
    ("ar", "msa"): "مرحباً بك في DataLens. هذا مثال على الصوت الذي اخترته.",
    ("en", None): "Welcome to DataLens. This is a sample of the selected voice.",
}

MIN_SPEED, MAX_SPEED = 0.5, 1.5
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_SPOKEN_CHARS = 900
HTTP_TIMEOUT = 45.0


# ══════════════════════════════════════════════════════════════
#  الإعدادات
# ══════════════════════════════════════════════════════════════

def normalize_settings(raw: dict = None) -> dict:
    """دمج المحفوظ مع الافتراضي، وتصحيح أي قيمة غير معروفة."""
    s = dict(DEFAULT_VOICE_SETTINGS)
    s.update({k: v for k, v in (raw or {}).items() if k in s and v is not None})
    allowed = {
        "language": LANGUAGES, "dialect": DIALECTS, "gender": GENDERS,
        "stt_provider": STT_PROVIDERS, "tts_provider": TTS_PROVIDERS,
    }
    for key, options in allowed.items():
        if s[key] not in options:
            s[key] = DEFAULT_VOICE_SETTINGS[key]
    try:
        s["speed"] = min(MAX_SPEED, max(MIN_SPEED, float(s["speed"])))
    except (TypeError, ValueError):
        s["speed"] = 1.0
    s["enabled"] = bool(s["enabled"])
    return s


def voice_name(settings: dict, language: str = None) -> str:
    s = normalize_settings(settings)
    lang = language or s["language"]
    dialect = s["dialect"] if lang == "ar" else None
    return _VOICES[(lang, dialect, s["gender"])]


def sample_text(settings: dict) -> str:
    s = normalize_settings(settings)
    return SAMPLE_TEXTS[(s["language"], s["dialect"] if s["language"] == "ar" else None)]


def detect_language(text: str, default: str = "ar") -> str:
    """لغة النص حسب الحروف الغالبة: الصوت الإنجليزي لا يقرأ العربية."""
    arabic = len(re.findall(r"[\u0621-\u064A]", text or ""))
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    if arabic == latin == 0:
        return default
    return "ar" if arabic >= latin * 0.5 else "en"


# ══════════════════════════════════════════════════════════════
#  STT
# ══════════════════════════════════════════════════════════════

def transcribe(audio: bytes, settings: dict, api_key: str,
               filename: str = "question.wav", mime: str = "audio/wav") -> dict:
    """تحويل التسجيل إلى نص. يرجع {"ok": True, "text": ...}."""
    s = normalize_settings(settings)
    provider = s["stt_provider"]
    model = (s["stt_model"] or "").strip() or DEFAULT_STT_MODELS[provider]

    if not audio:
        return _fail("التسجيل فارغ. سجّل السؤال من جديد.")
    if len(audio) > MAX_AUDIO_BYTES:
        return _fail("التسجيل أكبر من 25 ميجابايت. سجّل سؤالاً أقصر.")
    if not api_key:
        return _fail(f"لا يوجد مفتاح API لمزود {STT_PROVIDERS[provider]}. أضفه من إعدادات الصوت.")
    if not re.fullmatch(r"[\w.\-]+(/[\w.\-]+)?", model):
        return _fail("اسم نموذج تحويل الصوت غير صالح.")

    try:
        if provider == "groq":
            r = httpx.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key}"},
                data={"model": model, "language": s["language"],
                      "response_format": "json", "temperature": "0"},
                files={"file": (filename, audio, mime)},
                timeout=HTTP_TIMEOUT,
            )
            r.raise_for_status()
            text = r.json().get("text", "")
        else:
            prompt = (
                f"Transcribe this audio verbatim. Expected language: "
                f"{'Arabic (may be Egyptian dialect)' if s['language'] == 'ar' else 'English'}. "
                "Return only the transcript. Return nothing if there is no speech."
            )
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": api_key},
                json={"contents": [{"parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime,
                                     "data": base64.b64encode(audio).decode()}},
                ]}], "generationConfig": {"temperature": 0}},
                timeout=HTTP_TIMEOUT,
            )
            r.raise_for_status()
            parts = r.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
    except Exception as e:
        return _http_fail("تحويل الصوت إلى نص", e)

    text = (text or "").strip()
    if not text:
        return _fail("لم يُتعرَّف على كلام في التسجيل. حاول في مكان أهدأ.")
    return {"ok": True, "text": text}


# ══════════════════════════════════════════════════════════════
#  TTS
# ══════════════════════════════════════════════════════════════

def synthesize(text: str, settings: dict, api_key: str = "") -> dict:
    """تحويل النص إلى MP3. يرجع {"ok": True, "audio": bytes, "mime": ...}."""
    s = normalize_settings(settings)
    text = (text or "").strip()
    if not text:
        return _fail("لا يوجد نص لقراءته.")
    voice = voice_name(s, detect_language(text, s["language"]))
    rate = f"{round((s['speed'] - 1) * 100):+d}%"

    try:
        if s["tts_provider"] == "azure":
            region = (s["azure_region"] or "").strip().lower()
            if not api_key or not re.fullmatch(r"[a-z0-9]+", region):
                return _fail("Azure Speech يحتاج مفتاحاً ومنطقة صحيحة (مثل westeurope).")
            locale = "-".join(voice.split("-")[:2])
            ssml = (
                f"<speak version='1.0' xml:lang='{locale}'><voice name='{voice}'>"
                f"<prosody rate='{rate}'>{escape(text)}</prosody></voice></speak>"
            )
            r = httpx.post(
                f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
                headers={
                    "Ocp-Apim-Subscription-Key": api_key,
                    "Content-Type": "application/ssml+xml",
                    "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
                    "User-Agent": "DataLens",
                },
                content=ssml.encode("utf-8"),
                timeout=HTTP_TIMEOUT,
            )
            r.raise_for_status()
            audio = r.content
        else:
            audio = asyncio.run(asyncio.wait_for(_edge_audio(text, voice, rate), HTTP_TIMEOUT))
    except ImportError:
        return _fail("مكتبة edge-tts غير مثبتة على السيرفر.")
    except Exception as e:
        return _http_fail("تحويل النص إلى صوت", e)

    if not audio:
        return _fail("لم ترجع خدمة الصوت أي بيانات. حاول مرة أخرى أو غيّر المزود.")
    return {"ok": True, "audio": audio, "mime": "audio/mpeg"}


async def _edge_audio(text: str, voice: str, rate: str) -> bytes:
    import edge_tts  # استيراد متأخر: غيابها لا يعطّل بقية التطبيق

    buf = bytearray()
    async for chunk in edge_tts.Communicate(text, voice, rate=rate).stream():
        if chunk["type"] == "audio":
            buf.extend(chunk["data"])
    return bytes(buf)


# ══════════════════════════════════════════════════════════════
#  الملخص المنطوق (محلي، بلا AI)
# ══════════════════════════════════════════════════════════════

def build_spoken_text(result: dict, result_type: str, settings: dict) -> str:
    """
    نص قصير للقراءة: الإجابة/السرد بعد تنظيف Markdown، أو وصف موجز
    للجدول/الرسم/المقياس. يرجع "" لو لا يوجد ما يُقرأ.
    """
    if not result or not result.get("ok"):
        return ""
    s = normalize_settings(settings)
    ar = s["language"] == "ar"

    if result_type in ("qa", "story"):
        return _shorten(_clean_markdown(
            result.get("answer" if result_type == "qa" else "story") or ""), ar)

    df = result.get("df")
    if df is None or not hasattr(df, "empty") or df.empty:
        return "لا توجد بيانات مطابقة." if ar else "No matching data."

    if result_type in ("gauge", "kpi"):
        row = df.iloc[0].to_dict()
        if result_type == "gauge":
            value = _fmt(row.get("current_value"))
            lo, hi = _fmt(row.get("min_value")), _fmt(row.get("max_value"))
            return (f"القيمة الحالية {value}، ضمن مدى من {lo} إلى {hi}." if ar
                    else f"The current value is {value}, on a range from {lo} to {hi}.")
        value, target = _fmt(row.get("actual_value")), _fmt(row.get("target_value"))
        return (f"القيمة الفعلية {value}، والهدف {target}." if ar
                else f"The actual value is {value}, and the target is {target}.")

    rows, cols = len(df), [str(c) for c in df.columns]
    kind = ("الرسم البياني" if result_type == "chart" else "الجدول") if ar else (
        "The chart" if result_type == "chart" else "The table")
    parts = [f"{kind} يحتوي على {rows} من الصفوف." if ar else f"{kind} has {rows} rows."]

    if rows == 1:
        pairs = "، " if ar else ", "
        parts.append(pairs.join(f"{c}: {_fmt(df.iloc[0, i])}" for i, c in enumerate(cols[:5])) + ".")
    else:
        sep = "، " if ar else ", "
        parts.append(("الأعمدة: " if ar else "Columns: ") + sep.join(cols[:5]) + ".")
        extremes = _extremes(df, ar)
        if extremes:
            parts.append(extremes)
    return _shorten(" ".join(parts), ar)


def _extremes(df, ar: bool) -> str:
    """أعلى وأقل قيمة في أول عمود رقمي (بلا جمع: قد يكون نسباً)."""
    from pandas.api.types import is_bool_dtype, is_numeric_dtype

    for i in range(1, df.shape[1]):
        col = df.iloc[:, i]
        if not is_numeric_dtype(col) or is_bool_dtype(col):
            continue
        values = col.reset_index(drop=True).dropna()
        if values.empty:
            continue
        hi, lo = values.idxmax(), values.idxmin()
        name = str(df.columns[i])
        hi_label, lo_label = _fmt(df.iloc[hi, 0]), _fmt(df.iloc[lo, 0])
        if ar:
            return (f"أعلى {name} هو {_fmt(values[hi])} عند {hi_label}، "
                    f"وأقل قيمة {_fmt(values[lo])} عند {lo_label}.")
        return (f"The highest {name} is {_fmt(values[hi])} at {hi_label}, "
                f"and the lowest is {_fmt(values[lo])} at {lo_label}.")
    return ""


def _fmt(value) -> str:
    if value is None or str(value) in ("nan", "NaN", "NaT", "<NA>"):
        return "-"
    if isinstance(value, bool):
        return str(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer():
        return f"{int(number):,}"
    return f"{number:,.2f}".rstrip("0").rstrip(".")


def _clean_markdown(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)           # كتل الكود
    text = re.sub(r"^\s*\|.*$", " ", text, flags=re.M)           # صفوف الجداول
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)         # الروابط
    text = re.sub(r"^\s*(#{1,6}|>|[-*+•])\s*", "", text, flags=re.M)
    text = re.sub(r"[*`~]|__", "", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return " ".join(ln if ln[-1] in ".!?؟:،" else ln + "." for ln in lines)


def _shorten(text: str, ar: bool, limit: int = MAX_SPOKEN_CHARS) -> str:
    """قص عند نهاية جملة (الفاصلة العشرية ليست نهاية جملة)."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    ends = [m.end() for m in re.finditer(r"[.!?؟](?=\s)", head)]
    head = head[:ends[-1]] if ends else head.rsplit(" ", 1)[0] + "."
    return head + (" باقي التفاصيل على الشاشة." if ar else " More details are on screen.")


# ══════════════════════════════════════════════════════════════
#  الأخطاء
# ══════════════════════════════════════════════════════════════

def _fail(message: str) -> dict:
    return {"ok": False, "error": message}


def _http_fail(action: str, e: Exception) -> dict:
    """رسالة واضحة للمستخدم دون كشف المفتاح أو جسم الطلب."""
    status = getattr(getattr(e, "response", None), "status_code", None) or getattr(e, "status", None)
    logger.warning("speech failure: %s (status=%s)", type(e).__name__, status)
    if status in (401, 403):
        reason = "المفتاح مرفوض أو الخدمة رفضت الاتصال"
    elif status == 429:
        reason = "تم تجاوز حد الاستخدام المجاني، حاول بعد قليل"
    elif status in (400, 404):
        reason = "الطلب مرفوض، راجع اسم النموذج والإعدادات"
    elif isinstance(e, (httpx.TimeoutException, asyncio.TimeoutError, TimeoutError)):
        reason = "انتهت مهلة الاتصال"
    elif status:
        reason = f"الخدمة غير متاحة (رمز {status})"
    else:
        reason = "تعذر الاتصال بالخدمة"
    return _fail(f"فشل {action}: {reason}.")
