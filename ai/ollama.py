"""
ai/ollama.py
============
محرك Ollama المحلي مع إعدادات قابلة للضبط لمهام تحليل البيانات وكتابة SQL.

ملاحظات:
- num_ctx يحدد نافذة السياق التي يخصصها Ollama للنموذج.
- num_predict يحدد الحد الأقصى لطول المخرجات.
- لا يمكن معرفة عدد Tokens للـ prompt بدقة قبل الإرسال دون tokenizer مطابق
  للنموذج؛ لذلك نقدّرها بـ OLLAMA_CHARS_PER_TOKEN (محافظ للعربية) ونسجل
  prompt_eval_count الذي يعيده Ollama بعد التنفيذ.

🆕 send() يدعم max_output_tokens وjson_mode (راجع ai/base_engine.py):
- max_output_tokens يتجاوز اختيار num_predict التلقائي (الذي يعتمد على
  تخمين نوع المهمة من نص الـ prompt) لهذا الاستدعاء فقط.
- json_mode يرسل format="json" فيقيّد Ollama التوليد بـ JSON صالح — وهو
  أنفع ما يكون للنماذج الصغيرة التي تخلط النص بالـ JSON في خطة الاستعلامات.
  (لا JSON Schema في format عمداً — "json" فقط.)

🆕 ثلاث حمايات ضد هلوسة النماذج الصغيرة (تخص Ollama وحده):
-------------------------------------------------------------
١) seed ثابت (config.OLLAMA_SEED) في options: مع حرارة 0.0 يعطي نفس الـ
   prompt نفس الناتج في كل مرة (قابلية إعادة الإنتاج).
٢) سقف num_predict ديناميكي: Ollama يقتطع بداية الـ prompt (حيث القواعد)
   عندما يتجاوز prompt + num_predict نافذة السياق. لذلك:
       num_predict = max(128, min(المطلوب,
                                  num_ctx - len(prompt)/OLLAMA_CHARS_PER_TOKEN - 128))
   أي لا نحجز للرد أكثر مما تتسع له النافذة بعد الـ prompt (هامش أمان 128
   توكن)، وبحد أدنى 128 حتى لا يُقطع الرد كلياً.
٣) تحذير الاقتطاع: لو أعاد Ollama prompt_eval_count >= 95% من num_ctx
   يُسجَّل WARNING بأن الـ prompt اقتُطع غالباً (القواعد قد ضاعت). ملاحظة:
   Ollama يعيد استخدام الـ KV cache لبداية مطابقة لطلب سابق فيُبلِّغ أحياناً
   عدداً أقل من الحقيقي — فغياب التحذير لا يضمن عدم الاقتطاع تماماً.
"""

from core.logger_config import trace_calls

import logging
from typing import Optional

import httpx

from ai.base_engine import BaseEngine
from config import (
    OLLAMA_DEFAULT_URL, OLLAMA_TIMEOUT_SECONDS,
    OLLAMA_SEED, OLLAMA_CHARS_PER_TOKEN,
)

logger = logging.getLogger(__name__)

# هامش أمان (توكنات) يُترك بين نهاية الـ prompt وسقف الرد عند حساب num_predict
_NUM_PREDICT_SAFETY_TOKENS = 128
# أدنى num_predict مسموح (حتى لو ضاقت النافذة)
_NUM_PREDICT_FLOOR = 128
# نسبة من num_ctx يُعدّ عندها الـ prompt مقتطعاً غالباً
_TRUNCATION_WARN_RATIO = 0.95


