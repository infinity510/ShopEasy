"""ShopEasy Search & Choice Agent — auto-detects category options and makes grounded deal picks."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

import httpx

from app.assistant import run_free_llm_completion
from app.connectors.demo_catalog import catalog_match_confidence, list_catalog_titles
from app.db import Database
from app.engine.matcher import fuzzy_match_in_vocab, normalize_text, split_core_and_unit_tokens
from app.models import (
    AIDecision,
    DeliveryLocation,
    ProductComparison,
    ProductQuery,
    ScoredOffer,
)

_CLOTHES_TOP_WORDS = {
    "tshirt",
    "t-shirt",
    "tee",
    "shirt",
    "polo",
    "kurta",
    "kurti",
    "hoodie",
    "jacket",
    "sweater",
    "sweatshirt",
    "top",
    "dress",
    "blouse",
    "clothing",
    "clothes",
    "apparel",
    "kapde",
    "kapda",
    "kameez",
    "kamiz",
    "banyan",
}

_CLOTHES_BOTTOM_WORDS = {
    "jeans",
    "denim",
    "trouser",
    "trousers",
    "pants",
    "pant",
    "patloon",
    "pajama",
    "chino",
    "chinos",
    "shorts",
    "joggers",
    "trackpant",
    "bottomwear",
}

_FOOTWEAR_WORDS = {
    "shoes",
    "shoe",
    "sneakers",
    "sneaker",
    "sandals",
    "slippers",
    "boots",
    "loafers",
    "heels",
    "footwear",
    "joota",
    "joote",
    "jute",
    "jooti",
    "chappal",
}

_GROCERY_STAPLES_WORDS = {
    "rice",
    "chawal",
    "chaawal",
    "basmati",
    "masoori",
    "sona",
    "atta",
    "aata",
    "gehu",
    "gehun",
    "flour",
    "wheat",
    "dal",
    "daal",
    "toor",
    "arhar",
    "moong",
    "masoor",
    "lentils",
    "pulses",
    "sugar",
    "cheeni",
    "chini",
    "salt",
    "namak",
    "poha",
    "chiwda",
    "chura",
    "suji",
    "sooji",
    "rava",
    "semolina",
    "besan",
    "chana",
    "paneer",
    "butter",
    "makkhan",
    "dahi",
    "curd",
    "grains",
    "staples",
    "grocery",
    "groceries",
    "ration",
}

_GROCERY_LIQUID_WORDS = {
    "oil",
    "tel",
    "sunflower",
    "mustard",
    "sarso",
    "sarson",
    "ghee",
    "milk",
    "doodh",
    "dudh",
    "detergent",
    "washing",
}

_PERSONAL_CARE_WORDS = {
    "shampoo",
    "cleanser",
    "serum",
    "facewash",
    "moisturizer",
    "sunscreen",
    "conditioner",
    "skincare",
    "cosmetics",
    "lipstick",
    "mascara",
    "perfume",
    "deodorant",
    "lotion",
    "niacinamide",
    "haircare",
}

_GROCERY_BEVERAGE_WORDS = {
    "coffee",
    "kafi",
    "kaafi",
    "nescafe",
    "tea",
    "chai",
    "chay",
    "chaipatti",
    "butter",
    "makkhan",
    "biscuit",
}

_HINGLISH_MODIFIERS = {
    "kaala",
    "kala",
    "safed",
    "neela",
    "nila",
    "hara",
    "hari",
    "suti",
    "sooti",
    "dhila",
    "dheela",
    "patla",
    "chust",
    "chawal",
    "chaawal",
    "gehu",
    "gehun",
    "aata",
    "atta",
    "daal",
    "tel",
    "doodh",
    "dudh",
    "namak",
    "chaipatti",
    "kapde",
    "kapda",
    "kameez",
    "kamiz",
    "patloon",
    "joota",
    "joote",
    "jute",
    "chappal",
    "daudne",
    "ghadi",
    "basta",
    "pitthu",
    "botal",
    "kukar",
    "sasta",
    "badhiya",
    "wala",
    "wali",
    "wale",
    "chahiye",
    "dikhao",
}

_ELECTRONICS_STORAGE_WORDS = {
    "iphone",
    "ipad",
    "imac",
    "phone",
    "smartphone",
    "mobile",
    "galaxy",
    "s24",
    "oneplus",
    "laptop",
    "macbook",
    "victus",
    "notebook",
    "ssd",
    "ps5",
    "playstation",
}

_ELECTRONICS_AUDIO_WORDS = {
    "headphones",
    "earbuds",
    "earphones",
    "airpods",
    "earpods",
    "airdopes",
    "tws",
    "sony",
    "bose",
    "tv",
    "television",
    "monitor",
    "watch",
    "vacuum",
    "dryer",
    "fryer",
    "charger",
    "adapter",
    "magsafe",
    "airtag",
    "homepod",
    "mouse",
    "keyboard",
}


def extract_inline_budget(raw_query: str) -> tuple[Optional[float], str]:
    """Extract phrases like 'under 2000' or 'below rs 50k' into (max_budget, cleaned_query)."""
    m = re.search(
        r"\b(?:under|below|less\s+than|within|upto|up\s+to)\s*(?:rs\.?|inr|₹)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(k)?\b",
        raw_query,
        flags=re.IGNORECASE,
    )
    if not m:
        return None, raw_query
    val = float(m.group(1).replace(",", ""))
    if m.group(2):
        val *= 1000.0
    cleaned = (raw_query[: m.start()] + " " + raw_query[m.end() :]).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (val if val > 0 else None), (cleaned or raw_query)


def _extract_inline_defaults(raw_query: str, category_group: str) -> dict[str, str]:
    q_low = f" {raw_query.lower()} "
    toks = [t for t in normalize_text(raw_query).split() if t]
    defaults: dict[str, str] = {}

    # Detect weight / volume in query e.g. "5kg", "1 kg", "500 g", "1l"
    wm = re.search(r"\b(\d+(?:\.\d+)?)\s*(kg|kilo|g|gm|gms|l|ltr|ml)\b", q_low)
    if wm and (category_group.startswith("groceries") or category_group == "personal_care"):
        unit = wm.group(2)
        if unit in ("l", "ltr"):
            unit_fmt = "L"
        elif unit == "ml":
            unit_fmt = "ml"
        elif unit in ("g", "gm", "gms"):
            unit_fmt = "g"
        else:
            unit_fmt = "kg"
        defaults["weight"] = f"{float(wm.group(1)):g} {unit_fmt}"

    if "organic" in q_low or any(fuzzy_match_in_vocab(t, ("organic",), cutoff=0.75) for t in toks):
        defaults["quality"] = "Organic"

    # Apparel fit / fabric / color / size detection (English, typos & Hinglish)
    if category_group in ("apparel_top", "apparel_bottom", "footwear"):
        if (
            "oversized" in q_low
            or "loose" in q_low
            or any(fuzzy_match_in_vocab(t, ("oversized", "dhila", "dheela", "khula"), 0.78) for t in toks)
        ):
            defaults["fit"] = "Oversized"
        elif "slim" in q_low or any(fuzzy_match_in_vocab(t, ("slim", "patla", "chust"), 0.78) for t in toks):
            defaults["fit"] = "Slim Fit"
        elif "regular" in q_low or any(fuzzy_match_in_vocab(t, ("regular",), 0.78) for t in toks):
            defaults["fit"] = "Regular Fit"

        if "cotton" in q_low or any(fuzzy_match_in_vocab(t, ("cotton", "suti", "sooti", "ruyi"), 0.76) for t in toks):
            defaults["fabric"] = "100% Cotton"
        elif "denim" in q_low or any(fuzzy_match_in_vocab(t, ("denim",), 0.76) for t in toks):
            defaults["fabric"] = "Stretch Denim"
        elif "leather" in q_low or any(fuzzy_match_in_vocab(t, ("leather", "chamda"), 0.76) for t in toks):
            defaults["fabric"] = "Leather"

        hinglish_color_map = {
            "kaala": "Black",
            "kala": "Black",
            "safed": "White",
            "ujla": "White",
            "neela": "Blue",
            "nila": "Blue",
            "asmani": "Blue",
            "hara": "Olive",
            "hari": "Olive",
            "slaiti": "Grey",
            "black": "Black",
            "white": "White",
            "navy": "Navy",
            "blue": "Blue",
            "olive": "Olive",
            "grey": "Grey",
            "gray": "Grey",
        }
        color_vocab = tuple(hinglish_color_map.keys())
        for color in color_vocab:
            if f" {color} " in q_low:
                defaults["color"] = hinglish_color_map[color]
                break
        if "color" not in defaults:
            for t in toks:
                matched_color = fuzzy_match_in_vocab(t, color_vocab, cutoff=0.76)
                if matched_color:
                    defaults["color"] = hinglish_color_map[matched_color]
                    break

        if category_group == "apparel_top":
            for sz in ("xxl", "xl", "xs", "s", "m", "l"):
                if re.search(rf"\b(?:size\s+)?{sz}\b", raw_query.lower()):
                    defaults["size"] = sz.upper()
                    break
        elif category_group == "apparel_bottom":
            wm_sz = re.search(r"\b(28|30|32|34|36)\b", raw_query.lower())
            if wm_sz:
                defaults["size"] = wm_sz.group(1)
        elif category_group == "footwear":
            fm = re.search(r"\b(?:uk\s*)?([6-9]|10|11)\b", raw_query.lower())
            if fm:
                defaults["size"] = f"UK {fm.group(1)}"

        if category_group in ("apparel_top", "apparel_bottom"):
            if "polo" in q_low or "collar" in q_low:
                defaults["design"] = "Polo / Collar"
            elif "stripe" in q_low or "striped" in q_low or "dharidar" in q_low:
                defaults["design"] = "Striped"
            elif "check" in q_low or "checked" in q_low or "plaid" in q_low:
                defaults["design"] = "Checked"
            elif "print" in q_low or "printed" in q_low or "floral" in q_low or "chhapa" in q_low:
                defaults["design"] = "Printed"
            elif "graphic" in q_low:
                defaults["design"] = "Graphic"
            elif "embroider" in q_low or "chikankari" in q_low or "kadhai" in q_low:
                defaults["design"] = "Embroidered"
            elif "solid" in q_low or "plain" in q_low:
                defaults["design"] = "Solid"
            elif "kurta" in q_low or "kurti" in q_low or "ethnic" in q_low:
                defaults["occasion"] = "Ethnic / Festive"

    sm = re.search(r"\b(128\s*gb|256\s*gb|512\s*gb|1\s*tb)\b", q_low)
    if sm:
        defaults["spec"] = sm.group(1).replace(" ", "").upper()

    return defaults


def clean_design_search_phrase(raw_title: str, fallback: str = "") -> str:
    """Distill a verbose marketplace apparel title into a clean cross-store search query."""
    cleaned = re.split(r"\|\||\|", str(raw_title or ""))[0].strip()
    cleaned = re.sub(r"\([^)]{0,45}\)", " ", cleaned)
    cleaned = re.sub(r"\b(?:pack of \d+|set of \d+|free delivery|bestseller)\b", " ", cleaned, flags=re.I)
    words = [w.strip(",.-") for w in cleaned.split() if len(w.strip(",.-")) >= 2]
    trimmed = " ".join(words[:7]).strip()
    return trimmed if len(trimmed) >= 4 else (fallback or raw_title).strip()


def _template_for_group(group: str, query_name: str, defaults: dict[str, str]) -> dict[str, Any]:
    if group == "apparel_top":
        return {
            "category_group": "apparel_top",
            "category_label": "Clothes & Tops",
            "page_title": f"Choose Design, Size & Style for '{query_name}'",
            "agent_summary": (
                "Pick design pattern, size, fit & color—or browse actual product images listed by stores below to pick your favorite look before comparing prices."
            ),
            "needs_preferences": True,
            "supports_visual_designs": True,
            "option_groups": [
                {
                    "key": "design",
                    "label": "Design / Pattern / Neckline",
                    "options": ["Any", "Solid", "Printed", "Striped", "Checked", "Graphic", "Embroidered", "Polo / Collar", "Round Neck", "V-Neck"],
                },
                {"key": "size", "label": "Size", "options": ["Any", "XS", "S", "M", "L", "XL", "XXL"]},
                {"key": "fit", "label": "Fit", "options": ["Any", "Regular Fit", "Slim Fit", "Oversized"]},
                {"key": "fabric", "label": "Fabric / Material", "options": ["Any", "100% Cotton", "Dry-Fit / Blend"]},
                {"key": "color", "label": "Color", "options": ["Any", "Black", "White", "Navy", "Blue", "Olive", "Grey"]},
                {"key": "occasion", "label": "Style / Occasion", "options": ["Any", "Casual", "Formal", "Sports / Gym", "Ethnic / Festive"]},
            ],
            "defaults": defaults,
        }

    if group == "apparel_bottom":
        return {
            "category_group": "apparel_bottom",
            "category_label": "Jeans & Bottomwear",
            "page_title": f"Choose Waist Size, Wash & Style for '{query_name}'",
            "agent_summary": (
                "Pick waist size, wash/design & fit—or pick a style directly from store photos below before comparing prices."
            ),
            "needs_preferences": True,
            "supports_visual_designs": True,
            "option_groups": [
                {
                    "key": "design",
                    "label": "Style / Wash / Design",
                    "options": ["Any", "Solid", "Washed Denim", "Distressed", "Checked", "Cargos"],
                },
                {"key": "size", "label": "Waist Size", "options": ["Any", "28", "30", "32", "34", "36"]},
                {"key": "fit", "label": "Fit", "options": ["Any", "Slim Fit", "Regular Fit", "Relaxed Fit"]},
                {"key": "fabric", "label": "Fabric", "options": ["Any", "Stretch Denim", "100% Cotton"]},
                {"key": "color", "label": "Shade", "options": ["Any", "Blue", "Black", "Grey"]},
            ],
            "defaults": defaults,
        }

    if group == "footwear":
        return {
            "category_group": "footwear",
            "category_label": "Footwear",
            "page_title": f"Choose UK Shoe Size & Design for '{query_name}'",
            "agent_summary": (
                "Pick your UK size and shoe style—or pick an exact design from the store gallery below before comparing."
            ),
            "needs_preferences": True,
            "supports_visual_designs": True,
            "option_groups": [
                {
                    "key": "design",
                    "label": "Design / Shoe Style",
                    "options": ["Any", "Running / Sports", "Casual Sneakers", "Formal Lace-Up", "Slip-On / Loafer", "Solid"],
                },
                {"key": "size", "label": "Size (UK)", "options": ["Any", "UK 6", "UK 7", "UK 8", "UK 9", "UK 10", "UK 11"]},
                {"key": "fabric", "label": "Upper Material", "options": ["Any", "Leather", "Breathable Mesh"]},
                {"key": "color", "label": "Color", "options": ["Any", "White", "Black", "Blue"]},
            ],
            "defaults": defaults,
        }

    if group == "groceries_staples":
        return {
            "category_group": "groceries_staples",
            "category_label": "Groceries & Staples",
            "page_title": f"Choose Pack Weight & Quality for '{query_name}'",
            "agent_summary": (
                "Pick pack weight and quality—we compare ₹/kg per unit across Zepto, Blinkit, BigBasket, JioMart, Amazon & Flipkart."
            ),
            "needs_preferences": True,
            "option_groups": [
                {"key": "weight", "label": "Pack Weight", "options": ["Any", "500 g", "1 kg", "2 kg", "5 kg", "10 kg"]},
                {"key": "quality", "label": "Grade / Preference", "options": ["Any", "Regular", "Organic", "Premium"]},
                {"key": "delivery_pref", "label": "Shopping Priority", "options": ["Any", "Quick (15–30 min)", "Bulk Value Pack"]},
            ],
            "defaults": defaults,
        }

    if group == "groceries_liquid":
        return {
            "category_group": "groceries_liquid",
            "category_label": "Daily Liquids & Home Care",
            "page_title": f"Choose Pack Volume for '{query_name}'",
            "agent_summary": (
                "Select bottle/pouch volume so ShopEasy compares ₹/L value and quick 15-min delivery options cleanly."
            ),
            "needs_preferences": True,
            "option_groups": [
                {"key": "weight", "label": "Volume", "options": ["Any", "500 ml", "1 L", "2 L", "4 L", "5 L"]},
                {"key": "delivery_pref", "label": "Delivery Preference", "options": ["Any", "Quick (15–30 min)", "Bulk Value Pack"]},
            ],
            "defaults": defaults,
        }

    if group == "groceries_beverage":
        return {
            "category_group": "groceries_beverage",
            "category_label": "Beverages & Dairy Snacks",
            "page_title": f"Choose Pack Size for '{query_name}'",
            "agent_summary": (
                "Pick preferred pack size to compare per-gram prices across quick-commerce and online stores."
            ),
            "needs_preferences": True,
            "option_groups": [
                {"key": "weight", "label": "Pack Size", "options": ["Any", "50 g", "100 g", "200 g", "500 g", "1 kg"]},
                {"key": "delivery_pref", "label": "Delivery Preference", "options": ["Any", "Quick (15–30 min)", "Best Price"]},
            ],
            "defaults": defaults,
        }

    if group == "personal_care":
        return {
            "category_group": "personal_care",
            "category_label": "Beauty & Personal Care",
            "page_title": f"Choose Bottle Size for '{query_name}'",
            "agent_summary": (
                "Pick volume/pack size to compare per-ml prices across Nykaa, Purplle, Amazon, Flipkart & quick-commerce."
            ),
            "needs_preferences": True,
            "option_groups": [
                {"key": "weight", "label": "Volume", "options": ["Any", "30 ml", "50 ml", "100 ml", "200 ml", "500 ml", "650 ml"]},
                {"key": "delivery_pref", "label": "Delivery Preference", "options": ["Any", "Quick (15–30 min)", "Best Price"]},
            ],
            "defaults": defaults,
        }

    if group in ("electronics_storage", "electronics_audio"):
        groups = []
        if group == "electronics_storage":
            groups.append({"key": "spec", "label": "Storage / Configuration", "options": ["Any", "128GB", "256GB", "512GB", "1TB"]})
        groups.append({"key": "delivery_pref", "label": "Buying Priority", "options": ["Any", "Quick (15–30 min)", "Premium Grade"]})
        return {
            "category_group": group,
            "category_label": "Electronics & Tech",
            "page_title": f"Confirm Specs for '{query_name}'",
            "agent_summary": (
                "Optionally pick storage or priority preferences before comparing verified electronics sellers."
            ),
            "needs_preferences": group == "electronics_storage",
            "option_groups": groups,
            "defaults": defaults,
        }

    return {
        "category_group": "general",
        "category_label": "General Product",
        "page_title": f"Options for '{query_name}'",
        "agent_summary": "Ready to compare deals across all deliverable Indian stores.",
        "needs_preferences": False,
        "option_groups": [],
        "defaults": defaults,
    }


def _matches_fuzzy_words(tokens: set[str], vocab: set[str], cutoff: float = 0.78) -> bool:
    return any(fuzzy_match_in_vocab(tok, vocab, cutoff=cutoff) is not None for tok in tokens if len(tok) >= 4)


def classify_product_category(query_name: str) -> dict[str, Any]:
    """Classify common product keywords (exact first, then typo-tolerant fuzzy) into option pages."""
    raw = (query_name or "").strip()
    norm = re.sub(r"[^a-z0-9\-]+", " ", raw.lower()).strip()
    tokens = set(norm.split()) | {norm.replace("-", "")}

    group = "general"
    # Pass 1: exact token matches across all category vocabularies so short tokens (tea vs tee, cheeni vs chino) never collide
    if tokens & _CLOTHES_BOTTOM_WORDS or "jean" in norm:
        group = "apparel_bottom"
    elif tokens & _FOOTWEAR_WORDS:
        group = "footwear"
    elif tokens & _CLOTHES_TOP_WORDS or "tshirt" in norm or "t shirt" in norm:
        group = "apparel_top"
    elif tokens & _GROCERY_STAPLES_WORDS or tokens & {"fruit", "fruits", "vegetable", "vegetables", "sabzi", "fal", "apples"}:
        group = "groceries_staples"
    elif tokens & _GROCERY_LIQUID_WORDS:
        group = "groceries_liquid"
    elif tokens & _PERSONAL_CARE_WORDS:
        group = "personal_care"
    elif tokens & _GROCERY_BEVERAGE_WORDS:
        group = "groceries_beverage"
    elif tokens & _ELECTRONICS_STORAGE_WORDS:
        group = "electronics_storage"
    elif tokens & _ELECTRONICS_AUDIO_WORDS:
        group = "electronics_audio"
    # Pass 2: structural produce/pack units before fuzzy fallback (prevents 'gala' -> 'galaxy' or '500g' collisions)
    elif re.search(r"\b\d+(?:\.\d+)?\s*(?:ml|l|lt|ltr|litre|litres|liter|liters)\b", norm):
        group = "groceries_liquid"
    elif re.search(r"\b\d+(?:\.\d+)?\s*(?:kg|g|gm|gms|kilo|kilogram|gram|grams)\b", norm) or (
        tokens & {"fresh", "organic"}
    ):
        group = "groceries_staples"
    # Pass 3: fuzzy typo fallback across category vocabularies
    elif _matches_fuzzy_words(tokens, _CLOTHES_BOTTOM_WORDS):
        group = "apparel_bottom"
    elif _matches_fuzzy_words(tokens, _FOOTWEAR_WORDS):
        group = "footwear"
    elif _matches_fuzzy_words(tokens, _CLOTHES_TOP_WORDS):
        group = "apparel_top"
    elif _matches_fuzzy_words(tokens, _GROCERY_STAPLES_WORDS):
        group = "groceries_staples"
    elif _matches_fuzzy_words(tokens, _GROCERY_LIQUID_WORDS):
        group = "groceries_liquid"
    elif _matches_fuzzy_words(tokens, _PERSONAL_CARE_WORDS):
        group = "personal_care"
    elif _matches_fuzzy_words(tokens, _GROCERY_BEVERAGE_WORDS):
        group = "groceries_beverage"
    elif _matches_fuzzy_words({t for t in tokens if len(t) >= 5}, _ELECTRONICS_STORAGE_WORDS, cutoff=0.84):
        group = "electronics_storage"
    elif _matches_fuzzy_words({t for t in tokens if len(t) >= 5}, _ELECTRONICS_AUDIO_WORDS, cutoff=0.84):
        group = "electronics_audio"

    defaults = _extract_inline_defaults(raw, group)
    return _template_for_group(group, raw, defaults)


def _extract_json_block(text: str) -> Any:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        for pattern in (r"(\[[\s\S]*\])", r"(\{[\s\S]*\})"):
            m = re.search(pattern, cleaned)
            if m:
                return json.loads(m.group(1))
        raise


async def resolve_query_typo_with_llm_agent(
    db: Database,
    query_name: str,
    http_client: Optional[httpx.AsyncClient] = None,
) -> Optional[str]:
    """Ask LLM agent to map a Hinglish, misspelled, or ambiguous product query to its closest catalog match."""
    catalog = list_catalog_titles()
    titles_str = json.dumps([c["title"] for c in catalog])
    prompt = (
        "Map this Indian shopping query (which may be in Hinglish like 'khane ka tel', 'kaala suti tshirt', 'daudne ke jute', "
        "or contain a spelling typo) to its exact intended English product name (matching our catalog ONLY if it is genuinely the SAME product).\n"
        "IMPORTANT: Never force-map a distinct product (e.g. 'besan', 'paneer', 'ghee', 'bread', 'quinoa', 'kettle') onto a different catalog item like 'tea', 'rice', or 'backpack'. "
        "If it is a real standalone product that simply has no match in Catalog items, return the clean query unchanged.\n"
        f"User query: {json.dumps(query_name)}\n"
        f"Catalog items: {titles_str}\n"
        'Return ONLY JSON: {"corrected_query": "..."}.'
    )
    llm_res = await run_free_llm_completion(
        db,
        prompt,
        "You understand Hinglish (Roman Hindi + English), Indian shopping slang, and typos, and return the closest intended product name. Reply ONLY valid JSON.",
        http_client=http_client,
    )
    if not llm_res:
        return None
    try:
        parsed = _extract_json_block(llm_res["reply"])
        if isinstance(parsed, dict):
            corrected = str(parsed.get("corrected_query") or "").strip()
            if corrected and corrected.lower() != query_name.strip().lower():
                return corrected[:140]
    except Exception:
        pass
    return None


_VALID_CATEGORY_GROUPS = {
    "apparel_top",
    "apparel_bottom",
    "footwear",
    "groceries_staples",
    "groceries_liquid",
    "groceries_beverage",
    "personal_care",
    "electronics_storage",
    "electronics_audio",
    "general",
}


_INVALID_INTENT_VALUES = _VALID_CATEGORY_GROUPS | {
    "ambiguous",
    "ambiguous query",
    "unknown",
    "unspecified",
    "multiple",
    "multiple categories",
    "auto",
    "none",
    "na",
    "n/a",
    "null",
    "undefined",
}


def _clean_resolved_intent(raw_intent: str, fallback: str = "") -> str:
    """Reject internal snake_case IDs and placeholder words like 'ambiguous' as search phrases."""
    val = (raw_intent or "").strip()
    if not val or val.lower() in _INVALID_INTENT_VALUES or re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)+", val):
        fb = (fallback or "").strip()
        if fb and fb.lower() not in _INVALID_INTENT_VALUES and not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)+", fb):
            return fb[:120]
        return ""
    return val[:120]


def _normalize_category_group(raw_group: str) -> str:
    g = (raw_group or "").strip().lower()
    if g in _VALID_CATEGORY_GROUPS:
        return g
    if any(k in g for k in ("fruit", "produce", "vegetable", "grocer", "food", "staple")):
        return "groceries_staples"
    if any(k in g for k in ("liquid", "oil", "dairy", "milk")):
        return "groceries_liquid"
    if any(k in g for k in ("beverage", "tea", "coffee", "snack")):
        return "groceries_beverage"
    if any(k in g for k in ("shoe", "footwear", "sneaker")):
        return "footwear"
    if any(k in g for k in ("jean", "pant", "trouser", "bottom")):
        return "apparel_bottom"
    if any(k in g for k in ("cloth", "apparel", "shirt", "fashion")):
        return "apparel_top"
    if any(k in g for k in ("audio", "earbud", "headphone", "speaker")):
        return "electronics_audio"
    if any(k in g for k in ("electron", "phone", "laptop", "watch", "tech", "gadget")):
        return "electronics_storage"
    if any(k in g for k in ("beauty", "skin", "hair", "personal")):
        return "personal_care"
    return "general"


def _parse_intent_options(raw_opts: Any) -> list[dict[str, str]]:
    if not isinstance(raw_opts, list):
        return []
    cleaned: list[dict[str, str]] = []
    seen_labels: set[str] = set()
    for opt in raw_opts[:3]:
        if not isinstance(opt, dict):
            continue
        label = str(opt.get("label") or "").strip()
        q = str(opt.get("query") or "").strip()
        raw_cg = str(opt.get("category_group") or "general").strip()
        cg = _normalize_category_group(raw_cg if raw_cg and raw_cg.lower() != "general" else f"{label} {q}")
        # Trim generic trailing category filler like 'Apple electronics' -> 'Apple' when category_group is already locked
        if cg in ("electronics_storage", "electronics_audio") and q.lower().endswith(" electronics"):
            stripped = q[: -len(" electronics")].strip()
            if stripped:
                q = stripped
        if label and q and label.lower() not in seen_labels:
            seen_labels.add(label.lower())
            cleaned.append({"label": label[:80], "query": q[:120], "category_group": cg})
    return cleaned


async def verify_and_disambiguate_query_with_ai(
    db: Database,
    query_name: str,
    category_group: str,
    resolved_intent: str,
    candidates: list[dict[str, str]],
    http_client: Optional[httpx.AsyncClient] = None,
) -> Optional[dict[str, Any]]:
    """
    Use Free AI to verify whether matched catalog items truly fit the user's intent and detect
    multi-meaning terms (e.g. 'apple' fruit vs Apple electronics) without hardcoding product names.
    """
    if not candidates:
        return None
    prompt = (
        "You are an e-commerce semantic relevance and disambiguation judge for Indian shoppers.\n"
        f"User search query: {json.dumps(query_name)}\n"
        f"User chosen category hint: {json.dumps(category_group or 'auto')} | intent hint: {json.dumps(resolved_intent or 'none')}\n"
        f"Catalog candidates matched by keyword/brand: {json.dumps(candidates)}\n\n"
        "Tasks:\n"
        "1. Decide what the user most likely meant unless they explicitly named a gadget/brand product or picked a category.\n"
        "   - IMPORTANT: For everyday common-noun ambiguities like bare 'apple' (without 'iphone'/'watch'/'macbook'/'airpods'/'charger'/'phone'), 'orange', 'kiwi', 'mango' (brand vs fruit), prefer the everyday grocery/produce meaning by default, mark `is_ambiguous: true`, and reject unrelated Apple Inc. electronics from `matching_keys`!\n"
        "   - Conversely, for pure brand names like 'sony', 'samsung', 'nike', 'puma', 'boat', or explicit queries like 'apple iphone' / 'apple watch', keep matching items and set `is_ambiguous: false`.\n"
        "2. Set `matching_keys` to the subset of candidate `key` values that genuinely match the intended product.\n"
        "3. `intended_category_group` MUST be one of: groceries_staples, groceries_liquid, groceries_beverage, apparel_top, apparel_bottom, footwear, personal_care, electronics_storage, electronics_audio, general.\n"
        "4. When `is_ambiguous` is true, return 2 clear choices in `intent_options` with valid category_group values and clean searchable `query` (e.g. 'fresh apple fruit' with `groceries_staples`, vs 'Apple' with `electronics_storage`): "
        "[{\"label\": \"...\", \"query\": \"...\", \"category_group\": \"...\"}].\n"
        "Return ONLY valid JSON: "
        '{"matching_keys": [...], "intended_category_group": "...", "resolved_intent": "...", '
        '"is_ambiguous": false, "intent_options": [...], "note": "..."}'
    )
    llm_res = await run_free_llm_completion(
        db,
        prompt,
        "You prevent false product matches (e.g. never returning iPhones for fruit 'apple' or Tea for 'besan'). Reply ONLY valid JSON.",
        http_client=http_client,
    )
    if not llm_res:
        return None
    try:
        parsed = _extract_json_block(llm_res["reply"])
        if not isinstance(parsed, dict):
            return None
        valid_keys = {c["key"] for c in candidates}
        m_keys = [
            str(k).strip()
            for k in (parsed.get("matching_keys") or [])
            if str(k).strip() in valid_keys
        ]
        norm_group = _normalize_category_group(str(parsed.get("intended_category_group") or category_group or "general"))
        return {
            "matching_keys": m_keys,
            "intended_category_group": norm_group,
            "resolved_intent": _clean_resolved_intent(str(parsed.get("resolved_intent") or "")),
            "is_ambiguous": bool(parsed.get("is_ambiguous")),
            "intent_options": _parse_intent_options(parsed.get("intent_options")),
            "note": str(parsed.get("note") or "").strip(),
            "provider": llm_res["provider"],
        }
    except Exception:
        return None


def _has_hinglish_tokens(query_name: str) -> bool:
    toks = {t for t in normalize_text(query_name).split() if t}
    return bool(toks & _HINGLISH_MODIFIERS)


async def analyze_search_queries(
    db: Database,
    products: list[ProductQuery],
    location: Optional[DeliveryLocation] = None,
    http_client: Optional[httpx.AsyncClient] = None,
) -> dict[str, Any]:
    """
    Use ShopEasy LLM agent (when available) + deterministic fuzzy/Hinglish rules to interpret
    Hinglish & typos, detect categories, flag ambiguous words, and build Smart Options before comparison.
    """
    base_analyses: list[dict[str, Any]] = []
    low_match_conf = False
    has_hinglish = False
    has_single_core_word = False
    for idx, pq in enumerate(products):
        extracted_budget, budget_cleaned = extract_inline_budget(pq.name)
        info = classify_product_category(budget_cleaned)
        best_sc, best_title = catalog_match_confidence(budget_cleaned)
        q_core, _ = split_core_and_unit_tokens(budget_cleaned)
        if best_sc < 0.72:
            low_match_conf = True
        if len(q_core) <= 1:
            has_single_core_word = True
        if _has_hinglish_tokens(pq.name):
            has_hinglish = True
        info["product_index"] = idx
        info["query_name"] = pq.name
        info["corrected_query"] = budget_cleaned if (extracted_budget and budget_cleaned != pq.name) else pq.name
        info["typo_corrected"] = False
        info["extracted_budget"] = extracted_budget
        info["closest_catalog_hint"] = best_title if 0.25 <= best_sc < 0.72 else ""
        info["is_ambiguous"] = False
        info["intent_options"] = []
        info["resolved_intent"] = pq.resolved_intent or ""
        base_analyses.append(info)

    # Trigger Free AI for ambiguous single-word queries, general category, Hinglish, or low catalog match
    needs_llm_check = (
        low_match_conf
        or has_hinglish
        or has_single_core_word
        or any(a["category_group"] == "general" for a in base_analyses)
    )
    provider = "agent_rules"
    if needs_llm_check:
        loc_text = f"{location.pincode or ''} {location.city or ''}".strip() or "All India"
        catalog_titles = [c["title"] for c in list_catalog_titles()]
        prompt = (
            "Classify each Indian shopping product query into one category_group from: "
            "apparel_top, apparel_bottom, footwear, groceries_staples, groceries_liquid, "
            "groceries_beverage, personal_care, electronics_storage, electronics_audio, general.\n"
            "Queries may be in Hinglish (Hindi written in English script, e.g. 'kaala suti tshirt', 'khane ka tel', '5 kilo chawal', 'daudne wale jute', 'office pehenne ki white shirt'), "
            "single ambiguous words (e.g. 'apple' could mean Fresh Apples fruit OR Apple Electronics like iPhone/MacBook; 'orange', 'mouse', 'bat', 'kiwi', 'dove'), or contain spelling typos.\n"
            "Rules:\n"
            "- Translate Hinglish or fix typos into a clean English search phrase in `corrected_query` ONLY matching Catalog reference when it is genuinely that SAME product (NEVER substitute a different product like besan -> tea or apple -> iphone!).\n"
            "- If a short query is genuinely ambiguous across unrelated categories (such as bare 'apple' -> fruit vs Apple electronics), set `is_ambiguous: true`, set `category_group` to the everyday grocery/primary category (e.g. 'groceries_staples', NEVER 'general'), set `resolved_intent` to a concrete search phrase (e.g. 'fresh apple fruit', NEVER 'ambiguous'), keep `corrected_query` concise, and provide 2–3 choices in `intent_options`: [{\"label\": \"...\", \"query\": \"...\", \"category_group\": \"...\"}].\n"
            "- Extract any obvious `defaults` (size, fit, fabric, color, weight, quality, spec).\n"
            f"Location: {loc_text}\n"
            f"Catalog reference: {json.dumps(catalog_titles)}\n"
            f"Queries: {json.dumps([p.name for p in products])}\n"
            "Return ONLY a JSON array matching length of Queries with keys: category_group, corrected_query, defaults, is_ambiguous, intent_options, resolved_intent."
        )
        llm_res = await run_free_llm_completion(
            db,
            prompt,
            "You are a concise e-commerce query intent, Hinglish-understanding, ambiguity-disambiguation & typo-correction classifier for Indian shopping. Reply ONLY valid JSON.",
            http_client=http_client,
        )
        if llm_res:
            try:
                parsed = _extract_json_block(llm_res["reply"])
                if isinstance(parsed, list) and len(parsed) == len(products):
                    provider = llm_res["provider"]
                    valid_groups = {
                        "apparel_top",
                        "apparel_bottom",
                        "footwear",
                        "groceries_staples",
                        "groceries_liquid",
                        "groceries_beverage",
                        "personal_care",
                        "electronics_storage",
                        "electronics_audio",
                        "general",
                    }
                    for idx, item in enumerate(parsed):
                        if not isinstance(item, dict):
                            continue
                        g = str(item.get("category_group") or "").strip()
                        corrected = str(item.get("corrected_query") or "").strip() or products[idx].name
                        extra_defs = item.get("defaults") if isinstance(item.get("defaults"), dict) else {}
                        parsed_opts = _parse_intent_options(item.get("intent_options"))
                        is_ambig = bool(item.get("is_ambiguous")) and len(parsed_opts) >= 2
                        raw_intent = str(item.get("resolved_intent") or "").strip()
                        fallback_intent = parsed_opts[0]["query"] if is_ambig and parsed_opts else ""
                        res_intent = _clean_resolved_intent(raw_intent, fallback=fallback_intent)
                        q_core, _ = split_core_and_unit_tokens(products[idx].name)
                        can_override = (
                            base_analyses[idx]["category_group"] == "general"
                            or is_ambig
                            or len(q_core) <= 1
                        )
                        effective_group = (
                            g
                            if (can_override and g in valid_groups and g != "general")
                            else base_analyses[idx]["category_group"]
                        )
                        if effective_group == "general" and is_ambig and parsed_opts and parsed_opts[0]["category_group"] != "general":
                            effective_group = parsed_opts[0]["category_group"]
                        if effective_group == "general" and corrected != products[idx].name:
                            effective_group = classify_product_category(corrected)["category_group"]
                        if (
                            effective_group != base_analyses[idx]["category_group"]
                            or corrected != products[idx].name
                            or extra_defs
                            or is_ambig
                            or res_intent
                        ):
                            merged_defs = {**_extract_inline_defaults(corrected, effective_group), **base_analyses[idx]["defaults"], **extra_defs}
                            updated = _template_for_group(effective_group, corrected, merged_defs)
                            if is_ambig:
                                updated["needs_preferences"] = True
                                updated["page_title"] = f"What did you mean by '{products[idx].name}'?"
                                updated["agent_summary"] = (
                                    "Pick the exact product type so ShopEasy doesn't mix up unrelated brands and categories."
                                )
                            updated["product_index"] = idx
                            updated["query_name"] = products[idx].name
                            updated["corrected_query"] = corrected
                            updated["typo_corrected"] = (corrected.lower() != products[idx].name.strip().lower())
                            updated["extracted_budget"] = base_analyses[idx].get("extracted_budget")
                            updated["closest_catalog_hint"] = base_analyses[idx].get("closest_catalog_hint", "")
                            updated["is_ambiguous"] = is_ambig
                            updated["intent_options"] = parsed_opts
                            updated["resolved_intent"] = res_intent or (parsed_opts[0]["query"] if is_ambig and parsed_opts else "")
                            base_analyses[idx] = updated
            except Exception:
                pass

    return {
        "products": base_analyses,
        "has_customizable": any(a["needs_preferences"] for a in base_analyses),
        "provider": provider,
    }


def _fallback_ai_decision(comp: ProductComparison, location_label: str) -> Optional[AIDecision]:
    best: Optional[ScoredOffer] = comp.best_overall
    if not best:
        return None
    o = best.offer
    eta_text = "15–30 min delivery" if best.location_adjusted_delivery_days == 0 else f"{best.location_adjusted_delivery_days}d delivery"

    bits: list[str] = []
    if best.preference_matches:
        bits.append("Matches " + ", ".join(best.preference_matches[:3]))
    bits.append(f"{o.product_rating:.1f}★ across {o.product_review_count:,} reviews")
    if best.unit_price_label:
        bits.append(best.unit_price_label)
    if o.bank_discount > 0:
        bits.append(f"includes ₹{o.bank_discount:,.0f} bank offer")
    bits.append(f"{eta_text} to {location_label or 'your PIN'}")

    headline = f"AI Pick: {o.site_name} ({o.dealer_name}) · ₹{best.effective_unit_cost:,.0f}"
    reasoning = " — ".join([o.product_title, ", ".join(bits)]) + "."

    backup_tip = ""
    eligible = [item for item in comp.offers if not item.filtered_out and item.offer.id != o.id]
    if eligible:
        alt = eligible[0]
        if o.bank_discount > 0 and alt.offer.bank_discount == 0 and alt.offer.listed_price <= o.listed_price + 20:
            backup_tip = (
                f"Alternative: {alt.offer.site_name} ({alt.offer.dealer_name}) at ₹{alt.effective_unit_cost:,.0f} "
                "needs no bank card."
            )
        elif alt.location_adjusted_delivery_days == 0 and best.location_adjusted_delivery_days > 0:
            backup_tip = (
                f"Need it immediately? {alt.offer.site_name} delivers in 15–30 mins at ₹{alt.effective_unit_cost:,.0f}."
            )
        else:
            backup_tip = (
                f"Runner-up: {alt.offer.site_name} ({alt.offer.dealer_name}) at ₹{alt.effective_unit_cost:,.0f} "
                f"({alt.offer.product_rating:.1f}★)."
            )

    return AIDecision(
        headline=headline,
        reasoning=reasoning,
        backup_tip=backup_tip,
        chosen_offer_id=o.id,
        provider="agent_rules",
    )


async def generate_product_ai_decision(
    db: Database,
    comp: ProductComparison,
    location_label: str,
    http_client: Optional[httpx.AsyncClient] = None,
) -> Optional[AIDecision]:
    """Ask LLM agent (if configured) to pick & explain the best offer grounded in real candidates."""
    fallback = _fallback_ai_decision(comp, location_label)
    if not fallback:
        return None

    eligible = [o for o in comp.offers if not o.filtered_out and o.is_deliverable][:5]
    if not eligible:
        return fallback

    prefs_str = ", ".join(f"{k}: {v}" for k, v in (comp.query.preferences or {}).items() if v and str(v).lower() != "any")
    candidates = [
        {
            "offer_id": item.offer.id,
            "product": item.offer.product_title,
            "site": item.offer.site_name,
            "dealer": item.offer.dealer_name,
            "price_inr": item.effective_unit_cost,
            "unit_price": item.unit_price_label,
            "rating": item.offer.product_rating,
            "reviews": item.offer.product_review_count,
            "bank_discount": item.offer.bank_discount,
            "eta_days": item.location_adjusted_delivery_days,
            "matched_prefs": item.preference_matches,
            "score": item.total_score,
        }
        for item in eligible
    ]

    prompt = (
        f"User searched: '{comp.query.name}' (preferences: {prefs_str or 'none'}) for {location_label or 'India'}.\n"
        f"Candidate offers (use ONLY these exact facts):\n{json.dumps(candidates)}\n"
        'Pick the smartest single deal and reply ONLY valid JSON with keys: "chosen_offer_id", "headline", "reasoning", "backup_tip".'
    )
    llm_res = await run_free_llm_completion(
        db,
        prompt,
        "You are ShopEasy AI, helping an Indian buyer choose the best deal strictly from the candidate JSON. Keep reasoning clear and concise.",
        http_client=http_client,
    )
    if llm_res:
        try:
            parsed = _extract_json_block(llm_res["reply"])
            chosen_id = str(parsed.get("chosen_offer_id") or "")
            valid_ids = {c["offer_id"] for c in candidates}
            if chosen_id in valid_ids and parsed.get("headline") and parsed.get("reasoning"):
                return AIDecision(
                    headline=str(parsed["headline"])[:180],
                    reasoning=str(parsed["reasoning"])[:380],
                    backup_tip=str(parsed.get("backup_tip") or "")[:240],
                    chosen_offer_id=chosen_id,
                    provider=llm_res["provider"],
                )
        except Exception:
            pass

    return fallback
