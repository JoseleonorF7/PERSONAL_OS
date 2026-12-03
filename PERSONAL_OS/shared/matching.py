"""
Unified fuzzy matching and key finding utilities for PERSONAL_OS.
Eliminates duplicate SequenceMatcher and key matching logic across modules.
"""
import re
from difflib import SequenceMatcher
from typing import Dict, Tuple, Optional, Iterable, Set


def sequence_score(a: str, b: str) -> float:
    """
    Calculate similarity ratio between two strings using SequenceMatcher.
    Returns value between 0.0 and 1.0.
    """
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def fuzzy_match(
    query: str,
    candidates: Iterable[str],
    min_score: float = 0.7,
    limit: int = 5
) -> list[tuple[str, float]]:
    """
    Find best fuzzy matches for query among candidates.
    Returns list of (candidate, score) sorted by score descending.
    """
    scored = []
    for candidate in candidates:
        score = sequence_score(query, candidate)
        if score >= min_score:
            scored.append((candidate, round(score, 3)))
    
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:limit]


def find_best_key(
    target: str,
    section: Dict[str, any],
    normalizer: callable = None,
    strip_suffixes: Tuple[str, ...] = (),
    min_score: float = 0.8
) -> Optional[str]:
    """
    Find the best matching key in a dictionary section.
    
    Args:
        target: The target string to match
        section: Dictionary to search in
        normalizer: Function to normalize both target and keys (default: normalize_text)
        strip_suffixes: Suffixes to strip from keys before matching
        min_score: Minimum similarity score to consider a match
    
    Returns:
        Best matching key or None if no match above threshold
    """
    from .normalization import normalize_text
    
    if not target or not section:
        return None
    
    norm_fn = normalizer or normalize_text
    target_norm = norm_fn(target)
    
    if not target_norm:
        return None
    
    # Exact match first
    for key in section:
        key_norm = norm_fn(key)
        base_norm = key_norm
        for suf in strip_suffixes:
            if base_norm.endswith(" " + suf):
                base_norm = base_norm[:-(len(suf) + 1)].strip()
        if target_norm == key_norm or target_norm == base_norm:
            return key
    
    # Fuzzy match
    best_key = None
    best_score = 0.0
    
    for key in section:
        key_norm = norm_fn(key)
        base_norm = key_norm
        for suf in strip_suffixes:
            if base_norm.endswith(" " + suf):
                base_norm = base_norm[:-(len(suf) + 1)].strip()
        
        # Try both original and stripped
        for candidate in (key_norm, base_norm):
            score = sequence_score(target_norm, candidate)
            if score > best_score:
                best_score = score
                best_key = key
    
    return best_key if best_score >= min_score else None


def find_best_key_multi(
    target: str,
    sections: Dict[str, Dict[str, any]],
    normalizer: callable = None,
    strip_suffixes: Tuple[str, ...] = (),
    min_score: float = 0.8
) -> Optional[Tuple[str, str]]:
    """
    Find best matching key across multiple sections.
    Returns (section_name, key) or None.
    """
    from .normalization import normalize_text
    
    if not target:
        return None
    
    norm_fn = normalizer or normalize_text
    target_norm = norm_fn(target)
    
    if not target_norm:
        return None
    
    best_match = None
    best_score = 0.0
    best_section = None
    
    for section_name, section in sections.items():
        if not section:
            continue
        key = find_best_key(target, section, norm_fn, strip_suffixes, min_score)
        if key:
            # Calculate actual score for comparison
            key_norm = norm_fn(key)
            score = sequence_score(target_norm, key_norm)
            if score > best_score:
                best_score = score
                best_match = key
                best_section = section_name
    
    return (best_section, best_match) if best_match else None


def token_overlap_score(query: str, target: str) -> float:
    """
    Calculate token-based overlap score (Jaccard-like).
    Useful for multi-word queries where word order matters less.
    """
    query_tokens = set(query.split())
    target_tokens = set(target.split())
    
    if not query_tokens or not target_tokens:
        return 0.0
    
    intersection = query_tokens & target_tokens
    union = query_tokens | target_tokens
    
    return len(intersection) / len(union)


def multi_token_fuzzy_match(
    query: str,
    candidates: Iterable[str],
    min_score: float = 0.7,
    limit: int = 5,
    token_weight: float = 0.5
) -> list[tuple[str, float]]:
    """
    Combine sequence matching with token overlap for better multi-word matching.
    
    Args:
        token_weight: Weight for token overlap (0.0 = only sequence, 1.0 = only tokens)
    """
    scored = []
    for candidate in candidates:
        seq_score = sequence_score(query, candidate)
        tok_score = token_overlap_score(query, candidate)
        combined = (1 - token_weight) * seq_score + token_weight * tok_score
        
        if combined >= min_score:
            scored.append((candidate, round(combined, 3)))
    
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:limit]