class OllamaEngine(BaseEngine):
    """محرك Ollama المحلي."""

    supports_json_mode = True

    @trace_calls
    def __init__(
        self,
        base_url: str = OLLAMA_DEFAULT_URL,
        model: str = "",
        timeout: int = OLLAMA_TIMEOUT_SECONDS,
        api_key: str = "",
        num_ctx: Optional[int] = None,
        num_predict_sql: int = 384,
        num_predict_default: int = 768,
        keep_alive: str = "5m",
    ):
        super().__init__(api_key="", model=model, timeout=timeout)
        self.base_url = (base_url or OLLAMA_DEFAULT_URL).rstrip("/")

        # الإعداد الافتراضي متوافق مع السلوك السابق، ويمكن تجاوزه من إعدادات المشروع.
        if num_ctx is None:
            model_lower = (model or "").lower()
            num_ctx = 6144 if "3b" in model_lower else 4096

        self.num_ctx = max(2048, int(num_ctx))
        self.num_predict_sql = max(64, int(num_predict_sql))
        self.num_predict_default = max(128, int(num_predict_default))
        self.keep_alive = keep_alive or "5m"

    @property
    @trace_calls
    def models_url(self) -> str:
        return f"{self.base_url}/api/tags"

    @property
    @trace_calls
    def generate_url(self) -> str:
        return f"{self.base_url}/api/generate"

    @trace_calls
    def get_models(self) -> dict:
        """إرجاع النماذج المثبتة في Ollama."""
        try:
            resp = httpx.get(self.models_url, timeout=10)
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
            logger.info("Ollama models fetched: %d", len(models))
            return {"ok": True, "models": models}
        except httpx.ConnectError:
            msg = f"تعذر الاتصال بـ Ollama على {self.base_url}"
            logger.error(msg)
            return {"ok": False, "error": msg, "error_type": "transient"}
        except httpx.TimeoutException:
            return {
                "ok": False,
                "error": "انتهت مهلة الاتصال بـ Ollama أثناء جلب النماذج",
                "error_type": "transient",
            }
        except Exception as e:
            logger.error("Ollama get_models error: %s", e)
            return {"ok": False, "error": str(e), "error_type": "other"}

    @trace_calls
    def _num_predict_for_prompt(self, prompt: str) -> int:
        """اختيار حد المخرجات حسب نوع المهمة (يُتجاوز بـ max_output_tokens)."""
        if "SQL QUERY:" in prompt or "JSON PLAN:" in prompt:
            return self.num_predict_sql
        return self.num_predict_default

    @trace_calls
    def _estimate_prompt_tokens(self, prompt: str) -> int:
        """تقدير محافظ لعدد توكنات الـ prompt (بلا tokenizer): أحرف / OLLAMA_CHARS_PER_TOKEN."""
        return int(len(prompt) / OLLAMA_CHARS_PER_TOKEN)

    @trace_calls
    def _cap_num_predict(self, requested: int, prompt: str) -> int:
        """
        سقف الرد بحيث لا يتجاوز prompt + الرد نافذة السياق:
            max(128, min(requested, num_ctx - تقدير_توكنات_prompt - 128))
        """
        room = self.num_ctx - self._estimate_prompt_tokens(prompt) - _NUM_PREDICT_SAFETY_TOKENS
        capped = max(_NUM_PREDICT_FLOOR, min(int(requested), int(room)))
        if capped < int(requested):
            logger.info(
                "Ollama num_predict capped: requested=%d -> %d (num_ctx=%d, prompt_est_tokens=%d)",
                int(requested), capped, self.num_ctx, self._estimate_prompt_tokens(prompt),
            )
        return capped

    @trace_calls
    def send(
        self,
        prompt: str,
        temperature: float = 0.1,
        timeout_override: Optional[int] = None,
        max_output_tokens: Optional[int] = None,
        json_mode: bool = False,
    ) -> dict:
        """إرسال prompt إلى Ollama مع مهلة قراءة وإعدادات توليد مستقلة."""
        if not self.model:
            return {"ok": False, "error": "لم يتم تحديد النموذج", "error_type": "other"}
        if not prompt or not prompt.strip():
            return {"ok": False, "error": "الـ prompt فارغ", "error_type": "other"}

        effective_timeout = max(5, int(timeout_override or self.timeout))
        timeout = httpx.Timeout(
            connect=min(15, effective_timeout),
            read=effective_timeout,
            write=min(30, effective_timeout),
            pool=min(15, effective_timeout),
        )

        requested = int(max_output_tokens) if max_output_tokens else self._num_predict_for_prompt(prompt)
        num_predict = self._cap_num_predict(requested, prompt)
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": max(0.0, min(1.0, float(temperature))),
                "num_ctx": self.num_ctx,
                "num_predict": num_predict,
                "seed": OLLAMA_SEED,
            },
        }
        if json_mode:
            payload["format"] = "json"
        # مراحل الكتابة النثرية فقط: العقوبة في SQL تعاقب تكرار أسماء الأعمدة المطلوب
        if prompt.rstrip().endswith(("(Markdown):", "(Arabic):")): payload["options"]["repeat_penalty"] = 1.15

        logger.info(
            "Ollama request: model=%s num_ctx=%d num_predict=%d prompt_chars=%d "
            "prompt_est_tokens=%d json=%s",
            self.model, self.num_ctx, num_predict, len(prompt),
            self._estimate_prompt_tokens(prompt), json_mode,
        )

        try:
            resp = httpx.post(self.generate_url, json=payload, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            text = (data.get("response") or "").strip()
            if not text:
                return {
                    "ok": False,
                    "error": "الرد فارغ من Ollama؛ تحقق من توافق النموذج مع المهمة",
                    "error_type": "other",
                }

            duration = data.get("total_duration")
            duration_s = (
                round(duration / 1_000_000_000, 2)
                if isinstance(duration, (int, float)) else None
            )
            prompt_eval_count = data.get("prompt_eval_count")
            eval_count = data.get("eval_count")

            logger.info(
                "Ollama response: model=%s prompt_tokens=%s output_tokens=%s "
                "prompt_chars=%d response_chars=%d duration=%s",
                self.model,
                prompt_eval_count if prompt_eval_count is not None else "unknown",
                eval_count if eval_count is not None else "unknown",
                len(prompt),
                len(text),
                duration_s,
            )

            # الـ prompt ملأ النافذة تقريباً → Ollama اقتطع بدايته (القواعد) غالباً
            if (
                isinstance(prompt_eval_count, int)
                and prompt_eval_count >= _TRUNCATION_WARN_RATIO * self.num_ctx
            ):
                logger.warning(
                    "Ollama prompt likely truncated: prompt_tokens=%d >= %d%% of num_ctx=%d "
                    "(model=%s) — the start of the prompt (rules) may have been dropped",
                    prompt_eval_count, int(_TRUNCATION_WARN_RATIO * 100), self.num_ctx, self.model,
                )
            return {"ok": True, "text": text, "truncated": data.get("done_reason") == "length"}

        except httpx.ConnectError:
            msg = f"تعذر الاتصال بـ Ollama على {self.base_url}"
            logger.error(msg)
            return {"ok": False, "error": msg, "error_type": "transient"}
        except httpx.ConnectTimeout:
            return {
                "ok": False,
                "error": f"انتهت مهلة الاتصال بسيرفر Ollama ({effective_timeout}s)",
                "error_type": "transient",
            }
        except httpx.ReadTimeout:
            return {
                "ok": False,
                "error": (
                    f"تجاوز توليد النموذج مهلة القراءة ({effective_timeout}s). "
                    "قلّل حجم النموذج/السياق أو ارفع مهلة Ollama."
                ),
                "error_type": "transient",
            }
        except httpx.TimeoutException:
            return {
                "ok": False,
                "error": f"انتهت مهلة طلب Ollama ({effective_timeout}s)",
                "error_type": "transient",
            }
        except httpx.HTTPStatusError as e:
            detail = (e.response.text or "")[:500]
            logger.error("Ollama HTTP error %s: %s", e.response.status_code, detail)
            return {
                "ok": False,
                "error": f"خطأ من Ollama HTTP {e.response.status_code}: {detail}",
                "error_type": "other",
            }
        except Exception as e:
            logger.exception("Ollama send error")
            return {"ok": False, "error": str(e), "error_type": "other"}

    @trace_calls
    def status(self) -> dict:
        """التحقق من أن Ollama يعمل وإرجاع إعدادات السياق الفعالة."""
        result = self.get_models()
        if result["ok"]:
            return {
                "ok": True,
                "base_url": self.base_url,
                "models_count": len(result["models"]),
                "num_ctx": self.num_ctx,
                "num_predict_sql": self.num_predict_sql,
                "num_predict_default": self.num_predict_default,
            }
        return result
