"""Location, pincode, and city resolution for delivery serviceability and ETA adjustment."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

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
    "mumbai": ("400001", "Mumbai", "Maharashtra", "metro", "west"),
    "thane": ("400601", "Thane", "Maharashtra", "metro", "west"),
    "navi mumbai": ("400703", "Navi Mumbai", "Maharashtra", "metro", "west"),
    "pune": ("411001", "Pune", "Maharashtra", "metro", "west"),
    "bengaluru": ("560001", "Bengaluru", "Karnataka", "metro", "south"),
    "bangalore": ("560001", "Bengaluru", "Karnataka", "metro", "south"),
    "hyderabad": ("500001", "Hyderabad", "Telangana", "metro", "south"),
    "chennai": ("600001", "Chennai", "Tamil Nadu", "metro", "south"),
    "kolkata": ("700001", "Kolkata", "West Bengal", "metro", "east"),
    "ahmedabad": ("380001", "Ahmedabad", "Gujarat", "metro", "west"),
    "surat": ("395001", "Surat", "Gujarat", "tier2", "west"),
    "vadodara": ("390001", "Vadodara", "Gujarat", "tier2", "west"),
    "jaipur": ("302001", "Jaipur", "Rajasthan", "tier2", "north"),
    "lucknow": ("226001", "Lucknow", "Uttar Pradesh", "tier2", "north"),
    "chandigarh": ("160001", "Chandigarh", "Chandigarh", "tier2", "north"),
    "indore": ("452001", "Indore", "Madhya Pradesh", "tier2", "central"),
    "bhopal": ("462001", "Bhopal", "Madhya Pradesh", "tier2", "central"),
    "kochi": ("682001", "Kochi", "Kerala", "tier2", "south"),
    "coimbatore": ("641001", "Coimbatore", "Tamil Nadu", "tier2", "south"),
    "nagpur": ("440001", "Nagpur", "Maharashtra", "tier2", "west"),
    "patna": ("800001", "Patna", "Bihar", "tier2", "east"),
    "bhubaneswar": ("751001", "Bhubaneswar", "Odisha", "tier2", "east"),
    "guwahati": ("781001", "Guwahati", "Assam", "tier2", "northeast"),
    "shillong": ("793001", "Shillong", "Meghalaya", "tier3_remote", "northeast"),
    "imphal": ("795001", "Imphal", "Manipur", "tier3_remote", "northeast"),
    "leh": ("194101", "Leh", "Ladakh", "tier3_remote", "north"),
    "srinagar": ("190001", "Srinagar", "Jammu & Kashmir", "tier3_remote", "north"),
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


def resolve_location(loc: Optional[DeliveryLocation]) -> ResolvedLocation:
    """Resolve user pincode/city input into a standardized delivery zone & region."""
    if loc is None:
        return ResolvedLocation("", "", "", "", "metro", "north", "All India (No location set)", False)

    raw_pin = re.sub(r"\D", "", (loc.pincode or "").strip())
    raw_city = (loc.city or "").strip()
    combined = f"{raw_city} {raw_pin}".strip()

    if not raw_pin and not raw_city:
        return ResolvedLocation("", "", "", "", "metro", "north", "All India (No location set)", False)

    # Check if user typed a city name inside pincode box or vice versa
    text_candidate = (raw_city or (loc.pincode or "")).strip().lower()
    if not raw_pin and text_candidate:
        extracted_digits = re.sub(r"\D", "", text_candidate)
        if len(extracted_digits) == 6:
            raw_pin = extracted_digits

    if text_candidate in _KNOWN_CITIES:
        default_pin, cname, state, zone, region = _KNOWN_CITIES[text_candidate]
        pin = raw_pin[:6] if len(raw_pin) == 6 else default_pin
        return ResolvedLocation(
            raw_input=combined,
            pincode=pin,
            city=cname,
            state=state,
            zone=zone,
            region=region,
            label=f"{cname} ({pin}) · {_ZONE_LABEL[zone]}",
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
                    label=f"{raw_city or cname} ({pin6}) · {_ZONE_LABEL[zone]}",
                    is_specified=True,
                )
        first = pin6[0]
        rname, region = _PIN_FIRST_DIGIT_REGION.get(first, ("India", "central"))
        # Non-metro arbitrary pincodes default to tier2 if ending <=050 else tier3_remote for realistic variance
        zone = "tier2" if int(pin6[3:]) <= 200 else "tier3_remote"
        display_city = raw_city or rname
        return ResolvedLocation(
            raw_input=combined,
            pincode=pin6,
            city=display_city,
            state=rname,
            zone=zone,
            region=region,
            label=f"{display_city} ({pin6}) · {_ZONE_LABEL[zone]}",
            is_specified=True,
        )

    # Partial / unrecognized city text
    return ResolvedLocation(
        raw_input=combined,
        pincode=raw_pin,
        city=raw_city or "Custom Location",
        state="",
        zone="tier2",
        region="central",
        label=f"{raw_city or raw_pin} · {_ZONE_LABEL['tier2']}",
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
