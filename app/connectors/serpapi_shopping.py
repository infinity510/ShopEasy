"""Optional live Google Shopping / multi-merchant connector powered by SerpAPI."""

from __future__ import annotations

import re
import uuid
from typing import Any

import httpx

from app.connectors.base import MarketplaceProvider, ProviderResult
from app.connectors.demo_catalog import build_store_search_url
from app.engine.matcher import normalize_text
from app.models import DealerOffer, MarketplaceInfo, ProductQuery


def _parse_pack_metadata_from_title(title: str) -> tuple[str, float, str]:
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*(kg|g|gm|gms|l|lt|ltr|ml)\b", title or "", flags=re.IGNORECASE)
    if not m:
        return "", 0.0, ""
    val = float(m.group(1))
    unit = m.group(2).lower()
    if unit == "kg":
        return f"{val:g} kg", val * 1000.0, "weight"
    if unit in ("g", "gm", "gms"):
        return f"{val:g} g", val, "weight"
    if unit in ("l", "lt", "ltr"):
        return f"{val:g} L", val * 1000.0, "volume"
    return f"{val:g} ml", val, "volume"


def parse_price(value: Any) -> float | None:
    """Parse INR or numeric price strings into positive float values."""
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    if not value:
        return None
    cleaned = re.sub(r"[^\d.]", "", str(value))
    try:
        num = float(cleaned)
        return num if num > 0 else None
    except ValueError:
        return None


_SITE_SOURCE_ALIASES = {
    "bbnow": "bigbasket",
    "bb now": "bigbasket",
    "bbdaily": "bigbasket",
    "bb daily": "bigbasket",
    "big basket": "bigbasket",
    "bigbasket": "bigbasket",
    "amazon": "amazon_in",
    "amazon fresh": "amazon_in",
    "flipkart grocery": "flipkart",
    "flipkart minutes": "flipkart",
    "flipkart": "flipkart",
    "instamart": "swiggy_instamart",
    "swiggy": "swiggy_instamart",
    "swiggy instamart": "swiggy_instamart",
    "dmart": "dmart_ready",
    "d mart": "dmart_ready",
    "dmart ready": "dmart_ready",
    "tatacliq": "tata_cliq",
    "tata cliq": "tata_cliq",
    "tata cliq fashion": "tata_cliq",
    "tata cliq luxury": "tata_cliq",
    "nykaa fashion": "nykaa",
    "nykaa man": "nykaa",
    "nykaafashion": "nykaa",
    "reliancedigital": "reliance_digital",
    "reliance digital": "reliance_digital",
    "vijaysales": "vijay_sales",
    "vijay sales": "vijay_sales",
    "countrydelight": "country_delight",
    "country delight": "country_delight",
    "zeptonow": "zepto",
    "zepto now": "zepto",
    "grofers": "blinkit",
    "firstcry india": "firstcry",
    "reliance jiomart": "jiomart",
}

_SITE_EXTRA_DOMAINS = {
    "nykaa": ("nykaafashion.com", "nykaaman.com"),
    "blinkit": ("grofers.com",),
    "bigbasket": ("bbdaily.com",),
}


def match_site(source_text: str, link: str, site_map: dict[str, MarketplaceInfo]) -> MarketplaceInfo | None:
    """Map a Google Shopping merchant name or URL onto a known ShopEasy marketplace."""
    norm_src = normalize_text(source_text)
    raw_src_lower = (source_text or "").lower()
    norm_link = link.lower()
    src_tokens = norm_src.split()

    for site in site_map.values():
        dom = site.domain.lower()
        if dom and (dom in norm_link or dom in raw_src_lower):
            return site
        for extra_dom in _SITE_EXTRA_DOMAINS.get(site.id, ()):
            if extra_dom in norm_link or extra_dom in raw_src_lower:
                return site

    for alias, target_id in _SITE_SOURCE_ALIASES.items():
        if target_id in site_map and (
            norm_src == alias or alias in src_tokens or norm_src.startswith(f"{alias} ") or f" {alias} " in f" {norm_src} "
        ):
            return site_map[target_id]

    for site in site_map.values():
        site_norm = normalize_text(site.name)
        if site_norm and norm_src and (
            site_norm == norm_src
            or site_norm in norm_src
            or (len(norm_src) >= 5 and set(norm_src.split()) == set(site_norm.split()))
        ):
            return site
    return None


