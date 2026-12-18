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
    "good",
    "top",
    "branded",
    "cheap",
    "cheapest",
    "budget",
    "under",
    "below",
    "above",
    "around",
    "within",
    "less",
    "than",
    "rs",
    "inr",
    "rupees",
    "men",
    "mens",
    "women",
    "womens",
    "need",
    "want",
    "looking",
    "please",
    "show",
    "find",
    "suggest",
    # Common Hinglish filler / postposition / shopping-intent words
    "ka",
    "ki",
    "ke",
    "ko",
    "se",
    "me",
    "mein",
    "par",
    "liye",
    "wala",
    "wali",
    "wale",
    "hai",
    "chahiye",
    "lena",
    "batao",
    "dikhao",
    "sasta",
    "saste",
    "badhiya",
    "badiya",
    "acha",
    "accha",
    "naya",
    "nayi",
    "pehenne",
    "khane",
    "khaane",
    "peene",
    "pine",
    "banane",
}

_SYNONYMS: dict[str, set[str]] = {
    "rice": {"chawal", "chaawal", "basmati", "sona", "masoori"},
    "chawal": {"rice", "basmati"},
    "chaawal": {"rice", "basmati"},
    "basmati": {"rice"},
    "atta": {"aata", "flour", "wheat", "gehu", "gehun", "chakki"},
    "aata": {"atta", "flour", "wheat", "gehu"},
    "gehu": {"atta", "wheat", "flour"},
    "gehun": {"atta", "wheat", "flour"},
    "flour": {"atta", "wheat"},
    "wheat": {"atta", "flour"},
    "oil": {"tel", "sunflower", "mustard", "sarso", "sarson"},
    "tel": {"oil", "sunflower"},
    "dal": {"daal", "toor", "arhar", "moong", "masoor", "lentils", "pulses"},
    "daal": {"dal", "toor", "arhar", "moong", "masoor", "lentils"},
    "moong": {"dal", "daal", "lentils", "yellow"},
    "besan": {"gram", "chickpea", "chana"},
    "gram": {"besan", "chickpea"},
    "ghee": {"clarified", "cow"},
    "butter": {"makkhan", "pasteurised"},
    "makkhan": {"butter"},
    "paneer": {"malai", "cottage"},
    "poha": {"flattened", "chiwda", "chura"},
    "suji": {"sooji", "rava", "semolina"},
    "sooji": {"suji", "rava", "semolina"},
    "rava": {"suji", "sooji", "semolina"},
    "semolina": {"suji", "sooji", "rava"},
    "mustard": {"sarso", "sarson", "kachi", "ghani"},
    "sarso": {"mustard", "kachi", "ghani"},
    "sarson": {"mustard", "kachi", "ghani"},
    "lentils": {"dal", "pulses"},
    "milk": {"dairy", "toned", "doodh", "dudh"},
    "doodh": {"milk", "dairy"},
    "dudh": {"milk", "dairy"},
    "coffee": {"kafi", "kaafi", "instant"},
    "kafi": {"coffee"},
    "tea": {"chai", "chay", "chaipatti", "leaf"},
    "chai": {"tea", "chaipatti", "chay"},
    "chay": {"tea", "chai"},
    "chaipatti": {"tea", "chai"},
    "salt": {"namak", "iodised"},
    "namak": {"salt"},
    "sugar": {"cheeni", "chini", "shakkar"},
    "cheeni": {"sugar", "shakkar"},
    "chini": {"sugar", "shakkar"},
    "shakkar": {"sugar", "cheeni"},
    "detergent": {"washing", "laundry", "liquid", "sabun"},
    "shampoo": {"hair", "baal", "cleanser"},
    "serum": {"niacinamide", "skincare", "face", "chehra"},
    "cooker": {"kukar", "pressure", "kitchen"},
    "kukar": {"cooker", "pressure"},
    "bottle": {"botal", "flask", "thermosteel", "water", "pani", "paani"},
    "botal": {"bottle", "flask", "water"},
    "flask": {"bottle", "botal", "thermosteel"},
    "phone": {"smartphone", "mobile", "fon"},
    "mobile": {"smartphone", "phone"},
    "smartphone": {"phone", "mobile"},
    "earbuds": {"airpods", "airdopes", "earphones", "tws", "kaan", "buds"},
    "earphones": {"earbuds", "headphones", "airpods", "airdopes"},
    "headphones": {"anc", "earphones", "gaane"},
    "laptop": {"macbook", "notebook", "computer"},
    "charger": {"adapter", "20w", "usb", "power", "bijli"},
    "adapter": {"charger", "20w", "usb", "power"},
    "tv": {"television", "qled", "smart"},
    "shoes": {"sneakers", "joota", "joote", "jute", "daudne"},
    "joota": {"shoes", "sneakers"},
    "joote": {"shoes", "sneakers"},
    "jute": {"shoes", "sneakers"},
    "daudne": {"running", "shoes"},
    "sneakers": {"shoes", "joote", "jute"},
    "tshirt": {"t shirt", "t-shirt", "tee", "polo", "top", "cotton", "shirt", "suti"},
    "kapde": {"tshirt", "shirt", "jeans", "apparel"},
    "kapda": {"tshirt", "shirt", "cotton"},
    "kameez": {"shirt", "tshirt", "formal"},
    "kamiz": {"shirt", "tshirt", "formal"},
    "tee": {"tshirt", "t shirt", "polo", "top"},
    "polo": {"tshirt", "t shirt", "shirt"},
    "shirt": {"tshirt", "casual", "formal", "cotton", "polo", "kameez", "kamiz"},
    "jeans": {"denim", "trousers", "pants", "patloon"},
    "patloon": {"jeans", "trousers", "pants"},
    "denim": {"jeans"},
    "backpack": {"bag", "basta", "pitthu", "rucksack", "laptop bag"},
    "bag": {"backpack", "basta", "pitthu", "rucksack", "laptop bag"},
    "basta": {"backpack", "bag", "school", "college"},
    "pitthu": {"backpack", "bag"},
    "watch": {"ghadi", "smartwatch"},
    "ghadi": {"watch", "smartwatch"},
    "vacuum": {"dyson", "cleaner", "cordless", "safai"},
    "ssd": {"storage", "sandisk", "drive"},
    "kaala": {"black", "dark"},
    "kala": {"black", "dark"},
    "safed": {"white"},
    "neela": {"blue", "navy"},
    "nila": {"blue", "navy"},
    "suti": {"cotton", "100% cotton"},
    "sooti": {"cotton", "100% cotton"},
    "dhila": {"oversized", "loose", "relaxed"},
    "dheela": {"oversized", "loose", "relaxed"},
    "kilo": {"kg"},
}


