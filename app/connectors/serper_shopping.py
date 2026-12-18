"""Optional live Google Shopping India connector powered by Serper.dev (2,500 free queries, no card)."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from app.connectors.base import MarketplaceProvider, ProviderResult
from app.connectors.demo_catalog import build_store_search_url
from app.connectors.serpapi_shopping import (
    _SITE_EXTRA_DOMAINS,
    build_live_offer,
    looks_out_of_stock,
    match_site,
    parse_price,
)
from app.engine.location import evaluate_site_category_compatibility
from app.engine.matcher import match_score, normalize_text
from app.models import DealerOffer, MarketplaceInfo, ProductQuery

_SERPER_SHOPPING_URL = "https://google.serper.dev/shopping"
_SERPER_SEARCH_URL = "https://google.serper.dev/search"
_WEB_FALLBACK_PRIORITY = (
    "blinkit",
    "zepto",
    "bigbasket",
    "swiggy_instamart",
    "dmart_ready",
    "jiomart",
    "flipkart",
    "amazon_in",
    "croma",
    "reliance_digital",
    "myntra",
    "ajio",
    "nykaa",
    "tata_cliq",
    "firstcry",
)
_SITE_SEARCH_SCOPE = {
    "blinkit": "site:blinkit.com/prn",
    "zepto": "(site:zepto.com/pn OR site:zeptonow.com/pn)",
    "bigbasket": "site:bigbasket.com/pd",
    "swiggy_instamart": "site:swiggy.com/instamart",
    "dmart_ready": "site:dmart.in/product",
    "jiomart": "site:jiomart.com/p",
    "vijay_sales": "site:vijaysales.com/p",
    "purplle": "site:purplle.com/product",
    "snapdeal": "site:snapdeal.com/product",
}
_BLOCKED_WEB_PATH_TOKENS = (
    "/dc/",
    "/cn/",
    "/pc/",
    "/city/",
    "/restaurants/",
    "/collection",
    "/search",
    "/s?",
    "/ps/",
)
_PRODUCT_URL_MARKERS = (
    "/prn/",
    "/pn/",
    "/pd/",
    "/instamart/p/",
    "/instamart/item/",
    "/product/",
    "/p/",
    "/dp/",
    "/gp/product/",
    "/buy",
    "/p-",
)
_MAX_WEB_FALLBACK_STORES = 6


def _collect_serper_offers(
    results: list[dict[str, Any]],
    query: ProductQuery,
    selected_set: set[str],
    site_map: dict[str, MarketplaceInfo],
    category_group: str = "",
) -> tuple[list[DealerOffer], list[str]]:
    from app.agent_search import classify_product_category

    offers: list[DealerOffer] = []
    suggested_sites: list[str] = []
    seen_dedup: set[tuple[str, str, float]] = set()

    for item in results:
        source = str(item.get("source") or "").strip()
        link = str(item.get("link") or "").strip()
        matched_site = match_site(source, link, site_map)
        if matched_site is None:
            continue

        price = parse_price(item.get("price"))
        if price is None:
            continue

        title = str(item.get("title") or query.name).strip()
        if looks_out_of_stock(title, item.get("delivery"), item.get("snippet"), item.get("tag")):
            continue
        if match_score(query.name, title) < 0.35:
            continue
        if category_group.startswith("groceries") and classify_product_category(title)["category_group"].startswith("electronics"):
            continue

        if matched_site.id not in selected_set:
            if matched_site.id not in suggested_sites:
                suggested_sites.append(matched_site.id)
            continue

        dedup_key = (matched_site.id, normalize_text(title), float(price))
        if dedup_key in seen_dedup:
            continue
        seen_dedup.add(dedup_key)

        old_price = parse_price(item.get("originalPrice") or item.get("old_price"))
        offers.append(
            build_live_offer(
                query=query,
                matched_site=matched_site,
                source=source,
                title=title,
                link=link,
                price=price,
                mrp=old_price or price,
                rating=float(item.get("rating") or 0.0),
                reviews=int(item.get("ratingCount") or 0),
                delivery_text=str(item.get("delivery", "")),
                notes="Fetched via Serper Google Shopping India",
                image_url=str(item.get("imageUrl") or item.get("thumbnail") or "").strip(),
            )
        )
    return offers, suggested_sites


def _clean_product_link(url: str) -> str:
    """Strip ephemeral Google referral params like srsltid while preserving canonical product links."""
    try:
        parsed = urlparse(url)
        if not parsed.query:
            return url
        kept = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k.lower() != "srsltid"]
        return urlunparse(parsed._replace(query=urlencode(kept)))
    except Exception:
        return url


_ALLOWED_BETWEEN_WEIGHT_AND_PRICE = {
    "inr",
    "rs",
    "mrp",
    "price",
    "at",
    "for",
    "only",
    "just",
    "now",
    "online",
    "buy",
    "off",
    "save",
    "min",
    "mins",
    "delivery",
    "pack",
    "pouch",
    "jar",
    "carton",
    "bottle",
    "tin",
    "box",
    "tub",
    "net",
    "qty",
    "quantity",
    "weight",
    "wt",
    "approx",
    "unit",
    "units",
    "vegetarian",
    "veg",
    "regular",
    "economy",
    "classic",
    "fine",
    "medium",
    "grain",
    "gold",
    "super",
    "fresh",
    "premium",
    "long",
    "original",
}


def _extract_web_price_and_mrp(
    text: str,
    preferred_weight: str = "",
    query_name: str = "",
) -> tuple[Optional[float], Optional[float], str]:
    """Extract (selling_price, mrp, pack_weight_label) from an indexed store snippet."""
    if not text:
        return None, None, ""

    # Drop repeated glued SSR artifacts like '₹12400₹12400' or '₹414₹490' glued related-carousel prices
    cleaned = re.sub(r"((?:₹|Rs\.?)\s*\d+(?:,\d+)*(?:\.\d+)?)\1+", "", text, flags=re.IGNORECASE)
    # Remove per-unit rates like '(₹ 77.40 / 1 kg)' or '(₹72/1kg)', percentage labels like '24% OFF',
    # and rupee-off/save/cashback amounts (never stripping 'OFF ₹68' where ₹68 is the selling price after '% OFF')
    cleaned_no_rates = re.sub(
        r"(?:₹|Rs\.?)\s*\d+(?:,\d+)*(?:\.\d+)?\s*/\s*\d*\s*(?:kg|g|gm|gms|ml|l|ltr|pcs?|units?|pack)\b",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned_no_rates = re.sub(r"\b\d+(?:\.\d+)?\s*%\s*off\b", " ", cleaned_no_rates, flags=re.IGNORECASE)
    cleaned_no_rates = re.sub(
        r"\b(?:save|saving|discount|cashback)\s*(?:up\s*to\s*)?(?:₹|Rs\.?)\s*\d+(?:,\d+)*(?:\.\d+)?|"
        r"(?:₹|Rs\.?)\s*\d+(?:,\d+)*(?:\.\d+)?\s*(?:off|OFF|discount|cashback)\b",
        " ",
        cleaned_no_rates,
        flags=re.IGNORECASE,
    )

    q_words = set(normalize_text(query_name).split()) if query_name else set()
    allowed_words = _ALLOWED_BETWEEN_WEIGHT_AND_PRICE | q_words

    def _is_clean_bridge(bridge_text: str) -> bool:
        low = bridge_text.lower()
        if "out of stock" in low or "currently unavailable" in low or "combo" in low:
            return False
        words = [w for w in normalize_text(bridge_text).split() if not w.isdigit()]
        # Reject unrelated product titles appearing between weight and price (e.g. '500 g. Desi Tomato ... ₹21')
        foreign = [w for w in words if w not in allowed_words]
        return len(foreign) == 0

    def _scan_segment(seg: str, check_bridge: bool = False) -> tuple[Optional[float], Optional[float]]:
        mrp_val: Optional[float] = None
        price_val: Optional[float] = None
        mrp_m = re.search(r"\bMRP[:\s]*(?:₹|Rs\.?)\s*(\d+(?:,\d+)*(?:\.\d+)?)", seg, flags=re.IGNORECASE)
        if mrp_m:
            mrp_val = parse_price(mrp_m.group(1))
        for m in re.finditer(
            r"(?:(MRP|Price|Buy(?:\s+at)?|at|for)[:\s]*)?(?:₹|Rs\.?)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
            seg,
            flags=re.IGNORECASE,
        ):
            prefix = (m.group(1) or "").strip().lower()
            val = parse_price(m.group(2))
            if val is None or val < 5.0:
                continue
            if prefix == "mrp":
                mrp_val = mrp_val or val
                continue
            if check_bridge and not _is_clean_bridge(seg[: m.start()]):
                return None, None
            price_val = val
            break
        if price_val is not None and mrp_val is not None and price_val > mrp_val > 0:
            return mrp_val, price_val
        return price_val, mrp_val

    def _format_w(num_s: str, unit_s: str) -> str:
        u = unit_s.lower()
        if u in ("g", "gm", "gms"):
            return f"{float(num_s):g} g"
        if u in ("l", "lt", "ltr"):
            return f"{float(num_s):g} L"
        if u == "ml":
            return f"{float(num_s):g} ml"
        return f"{float(num_s):g} kg"

    pref_w = normalize_text(preferred_weight)
    if pref_w:
        m_w = re.match(r"^(\d+(?:\.\d+)?)\s*(kg|g|ml|l)$", pref_w)
        if m_w:
            num, unit = m_w.group(1), m_w.group(2)
            for wm in re.finditer(
                rf"(?<!x\s)(?<!×\s)(?<!\d\s)\b{re.escape(num)}\s*{re.escape(unit)}\b(?!\s*(?:x|×)\s*\d)",
                cleaned_no_rates,
                flags=re.IGNORECASE,
            ):
                snippet_slice = cleaned_no_rates[wm.end() : wm.end() + 45]
                p, m = _scan_segment(snippet_slice, check_bridge=True)
                if p is not None:
                    return p, m, _format_w(num, unit)

    # Check any standalone pack-weight + price pair (e.g. '5 kg. ₹520. MRP ₹745.')
    for wm in re.finditer(
        r"(?<!x\s)(?<!×\s)(?<!\d\s)\b(\d+(?:\.\d+)?)\s*(kg|g|gm|gms|ml|l|lt|ltr)\b(?!\s*(?:x|×)\s*\d)",
        cleaned_no_rates,
        flags=re.IGNORECASE,
    ):
        snippet_slice = cleaned_no_rates[wm.end() : wm.end() + 45]
        p, m = _scan_segment(snippet_slice, check_bridge=True)
        if p is not None:
            return p, m, _format_w(wm.group(1), wm.group(2))

    # Avoid falling back to a full snippet when an unrelated product price could appear after a missing desired weight
    lead_seg = cleaned_no_rates.split(";")[0][:140]
    if "out of stock" in lead_seg.lower() or "combo" in lead_seg.lower():
        return None, None, ""
    p, m = _scan_segment(lead_seg)
    return p, m, ""


def _collect_serper_web_offer(
    organic_results: list[dict[str, Any]],
    query: ProductQuery,
    target_site: MarketplaceInfo,
    category_group: str = "",
) -> Optional[DealerOffer]:
    from app.agent_search import classify_product_category

    pref_weight = str((query.preferences or {}).get("weight") or "").strip()
    best_direct_url = ""
    best_candidate: Optional[tuple[float, DealerOffer]] = None

    target_domains = [target_site.domain.lower(), *_SITE_EXTRA_DOMAINS.get(target_site.id, ())]

    for item in organic_results:
        raw_link = str(item.get("link") or "").strip()
        raw_low = raw_link.lower()
        if any(bad in raw_low for bad in _BLOCKED_WEB_PATH_TOKENS):
            continue
        link_host = (urlparse(raw_link).hostname or "").lower().removeprefix("www.")
        is_store_url = any(
            link_host == d.removeprefix("www.") or link_host.endswith(f".{d.removeprefix('www.')}")
            for d in target_domains
        )
        is_product_url = is_store_url and any(m in raw_low for m in _PRODUCT_URL_MARKERS)
        clean_link = _clean_product_link(raw_link) if is_product_url else ""
        if clean_link and not best_direct_url:
            best_direct_url = clean_link
        # Skip non-product landing URLs on the store domain (keep only verified product pages or google goto refs)
        if is_store_url and not clean_link:
            continue

        title = re.sub(
            r"\s*[-|:]\s*(?:Buy|Price|Online).*$",
            "",
            str(item.get("title") or "").strip(),
            flags=re.IGNORECASE,
        ).strip()
        title = re.sub(r"\.\.\.$", "", title).strip() or query.name
        if "dish restaurants" in title.lower() or title.lower().startswith("order ") and " in " in title.lower():
            continue
        if match_score(query.name, title) < 0.35:
            # Also allow snippet title confirmation when Google shortened title with '...'
            snippet = str(item.get("snippet") or "")
            if match_score(query.name, snippet[:120]) < 0.35:
                continue
        if category_group.startswith("groceries") and classify_product_category(title)["category_group"].startswith("electronics"):
            continue
        # Reject multipacks like '(1 kg x 2)' or '(5 kg x 2)' when user is looking for a single pack
        if re.search(r"\b\d+(?:\.\d+)?\s*(?:kg|g|gm|ml|l)\s*(?:x|×)\s*\d+|\b\d+\s*(?:x|×)\s*\d+(?:\.\d+)?\s*(?:kg|g|gm|ml|l)\b", title, flags=re.IGNORECASE):
            continue

        combined_text = f"{item.get('title', '')} {item.get('snippet', '')}"
        if looks_out_of_stock(combined_text):
            continue
        if "combo" in combined_text.lower() and "combo" not in query.name.lower():
            continue
        price, mrp, detected_weight = _extract_web_price_and_mrp(
            combined_text,
            preferred_weight=pref_weight,
            query_name=query.name,
        )
        if price is None:
            continue
        if pref_weight and pref_weight.lower() != "any":
            norm_pw = normalize_text(pref_weight)
            # Only look in cleaned text (without '₹ 77.40 / 1 kg' unit-rate parens!) when checking weight_in_text
            cleaned_weight_text = re.sub(
                r"(?:₹|Rs\.?)\s*\d+(?:,\d+)*(?:\.\d+)?\s*/\s*\d*\s*(?:kg|g|gm|gms|ml|l|ltr)\b",
                " ",
                f"{combined_text} {raw_link}",
                flags=re.IGNORECASE,
            )
            weight_in_text = bool(
                re.search(rf"\b{re.escape(norm_pw)}\b", normalize_text(cleaned_weight_text))
            )
            if detected_weight and normalize_text(detected_weight) != norm_pw:
                continue
            if not detected_weight and not weight_in_text:
                continue

        final_url = (
            clean_link
            or best_direct_url
            or build_store_search_url(target_site.id, title)
            or f"https://{target_site.domain}"
        )
        is_direct = bool(clean_link or best_direct_url)
        display_title = title
        weight_tag = detected_weight or pref_weight
        if weight_tag and normalize_text(weight_tag) not in normalize_text(display_title):
            if detected_weight or re.search(rf"\b{re.escape(normalize_text(weight_tag))}\b", normalize_text(combined_text)):
                display_title = f"{title} ({weight_tag})"

        offer = build_live_offer(
            query=query,
            matched_site=target_site,
            source=target_site.name,
            title=display_title,
            link=final_url,
            price=price,
            mrp=mrp or price,
            rating=float(item.get("rating") or 0.0),
            reviews=int(item.get("ratingCount") or 0),
            delivery_text="",
            notes="Indexed from Google Store Search (live crawl; verify exact PIN price at checkout)",
        )
        offer = offer.model_copy(
            update={
                "product_url": final_url,
                "is_direct_product_url": is_direct,
                "price_source_label": "Store Index Quote",
                "fulfillment_badge": "Indexed Store",
                "delivery_days": 0 if target_site.id in ("blinkit", "zepto", "swiggy_instamart", "bigbasket") else 2,
            }
        )
        weight_bonus = (
            0.25
            if (pref_weight and detected_weight and normalize_text(detected_weight) == normalize_text(pref_weight))
            else 0.0
        )
        rel = match_score(query.name, display_title) + (0.2 if is_direct else 0.0) + weight_bonus
        if best_candidate is None or rel > best_candidate[0]:
            best_candidate = (rel, offer)

    if best_candidate is None:
        return None
    offer = best_candidate[1]
    if not offer.is_direct_product_url and best_direct_url:
        offer = offer.model_copy(update={"product_url": best_direct_url, "is_direct_product_url": True})
    return offer


class SerperShoppingProvider(MarketplaceProvider):
    """Queries live Indian Google Shopping + store index offers via Serper.dev when SERPER_API_KEY is set."""

    def __init__(self, api_key: str, http_client: Optional[httpx.AsyncClient] = None) -> None:
        self.api_key = api_key.strip()
        self.http_client = http_client

    async def _fetch_shopping(self, client: httpx.AsyncClient, search_q: str, num: int = 30) -> list[dict[str, Any]]:
        last_exc: Exception | None = None
        for _ in range(2):
            try:
                resp = await client.post(
                    _SERPER_SHOPPING_URL,
                    headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
                    json={"q": search_q, "gl": "in", "hl": "en", "num": num},
                )
                resp.raise_for_status()
                return list(resp.json().get("shopping", []))
            except httpx.TimeoutException as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc

    async def _fetch_web_store_results(
        self, client: httpx.AsyncClient, site_scope: str, search_q: str
    ) -> list[dict[str, Any]]:
        scoped_prefix = site_scope if site_scope.startswith(("site:", "(site:")) else f"site:{site_scope}"
        try:
            resp = await client.post(
                _SERPER_SEARCH_URL,
                headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
                json={"q": f"{scoped_prefix} {search_q}", "gl": "in", "hl": "en"},
            )
            resp.raise_for_status()
            return list(resp.json().get("organic", []))
        except httpx.HTTPError:
            return []

    async def search(
        self,
        query: ProductQuery,
        selected_sites: list[str],
        site_map: dict[str, MarketplaceInfo],
        search_phrase: str = "",
        num: int = 30,
    ) -> ProviderResult:
        if not self.api_key:
            return ProviderResult(matched_title=query.name, offers=[], warnings=[], source_name="live_api")

        search_q = (search_phrase or f"{query.name} {query.variant}").strip()
        selected_set = set(selected_sites)
        category_group = (query.category_group or "").strip()

        owns_client = self.http_client is None
        client = self.http_client or httpx.AsyncClient(timeout=12.0)
        try:
            results = await self._fetch_shopping(client, search_q, num=num)
            offers, suggested_sites = _collect_serper_offers(
                results, query, selected_set, site_map, category_group=category_group
            )
            # If appending pack weight/variant (e.g. 'apple 500 g') matched <2 stores, also fetch broader product name
            # so available weights across all selected stores remain visible.
            matched_offer_sites = {o.site_id for o in offers}
            if (
                not search_phrase
                and len(matched_offer_sites) < 2
                and query.name.strip().lower() != search_q.lower()
            ):
                broad_results = await self._fetch_shopping(client, query.name.strip())
                broad_offers, broad_suggested = _collect_serper_offers(
                    broad_results, query, selected_set, site_map, category_group=category_group
                )
                seen_existing = {
                    (
                        o.site_id,
                        normalize_text(o.product_title),
                        float(o.listed_price),
                        (o.product_url or o.dealer_name or "").strip().lower(),
                    )
                    for o in offers
                }
                for bo in broad_offers:
                    dk = (
                        bo.site_id,
                        normalize_text(bo.product_title),
                        float(bo.listed_price),
                        (bo.product_url or bo.dealer_name or "").strip().lower(),
                    )
                    if dk not in seen_existing:
                        seen_existing.add(dk)
                        offers.append(bo)
                for sid in broad_suggested:
                    if sid not in suggested_sites:
                        suggested_sites.append(sid)
                results = results or broad_results

            # Enrich key selected stores missing from Google Shopping OR lacking a direct product URL
            # (e.g. Blinkit /prn/, Zepto /pn/, BigBasket /pd/, DMart /product/) via Google Store Index.
            matched_offer_sites = {o.site_id for o in offers}
            direct_offer_sites = {o.site_id for o in offers if o.is_direct_product_url}
            missing_priority: list[MarketplaceInfo] = []
            for sid in _WEB_FALLBACK_PRIORITY:
                if sid not in selected_set or sid in direct_offer_sites:
                    continue
                site_obj = site_map.get(sid)
                if not site_obj or not site_obj.domain:
                    continue
                cat_ok, _ = evaluate_site_category_compatibility(
                    site_obj.supported_categories,
                    [category_group or "general"],
                    is_custom=site_obj.is_custom,
                )
                if cat_ok:
                    missing_priority.append(site_obj)
                if len(missing_priority) >= _MAX_WEB_FALLBACK_STORES:
                    break

            if missing_priority:
                pref_w = str((query.preferences or {}).get("weight") or "").strip()
                base_web_q = (search_phrase or query.name).strip()
                if pref_w and pref_w.lower() != "any" and pref_w.lower() not in base_web_q.lower():
                    web_query = f"{base_web_q} {pref_w}".strip()
                else:
                    web_query = base_web_q
                web_lists = await asyncio.gather(
                    *(
                        self._fetch_web_store_results(
                            client, _SITE_SEARCH_SCOPE.get(s.id, s.domain), web_query
                        )
                        for s in missing_priority
                    )
                )
                for s_obj, org_rows in zip(missing_priority, web_lists):
                    web_offer = _collect_serper_web_offer(
                        org_rows, query, s_obj, category_group=category_group
                    )
                    if web_offer is None:
                        continue
                    if s_obj.id not in matched_offer_sites:
                        offers.append(web_offer)
                    elif web_offer.is_direct_product_url:
                        # Upgrade opaque Google Shopping redirect link on matching offer to the direct product page
                        for idx, existing in enumerate(offers):
                            if (
                                existing.site_id == s_obj.id
                                and not existing.is_direct_product_url
                                and match_score(existing.product_title, web_offer.product_title) >= 0.35
                            ):
                                offers[idx] = existing.model_copy(
                                    update={
                                        "product_url": web_offer.product_url,
                                        "is_direct_product_url": True,
                                    }
                                )
                                break
        except httpx.HTTPError as exc:
            err_detail = str(exc).strip() or type(exc).__name__
            return ProviderResult(
                matched_title=query.name,
                offers=[],
                warnings=[f"Live store lookup is temporarily unavailable for '{query.name}' ({err_detail})."],
                source_name="live_api",
            )
        finally:
            if owns_client:
                await client.aclose()

        warnings: list[str] = []
        if not offers and results and not suggested_sites:
            warnings.append(
                f"Serper returned {len(results)} live listings for '{query.name}', "
                "but none matched your currently selected stores."
            )

        return ProviderResult(
            matched_title=query.name,
            offers=offers,
            suggested_sites=suggested_sites,
            warnings=warnings,
            source_name="live_api",
        )
