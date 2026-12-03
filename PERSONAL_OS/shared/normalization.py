"""
Unified text normalization utilities for PERSONAL_OS.
Eliminates duplicate implementations across voice_listener.py, file_finder.py, 
resource_resolver.py, processes.py, and learned_skills.py.
"""
import re
import unicodedata
from typing import Optional


def _strip_accents(text: str) -> str:
    """Remove diacritical marks (accents, tildes, etc.) from text."""
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _remove_special_chars(text: str, keep_underscore: bool = False) -> str:
    """Remove special characters, keeping only alphanumeric, spaces, and optionally underscores."""
    if keep_underscore:
        return re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"[^\w\s]", " ", text).replace("_", " ")


def _collapse_whitespace(text: str) -> str:
    """Collapse multiple whitespace characters into single spaces."""
    return " ".join(text.split())


def normalize_text(text: str) -> str:
    """
    Normalize text for general comparison: lowercase, strip accents, 
    remove special chars, collapse whitespace.
    
    Used by: voice_listener.py, command_router.py, web_intent_parser.py
    """
    if not text:
        return ""
    text = text.lower().strip()
    text = _strip_accents(text)
    text = _remove_special_chars(text, keep_underscore=False)
    return _collapse_whitespace(text)


def normalize_search_text(text: str) -> str:
    """
    Normalize text for search/indexing: lowercase, strip accents, 
    remove special chars (keep underscore), collapse whitespace.
    
    Used by: file_finder.py, browser.py, web_tools.py
    """
    if not text:
        return ""
    text = text.lower().strip()
    text = _strip_accents(text)
    text = _remove_special_chars(text, keep_underscore=True)
    return _collapse_whitespace(text)


def normalize_skill(text: str) -> str:
    """
    Normalize skill trigger phrases: lowercase, strip accents, 
    remove special chars, collapse whitespace.
    
    Used by: learned_skills.py (was _norm_skill)
    """
    if not text:
        return ""
    text = text.lower().strip()
    text = _strip_accents(text)
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return _collapse_whitespace(text)


def normalize_path_for_comparison(path: str) -> str:
    """
    Normalize a file path for comparison: resolve, lowercase, forward slashes.
    
    Used by: path_validator.py, resource_resolver.py
    """
    from pathlib import Path
    try:
        resolved = Path(path).expanduser().resolve()
        return str(resolved).replace("\\", "/").lower()
    except (OSError, ValueError):
        return path.replace("\\", "/").lower()


# Backward compatibility aliases
_norm_text = normalize_text
_norm_search = normalize_search_text
_norm_skill = normalize_skill