_PACK_UNIT_WORDS = {
    "kg",
    "g",
    "gm",
    "gms",
    "kilo",
    "kilogram",
    "kilograms",
    "gram",
    "grams",
    "l",
    "lt",
    "ltr",
    "litre",
    "litres",
    "liter",
    "liters",
    "ml",
    "gb",
    "tb",
    "pack",
    "pouch",
    "bottle",
    "jar",
    "box",
    "tin",
    "carton",
}


def normalize_text(text: str) -> str:
    """Lowercase, separate pack units (e.g. 1kg -> 1 kg), and normalize punctuation into spaces."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", text.lower())
    cleaned = re.sub(r"\b(\d+(?:\.\d+)?)(kg|g|gm|gms|ml|l|lt|ltr|gb|tb)\b", r"\1 \2", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def split_core_and_unit_tokens(text: str) -> tuple[set[str], set[str]]:
    """Split tokens into core product words and pack-size/unit qualifiers (e.g. 1, kg, 500, g)."""
    norm = normalize_text(text)
    parts = norm.split()
    core: set[str] = set()
    units: set[str] = set()
    for idx, tok in enumerate(parts):
        if not tok or tok in _STOP_WORDS:
            continue
        if tok.isdigit() and len(tok) >= 4:
            continue
        next_tok = parts[idx + 1] if idx + 1 < len(parts) else ""
        is_unit_num = bool(re.fullmatch(r"\d+(?:\.\d+)?", tok) and next_tok in _PACK_UNIT_WORDS)
        if tok in _PACK_UNIT_WORDS or is_unit_num:
            units.add(tok)
        else:
            core.add(tok)
    return core, units


def tokenize(text: str) -> set[str]:
    """Extract informative lowercase tokens (ignoring noise words & standalone large budget numbers)."""
    core, units = split_core_and_unit_tokens(text)
    return core | units


def _consonant_skeleton(text: str) -> str:
    return re.sub(r"[aeiou]+", "", text.lower())


def fuzzy_match_in_vocab(token: str, vocab: Iterable[str], cutoff: float = 0.76) -> str | None:
    """Return the closest vocabulary word when `token` is a close typo, else None."""
    tok = normalize_text(token)
    if not tok:
        return None
    vocab_list = list(vocab)
    if tok in vocab_list:
        return tok
    if len(tok) < 3:
        return None
    t_skel = _consonant_skeleton(tok)
    best_word = None
    best_score = 0.0
    for word in vocab_list:
        if len(word) < 3:
            continue
        ratio = SequenceMatcher(None, tok, word).ratio()
        w_skel = _consonant_skeleton(word)
        skel_ratio = (
            SequenceMatcher(None, t_skel, w_skel).ratio()
            if len(t_skel) >= 3 and len(w_skel) >= 3 and ratio >= 0.50
            else 0.0
        )
        score = max(ratio, 0.90 * skel_ratio)
        if score > best_score:
            best_score = score
            best_word = word
    return best_word if best_score >= cutoff else None


def _expand_tokens(tokens: set[str], allow_fuzzy_synonyms: bool = True) -> set[str]:
    expanded = set(tokens)
    for tok in tokens:
        if tok.endswith("s") and len(tok) > 3:
            expanded.add(tok[:-1])
        if tok in _SYNONYMS:
            expanded.update(_SYNONYMS[tok])
        elif allow_fuzzy_synonyms and len(tok) >= 3:
            matched_key = fuzzy_match_in_vocab(tok, _SYNONYMS.keys(), cutoff=0.76)
            if matched_key:
                expanded.add(matched_key)
                expanded.update(_SYNONYMS[matched_key])
    return expanded


def _token_similarity(q_tok: str, c_tokens: set[str]) -> float:
    """Return best [0, 1] similarity of a query token against any candidate token."""
    if q_tok in c_tokens:
        return 1.0
    q_skel = _consonant_skeleton(q_tok)
    allow_prefix = len(q_tok) >= 4 or q_tok not in _SYNONYMS
    best = 0.0
    for c_tok in c_tokens:
        if allow_prefix and len(q_tok) >= 3 and len(c_tok) >= 3 and (c_tok.startswith(q_tok) or q_tok.startswith(c_tok)):
            best = max(best, 0.88)
        elif len(q_tok) >= 3 and len(c_tok) >= 3:
            ratio = SequenceMatcher(None, q_tok, c_tok).ratio()
            c_skel = _consonant_skeleton(c_tok)
            skel_ratio = (
                SequenceMatcher(None, q_skel, c_skel).ratio()
                if len(q_skel) >= 3 and len(c_skel) >= 3 and ratio >= 0.50
                else 0.0
            )
            eff = max(ratio, 0.88 * skel_ratio)
            if eff >= 0.72:
                best = max(best, eff * 0.96)
    return best


def match_score(query: str, candidate: str, aliases: Iterable[str] = ()) -> float:
    """Compute [0.0, 1.0] match confidence supporting partial keywords, prefixes, typos, and synonyms."""
    q_norm = normalize_text(query)
    if not q_norm:
        return 0.0

    best = 0.0
    candidates = [candidate, *aliases]
    q_all = tokenize(q_norm) or set(q_norm.split())
    q_core, q_units = split_core_and_unit_tokens(q_norm)
    q_tokens = q_core or q_all
    q_token_expansions = [_expand_tokens({qt}) for qt in q_tokens]

    for idx, text in enumerate(candidates):
        c_norm = normalize_text(text)
        if not c_norm:
            continue
        if q_norm == c_norm:
            return 1.0

        c_all = tokenize(c_norm) or set(c_norm.split())
        c_core, c_units = split_core_and_unit_tokens(c_norm)
        c_tokens = c_core or c_all

        unit_bonus = (
            0.03 * (len(q_units & c_units) / len(q_units))
            if (q_core and q_units and c_units and (q_units & c_units))
            else 0.0
        )

        # Whole-query containment in candidate (avoid substring accidents for short Hinglish synonyms like 'tel' in 'television')
        short_synonym = " " not in q_norm and len(q_norm) <= 4 and q_norm in _SYNONYMS and not (q_tokens & c_tokens)
        if not short_synonym and (q_norm in c_norm or (c_norm in q_norm and len(c_norm) / len(q_norm) >= 0.55)):
            shorter = min(len(q_norm), len(c_norm))
            longer = max(len(q_norm), len(c_norm))
            if q_tokens & c_tokens:
                containment_score = 0.90 + 0.09 * (shorter / longer)
            else:
                containment_score = 0.80 + 0.16 * (shorter / longer)
            best = max(best, min(1.0, containment_score + unit_bonus))
            continue

        # Direct token-by-token prefix & typo-tolerant matching (strictly evaluated on core product tokens)
        if q_tokens and c_tokens:
            direct_scores = [_token_similarity(qt, c_tokens) for qt in q_tokens]
            direct_recall = sum(direct_scores) / len(q_tokens)
            # Require strong core token recall so pack units ('1kg') or single shared words never cause false matches
            if direct_recall >= 0.55 and max(direct_scores) >= 0.70:
                precision_overlap = len(q_tokens & c_tokens) / len(c_tokens)
                best = max(best, min(1.0, 0.90 * direct_recall + 0.07 * precision_overlap + unit_bonus))

        # Synonym-expanded token match (count distinct core query tokens matched)
        c_expanded = _expand_tokens(c_tokens, allow_fuzzy_synonyms=False)
        if q_token_expansions and q_tokens:
            matched_q = sum(1 for q_exp in q_token_expansions if q_exp & c_expanded)
            syn_recall = matched_q / len(q_tokens)
            if syn_recall >= 0.60:
                cap = 0.78 if idx == 0 else 0.74
                best = max(best, min(cap, 0.56 + 0.19 * syn_recall + unit_bonus))

        seq_ratio = SequenceMatcher(None, q_norm, c_norm).ratio()
        if len(q_norm) >= 5 and len(c_norm) >= 5 and seq_ratio >= 0.72 and (not q_core or max(_token_similarity(qt, c_tokens) for qt in q_tokens) >= 0.50):
            best = max(best, seq_ratio * 0.85)

    return round(min(best, 1.0), 4)
