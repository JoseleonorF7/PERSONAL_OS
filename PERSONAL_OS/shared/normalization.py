"""
Unified text normalization utilities for PERSONAL_OS.
"""
import re
import unicodedata

_ASCII_KEEP_US = str.maketrans({
    chr(i): (chr(i) if (97 <= i <= 122 or 48 <= i <= 57 or i == 95) else (chr(i + 32) if 65 <= i <= 90 else " "))
    for i in range(128)
})
_ASCII_NO_US = str.maketrans({
    chr(i): (chr(i) if (97 <= i <= 122 or 48 <= i <= 57) else (chr(i + 32) if 65 <= i <= 90 else " "))
    for i in range(128)
})


def _strip_accents(text: str) -> str:
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _remove_special_chars(text: str, keep_underscore: bool = False) -> str:
    if keep_underscore:
        return re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"[^\w\s]", " ", text).replace("_", " ")


def _collapse_whitespace(text: str) -> str:
    return " ".join(text.split())


def normalize_text(text: str) -> str:
    if not text:
        return ""
    if text.isascii():
        return " ".join(text.translate(_ASCII_NO_US).split())
    text = text.lower().strip()
    text = _strip_accents(text)
    text = _remove_special_chars(text, keep_underscore=False)
    return _collapse_whitespace(text)


def normalize_search_text(text: str) -> str:
    if not text:
        return ""
    if text.isascii():
        return " ".join(text.translate(_ASCII_KEEP_US).split())
    text = text.lower().strip()
    text = _strip_accents(text)
    text = _remove_special_chars(text, keep_underscore=True)
    return _collapse_whitespace(text)


def normalize_skill(text: str) -> str:
    return normalize_text(text)


def normalize_path_for_comparison(path: str) -> str:
    from pathlib import Path
    try:
        resolved = Path(path).expanduser().resolve()
        return str(resolved).replace("\\", "/").lower()
    except (OSError, ValueError):
        return path.replace("\\", "/").lower()


_norm_text = normalize_text
_norm_search = normalize_search_text
_norm_skill = normalize_skill