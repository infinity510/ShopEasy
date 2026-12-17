"""Optional live Google Shopping / multi-merchant connector powered by SerpAPI."""

from __future__ import annotations

import re
import uuid
from typing import Any

import httpx

from app.connectors.base import MarketplaceProvider, ProviderResult
from app.engine.matcher import normalize_text
from app.models import DealerOffer, MarketplaceInfo, ProductQuery


def _parse_price(value: Any) -> float | None:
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


def _match_site(source_text: str, link: str, site_map: dict[str, MarketplaceInfo]) -> MarketplaceInfo | None:
    norm_src = normalize_text(source_text)
    norm_link = link.lower()
    for site in site_map.values():
        if site.domain.lower() in norm_link:
            return site
        if normalize_text(site.name) in norm_src or norm_src in normalize_text(site.name):
            return site
    return None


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
            return ProviderResult(
                matched_title=query.name,
                offers=[],
                warnings=[f"Live Shopping API request failed for '{query.name}': {exc}"],
                source_name="live_api",
            )

        selected_set = set(selected_sites)
        results = payload.get("shopping_results", [])
        offers: list[DealerOffer] = []

        for item in results:
            source = str(item.get("source", "")).strip()
            link = str(item.get("product_link") or item.get("link") or "").strip()
            matched_site = _match_site(source, link, site_map)
            if matched_site is None or matched_site.id not in selected_set:
                continue

            price = _parse_price(item.get("extracted_price") or item.get("price"))
            if price is None:
                continue

            old_price = _parse_price(item.get("extracted_old_price") or item.get("old_price"))
            mrp = old_price if (old_price and old_price >= price) else price

            rating = float(item.get("rating") or 0.0)
            reviews = int(item.get("reviews") or 0)
            delivery_text = str(item.get("delivery", "")).lower()
            shipping = 0.0 if ("free" in delivery_text or not delivery_text) else 99.0

            title = str(item.get("title") or query.name)
            inferred_brand = str(item.get("brand") or (title.split()[0] if title.split() else "")).strip()
            offers.append(
                DealerOffer(
                    id=f"live_{uuid.uuid4().hex[:10]}",
                    product_key=normalize_text(query.name).replace(" ", "_"),
                    product_title=title,
                    brand=inferred_brand,
                    site_id=matched_site.id,
                    site_name=matched_site.name,
                    dealer_name=source or matched_site.name,
                    fulfillment_tier="verified_seller",
                    fulfillment_badge="Live Merchant",
                    mrp=mrp,
                    listed_price=price,
                    shipping_fee=shipping,
                    bank_discount=0.0,
                    currency="INR",
                    product_rating=min(5.0, max(0.0, rating)),
                    product_review_count=max(0, reviews),
                    dealer_rating=4.3 if rating >= 4.0 else 4.0,
                    dealer_review_count=max(20, reviews // 4),
                    delivery_days=3,
                    return_days=7,
                    warranty_months=12,
                    in_stock=True,
                    cod_available=True,
                    product_url=link,
                    source_mode="live_api",
                    notes=str(item.get("delivery") or "Fetched via Google Shopping API"),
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