def build_live_offer(
    query: ProductQuery,
    matched_site: MarketplaceInfo,
    source: str,
    title: str,
    link: str,
    price: float,
    mrp: float,
    rating: float,
    reviews: int,
    delivery_text: str,
    brand: str = "",
    notes: str = "Fetched via Live Google Shopping API",
) -> DealerOffer:
    """Build a normalized live DealerOffer shared across SerpAPI and Serper connectors."""
    deliv_low = delivery_text.lower()
    shipping = 0.0 if ("free" in deliv_low or not deliv_low) else 99.0
    is_quick_deliv = matched_site.id in ("zepto", "blinkit", "swiggy_instamart", "bigbasket") or any(
        tok in deliv_low for tok in ("1h", "hr", "min", "today", "same day", "same-day")
    )
    est_delivery_days = 0 if is_quick_deliv else 3
    inferred_brand = brand or (title.split()[0] if title.split() else "")
    raw_link = (link or "").strip()
    is_google_redirect = ("google.com/search" in raw_link.lower()) or ("google.com/url" in raw_link.lower())
    if not raw_link or is_google_redirect:
        final_url = build_store_search_url(matched_site.id, title) or (
            f"https://{matched_site.domain}" if matched_site.domain else ""
        )
        is_direct = False
    else:
        final_url = raw_link
        is_direct = "/search" not in raw_link and "/s?" not in raw_link and "/ps/" not in raw_link
    pack_label, pack_grams, unit_type = _parse_pack_metadata_from_title(title)
    return DealerOffer(
        id=f"live_{uuid.uuid4().hex[:10]}",
        product_key=normalize_text(query.name).replace(" ", "_"),
        product_title=title,
        brand=inferred_brand.strip(),
        site_id=matched_site.id,
        site_name=matched_site.name,
        dealer_name=source or matched_site.name,
        fulfillment_tier="verified_seller",
        fulfillment_badge="Live Merchant",
        mrp=mrp if mrp >= price else price,
        listed_price=price,
        shipping_fee=shipping,
        bank_discount=0.0,
        currency="INR",
        product_rating=min(5.0, max(0.0, rating)),
        product_review_count=max(0, reviews),
        dealer_rating=4.3 if rating >= 4.0 else 4.0,
        dealer_review_count=max(20, reviews // 4),
        delivery_days=est_delivery_days,
        return_days=7,
        warranty_months=12,
        in_stock=True,
        cod_available=True,
        product_url=final_url,
        is_direct_product_url=is_direct,
        source_mode="live_api",
        price_source_label="Live Store Quote",
        notes=delivery_text or notes,
        pack_weight_label=pack_label,
        pack_weight_grams=pack_grams,
        unit_measure_type=unit_type,
    )


class SerpApiShoppingProvider(MarketplaceProvider):
    """Queries live merchant offers via SerpAPI Google Shopping when an API key is configured."""

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key.strip()

    async def search(
        self,
        query: ProductQuery,
        selected_sites: list[str],
        site_map: dict[str, MarketplaceInfo],
    ) -> ProviderResult:
        if not self.api_key:
            return ProviderResult(matched_title=query.name, offers=[], warnings=[], source_name="live_api")

        search_q = f"{query.name} {query.variant}".strip()
        params = {
            "engine": "google_shopping",
            "q": search_q,
            "gl": "in",
            "hl": "en",
            "num": 30,
            "api_key": self.api_key,
        }

        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.get("https://serpapi.com/search.json", params=params)
                resp.raise_for_status()
                payload = resp.json()
        except httpx.HTTPError as exc:
            err_detail = str(exc).strip() or type(exc).__name__
            return ProviderResult(
                matched_title=query.name,
                offers=[],
                warnings=[f"Live store lookup is temporarily unavailable for '{query.name}' ({err_detail})."],
                source_name="live_api",
            )

        selected_set = set(selected_sites)
        results = payload.get("shopping_results", [])
        offers: list[DealerOffer] = []

        for item in results:
            source = str(item.get("source", "")).strip()
            link = str(item.get("product_link") or item.get("link") or "").strip()
            matched_site = match_site(source, link, site_map)
            if matched_site is None or matched_site.id not in selected_set:
                continue

            price = parse_price(item.get("extracted_price") or item.get("price"))
            if price is None:
                continue

            old_price = parse_price(item.get("extracted_old_price") or item.get("old_price"))
            offers.append(
                build_live_offer(
                    query=query,
                    matched_site=matched_site,
                    source=source,
                    title=str(item.get("title") or query.name),
                    link=link,
                    price=price,
                    mrp=old_price or price,
                    rating=float(item.get("rating") or 0.0),
                    reviews=int(item.get("reviews") or 0),
                    delivery_text=str(item.get("delivery", "")),
                    brand=str(item.get("brand") or ""),
                    notes="Fetched via Google Shopping API",
                )
            )

        warnings: list[str] = []
        if not offers and results:
            warnings.append(
                f"Live API returned {len(results)} listings for '{query.name}', "
                "but none matched your currently selected stores."
            )

        return ProviderResult(
            matched_title=query.name,
            offers=offers,
            warnings=warnings,
            source_name="live_api",
        )
