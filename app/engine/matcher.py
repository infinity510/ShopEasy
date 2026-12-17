"""Query normalization and fuzzy matching for products across catalogs and custom entries."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Iterable

_STOP_WORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "for",
    "with",
    "in",
    "on",
    "of",
    "by",
    "to",
    "buy",
    "online",
    "price",
}


def normalize_text(text: str) -> str:
    """Lowercase and normalize punctuation into single spaces."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def tokenize(text: str) -> set[str]:
    """Extract informative lowercase tokens."""
    norm = normalize_text(text)
    return {tok for tok in norm.split() if tok and tok not in _STOP_WORDS}


def match_score(query: str, candidate: str, aliases: Iterable[str] = ()) -> float:
    """Compute a [0.0, 1.0] match confidence between a product query and candidate title."""
    q_norm = normalize_text(query)
    if not q_norm:
        return 0.0

    best = 0.0
    candidates = [candidate, *aliases]
    q_tokens = tokenize(q_norm)

    for text in candidates:
        c_norm = normalize_text(text)
        if not c_norm:
            continue
        if q_norm == c_norm:
            return 1.0
        if q_norm in c_norm or c_norm in q_norm:
            shorter = min(len(q_norm), len(c_norm))
            longer = max(len(q_norm), len(c_norm))
            containment_score = 0.82 + 0.16 * (shorter / longer)
            best = max(best, containment_score)
            continue

        c_tokens = tokenize(c_norm)
        if q_tokens and c_tokens:
            overlap = len(q_tokens & c_tokens)
            recall = overlap / len(q_tokens)
            precision = overlap / len(c_tokens)
            token_score = 0.7 * recall + 0.3 * precision
        else:
            token_score = 0.0

        seq_ratio = SequenceMatcher(None, q_norm, c_norm).ratio()
        combined = max(token_score, 0.55 * token_score + 0.45 * seq_ratio)
        best = max(best, combined)

    return round(min(best, 1.0), 4)
