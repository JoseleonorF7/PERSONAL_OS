"""
Shared utilities for PERSONAL_OS - Common functions used across modules.
"""
from .normalization import normalize_text, normalize_search_text, normalize_skill
from .matching import fuzzy_match, find_best_key, sequence_score
from .json_utils import load_json, save_json, atomic_write_json
from .path_utils import resolve_path, is_under_allowed_roots, expand_and_resolve
from .decorators import cached, timed, retry, async_sync

__all__ = [
    "normalize_text",
    "normalize_search_text", 
    "normalize_skill",
    "fuzzy_match",
    "find_best_key",
    "sequence_score",
    "load_json",
    "save_json",
    "atomic_write_json",
    "resolve_path",
    "is_under_allowed_roots",
    "expand_and_resolve",
    "cached",
    "timed",
    "retry",
    "async_sync",
]