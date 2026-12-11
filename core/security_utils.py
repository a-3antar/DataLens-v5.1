"""Small security helpers shared by UI export flows."""
import re
import unicodedata


_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def safe_filename(value, fallback: str = "export", max_length: int = 120) -> str:
    """Return a portable filename component; never return a path."""
    text = unicodedata.normalize("NFKC", str(value or "")).strip()
    text = re.sub(r'[\\/<>:"|?*\x00-\x1f]+', "_", text)
    text = re.sub(r"\.{2,}", "_", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if not text:
        text = fallback
    if text.split(".", 1)[0].upper() in _WINDOWS_RESERVED:
        text = f"_{text}"
    text = text[:max_length].rstrip(" .")
    return text or fallback
