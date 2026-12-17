"""Query normalization, prefix, typo-tolerant fuzzy, and synonym matching for product searches."""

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
    "pack",
    "best",
}

_SYNONYMS: dict[str, set[str]] = {
    "rice": {"chawal", "basmati", "sona", "masoori", "grains", "staples", "grocery"},
    "chawal": {"rice", "basmati"},
    "basmati": {"rice"},
    "atta": {"flour", "wheat", "chakki", "aashirvaad", "grocery"},
    "flour": {"atta", "wheat"},
    "wheat": {"atta", "flour"},
    "oil": {"sunflower", "cooking", "fortune", "refined", "grocery"},
    "dal": {"toor", "arhar", "lentils", "pulses", "sampann", "grocery"},
    "lentils": {"dal", "pulses"},
    "milk": {"dairy", "amul", "taaza", "toned", "grocery"},
    "coffee": {"nescafe", "instant", "beverage", "grocery"},
    "tea": {"chai", "tata", "leaf", "beverage", "grocery"},
    "chai": {"tea"},
    "salt": {"iodised", "tata", "grocery"},
    "detergent": {"surf", "washing", "laundry", "liquid"},
    "shampoo": {"loreal", "hair", "cleanser"},
    "serum": {"niacinamide", "skincare", "minimalist", "face"},
    "cooker": {"pressure", "prestige", "kitchen"},
    "bottle": {"flask", "thermosteel", "milton", "water"},
    "flask": {"bottle", "thermosteel", "milton"},
    "phone": {"smartphone", "mobile", "iphone", "galaxy", "oneplus"},
    "mobile": {"smartphone", "phone", "iphone", "galaxy", "oneplus"},
    "smartphone": {"phone", "mobile", "iphone", "galaxy", "oneplus"},
    "earbuds": {"airpods", "airdopes", "earphones", "tws", "audio", "boat"},
    "earphones": {"earbuds", "headphones", "airpods", "airdopes", "audio"},
    "headphones": {"sony", "bose", "audio", "anc", "earphones"},
    "laptop": {"macbook", "victus", "notebook", "computer"},
    "charger": {"adapter", "20w", "usb", "power"},
    "adapter": {"charger", "20w", "usb", "power"},
    "tv": {"television", "qled", "smart", "samsung"},
    "shoes": {"sneakers", "nike", "footwear", "fashion"},
    "sneakers": {"shoes", "nike", "footwear", "fashion"},
    "tshirt": {"t shirt", "t-shirt", "tee", "polo", "top", "cotton", "shirt", "apparel"},
    "tee": {"tshirt", "t shirt", "polo", "top"},
    "polo": {"tshirt", "t shirt", "shirt", "uspa"},
    "shirt": {"tshirt", "casual", "formal", "cotton", "polo", "apparel"},
    "jeans": {"denim", "trousers", "pants", "levis", "apparel"},
    "denim": {"jeans", "levis"},
    "backpack": {"bag", "rucksack", "laptop bag"},
    "bag": {"backpack", "rucksack", "laptop bag"},
    "watch": {"smartwatch", "apple", "wearables"},
    "vacuum": {"dyson", "cleaner", "cordless"},
    "ssd": {"storage", "sandisk", "drive"},
    "grocery": {"rice", "atta", "oil", "dal", "salt", "milk", "coffee", "tea", "staples"},
    "groceries": {"rice", "atta", "oil", "dal", "salt", "milk", "coffee", "tea", "staples"},
}


def normalize_text(text: str) -> str:
    """Lowercase and normalize punctuation into single spaces."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def tokenize(text: str) -> set[str]:
    """Extract informative lowercase tokens."""
    norm = normalize_text(text)
    return {tok for tok in norm.split() if tok and tok not in _STOP_WORDS}


def _expand_tokens(tokens: set[str]) -> set[str]:
    expanded = set(tokens)
    for tok in tokens:
        if tok.endswith("s") and len(tok) > 3:
            expanded.add(tok[:-1])
        if tok in _SYNONYMS:
            expanded.update(_SYNONYMS[tok])
    return expanded


def _token_similarity(q_tok: str, c_tokens: set[str]) -> float:
    """Return best [0, 1] similarity of a query token against any candidate token."""
    if q_tok in c_tokens:
        return 1.0
    best = 0.0
    for c_tok in c_tokens:
        if len(q_tok) >= 3 and (c_tok.startswith(q_tok) or q_tok.startswith(c_tok)):
            best = max(best, 0.88)
        elif len(q_tok) >= 3 and len(c_tok) >= 3:
            ratio = SequenceMatcher(None, q_tok, c_tok).ratio()
            if ratio >= 0.72:
                best = max(best, ratio * 0.96)
    return best


def match_score(query: str, candidate: str, aliases: Iterable[str] = ()) -> float:
    """Compute [0.0, 1.0] match confidence supporting partial keywords, prefixes, typos, and synonyms."""
    q_norm = normalize_text(query)
    if not q_norm:
        return 0.0

    best = 0.0
    candidates = [candidate, *aliases]
    q_tokens = tokenize(q_norm) or set(q_norm.split())
    q_expanded = _expand_tokens(q_tokens)

    for idx, text in enumerate(candidates):
        c_norm = normalize_text(text)
        if not c_norm:
            continue
        if q_norm == c_norm:
            return 1.0

        c_tokens = tokenize(c_norm) or set(c_norm.split())

        # Whole-query containment in candidate (or candidate covers almost all of query)
        if q_norm in c_norm or (c_norm in q_norm and len(c_norm) / len(q_norm) >= 0.55):
            shorter = min(len(q_norm), len(c_norm))
            longer = max(len(q_norm), len(c_norm))
            if q_tokens & c_tokens:
                containment_score = 0.90 + 0.09 * (shorter / longer)
            else:
                containment_score = 0.80 + 0.16 * (shorter / longer)
            best = max(best, containment_score)
            continue

        # Direct token-by-token prefix & typo-tolerant matching
        if q_tokens and c_tokens:
            direct_scores = [_token_similarity(qt, c_tokens) for qt in q_tokens]
            direct_recall = sum(direct_scores) / len(q_tokens)
            # Require strong token recall across query tokens so a single shared brand word doesn't match unrelated models
            if direct_recall >= 0.55 and max(direct_scores) >= 0.70:
                precision_overlap = len(q_tokens & c_tokens) / len(c_tokens)
                best = max(best, 0.92 * direct_recall + 0.08 * precision_overlap)

        # Synonym-expanded token match (requires majority of query tokens to align)
        c_expanded = _expand_tokens(c_tokens)
        syn_overlap = len(q_expanded & c_expanded)
        if syn_overlap > 0 and q_tokens:
            syn_recall = min(1.0, syn_overlap / len(q_tokens))
            if syn_recall >= 0.60:
                cap = 0.76 if idx == 0 else 0.72
                best = max(best, min(cap, 0.56 + 0.20 * syn_recall))

        seq_ratio = SequenceMatcher(None, q_norm, c_norm).ratio()
        if seq_ratio >= 0.62:
            best = max(best, seq_ratio * 0.85)

    return round(min(best, 1.0), 4)
