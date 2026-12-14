"""
ai/gemini.py
============
محرك Google Gemini AI.
يرث من BaseEngine ويطبق get_models / send / status.

🆕 send() يدعم max_output_tokens وjson_mode (راجع ai/base_engine.py):
- json_mode يضبط generationConfig.responseMimeType = "application/json"
  فيلتزم Gemini برد JSON صالح دون أسوار markdown أو نص قبل/بعد الكائن.
- نماذج Gemini 2.5 تستهلك جزءاً من maxOutputTokens في "التفكير" الداخلي
  قبل كتابة الرد، لذا السقف الافتراضي 2048 كان يقطع الردود؛
  المستدعي يرفعه عبر max_output_tokens (خطط الاستعلامات والإجابات النصية).

🆕 كشف الرد المقطوع:
- لو أنهى Gemini الرد بسبب MAX_TOKENS يُعاد "truncated": True مع النص
  الجزئي (وليس نجاحاً صامتاً) ليقرر المستدعي: تنبيه المستخدم أو إعادة المحاولة.
- نص الرد يُجمَع من كل الـ parts (وليس الأول فقط)، مع تجاهل parts
  "التفكير" (thought=True) حتى لا يتسرب نص التفكير الداخلي للإجابة.
"""


from core.logger_config import trace_calls

import logging
from typing import Optional

import httpx

from ai.base_engine import BaseEngine

logger = logging.getLogger(__name__)

GEMINI_API_BASE   = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_LIST_URL   = f"{GEMINI_API_BASE}/models"
GEMINI_GEN_URL    = f"{GEMINI_API_BASE}/models/{{model}}:generateContent"

# سقف الرد الافتراضي حين لا يمرّر المستدعي max_output_tokens
DEFAULT_MAX_OUTPUT_TOKENS = 2048


