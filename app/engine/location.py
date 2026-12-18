"""Location, pincode, and city resolution for delivery serviceability and ETA adjustment."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, Optional

import httpx

from app.models import DealerOffer, DeliveryLocation


@dataclass(frozen=True)
class ResolvedLocation:
    raw_input: str
    pincode: str
    city: str
    state: str
    zone: str  # "metro" | "tier2" | "tier3_remote"
    region: str  # "north" | "west" | "south" | "east" | "central" | "northeast" | "islands"
    label: str
    is_specified: bool = True


_KNOWN_CITIES: dict[str, tuple[str, str, str, str, str]] = {
    # city_lower: (pincode, canonical_city, state, zone, region)
    "delhi": ("110001", "New Delhi", "Delhi NCR", "metro", "north"),
    "new delhi": ("110001", "New Delhi", "Delhi NCR", "metro", "north"),
    "gurgaon": ("122001", "Gurugram", "Delhi NCR", "metro", "north"),
    "gurugram": ("122001", "Gurugram", "Delhi NCR", "metro", "north"),
    "noida": ("201301", "Noida", "Delhi NCR", "metro", "north"),
    "faridabad": ("121001", "Faridabad", "Delhi NCR", "metro", "north"),
    "ghaziabad": ("201001", "Ghaziabad", "Delhi NCR", "metro", "north"),
    "mumbai": ("400001", "Mumbai", "Maharashtra", "metro", "west"),
    "bombay": ("400001", "Mumbai", "Maharashtra", "metro", "west"),
    "thane": ("400601", "Thane", "Maharashtra", "metro", "west"),
    "navi mumbai": ("400703", "Navi Mumbai", "Maharashtra", "metro", "west"),
    "pune": ("411001", "Pune", "Maharashtra", "metro", "west"),
    "poona": ("411001", "Pune", "Maharashtra", "metro", "west"),
    "bengaluru": ("560001", "Bengaluru", "Karnataka", "metro", "south"),
    "bangalore": ("560001", "Bengaluru", "Karnataka", "metro", "south"),
    "hyderabad": ("500001", "Hyderabad", "Telangana", "metro", "south"),
    "secunderabad": ("500003", "Secunderabad", "Telangana", "metro", "south"),
    "chennai": ("600001", "Chennai", "Tamil Nadu", "metro", "south"),
    "madras": ("600001", "Chennai", "Tamil Nadu", "metro", "south"),
    "kolkata": ("700001", "Kolkata", "West Bengal", "metro", "east"),
    "calcutta": ("700001", "Kolkata", "West Bengal", "metro", "east"),
    "ahmedabad": ("380001", "Ahmedabad", "Gujarat", "metro", "west"),
    "surat": ("395001", "Surat", "Gujarat", "tier2", "west"),
    "vadodara": ("390001", "Vadodara", "Gujarat", "tier2", "west"),
    "baroda": ("390001", "Vadodara", "Gujarat", "tier2", "west"),
    "jaipur": ("302001", "Jaipur", "Rajasthan", "tier2", "north"),
    "udaipur": ("313001", "Udaipur", "Rajasthan", "tier2", "north"),
    "jodhpur": ("342001", "Jodhpur", "Rajasthan", "tier2", "north"),
    "lucknow": ("226001", "Lucknow", "Uttar Pradesh", "tier2", "north"),
    "kanpur": ("208001", "Kanpur", "Uttar Pradesh", "tier2", "north"),
    "varanasi": ("221001", "Varanasi", "Uttar Pradesh", "tier2", "north"),
    "agra": ("282001", "Agra", "Uttar Pradesh", "tier2", "north"),
    "dehradun": ("248001", "Dehradun", "Uttarakhand", "tier2", "north"),
    "chandigarh": ("160001", "Chandigarh", "Chandigarh", "tier2", "north"),
    "ludhiana": ("141001", "Ludhiana", "Punjab", "tier2", "north"),
    "amritsar": ("143001", "Amritsar", "Punjab", "tier2", "north"),
    "indore": ("452001", "Indore", "Madhya Pradesh", "tier2", "central"),
    "bhopal": ("462001", "Bhopal", "Madhya Pradesh", "tier2", "central"),
    "kochi": ("682001", "Kochi", "Kerala", "tier2", "south"),
    "cochin": ("682001", "Kochi", "Kerala", "tier2", "south"),
    "thiruvananthapuram": ("695001", "Thiruvananthapuram", "Kerala", "tier2", "south"),
    "trivandrum": ("695001", "Thiruvananthapuram", "Kerala", "tier2", "south"),
    "coimbatore": ("641001", "Coimbatore", "Tamil Nadu", "tier2", "south"),
    "madurai": ("625001", "Madurai", "Tamil Nadu", "tier2", "south"),
    "mysuru": ("570001", "Mysuru", "Karnataka", "tier2", "south"),
    "mysore": ("570001", "Mysuru", "Karnataka", "tier2", "south"),
    "mangaluru": ("575001", "Mangaluru", "Karnataka", "tier2", "south"),
    "mangalore": ("575001", "Mangaluru", "Karnataka", "tier2", "south"),
    "visakhapatnam": ("530001", "Visakhapatnam", "Andhra Pradesh", "tier2", "south"),
    "vizag": ("530001", "Visakhapatnam", "Andhra Pradesh", "tier2", "south"),
    "vijayawada": ("520001", "Vijayawada", "Andhra Pradesh", "tier2", "south"),
    "puducherry": ("605001", "Puducherry", "Puducherry", "tier2", "south"),
    "pondicherry": ("605001", "Puducherry", "Puducherry", "tier2", "south"),
    "nagpur": ("440001", "Nagpur", "Maharashtra", "tier2", "west"),
    "nashik": ("422001", "Nashik", "Maharashtra", "tier2", "west"),
    "rajkot": ("360001", "Rajkot", "Gujarat", "tier2", "west"),
    "goa": ("403001", "Panaji (Goa)", "Goa", "tier2", "west"),
    "panaji": ("403001", "Panaji (Goa)", "Goa", "tier2", "west"),
    "patna": ("800001", "Patna", "Bihar", "tier2", "east"),
    "ranchi": ("834001", "Ranchi", "Jharkhand", "tier2", "east"),
    "raipur": ("492001", "Raipur", "Chhattisgarh", "tier2", "central"),
    "bhubaneswar": ("751001", "Bhubaneswar", "Odisha", "tier2", "east"),
    "guwahati": ("781001", "Guwahati", "Assam", "tier2", "northeast"),
    "shillong": ("793001", "Shillong", "Meghalaya", "tier3_remote", "northeast"),
    "imphal": ("795001", "Imphal", "Manipur", "tier3_remote", "northeast"),
    "agartala": ("799001", "Agartala", "Tripura", "tier3_remote", "northeast"),
    "aizawl": ("796001", "Aizawl", "Mizoram", "tier3_remote", "northeast"),
    "kohima": ("797001", "Kohima", "Nagaland", "tier3_remote", "northeast"),
    "itanagar": ("791111", "Itanagar", "Arunachal Pradesh", "tier3_remote", "northeast"),
    "leh": ("194101", "Leh", "Ladakh", "tier3_remote", "north"),
    "srinagar": ("190001", "Srinagar", "Jammu & Kashmir", "tier3_remote", "north"),
    "jammu": ("180001", "Jammu", "Jammu & Kashmir", "tier3_remote", "north"),
    "port blair": ("744101", "Port Blair", "Andaman & Nicobar", "tier3_remote", "islands"),
    "gangtok": ("737101", "Gangtok", "Sikkim", "tier3_remote", "northeast"),
    "shimla": ("171001", "Shimla", "Himachal Pradesh", "tier3_remote", "north"),
}

_KNOWN_PIN_PREFIXES: list[tuple[str, str, str, str, str]] = [
    ("110", "New Delhi", "Delhi NCR", "metro", "north"),
    ("122", "Gurugram", "Delhi NCR", "metro", "north"),
    ("201", "Noida / Ghaziabad", "Delhi NCR", "metro", "north"),
    ("400", "Mumbai", "Maharashtra", "metro", "west"),
    ("411", "Pune", "Maharashtra", "metro", "west"),
    ("560", "Bengaluru", "Karnataka", "metro", "south"),
    ("500", "Hyderabad", "Telangana", "metro", "south"),
    ("600", "Chennai", "Tamil Nadu", "metro", "south"),
    ("700", "Kolkata", "West Bengal", "metro", "east"),
    ("380", "Ahmedabad", "Gujarat", "metro", "west"),
    ("395", "Surat", "Gujarat", "tier2", "west"),
    ("302", "Jaipur", "Rajasthan", "tier2", "north"),
    ("226", "Lucknow", "Uttar Pradesh", "tier2", "north"),
    ("160", "Chandigarh", "Chandigarh", "tier2", "north"),
    ("452", "Indore", "Madhya Pradesh", "tier2", "central"),
    ("682", "Kochi", "Kerala", "tier2", "south"),
    ("440", "Nagpur", "Maharashtra", "tier2", "west"),
    ("751", "Bhubaneswar", "Odisha", "tier2", "east"),
    ("800", "Patna", "Bihar", "tier2", "east"),
    ("781", "Guwahati", "Assam", "tier2", "northeast"),
    ("744", "Andaman & Nicobar", "Islands", "tier3_remote", "islands"),
    ("194", "Leh / Ladakh", "Ladakh", "tier3_remote", "north"),
    ("79", "North-East India", "NE Region", "tier3_remote", "northeast"),
    ("19", "Jammu & Kashmir", "J&K", "tier3_remote", "north"),
    ("17", "Himachal Pradesh", "HP", "tier3_remote", "north"),
    ("737", "Sikkim", "Sikkim", "tier3_remote", "northeast"),
    ("313", "Udaipur", "Rajasthan", "tier2", "north"),
    ("248", "Dehradun", "Uttarakhand", "tier2", "north"),
    ("208", "Kanpur", "Uttar Pradesh", "tier2", "north"),
    ("221", "Varanasi", "Uttar Pradesh", "tier2", "north"),
    ("282", "Agra", "Uttar Pradesh", "tier2", "north"),
    ("141", "Ludhiana", "Punjab", "tier2", "north"),
    ("143", "Amritsar", "Punjab", "tier2", "north"),
    ("462", "Bhopal", "Madhya Pradesh", "tier2", "central"),
    ("641", "Coimbatore", "Tamil Nadu", "tier2", "south"),
    ("695", "Thiruvananthapuram", "Kerala", "tier2", "south"),
    ("530", "Visakhapatnam", "Andhra Pradesh", "tier2", "south"),
    ("520", "Vijayawada", "Andhra Pradesh", "tier2", "south"),
    ("492", "Raipur", "Chhattisgarh", "tier2", "central"),
    ("834", "Ranchi", "Jharkhand", "tier2", "east"),
]

_PIN_FIRST_DIGIT_REGION: dict[str, tuple[str, str]] = {
    "1": ("North India", "north"),
    "2": ("North India", "north"),
    "3": ("West India", "west"),
    "4": ("West / Central India", "west"),
    "5": ("South India", "south"),
    "6": ("South India", "south"),
    "7": ("East / North-East India", "east"),
    "8": ("East India", "east"),
}

_ZONE_LABEL = {
    "metro": "Metro",
    "tier2": "Tier-2 City",
    "tier3_remote": "Tier-3 / Remote",
}


def _format_location_label(city: str, pincode: str) -> str:
    if city and pincode:
        return f"{city} ({pincode})"
    return city or pincode or "All India"


def _consonant_skeleton(text: str) -> str:
    return re.sub(r"[aeiou\s\-]+", "", text.lower())


_CITY_STOPWORDS = {"india", "city", "town", "village", "near", "pin", "pincode", "code", "of", "in", "the"}


def fuzzy_match_city(raw_text: str) -> tuple[Optional[str], float]:
    """Return (known_city_key, confidence) tolerating typos, phonetic slips, and extra words."""
    cleaned = re.sub(r"[^a-z\s]+", " ", (raw_text or "").lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return None, 0.0
    if cleaned in _KNOWN_CITIES:
        return cleaned, 1.0

    q_skel = _consonant_skeleton(cleaned)
    tokens = [t for t in cleaned.split() if len(t) >= 3 and t not in _CITY_STOPWORDS]
    filtered_phrase = " ".join(tokens) or cleaned
    best_key: Optional[str] = None
    best_score = 0.0

    for key in _KNOWN_CITIES:
        ratio = SequenceMatcher(None, filtered_phrase, key).ratio()
        k_skel = _consonant_skeleton(key)
        skel_ratio = (
            SequenceMatcher(None, _consonant_skeleton(filtered_phrase), k_skel).ratio()
            if len(q_skel) >= 3 and len(k_skel) >= 3
            else 0.0
        )
        score = max(ratio, 0.88 * skel_ratio)
        if len(filtered_phrase) >= 4 and key.startswith(filtered_phrase):
            score = max(score, 0.86)
        for tok in tokens:
            t_ratio = SequenceMatcher(None, tok, key).ratio()
            t_skel = _consonant_skeleton(tok)
            t_skel_ratio = (
                SequenceMatcher(None, t_skel, k_skel).ratio()
                if len(t_skel) >= 3 and len(k_skel) >= 3
                else 0.0
            )
            score = max(score, 0.94 * max(t_ratio, 0.88 * t_skel_ratio))
        if score > best_score:
            best_score = score
            best_key = key

    if best_score >= 0.72 and best_key:
        return best_key, round(best_score, 3)
    return None, round(best_score, 3)


def resolve_location(loc: Optional[DeliveryLocation]) -> ResolvedLocation:
    """Resolve user pincode/city input (including typos) into a standardized delivery zone & region."""
    if loc is None:
        return ResolvedLocation("", "", "", "", "metro", "north", "All India (No location set)", False)

    raw_pin_field = (loc.pincode or "").strip()
    raw_city = (loc.city or "").strip()
    combined = f"{raw_city} {raw_pin_field}".strip()

    raw_pin = _extract_valid_indian_pin(raw_pin_field) or _extract_valid_indian_pin(raw_city)
    if not raw_pin:
        digits_only = re.sub(r"\D", "", raw_pin_field)
        if len(digits_only) == 6:
            raw_pin = digits_only

    if not raw_pin and not raw_city and not raw_pin_field:
        return ResolvedLocation("", "", "", "", "metro", "north", "All India (No location set)", False)

    # Extract alphabetical city text from either city field or pincode field (when user types a city there)
    alpha_source = raw_city or re.sub(r"\d+", " ", raw_pin_field)
    text_candidate = re.sub(r"[^a-z\s]+", " ", alpha_source.lower())
    text_candidate = re.sub(r"\s+", " ", text_candidate).strip()

    matched_city_key, match_conf = fuzzy_match_city(text_candidate)
    if matched_city_key and match_conf >= 0.70:
        default_pin, cname, state, zone, region = _KNOWN_CITIES[matched_city_key]
        pin_conflict = False
        if len(raw_pin) == 6:
            for prefix, p_city, p_state, p_zone, p_region in _KNOWN_PIN_PREFIXES:
                if raw_pin.startswith(prefix):
                    if p_state.lower() != state.lower():
                        pin_conflict = True
                        # Specific 6-digit PIN disagrees with city state; trust the exact PIN region
                        return ResolvedLocation(
                            raw_input=combined,
                            pincode=raw_pin,
                            city=p_city,
                            state=p_state,
                            zone=p_zone,
                            region=p_region,
                            label=_format_location_label(p_city, raw_pin),
                            is_specified=True,
                        )
                    break
        pin = raw_pin[:6] if (len(raw_pin) == 6 and not pin_conflict) else default_pin
        return ResolvedLocation(
            raw_input=combined,
            pincode=pin,
            city=cname,
            state=state,
            zone=zone,
            region=region,
            label=_format_location_label(cname, pin),
            is_specified=True,
        )

    if len(raw_pin) >= 6:
        pin6 = raw_pin[:6]
        for prefix, cname, state, zone, region in _KNOWN_PIN_PREFIXES:
            if pin6.startswith(prefix):
                return ResolvedLocation(
                    raw_input=combined,
                    pincode=pin6,
                    city=raw_city or cname,
                    state=state,
                    zone=zone,
                    region=region,
                    label=_format_location_label(raw_city or cname, pin6),
                    is_specified=True,
                )
        first = pin6[0]
        rname, region = _PIN_FIRST_DIGIT_REGION.get(first, ("India", "central"))
        # Non-metro arbitrary pincodes default to tier2 if ending <=200 else tier3_remote for realistic variance
        zone = "tier2" if int(pin6[3:]) <= 200 else "tier3_remote"
        display_city = raw_city or rname
        return ResolvedLocation(
            raw_input=combined,
            pincode=pin6,
            city=display_city,
            state=rname,
            zone=zone,
            region=region,
            label=_format_location_label(display_city, pin6),
            is_specified=True,
        )

    # Partial / unrecognized city text
    fallback_city = raw_city or re.sub(r"\d+", "", raw_pin_field).strip() or "Custom Location"
    partial_digits = re.sub(r"\D", "", raw_pin_field)
    return ResolvedLocation(
        raw_input=combined,
        pincode=partial_digits,
        city=fallback_city,
        state="",
        zone="tier2",
        region="central",
        label=_format_location_label(fallback_city, partial_digits),
        is_specified=True,
    )


def evaluate_deliverability(
    offer: DealerOffer,
    location: ResolvedLocation,
) -> tuple[bool, str, int, float, bool]:
    """
    Evaluate whether an offer can deliver to `location`.
    Returns: (is_deliverable, status_label, adjusted_eta_days, extra_shipping_fee, cod_available).
    """
    if not location.is_specified:
        return (
            True,
            f"Deliverable in {offer.delivery_days}d (select location for pincode check)",
            offer.delivery_days,
            0.0,
            offer.cod_available,
        )

    # Explicit non-serviceable pincode check
    if location.pincode and location.pincode in offer.excluded_pincodes:
        return (
            False,
            f"Not deliverable to {location.pincode} ({location.city})",
            offer.delivery_days,
            0.0,
            False,
        )

    # Explicit whitelist of serviceable pincodes if dealer restricted to specific pins
    if offer.serviceable_pincodes:
        if not location.pincode or location.pincode not in offer.serviceable_pincodes:
            return (
                False,
                f"Seller only ships to {', '.join(offer.serviceable_pincodes[:3])}",
                offer.delivery_days,
                0.0,
                False,
            )

    # Zone restriction check (e.g. metro-only or metro+tier2 only)
    if offer.serviceable_zones and location.zone not in offer.serviceable_zones:
        zone_human = _ZONE_LABEL.get(location.zone, location.zone)
        return (
            False,
            f"Not deliverable to {location.city} ({zone_human}) — seller ships to {', '.join(offer.serviceable_zones)} only",
            offer.delivery_days,
            0.0,
            False,
        )

    # Regional / store-network restriction check (e.g. Vijay Sales only West/North/Hyd)
    if offer.serviceable_regions:
        city_key = location.city.lower()
        allowed = {r.lower() for r in offer.serviceable_regions}
        if location.region.lower() not in allowed and city_key not in allowed:
            return (
                False,
                f"Not deliverable to {location.city} — regional store coverage only",
                offer.delivery_days,
                0.0,
                False,
            )

    # Adjust ETA and remote surcharge realistically by zone
    eta = offer.delivery_days
    surcharge = 0.0
    cod_ok = offer.cod_available

    if offer.delivery_days == 0:
        # Quick commerce (10–30 min / same-day dark store)
        eta = 0 if location.zone == "metro" else 1
    elif location.zone == "tier2":
        eta = max(offer.delivery_days + 1, 2)
    elif location.zone == "tier3_remote":
        eta = offer.delivery_days + (4 if location.region in ("northeast", "islands") else 3)
        if offer.fulfillment_tier in ("verified_seller", "third_party") and offer.shipping_fee == 0:
            surcharge = 149.0
        if offer.listed_price > 40000:
            cod_ok = False

    pin_str = f" ({location.pincode})" if location.pincode else ""
    eta_text = "Same-day (15–30 min)" if eta == 0 else f"{eta}d"
    label = f"Deliverable to {location.city}{pin_str} · {eta_text}"
    if surcharge > 0:
        label += f" (+₹{surcharge:.0f} remote shipping)"

    return True, label, eta, surcharge, cod_ok


SITE_COVERAGE_RULES: dict[str, tuple[tuple[str, ...], tuple[str, ...], str]] = {
    "vijay_sales": (("metro", "tier2"), ("west", "north", "hyderabad"), "West, North & Hyderabad only"),
    "zepto": (("metro",), (), "Metro PINs only (10–30 min dark stores)"),
    "blinkit": (("metro", "tier2"), (), "Metro & Tier-2 cities only"),
    "swiggy_instamart": (("metro", "tier2"), (), "Metro & Tier-2 cities only"),
    "bigbasket": (("metro", "tier2"), (), "Metro & Tier-2 cities only"),
    "milkbasket": (("metro", "tier2"), (), "Metro & Tier-2 cities (Morning 7 AM delivery)"),
    "dmart_ready": (("metro", "tier2"), (), "Metro & Tier-2 cities only"),
    "country_delight": (("metro", "tier2"), (), "Metro & Tier-2 cities (Morning dairy & staples)"),
    "croma": (("metro", "tier2"), (), "Metro & Tier-2 cities only"),
    "reliance_digital": (("metro", "tier2"), (), "Metro & Tier-2 cities only"),
    "tata_cliq": (("metro", "tier2"), (), "Metro & Tier-2 cities only"),
    "jiomart": (("metro", "tier2"), (), "Metro & Tier-2 cities only"),
}

_QUICK_COMMERCE_IDS = {"zepto", "blinkit", "swiggy_instamart", "bigbasket"}
_MORNING_DELIVERY_IDS = {"milkbasket", "country_delight"}


def get_site_coverage(site_id: str) -> tuple[list[str], list[str]]:
    """Return default (serviceable_zones, serviceable_regions) for a built-in site."""
    rule = SITE_COVERAGE_RULES.get(site_id)
    if not rule:
        return ["metro", "tier2", "tier3_remote"], []
    return list(rule[0]), list(rule[1])


def evaluate_site_serviceability(
    site_id: str,
    location: ResolvedLocation,
) -> tuple[bool, str]:
    """Determine whether a website delivers to `location` and provide a concise note."""
    rule = SITE_COVERAGE_RULES.get(site_id)
    if not location.is_specified:
        if rule:
            return True, rule[2]
        return True, "Pan-India delivery"

    if rule:
        zones, regions, reason = rule
        if zones and location.zone not in zones:
            return False, reason
        if regions:
            city_key = location.city.lower()
            allowed = {r.lower() for r in regions}
            if location.region.lower() not in allowed and city_key not in allowed:
                return False, reason

    if site_id in _QUICK_COMMERCE_IDS:
        return True, ("10–30 min delivery" if location.zone == "metro" else "Same-day / 1d")
    if site_id in _MORNING_DELIVERY_IDS:
        return True, "7 AM morning delivery"
    if site_id == "dmart_ready":
        return True, "Same-day / next-day slot"
    return True, f"Delivers to {location.city}"


def evaluate_site_category_compatibility(
    supported_categories: list[str],
    requested_categories: list[str],
    is_custom: bool = False,
) -> tuple[bool, str]:
    """Return whether a website sells at least one of the requested product categories."""
    cleaned_req = [c.strip() for c in requested_categories if c and c.strip()]
    specific_req = [c for c in cleaned_req if c != "general"]
    if is_custom or not supported_categories or not specific_req:
        return True, ""
    supported_set = set(supported_categories)
    if any(cat in supported_set for cat in specific_req):
        return True, ""
    return False, "Store does not carry selected product category"


_PIN_LOOKUP_CACHE: dict[str, tuple[str, str, str, str]] = {}


def _extract_valid_indian_pin(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if re.fullmatch(r"[1-8]\d{5}", digits):
        return digits
    match = re.search(r"\b([1-8]\d{5})\b", raw or "")
    return match.group(1) if match else ""


def _has_specific_pin_prefix(pin6: str) -> bool:
    return any(pin6.startswith(prefix) for prefix, *_ in _KNOWN_PIN_PREFIXES)


def _is_global_ip(ip_str: str) -> bool:
    if not ip_str:
        return False
    try:
        ip_obj = ipaddress.ip_address(ip_str.strip())
        return ip_obj.is_global
    except ValueError:
        return False


def _clean_district_name(raw_name: str) -> str:
    cleaned = re.sub(r"\s+District$", "", (raw_name or "").strip(), flags=re.IGNORECASE)
    if cleaned.lower() == "bangalore":
        return "Bengaluru"
    return cleaned


async def resolve_pincode_async(
    pincode: str,
    http_client: Optional[httpx.AsyncClient] = None,
) -> ResolvedLocation:
    """Resolve an Indian 6-digit PIN code, enriching unknown prefixes via India Post if online."""
    pin6 = _extract_valid_indian_pin(pincode)
    if not pin6:
        return resolve_location(DeliveryLocation(pincode=(pincode or "").strip()))

    local_resolved = resolve_location(DeliveryLocation(pincode=pin6))
    if _has_specific_pin_prefix(pin6):
        return local_resolved

    cached = _PIN_LOOKUP_CACHE.get(pin6)
    if cached:
        city, state, zone, region = cached
        return ResolvedLocation(
            raw_input=pin6,
            pincode=pin6,
            city=city,
            state=state,
            zone=zone,
            region=region,
            label=_format_location_label(city, pin6),
            is_specified=True,
        )

    own_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=2.5)
    try:
        resp = await client.get(
            f"https://api.postalpincode.in/pincode/{pin6}",
            headers={"User-Agent": "ShopEasy/1.0"},
        )
        if resp.status_code == 200:
            payload = resp.json()
            if isinstance(payload, list) and payload and payload[0].get("Status") == "Success":
                offices = payload[0].get("PostOffice") or []
                if offices and isinstance(offices[0], dict):
                    po = offices[0]
                    district = _clean_district_name(
                        str(po.get("District") or po.get("Block") or po.get("Region") or "")
                    )
                    state = str(po.get("State") or local_resolved.state).strip()
                    if district:
                        city_known = _KNOWN_CITIES.get(district.lower())
                        zone = city_known[3] if city_known else local_resolved.zone
                        region = city_known[4] if city_known else local_resolved.region
                        city = city_known[1] if city_known else district
                        if len(_PIN_LOOKUP_CACHE) < 500:
                            _PIN_LOOKUP_CACHE[pin6] = (city, state, zone, region)
                        return ResolvedLocation(
                            raw_input=pin6,
                            pincode=pin6,
                            city=city,
                            state=state,
                            zone=zone,
                            region=region,
                            label=_format_location_label(city, pin6),
                            is_specified=True,
                        )
    except Exception:
        pass
    finally:
        if own_client:
            await client.aclose()

    return local_resolved


async def detect_location(
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    mode: str = "auto",
    client_ip: str = "",
    http_client: Optional[httpx.AsyncClient] = None,
) -> dict[str, Any]:
    """
    Auto-detect Indian PIN code & city.
    Uses OpenStreetMap Nominatim reverse geocoding when GPS lat/lon is supplied,
    with automatic fallback to zero-key public IP geolocation.
    """
    own_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=3.5)
    outside_india = False

    try:
        # 1. GPS reverse geocoding (exact PIN code from coordinates)
        if mode != "ip" and lat is not None and lon is not None:
            try:
                resp = await client.get(
                    "https://nominatim.openstreetmap.org/reverse",
                    params={
                        "format": "jsonv2",
                        "lat": f"{lat:.6f}",
                        "lon": f"{lon:.6f}",
                        "addressdetails": "1",
                        "accept-language": "en",
                    },
                    headers={"User-Agent": "ShopEasy/1.0 (local comparison app)"},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    addr = data.get("address") or {}
                    cc = str(addr.get("country_code") or "").lower()
                    if cc and cc != "in":
                        outside_india = True
                    else:
                        pin = _extract_valid_indian_pin(str(addr.get("postcode") or ""))
                        city = _clean_district_name(
                            str(
                                addr.get("city")
                                or addr.get("town")
                                or addr.get("village")
                                or addr.get("suburb")
                                or addr.get("city_district")
                                or addr.get("state_district")
                                or addr.get("county")
                                or ""
                            )
                        )
                        if pin or city:
                            resolved = (
                                await resolve_pincode_async(pin, http_client=client)
                                if pin and not city
                                else resolve_location(DeliveryLocation(pincode=pin, city=city))
                            )
                            return {
                                "detected": True,
                                "source": "gps",
                                "pincode": resolved.pincode,
                                "city": resolved.city,
                                "state": resolved.state,
                                "zone": resolved.zone,
                                "label": resolved.label,
                            }
            except Exception:
                pass

        if mode == "gps":
            return {
                "detected": False,
                "source": "gps",
                "reason": "outside_india" if outside_india else "unavailable",
                "pincode": "",
                "city": "",
                "state": "",
                "zone": "",
                "label": "All India",
                "message": (
                    "Detected location is outside India. Please enter a 6-digit Indian PIN code."
                    if outside_india
                    else "Could not reverse-geocode GPS coordinates. Please enter your 6-digit PIN code."
                ),
            }

        # 2. Passive / Fallback IP-based geolocation
        ip_suffix = client_ip.strip() if _is_global_ip(client_ip) else ""
        ip_endpoints = [
            (f"https://ipwho.is/{ip_suffix}", "ipwho"),
            (f"https://ipapi.co/{ip_suffix}/json/" if ip_suffix else "https://ipapi.co/json/", "ipapi"),
        ]
        for url, provider in ip_endpoints:
            try:
                resp = await client.get(url, headers={"User-Agent": "ShopEasy/1.0"})
                if resp.status_code != 200:
                    continue
                data = resp.json()
                if provider == "ipwho" and data.get("success") is False:
                    continue
                cc = str(data.get("country_code") or "").upper()
                if cc and cc != "IN":
                    outside_india = True
                    continue
                pin = _extract_valid_indian_pin(str(data.get("postal") or ""))
                city = _clean_district_name(str(data.get("city") or ""))
                region = str(data.get("region") or "").strip()
                if pin or city:
                    resolved = (
                        await resolve_pincode_async(pin, http_client=client)
                        if pin and not city
                        else resolve_location(DeliveryLocation(pincode=pin, city=city))
                    )
                    if resolved.pincode or resolved.city:
                        return {
                            "detected": True,
                            "source": "ip",
                            "pincode": resolved.pincode,
                            "city": resolved.city,
                            "state": resolved.state or region,
                            "zone": resolved.zone,
                            "label": resolved.label,
                        }
            except Exception:
                continue

        return {
            "detected": False,
            "source": "none",
            "reason": "outside_india" if outside_india else "unavailable",
            "pincode": "",
            "city": "",
            "state": "",
            "zone": "",
            "label": "All India",
            "message": (
                "Detected network location is outside India. Please enter a 6-digit Indian PIN code or city name."
                if outside_india
                else "Could not auto-detect location. Please enter a 6-digit PIN code or city name."
            ),
        }
    finally:
        if own_client:
            await client.aclose()


async def resolve_location_smart_async(
    query: str = "",
    pincode: str = "",
    city: str = "",
    db: Optional[Any] = None,
    location_http_client: Optional[httpx.AsyncClient] = None,
    llm_http_client: Optional[httpx.AsyncClient] = None,
) -> tuple[ResolvedLocation, dict[str, Any]]:
    """
    Resolve either an Indian 6-digit PIN code or a city name (tolerating typos),
    using deterministic closest-match + India Post + optional Free LLM agent fallback.
    """
    combined = (query or "").strip() or f"{city} {pincode}".strip()
    if not combined:
        return resolve_location(None), {"corrected_from": "", "provider": "none"}

    pin6 = _extract_valid_indian_pin(pincode) or _extract_valid_indian_pin(combined)
    alpha_only = re.sub(r"[^a-z\s]+", " ", (city or combined).lower())
    alpha_only = re.sub(r"\s+", " ", alpha_only).strip()

    if pin6 and not alpha_only:
        resolved = await resolve_pincode_async(pin6, http_client=location_http_client)
        return resolved, {"corrected_from": "", "provider": "pincode"}

    if pin6 and alpha_only:
        base = await resolve_pincode_async(pin6, http_client=location_http_client)
        fuzzy_key, conf = fuzzy_match_city(alpha_only)
        resolved = resolve_location(
            DeliveryLocation(
                pincode=pin6,
                city=_KNOWN_CITIES[fuzzy_key][1] if (fuzzy_key and conf >= 0.70) else (base.city or alpha_only.title()),
            )
        )
        return resolved, {"corrected_from": "", "provider": "pincode"}

    # City-name-only input (may include typos or colloquial names)
    fuzzy_key, conf = fuzzy_match_city(alpha_only)
    if fuzzy_key and conf >= 0.76:
        resolved = resolve_location(DeliveryLocation(city=fuzzy_key))
        corrected_from = (
            alpha_only if alpha_only != resolved.city.lower() and conf < 1.0 else ""
        )
        return resolved, {"corrected_from": corrected_from, "provider": "fuzzy_city"}

    # Try integrated LLM agent when local match is missing or uncertain
    if db is not None and alpha_only:
        try:
            import json
            from app.assistant import run_free_llm_completion

            prompt = (
                "Map this Indian location/city input (which may contain typos or nicknames) to the closest Indian city and its main 6-digit PIN code.\n"
                f"User input: {json.dumps(combined)}\n"
                'Return ONLY JSON with keys: "city", "pincode". Example: {"city": "Bengaluru", "pincode": "560001"}.'
            )
            llm_res = await run_free_llm_completion(
                db,
                prompt,
                "You normalize Indian city names, nicknames, and spelling typos accurately. Reply ONLY valid JSON.",
                http_client=llm_http_client,
            )
            if llm_res and llm_res.get("reply"):
                cleaned = re.sub(r"```(?:json)?|```", "", llm_res["reply"]).strip()
                m = re.search(r"\{[\s\S]*\}", cleaned)
                if m:
                    cleaned = m.group(0)
                parsed = json.loads(cleaned)
                ai_city = str(parsed.get("city") or "").strip()
                ai_pin = _extract_valid_indian_pin(str(parsed.get("pincode") or ""))
                if ai_city or ai_pin:
                    resolved = resolve_location(DeliveryLocation(pincode=ai_pin, city=ai_city))
                    return resolved, {
                        "corrected_from": combined if ai_city.lower() != alpha_only else "",
                        "provider": llm_res.get("provider", "agent"),
                    }
        except Exception:
            pass

    if fuzzy_key:
        resolved = resolve_location(DeliveryLocation(city=fuzzy_key))
        return resolved, {
            "corrected_from": alpha_only if conf < 1.0 else "",
            "provider": "fuzzy_city",
        }

    resolved = resolve_location(DeliveryLocation(pincode=pincode, city=city or combined))
    return resolved, {"corrected_from": "", "provider": "raw"}