class GeminiEngine(BaseEngine):
    """
    محرك Google Gemini.

    الاستخدام:
        engine = GeminiEngine(api_key="AIza...", model="gemini-2.0-flash")
        models = engine.get_models()
        result = engine.send("SELECT * FROM sales")
        plan   = engine.send(prompt, 0.0, max_output_tokens=4096, json_mode=True)
    """

    supports_json_mode = True

    @trace_calls
    def __init__(self, api_key: str, model: str = "gemini-2.0-flash", timeout: int = 30):
        super().__init__(api_key, model, timeout)

    # ──────────────────────────────────────────────────────────
    #  قائمة النماذج
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def get_models(self) -> dict:
        """إرجاع قائمة نماذج Gemini المتاحة."""
        if not self.api_key:
            return {"ok": False, "error": "API key غير موجود", "error_type": "auth"}
        try:
            resp = httpx.get(
                GEMINI_LIST_URL,
                params={"key": self.api_key},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data   = resp.json()
            models = [
                m["name"].replace("models/", "")
                for m in data.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])
            ]
            logger.info("Gemini models fetched: %d models", len(models))
            return {"ok": True, "models": models}

        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            msg = f"HTTP {status}: {e.response.text[:200]}"
            logger.error("Gemini get_models HTTP error: %s", msg)
            error_type = "auth" if status in (401, 403) else ("rate_limit" if status == 429 else "other")
            return {"ok": False, "error": msg, "error_type": error_type}
        except httpx.RequestError as e:
            logger.error("Gemini get_models connection error: %s", e)
            return {"ok": False, "error": f"خطأ في الاتصال: {e}", "error_type": "transient"}
        except Exception as e:
            logger.error("Gemini get_models unexpected error: %s", e)
            return {"ok": False, "error": str(e), "error_type": "other"}

    # ──────────────────────────────────────────────────────────
    #  إرسال Prompt
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def send(
        self,
        prompt: str,
        temperature: float = 0.1,
        timeout_override: Optional[int] = None,
        max_output_tokens: Optional[int] = None,
        json_mode: bool = False,
    ) -> dict:
        """
        إرسال prompt إلى Gemini وإرجاع الرد.
        يرجع: {"ok": True, "text": "...", "truncated": bool} أو
              {"ok": False, "error": "...", "error_type": "auth"|"rate_limit"|"transient"|"other"}

        truncated=True يعني أن Gemini توقف عند سقف التوكنات فالنص ناقص.

        error_type يُستخدم في AIManager للتمييز بين خطأ دائم (مثل رفض
        المصادقة — لا فائدة من إعادة المحاولة بنفس المفتاح) وخطأ مؤقت
        (انقطاع شبكة عابر أو ضغط مؤقت) يستحق إعادة المحاولة فعلاً.

        timeout_override: مهلة اتصال بديلة لهذا الاستدعاء فقط (بدون
        تعديل self.timeout الدائم) — راجع BaseEngine.send للتفاصيل.
        max_output_tokens / json_mode: راجع توثيق الوحدة.
        """
        if not self.api_key:
            return {"ok": False, "error": "API key غير موجود", "error_type": "auth"}
        if not self.model:
            return {"ok": False, "error": "لم يتم تحديد النموذج", "error_type": "other"}
        if not prompt.strip():
            return {"ok": False, "error": "الـ prompt فارغ", "error_type": "other"}

        effective_timeout = timeout_override or self.timeout

        generation_config = {
            "temperature"    : max(0.0, min(2.0, temperature)),
            "maxOutputTokens": int(max_output_tokens or DEFAULT_MAX_OUTPUT_TOKENS),
        }
        if json_mode:
            generation_config["responseMimeType"] = "application/json"

        url     = GEMINI_GEN_URL.format(model=self.model)
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": generation_config,
        }
        # لا يُسجَّل نص الـ prompt نفسه: آلاف الأحرف وبيانات المستخدم داخل ملف اللوج
        logger.debug(
            "Gemini request | model=%s | prompt_chars=%d | max_tokens=%s | json_mode=%s",
            self.model, len(prompt), generation_config["maxOutputTokens"], json_mode,
        )
        try:
            resp = httpx.post(
                url,
                params={"key": self.api_key},
                json=payload,
                timeout=effective_timeout,
            )
            resp.raise_for_status()
            data = resp.json()

            # استخراج النص من الرد
            candidates = data.get("candidates", [])
            if not candidates:
                return {"ok": False, "error": "الرد لا يحتوي على candidates", "error_type": "other"}

            parts = candidates[0].get("content", {}).get("parts", [])
            if not parts:
                # MAX_TOKENS بلا أي نص: التفكير الداخلي استهلك السقف كله
                if candidates[0].get("finishReason") == "MAX_TOKENS":
                    logger.warning(
                        "Gemini hit MAX_TOKENS before writing any text (limit=%s)",
                        generation_config["maxOutputTokens"],
                    )
                    return {
                        "ok": False,
                        "error": "استهلك النموذج سقف التوكنات في التفكير قبل كتابة الرد",
                        "error_type": "transient",
                    }
                return {"ok": False, "error": "الرد لا يحتوي على parts", "error_type": "other"}

            # كل parts النصية (بدون parts التفكير الداخلي thought=True)
            text = "".join(
                p.get("text", "") for p in parts if not p.get("thought")
            ).strip()
            if not text:
                return {"ok": False, "error": "الرد فارغ", "error_type": "other"}

            truncated = candidates[0].get("finishReason") == "MAX_TOKENS"
            if truncated:
                # الرد وصل لسقف التوكنات: يُعاد للمستدعي بعلامة truncated ليتصرف
                logger.warning("Gemini response hit MAX_TOKENS (limit=%s)", generation_config["maxOutputTokens"])

            logger.info("Gemini response received: %d chars", len(text))
            return {"ok": True, "text": text, "truncated": truncated}

        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            msg = f"HTTP {status}: {e.response.text[:200]}"
            logger.error("Gemini send HTTP error: %s", msg)

            if status in (401, 403):
                # خطأ مصادقة دائم — لا فائدة من إعادة المحاولة بنفس المفتاح.
                # الأسباب الشائعة: قيد IP/Application restriction على المفتاح
                # في Google Cloud Console (خطير خصوصاً على استضافة سحابية
                # بـ IP متغير مثل Streamlit Community Cloud)، أو Generative
                # Language API غير مفعّلة على المشروع المرتبط بالمفتاح،
                # أو المفتاح غير صالح/منتهي.
                friendly = (
                    "فشل التحقق من مفتاح Gemini API (401/403). الأسباب "
                    "المحتملة: (1) قيد IP على المفتاح في Google Cloud "
                    "Console — يجب ضبط Application restrictions على None، "
                    "(2) عدم تفعيل Generative Language API على نفس "
                    "المشروع، (3) مفتاح غير صالح."
                )
                return {"ok": False, "error": f"{friendly}\n({msg})", "error_type": "auth"}

            if status == 429:
                return {
                    "ok": False,
                    "error": f"تم تجاوز الحد المسموح من الطلبات (Quota/Rate Limit). {msg}",
                    "error_type": "rate_limit",
                }

            if status >= 500:
                return {"ok": False, "error": msg, "error_type": "transient"}

            return {"ok": False, "error": msg, "error_type": "other"}

        except httpx.TimeoutException:
            logger.error("Gemini send timeout after %ds", effective_timeout)
            return {"ok": False, "error": f"انتهت مهلة الاتصال ({effective_timeout}s)", "error_type": "transient"}
        except httpx.RequestError as e:
            logger.error("Gemini send connection error: %s", e)
            return {"ok": False, "error": f"خطأ في الاتصال: {e}", "error_type": "transient"}
        except Exception as e:
            logger.error("Gemini send unexpected error: %s", e)
            return {"ok": False, "error": str(e), "error_type": "other"}

    # ──────────────────────────────────────────────────────────
    #  فحص الحالة
    # ──────────────────────────────────────────────────────────

    @trace_calls
    def status(self) -> dict:
        """التحقق من أن Gemini API يعمل."""
        result = self.get_models()
        if result["ok"]:
            return {"ok": True, "models_count": len(result["models"])}
        return result