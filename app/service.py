"""Core orchestration service tying connectors, scoring, basket optimization, and DB history together."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

import httpx

from app.agent_search import (
    _fallback_ai_decision,
    classify_product_category,
    clean_design_search_phrase,
    extract_inline_budget,
    generate_product_ai_decision,
    resolve_query_typo_with_llm_agent,
    verify_and_disambiguate_query_with_ai,
)
from app.connectors.browser_engine import (
    ChromiumEngine,
    get_browser_engine,
    is_waf_gated_domain,
)
from app.connectors.demo_catalog import (
    DemoCatalogProvider,
    _compact_quick_commerce_query,
    build_store_search_url,
    catalog_match_confidence,
)
from app.connectors.manual_store import ManualOfferProvider
from app.connectors.serpapi_shopping import SerpApiShoppingProvider, infer_design_tags
from app.connectors.serper_shopping import SerperShoppingProvider
from app.db import Database
from app.engine.location import (
    evaluate_site_category_compatibility,
    evaluate_site_serviceability,
    resolve_location,
)
from app.engine.matcher import match_score, normalize_text, split_core_and_unit_tokens
from app.engine.optimizer import optimize_basket
from app.engine.scorer import score_product_offers
from app.models import (
    BrowserStoreStatus,
    CompareRequest,
    ComparisonFilters,
    ComparisonResponse,
    DealerOffer,
    DeliveryLocation,
    DirectStoreLink,
    IntentChoice,
    ProductComparison,
    ScoringWeights,
    VerifyLiveOfferRequest,
    VisualDesignOption,
    VisualDesignSearchRequest,
)


def _build_browser_store_statuses(
    valid_sites: list[str],
    site_map: dict[str, Any],
    offers: list[DealerOffer],
    resolved_loc: Any,
    query_group: str,
    query_phrase: str,
    blocked_sites: set[str] | None = None,
) -> list[BrowserStoreStatus]:
    blocked_set = set(blocked_sites or ())
    statuses: list[BrowserStoreStatus] = []
    for sid in valid_sites:
        site_obj = site_map.get(sid)
        if not site_obj:
            continue
        can_ship, _ = evaluate_site_serviceability(sid, resolved_loc)
        cat_ok, _ = evaluate_site_category_compatibility(
            site_obj.supported_categories,
            [query_group],
            is_custom=site_obj.is_custom,
        )
        if not can_ship or not cat_ok:
            continue

        site_offers = [o for o in offers if o.site_id == sid]
        specs_count = max((len(o.key_specs or []) for o in site_offers), default=0)
        has_disc = any(o.bank_discount > 0 or o.mrp > o.listed_price for o in site_offers)
        has_ship_ver = any(getattr(o, "shipping_fee_verified", True) for o in site_offers)
        direct_url = next((o.product_url for o in site_offers if o.product_url), "") or build_store_search_url(
            sid, query_phrase, query_group
        )

        is_pdp_verified = any(
            o.source_mode == "live_api"
            and o.price_source_label == "Live Store Page"
            and "Live DOM verified" in (o.notes or "")
            for o in site_offers
        )
        has_live_page = any(o.price_source_label == "Live Store Page" for o in site_offers)
        has_live_feed = any(o.source_mode == "live_api" for o in site_offers)
        is_waf = is_waf_gated_domain(site_obj.domain) or sid in blocked_set

        if is_pdp_verified:
            status = "live_pdp_verified"
            parts = ["Live price"]
            if specs_count:
                parts.append(f"{specs_count} specs")
            if any(o.bank_discount > 0 for o in site_offers):
                parts.append("bank offers")
            note = f"Virtual browser loaded product page ({', '.join(parts)})"
        elif has_live_page:
            status = "live_search"
            note = "Virtual browser loaded live store search results"
        elif has_live_feed:
            status = "live_feed"
            note = (
                "Google Shopping live quote (store protects direct bot browsing — use link to verify PIN checkout)"
                if is_waf
                else "Live store quote from Google Shopping feed"
            )
        elif is_waf:
            status = "blocked"
            note = f"{site_obj.name} protects direct automated browsing — click Open to check PIN price"
        elif site_offers:
            status = "fallback"
            note = "Reference catalog estimate (click Search Link to view live price)"
        else:
            status = "skipped"
            note = "No matching item returned in this query"

        statuses.append(
            BrowserStoreStatus(
                site_id=sid,
                site_name=site_obj.name,
                status=status,
                offers_found=len(site_offers),
                specs_count=specs_count,
                has_discount_info=has_disc,
                has_verified_shipping=has_ship_ver,
                note=note,
                url=direct_url,
            )
        )
    return statuses


_DESIGN_STOPWORDS = frozenset({
    "women", "womens", "woman", "men", "mens", "man", "girl", "girls", "boy", "boys",
    "kids", "for", "with", "and", "the", "in", "on", "of", "by", "to", "a", "an",
    "new", "latest", "stylish", "fashion", "trending", "comfortable", "soft", "premium",
    "combo", "pack", "set", "piece", "pieces", "free", "size", "sizes", "pocket", "pockets",
    "delivery", "bestseller", "wear", "1", "2", "only",
})


def _canonical_image_key(image_url: str) -> str:
    """Normalize store/CDN image URLs so identical product photos across sellers deduplicate cleanly."""
    raw = (image_url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        host = parsed.netloc.lower()
        path = parsed.path.lower()
        if "gstatic.com" in host:
            qs = parse_qs(parsed.query)
            tbn = (qs.get("q") or [""])[0]
            return f"gstatic:{tbn}" if tbn else f"{host}{path}"
        if "media-amazon.com" in host:
            stem = re.sub(r"\._[^/.]+(?=\.[a-z0-9]+$)", "", path.rsplit("/", 1)[-1])
            return f"amazon-img:{stem}"
        if "flixcart.com" in host:
            norm_p = re.sub(r"^/image/\d+/\d+/", "/", path)
            return f"fk-img:{norm_p}"
        norm_p = re.sub(r"/(?:w|h|c|q|dpr)_\d+(?:,(?:w|h|c|q|dpr)_\d+)*/", "/", path)
        return f"{host}{norm_p}"
    except Exception:
        return raw.split("?", 1)[0].lower()


def _design_similarity_tokens(title: str, base_query: str) -> set[str]:
    """Return meaningful design/brand/color tokens excluding stopwords and base category words."""
    base_tokens = set(normalize_text(base_query).split())
    title_tokens = set(normalize_text(title).split())
    return {t for t in title_tokens if len(t) >= 2 and t not in _DESIGN_STOPWORDS and t not in base_tokens}


def _style_expansion_queries(base_name: str, query_group: str) -> list[str]:
    """Generate complementary style search phrases to pull all diverse silhouettes/patterns across stores."""
    clean_base = re.sub(r"\s+", " ", (base_name or "").strip())
    if not clean_base:
        return []
    low = clean_base.lower()
    if query_group == "apparel_bottom":
        if "skirt" in low:
            return [
                f"{clean_base} pleated floral printed denim",
                f"{clean_base} a-line wrap tiered ethnic",
            ]
        return [
            f"{clean_base} slim regular cargo relaxed",
            f"{clean_base} washed distressed black blue",
        ]
    if query_group == "apparel_top":
        if any(k in low for k in ("kurta", "kurti", "saree", "lehenga", "suit", "ethnic", "dress", "gown")):
            return [
                f"{clean_base} floral embroidered printed cotton",
                f"{clean_base} anarkali ethnic festive silk",
            ]
        return [
            f"{clean_base} striped checked printed floral",
            f"{clean_base} oversized graphic polo embroidered",
        ]
    if query_group == "footwear":
        return [
            f"{clean_base} sneakers running casual",
            f"{clean_base} loafers formal slip-on",
        ]
    return []


def _extract_color_label(title: str, color_options: list[str] | None = None) -> str:
    low_t = f" {(title or '').lower()} "
    for col in (
        "black", "white", "navy", "blue", "olive", "grey", "beige", "maroon",
        "green", "red", "pink", "yellow", "purple", "lavender", "brown",
        "tan", "peach", "teal", "burgundy", "cream", "multicolor",
    ):
        if f" {col} " in low_t:
            return col.title()
    if color_options:
        return str(color_options[0]).strip().title()
    return ""


def _diversify_unique_designs(
    candidates: list[VisualDesignOption],
    limit: int,
) -> list[VisualDesignOption]:
    """Order unique designs round-robin across distinct styles, stores, brands, and colors."""
    if len(candidates) <= 2:
        return candidates[:limit]

    buckets: dict[str, list[VisualDesignOption]] = {}
    for item in candidates:
        primary_tag = item.design_tags[0] if item.design_tags else "Classic"
        buckets.setdefault(primary_tag, []).append(item)

    result: list[VisualDesignOption] = []
    used_ids: set[str] = set()
    bucket_keys = list(buckets.keys())
    recent_sites: list[str] = []
    seen_brands_round: set[str] = set()

    while len(result) < limit:
        added_this_round = False
        seen_brands_round.clear()
        for key in bucket_keys:
            queue = buckets[key]
            chosen_idx = -1
            # Prefer an unused item from a store not seen in the last 2 picks & distinct brand
            for idx, cand in enumerate(queue):
                if cand.id in used_ids:
                    continue
                b_low = (cand.brand or "").strip().lower()
                if cand.site_id not in recent_sites[-2:] and (not b_low or b_low not in seen_brands_round):
                    chosen_idx = idx
                    break
            if chosen_idx < 0:
                for idx, cand in enumerate(queue):
                    if cand.id in used_ids:
                        continue
                    if cand.site_id not in recent_sites[-1:]:
                        chosen_idx = idx
                        break
            if chosen_idx < 0:
                for idx, cand in enumerate(queue):
                    if cand.id not in used_ids:
                        chosen_idx = idx
                        break
            if chosen_idx >= 0:
                picked = queue[chosen_idx]
                used_ids.add(picked.id)
                result.append(picked)
                recent_sites.append(picked.site_id)
                if picked.brand:
                    seen_brands_round.add(picked.brand.strip().lower())
                added_this_round = True
                if len(result) >= limit:
                    break
        if not added_this_round:
            break
    return result


class ComparisonService:
    """Executes multi-site, multi-dealer product comparisons and live rescoring."""

    def __init__(
        self,
        db: Database,
        llm_http_client: Optional[httpx.AsyncClient] = None,
        shopping_http_client: Optional[httpx.AsyncClient] = None,
        browser_engine: Optional[ChromiumEngine] = None,
    ) -> None:
        self.db = db
        self.llm_http_client = llm_http_client
        self.shopping_http_client = shopping_http_client
        self.browser_engine = browser_engine
        self.demo_provider = DemoCatalogProvider()

    async def compare(self, req: CompareRequest, user_id: str = "guest") -> ComparisonResponse:
        site_map = self.db.get_site_map(user_id=user_id)
        valid_sites = [s for s in req.selected_sites if s in site_map]
        if not valid_sites:
            valid_sites = list(site_map.keys())

        manual_provider = ManualOfferProvider(self.db, user_id=user_id)
        serpapi_key = self.db.get_serpapi_key()
        serper_key = self.db.get_serper_key()
        serpapi_provider = SerpApiShoppingProvider(serpapi_key) if serpapi_key else None
        serper_provider = (
            SerperShoppingProvider(serper_key, http_client=self.shopping_http_client)
            if serper_key
            else None
        )

        sources_used: set[str] = set()
        global_warnings: list[str] = []
        comparisons: list[ProductComparison] = []
        resolved_loc = resolve_location(req.location)

        async def _evaluate_query(query):
            parsed_budget, clean_name = extract_inline_budget(query.name)
            effective_query = query
            if parsed_budget and query.max_budget is None:
                effective_query = query.model_copy(update={"name": clean_name, "max_budget": parsed_budget})
            query_group = (
                (effective_query.category_group or "").strip()
                or classify_product_category(effective_query.name)["category_group"]
            )

            def _is_suggested_site_ok(site_id: str) -> bool:
                can_ship, _ = evaluate_site_serviceability(site_id, resolved_loc)
                if not can_ship:
                    return False
                site_obj = site_map.get(site_id)
                if not site_obj:
                    return False
                cat_ok, _ = evaluate_site_category_compatibility(
                    site_obj.supported_categories,
                    [query_group],
                    is_custom=site_obj.is_custom,
                )
                return cat_ok
            browser_eng = self.browser_engine or get_browser_engine()
            use_dynamic_browser = bool(
                req.filters.include_live_api and req.filters.use_browser_engine and browser_eng.available
            )
            dynamic_store_ids = ("amazon_in", "flipkart", "dmart_ready", "purplle", "snapdeal")
            eligible_dynamic_sites = [
                site_map[sid]
                for sid in dynamic_store_ids
                if sid in valid_sites and sid in site_map and _is_suggested_site_ok(sid)
            ]
            q_core_init, _ = split_core_and_unit_tokens(effective_query.name)
            defer_dynamic_until_intent = bool(
                len(q_core_init) == 1
                and not effective_query.resolved_intent
                and not effective_query.category_group
                and query_group == "general"
            )

            tasks = []
            if req.filters.include_manual:
                tasks.append(manual_provider.search(effective_query, valid_sites, site_map))
            if serpapi_provider and req.filters.include_live_api:
                tasks.append(serpapi_provider.search(effective_query, valid_sites, site_map))
            if serper_provider and req.filters.include_live_api:
                tasks.append(serper_provider.search(effective_query, valid_sites, site_map))
            if req.filters.include_demo:
                tasks.append(self.demo_provider.search(effective_query, valid_sites, site_map))

            browser_init_coros = []
            if use_dynamic_browser and eligible_dynamic_sites and not defer_dynamic_until_intent:
                browser_init_coros = [
                    browser_eng.search_store(
                        effective_query.model_copy(update={"category_group": query_group}),
                        s_obj,
                    )
                    for s_obj in eligible_dynamic_sites
                ]

            gather_all = await asyncio.gather(
                asyncio.gather(*tasks) if tasks else asyncio.sleep(0, result=[]),
                asyncio.gather(*browser_init_coros) if browser_init_coros else asyncio.sleep(0, result=[]),
            )
            results = gather_all[0]
            browser_search_outputs = gather_all[1]

            seen_ids: set[str] = set()
            merged_offers: list[DealerOffer] = []
            suggested_sites: list[str] = []
            matched_title = effective_query.name
            demo_warnings: list[str] = []
            other_warnings: list[str] = []
            dynamic_sites_fetched: set[str] = set()

            for b_offers, b_warns in browser_search_outputs:
                if b_offers:
                    sources_used.add("live_api")
                    sources_used.add("browser_engine")
                    for bo in b_offers:
                        dynamic_sites_fetched.add(bo.site_id)
                        if bo.id not in seen_ids:
                            seen_ids.add(bo.id)
                            merged_offers.append(bo)
                other_warnings.extend(b_warns)

            for res in results:
                if res.offers:
                    sources_used.add(res.source_name)
                if res.source_name == "demo" and (res.offers or res.suggested_sites):
                    matched_title = res.matched_title or matched_title
                for sid in res.suggested_sites:
                    if sid not in suggested_sites and _is_suggested_site_ok(sid):
                        suggested_sites.append(sid)
                for offer in res.offers:
                    if offer.id not in seen_ids:
                        seen_ids.add(offer.id)
                        merged_offers.append(offer)
                if res.source_name == "demo":
                    demo_warnings.extend(res.warnings)
                else:
                    other_warnings.extend(res.warnings)

            # If live Shopping API missed on generic keyword (e.g. 'besan') while catalog found a concrete product,
            # retry live lookup with the compact catalog product title (e.g. 'Tata Sampann Besan') to get real live quotes.
            live_provider = serper_provider or serpapi_provider
            has_live_offers = any(o.source_mode == "live_api" for o in merged_offers)
            if (
                live_provider
                and req.filters.include_live_api
                and not has_live_offers
                and matched_title
            ):
                compact_live_q = _compact_quick_commerce_query(matched_title)
                if (
                    compact_live_q
                    and compact_live_q.lower() != effective_query.name.strip().lower()
                    and not matched_title.endswith("similar products)")
                ):
                    live_retry = await live_provider.search(
                        effective_query.model_copy(update={"name": compact_live_q, "variant": ""}),
                        valid_sites,
                        site_map,
                    )
                    if live_retry.offers:
                        sources_used.add("live_api")
                        for offer in live_retry.offers:
                            if offer.id not in seen_ids:
                                seen_ids.add(offer.id)
                                merged_offers.append(offer)
                    for sid in live_retry.suggested_sites:
                        if sid not in suggested_sites and _is_suggested_site_ok(sid):
                            suggested_sites.append(sid)

            # Prefer real Live Store Quotes over static catalog estimates when both cover the same store
            live_site_ids = {o.site_id for o in merged_offers if o.source_mode == "live_api"}
            if live_site_ids:
                merged_offers = [
                    o for o in merged_offers
                    if o.source_mode != "demo" or o.site_id not in live_site_ids
                ]

            # AI relevance guard & disambiguation for single-word / brand-ambiguous / low-confidence matches
            best_conf, _ = catalog_match_confidence(effective_query.name)
            q_core, _ = split_core_and_unit_tokens(effective_query.name)
            demo_offers = [o for o in merged_offers if o.source_mode == "demo"]
            matched_only_via_brand = bool(
                demo_offers
                and q_core
                and all(
                    o.brand
                    and q_core.issubset(set(normalize_text(o.brand).split()))
                    for o in demo_offers
                )
            )
            intent_choices: list[IntentChoice] = []
            needs_ai_relevance_check = bool(
                demo_offers
                and not effective_query.resolved_intent
                and not effective_query.category_group
                and (
                    best_conf < 0.85
                    or (len(q_core) == 1 and matched_only_via_brand and not effective_query.preferences)
                )
            )
            if needs_ai_relevance_check:
                unique_candidates: list[dict[str, str]] = []
                seen_keys: set[str] = set()
                for o in demo_offers:
                    if o.product_key not in seen_keys:
                        seen_keys.add(o.product_key)
                        unique_candidates.append(
                            {"key": o.product_key, "title": o.product_title, "brand": o.brand, "site": o.site_name}
                        )
                ai_judge = await verify_and_disambiguate_query_with_ai(
                    self.db,
                    effective_query.name,
                    query_group,
                    effective_query.resolved_intent,
                    unique_candidates,
                    http_client=self.llm_http_client,
                )
                if ai_judge:
                    allowed_keys = set(ai_judge.get("matching_keys") or [])
                    if ai_judge.get("intended_category_group") and ai_judge["intended_category_group"] != "general":
                        query_group = ai_judge["intended_category_group"]
                    intent_choices = [IntentChoice(**opt) for opt in ai_judge.get("intent_options", [])]
                    if allowed_keys != seen_keys:
                        merged_offers = [
                            o for o in merged_offers
                            if o.source_mode != "demo" or o.product_key in allowed_keys
                        ]
                        if query_group.startswith("groceries"):
                            merged_offers = [
                                o for o in merged_offers
                                if not classify_product_category(o.product_title)["category_group"].startswith("electronics")
                            ]
                        suggested_sites = [s for s in suggested_sites if _is_suggested_site_ok(s)] if merged_offers else []
                        if not merged_offers:
                            matched_title = ai_judge.get("resolved_intent") or effective_query.name
                    if ai_judge.get("resolved_intent") and not effective_query.resolved_intent:
                        effective_query = effective_query.model_copy(
                            update={"resolved_intent": ai_judge["resolved_intent"]}
                        )
                    if ai_judge.get("note"):
                        other_warnings.append(ai_judge["note"])

            # If live lookup missed on an ambiguous or terse query (e.g. 'apple' -> 'fresh apple fruit'),
            # retry live lookup with the resolved intent phrase while preserving category filters.
            has_live_offers = any(o.source_mode == "live_api" for o in merged_offers)
            intent_q = (effective_query.resolved_intent or "").strip()
            if (
                live_provider
                and req.filters.include_live_api
                and not has_live_offers
                and intent_q
                and "_" not in intent_q
                and intent_q.lower() != effective_query.name.strip().lower()
            ):
                live_intent_query = effective_query.model_copy(update={"category_group": query_group})
                if isinstance(live_provider, SerperShoppingProvider):
                    intent_retry = await live_provider.search(
                        live_intent_query,
                        valid_sites,
                        site_map,
                        search_phrase=intent_q,
                    )
                else:
                    intent_retry = await live_provider.search(
                        live_intent_query.model_copy(update={"name": intent_q, "variant": ""}),
                        valid_sites,
                        site_map,
                    )
                if intent_retry.offers:
                    sources_used.add("live_api")
                    for offer in intent_retry.offers:
                        if offer.id not in seen_ids:
                            seen_ids.add(offer.id)
                            merged_offers.append(offer)
                    live_site_ids = {o.site_id for o in merged_offers if o.source_mode == "live_api"}
                    merged_offers = [
                        o for o in merged_offers
                        if o.source_mode != "demo" or o.site_id not in live_site_ids
                    ]
                    if merged_offers and matched_title == effective_query.name:
                        matched_title = intent_q
                for sid in intent_retry.suggested_sites:
                    if sid not in suggested_sites and _is_suggested_site_ok(sid):
                        suggested_sites.append(sid)

            if (
                use_dynamic_browser
                and eligible_dynamic_sites
                and not dynamic_sites_fetched
                and defer_dynamic_until_intent
            ):
                resolved_q = effective_query.model_copy(
                    update={"category_group": query_group, "resolved_intent": intent_q or effective_query.name}
                )
                deferred_outs = await asyncio.gather(
                    *(browser_eng.search_store(resolved_q, s_obj) for s_obj in eligible_dynamic_sites)
                )
                for b_offers, b_warns in deferred_outs:
                    if b_offers:
                        sources_used.add("live_api")
                        sources_used.add("browser_engine")
                        for bo in b_offers:
                            dynamic_sites_fetched.add(bo.site_id)
                            if bo.id not in seen_ids:
                                seen_ids.add(bo.id)
                                merged_offers.append(bo)
                    other_warnings.extend(b_warns)

            # Verify direct product URLs on live store product pages (flipkart /p/, dmart /product/,
            # purplle /product/, snapdeal /product/, vijaysales /p/, blinkit /prn/, etc.) to pull
            # latest prices, bank/coupon discounts, verified shipping fees, and product specifications.
            blocked_browser_sites: set[str] = set()
            for warn_txt in other_warnings:
                low_w = warn_txt.lower()
                if "blocked automated lookup" in low_w:
                    for sid, s_obj in site_map.items():
                        if s_obj.name.lower() in low_w:
                            blocked_browser_sites.add(sid)

            if use_dynamic_browser:
                to_verify: list[DealerOffer] = []
                seen_pdp_sites: set[str] = set()
                pdp_candidates = [
                    o
                    for o in merged_offers
                    if o.source_mode == "live_api"
                    and o.is_direct_product_url
                    and not is_waf_gated_domain(o.product_url)
                    and not (o.site_id == "amazon_in" and o.price_source_label == "Live Store Page")
                    and "Live DOM verified" not in (o.notes or "")
                ]
                pdp_candidates.sort(
                    key=lambda o: (
                        0 if o.price_source_label == "Live Store Page" else 1,
                        -match_score(effective_query.name, o.product_title),
                        o.listed_price,
                    )
                )
                for o in pdp_candidates:
                    if o.site_id not in seen_pdp_sites:
                        seen_pdp_sites.add(o.site_id)
                        to_verify.append(o)
                        if len(to_verify) >= 7:
                            break
                if to_verify:
                    verified_pairs = await asyncio.gather(
                        *(browser_eng.verify_offer(o, site_map.get(o.site_id)) for o in to_verify)
                    )
                    verified_by_id: dict[str, DealerOffer] = {}
                    verified_oos_sites: set[str] = set()
                    for orig_o, (new_o, meta) in zip(to_verify, verified_pairs):
                        if meta.get("status") == "ok":
                            sources_used.add("browser_engine")
                            verified_by_id[orig_o.id] = new_o
                            if not new_o.in_stock:
                                verified_oos_sites.add(orig_o.site_id)
                        elif meta.get("status") == "blocked":
                            blocked_browser_sites.add(orig_o.site_id)
                    if verified_by_id:
                        merged_offers = [verified_by_id.get(o.id, o) for o in merged_offers]
                    if req.filters.in_stock_only and verified_oos_sites:
                        in_stock_live_sites = {
                            o.site_id for o in merged_offers if o.source_mode == "live_api" and o.in_stock
                        }
                        drop_oos_fallback = verified_oos_sites - in_stock_live_sites
                        if drop_oos_fallback:
                            merged_offers = [
                                o for o in merged_offers
                                if not (o.site_id in drop_oos_fallback and o.source_mode == "demo")
                            ]

            # Freshness hierarchy per store:
            # Live Store Page (dynamic DOM) > Google Shopping / Store Index > Static Catalog Estimates
            dom_live_sites = {
                o.site_id
                for o in merged_offers
                if o.price_source_label == "Live Store Page" and o.in_stock
            }
            if dom_live_sites:
                merged_offers = [
                    o
                    for o in merged_offers
                    if o.source_mode == "manual"
                    or o.site_id not in dom_live_sites
                    or o.price_source_label == "Live Store Page"
                ]
            live_all_sites = {o.site_id for o in merged_offers if o.source_mode == "live_api"}
            if live_all_sites:
                merged_offers = [
                    o
                    for o in merged_offers
                    if o.source_mode != "demo" or o.site_id not in live_all_sites
                ]

            if (
                req.filters.include_demo
                and not merged_offers
                and best_conf < 0.60
            ):
                corrected = await resolve_query_typo_with_llm_agent(
                    self.db, effective_query.name, http_client=self.llm_http_client
                )
                if corrected and corrected.strip().lower() != effective_query.name.strip().lower():
                    corr_group = classify_product_category(corrected)["category_group"]
                    same_domain = (
                        query_group == "general"
                        or corr_group == "general"
                        or corr_group.split("_")[0] == query_group.split("_")[0]
                    )
                    if same_domain:
                        alt_query = effective_query.model_copy(update={"name": corrected})
                        alt_res = await self.demo_provider.search(alt_query, valid_sites, site_map)
                        if alt_res.offers or alt_res.suggested_sites:
                            sources_used.add("demo")
                            matched_title = alt_res.matched_title or corrected
                            for sid in alt_res.suggested_sites:
                                if sid not in suggested_sites and _is_suggested_site_ok(sid):
                                    suggested_sites.append(sid)
                            for offer in alt_res.offers:
                                if offer.id not in seen_ids:
                                    seen_ids.add(offer.id)
                                    merged_offers.append(offer)
                            other_warnings.append(f"AI closest match for '{query.name}' → '{corrected}'.")

            direct_links: list[DirectStoreLink] = []
            if not merged_offers:
                link_sites = [sid for sid in valid_sites if _is_suggested_site_ok(sid)]
                if not link_sites:
                    link_sites = [sid for sid in suggested_sites if _is_suggested_site_ok(sid)]
                if not link_sites:
                    link_sites = [sid for sid in site_map if _is_suggested_site_ok(sid)][:8]
                candidate_phrase = (effective_query.resolved_intent or "").strip()
                if (
                    not candidate_phrase
                    or "_" in candidate_phrase
                    or "(" in candidate_phrase
                ):
                    candidate_phrase = effective_query.name
                for sid in link_sites:
                    site_obj = site_map.get(sid)
                    if not site_obj:
                        continue
                    store_url = build_store_search_url(sid, candidate_phrase, query_group)
                    if not store_url and site_obj.domain:
                        store_url = f"https://{site_obj.domain}"
                    if store_url:
                        direct_links.append(
                            DirectStoreLink(site_id=sid, site_name=site_obj.name, url=store_url)
                        )

            def _is_redundant_no_match_warning(msg: str) -> bool:
                low = msg.lower()
                return (
                    low.startswith("live store lookup is temporarily unavailable")
                    or "but none matched your currently selected stores." in low
                    or low.startswith("no matching products found for ")
                )

            has_direct_fallback = bool(direct_links or suggested_sites)
            effective_warnings = [
                w
                for w in other_warnings
                if not ((merged_offers or has_direct_fallback) and _is_redundant_no_match_warning(w))
            ]
            for dw in demo_warnings:
                if dw.startswith("Showing closest match"):
                    effective_warnings.append(dw)
                elif not merged_offers and not (has_direct_fallback and _is_redundant_no_match_warning(dw)):
                    effective_warnings.append(dw)

            if req.filters.in_stock_only:
                merged_offers = [
                    o
                    for o in merged_offers
                    if o.in_stock and (o.stock_count is None or o.stock_count > 0)
                ]

            comp = score_product_offers(
                query=effective_query,
                matched_catalog_name=matched_title,
                offers=merged_offers,
                selected_sites=valid_sites,
                site_map=site_map,
                weights=req.weights,
                filters=req.filters,
                warnings=effective_warnings,
                location=req.location,
                suggested_sites=suggested_sites,
            )
            comp.intent_choices = intent_choices
            comp.direct_store_links = direct_links
            comp.browser_store_statuses = _build_browser_store_statuses(
                valid_sites,
                site_map,
                merged_offers,
                resolved_loc,
                query_group,
                (effective_query.resolved_intent or effective_query.name).strip(),
                blocked_browser_sites,
            )
            comp.ai_decision = await generate_product_ai_decision(
                self.db, comp, resolved_loc.label, http_client=self.llm_http_client
            )
            return comp

        comparisons = list(await asyncio.gather(*(_evaluate_query(q) for q in req.products)))

        strategies = optimize_basket(comparisons, valid_sites, site_map)
        comparison_id = f"cmp_{uuid.uuid4().hex[:10]}"
        created_at = datetime.now(timezone.utc).isoformat()
        currency = self.db.get_user_preferences(user_id).get("currency") or "INR"

        response = ComparisonResponse(
            comparison_id=comparison_id,
            created_at=created_at,
            currency=currency,
            location=req.location,
            resolved_location_label=resolved_loc.label,
            weights=req.weights,
            filters=req.filters,
            selected_sites=valid_sites,
            products=comparisons,
            basket_strategies=strategies,
            data_sources_used=sorted(sources_used),
            warnings=global_warnings,
        )

        summary = ", ".join(q.name for q in req.products[:3])
        if len(req.products) > 3:
            summary += f" (+{len(req.products) - 3} more)"
        self.db.save_comparison(comparison_id, summary, response.model_dump_json(), user_id=user_id)
        return response

    def rescore(
        self,
        comparison_id: str,
        weights: ScoringWeights,
        filters: ComparisonFilters,
        location: DeliveryLocation | None = None,
        user_id: str = "guest",
    ) -> ComparisonResponse | None:
        saved = self.db.get_comparison(comparison_id, user_id=user_id)
        if not saved:
            return None

        prev = ComparisonResponse.model_validate(saved["payload"])
        site_map = self.db.get_site_map(user_id=user_id)
        active_location = location if location is not None else prev.location
        resolved_loc = resolve_location(active_location)

        recomputed: list[ProductComparison] = []
        for prod in prev.products:
            raw_offers = [s.offer for s in prod.offers]
            comp = score_product_offers(
                query=prod.query,
                matched_catalog_name=prod.matched_catalog_name,
                offers=raw_offers,
                selected_sites=prev.selected_sites,
                site_map=site_map,
                weights=weights,
                filters=filters,
                warnings=[],
                location=active_location,
                suggested_sites=[
                    sid
                    for sid in prod.suggested_sites
                    if evaluate_site_serviceability(sid, resolved_loc)[0]
                ],
            )
            comp.browser_store_statuses = prod.browser_store_statuses
            comp.direct_store_links = prod.direct_store_links
            comp.intent_choices = prod.intent_choices
            comp.ai_decision = _fallback_ai_decision(comp, resolved_loc.label)
            recomputed.append(comp)

        strategies = optimize_basket(recomputed, prev.selected_sites, site_map)
        updated = prev.model_copy(
            update={
                "location": active_location,
                "resolved_location_label": resolved_loc.label,
                "weights": weights,
                "filters": filters,
                "products": recomputed,
                "basket_strategies": strategies,
            }
        )
        self.db.save_comparison(comparison_id, saved["summary"], updated.model_dump_json(), user_id=user_id)
        return updated

    async def verify_live_offer(
        self,
        req: VerifyLiveOfferRequest,
        user_id: str = "guest",
    ) -> dict[str, Any]:
        """Dynamically verify one offer against its live website via inner Chromium engine."""
        saved = self.db.get_comparison(req.comparison_id, user_id=user_id)
        if not saved:
            return {"status": "not_found", "message": "Comparison ID not found."}

        prev = ComparisonResponse.model_validate(saved["payload"])
        if req.product_index >= len(prev.products):
            return {"status": "not_found", "message": "Product index out of range."}

        prod = prev.products[req.product_index]
        site_map = self.db.get_site_map(user_id=user_id)
        target_scored = next((s for s in prod.offers if s.offer.id == req.offer_id), None)
        if target_scored is None:
            return {"status": "not_found", "message": "Offer ID not found in comparison."}

        engine = self.browser_engine or get_browser_engine()
        if not engine.available:
            return {
                "status": "unavailable",
                "message": "Chromium/Chrome engine is not available on this host.",
            }

        target_offer = target_scored.offer
        matched_site = site_map.get(target_offer.site_id)

        if target_offer.is_direct_product_url and target_offer.product_url:
            updated_offer, meta = await engine.verify_offer(
                target_offer, matched_site, force_refresh=req.force_refresh
            )
            if meta.get("status") != "ok":
                return meta
            replacement_offers = [
                updated_offer if s.offer.id == req.offer_id else s.offer for s in prod.offers
            ]
        elif target_offer.site_id in ("amazon_in", "flipkart", "dmart_ready", "purplle", "snapdeal") and matched_site:
            found_offers, warns = await engine.search_store(
                prod.query, matched_site, force_refresh=req.force_refresh
            )
            if not found_offers:
                return {
                    "status": "no_match" if not warns else "blocked",
                    "message": warns[0]
                    if warns
                    else f"No matching live listing returned from {matched_site.name}.",
                }
            # Replace the estimate/non-direct row with the top live DOM match
            updated_offer = found_offers[0]
            replacement_offers = [
                updated_offer if s.offer.id == req.offer_id else s.offer for s in prod.offers
            ]
            meta = {
                "status": "ok",
                "message": f"Updated live {matched_site.name} price: ₹{updated_offer.listed_price:g}",
            }
        else:
            return {
                "status": "skipped",
                "message": f"{target_offer.site_name} does not expose a direct verified page URL for live refresh. Click Open on {target_offer.site_name} to check.",
            }

        resolved_loc = resolve_location(prev.location)
        new_comp = score_product_offers(
            query=prod.query,
            matched_catalog_name=prod.matched_catalog_name,
            offers=replacement_offers,
            selected_sites=prev.selected_sites,
            site_map=site_map,
            weights=prev.weights,
            filters=prev.filters,
            warnings=prod.warnings,
            location=prev.location,
            suggested_sites=[
                sid for sid in prod.suggested_sites if evaluate_site_serviceability(sid, resolved_loc)[0]
            ],
        )
        new_comp.direct_store_links = prod.direct_store_links
        new_comp.intent_choices = prod.intent_choices
        q_group = (
            (prod.query.category_group or "").strip()
            or classify_product_category(prod.query.name)["category_group"]
        )
        prev_blocked = {
            st.site_id for st in prod.browser_store_statuses if st.status == "blocked"
        }
        new_comp.browser_store_statuses = _build_browser_store_statuses(
            prev.selected_sites,
            site_map,
            replacement_offers,
            resolved_loc,
            q_group,
            (prod.query.resolved_intent or prod.query.name).strip(),
            prev_blocked,
        )
        new_comp.ai_decision = _fallback_ai_decision(new_comp, resolved_loc.label)

        new_products = [
            new_comp if idx == req.product_index else p for idx, p in enumerate(prev.products)
        ]
        strategies = optimize_basket(new_products, prev.selected_sites, site_map)
        sources = sorted(set(prev.data_sources_used) | {"live_api", "browser_engine"})
        updated_resp = prev.model_copy(
            update={
                "products": new_products,
                "basket_strategies": strategies,
                "data_sources_used": sources,
            }
        )
        self.db.save_comparison(
            prev.comparison_id, saved["summary"], updated_resp.model_dump_json(), user_id=user_id
        )
        return {
            "status": "ok",
            "message": meta.get("message", "Live website price refreshed."),
            "updated_offer_id": updated_offer.id,
            "comparison": updated_resp.model_dump(),
        }

    async def find_visual_designs(
        self,
        req: VisualDesignSearchRequest,
        user_id: str = "guest",
    ) -> dict[str, Any]:
        """Fetch live visual product cards & images across stores so shoppers can pick a unique design first."""
        site_map = self.db.get_site_map(user_id=user_id)
        resolved_loc = resolve_location(req.location)
        query_group = (
            (req.query.category_group or "").strip()
            or classify_product_category(req.query.name)["category_group"]
        )
        valid_sites = [s for s in req.selected_sites if s in site_map]
        if not valid_sites:
            valid_sites = [
                sid
                for sid, s_obj in site_map.items()
                if evaluate_site_serviceability(sid, resolved_loc)[0]
                and evaluate_site_category_compatibility(
                    s_obj.supported_categories, [query_group], is_custom=s_obj.is_custom
                )[0]
            ]

        prefs = req.query.preferences or {}
        search_tokens = [req.query.name.strip()]
        low_base = req.query.name.strip().lower()
        for k in ("color", "design", "fit", "fabric", "occasion"):
            v = str(prefs.get(k) or "").strip()
            if v and v.lower() != "any":
                tok = v.split("/")[0].split()[0].strip()
                if tok and tok.lower() not in low_base and tok.lower() not in " ".join(search_tokens).lower():
                    search_tokens.append(tok)
        visual_phrase = " ".join(search_tokens).strip()
        effective_query = req.query.model_copy(update={"category_group": query_group})

        pref_design = str(prefs.get("design") or "").strip().lower()
        pref_color = str(prefs.get("color") or "").strip().lower()

        browser_eng = self.browser_engine or get_browser_engine()
        browser_coros = []
        stores_checked: set[str] = set()
        if browser_eng.available:
            for sid in ("amazon_in", "flipkart", "snapdeal", "purplle"):
                s_obj = site_map.get(sid)
                if not s_obj:
                    continue
                if sid in valid_sites or evaluate_site_category_compatibility(
                    s_obj.supported_categories, [query_group], is_custom=s_obj.is_custom
                )[0]:
                    stores_checked.add(s_obj.name)
                    browser_coros.append(
                        browser_eng.search_store(
                            effective_query,
                            s_obj,
                            max_offers=16,
                        )
                    )

        serper_key = self.db.get_serper_key()
        serpapi_key = self.db.get_serpapi_key()
        serper_provider = (
            SerperShoppingProvider(serper_key, http_client=self.shopping_http_client)
            if serper_key
            else None
        )
        serpapi_provider = SerpApiShoppingProvider(serpapi_key) if serpapi_key else None

        api_tasks = []
        all_compatible_sites = [
            sid
            for sid, s_obj in site_map.items()
            if evaluate_site_category_compatibility(
                s_obj.supported_categories, [query_group], is_custom=s_obj.is_custom
            )[0]
        ]
        if serper_provider:
            for sid in all_compatible_sites:
                if sid in site_map:
                    stores_checked.add(site_map[sid].name)
            api_tasks.append(
                serper_provider.search(
                    effective_query,
                    all_compatible_sites,
                    site_map,
                    search_phrase=visual_phrase,
                    num=40,
                )
            )
            # When the shopper has not pinned a single style/color yet, broaden across complementary style queries
            if (not pref_design or pref_design == "any") and (not pref_color or pref_color == "any"):
                for extra_phrase in _style_expansion_queries(req.query.name, query_group):
                    api_tasks.append(
                        serper_provider.search(
                            effective_query,
                            all_compatible_sites,
                            site_map,
                            search_phrase=extra_phrase,
                            num=30,
                        )
                    )
        elif serpapi_provider:
            for sid in all_compatible_sites:
                if sid in site_map:
                    stores_checked.add(site_map[sid].name)
            api_tasks.append(
                serpapi_provider.search(
                    effective_query.model_copy(update={"name": visual_phrase}),
                    all_compatible_sites,
                    site_map,
                )
            )

        browser_outs, api_outs = await asyncio.gather(
            asyncio.gather(*browser_coros) if browser_coros else asyncio.sleep(0, result=[]),
            asyncio.gather(*api_tasks) if api_tasks else asyncio.sleep(0, result=[]),
        )

        collected: list[DealerOffer] = []
        for b_offers, _ in browser_outs:
            for bo in b_offers:
                stores_checked.add(bo.site_name)
                if bo.in_stock and (bo.stock_count is None or bo.stock_count > 0):
                    collected.append(bo)

        for res in api_outs:
            for ao in res.offers:
                stores_checked.add(ao.site_name)
                if ao.in_stock and (ao.stock_count is None or ao.stock_count > 0):
                    collected.append(ao)

        if not collected:
            demo_res = await self.demo_provider.search(effective_query, all_compatible_sites, site_map)
            for do in demo_res.offers:
                if do.in_stock and (do.stock_count is None or do.stock_count > 0):
                    collected.append(do)

        # Rank items with real store images and higher trust/ratings first before strict unique filtering
        def _rank_design(o: DealerOffer) -> tuple[int, int, float, float]:
            has_img = 1 if o.image_url else 0
            in_sel = 1 if o.site_id in valid_sites else 0
            return (
                -has_img,
                -in_sel,
                -float(o.product_rating or 0.0),
                -match_score(visual_phrase, o.product_title),
            )

        collected.sort(key=_rank_design)
        unique_candidates: list[VisualDesignOption] = []
        seen_title_keys: set[str] = set()
        seen_image_keys: set[str] = set()
        seen_token_sets: list[tuple[str, set[str]]] = []

        for o in collected:
            clean_q = clean_design_search_phrase(o.product_title, req.query.name)
            norm_full = normalize_text(o.product_title)
            norm_clean = normalize_text(clean_q)
            if not norm_full or norm_full in seen_title_keys or (norm_clean and norm_clean in seen_title_keys):
                continue

            img_key = _canonical_image_key(o.image_url)
            if img_key and img_key in seen_image_keys:
                continue

            toks = _design_similarity_tokens(o.product_title, req.query.name)
            is_near_dup = False
            if len(toks) >= 2:
                for prev_site, prev_toks in seen_token_sets:
                    if not prev_toks:
                        continue
                    inter = len(toks & prev_toks)
                    union = len(toks | prev_toks)
                    jacc = inter / max(1, union)
                    if jacc >= 0.72:
                        is_near_dup = True
                        break
                    if o.site_id == prev_site and inter >= max(2, min(len(toks), len(prev_toks))) and abs(len(toks) - len(prev_toks)) <= 1:
                        is_near_dup = True
                        break
            if is_near_dup:
                continue

            tags = infer_design_tags(o.product_title)
            if o.fit_type and o.fit_type not in tags:
                tags.append(o.fit_type)
            if o.fabric_type and o.fabric_type not in tags:
                tags.append(o.fabric_type)
            low_t = f" {o.product_title.lower()} "
            color_hit = _extract_color_label(o.product_title, o.color_options)

            # If user explicitly picked a design/color pill, prioritize matching cards unless too few remain
            if pref_design and pref_design != "any":
                tok = pref_design.split("/")[0].split()[0].strip()
                if tok and tok not in low_t and tags and not any(tok in tg.lower() for tg in tags):
                    if len(collected) >= 8:
                        continue
            if pref_color and pref_color != "any":
                if pref_color not in low_t and (not o.color_options or not any(pref_color == c.lower() for c in o.color_options)):
                    if len(collected) >= 8:
                        continue

            seen_title_keys.add(norm_full)
            if norm_clean:
                seen_title_keys.add(norm_clean)
            if img_key:
                seen_image_keys.add(img_key)
            if toks:
                seen_token_sets.append((o.site_id, toks))

            unique_candidates.append(
                VisualDesignOption(
                    id=o.id,
                    title=o.product_title,
                    clean_query=clean_q,
                    brand=o.brand,
                    site_id=o.site_id,
                    site_name=o.site_name,
                    price=o.listed_price,
                    mrp=o.mrp,
                    image_url=o.image_url,
                    product_url=o.product_url,
                    design_tags=tags[:4],
                    fit_type=o.fit_type,
                    fabric_type=o.fabric_type,
                    color=color_hit,
                    rating=o.product_rating,
                    reviews=o.product_review_count,
                    source_label=o.price_source_label or ("Live Store" if o.source_mode == "live_api" else "Catalog"),
                )
            )

        designs = _diversify_unique_designs(unique_candidates, req.limit)

        return {
            "query": visual_phrase,
            "resolved_location_label": resolved_loc.label,
            "stores_checked": sorted(stores_checked),
            "total_unique": len(unique_candidates),
            "designs": [d.model_dump() for d in designs],
        }


def _csv_safe_cell(val: Any) -> Any:
    """Neutralize spreadsheet formula prefixes (=, +, -, @, tab, CR) on exported CSV cells."""
    if not isinstance(val, str):
        return val
    stripped = val.lstrip(" \t\r\n")
    if stripped and stripped[0] in ("=", "+", "-", "@"):
        return f"'{val}"
    if val and val[0] in ("\t", "\r"):
        return f"'{val}"
    return val


def comparison_to_csv(response: ComparisonResponse) -> str:
    """Serialize all scored dealer offers across products to a clean CSV report."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Product Query",
            "Brand",
            "Quantity",
            "Rank",
            "Badges",
            "Website",
            "Dealer / Seller",
            "Fulfillment",
            "Listed Price",
            "Shipping Fee",
            "Bank Discount",
            "Effective Unit Cost",
            "Effective Total Cost",
            "MRP",
            "Savings vs MRP",
            "Product Rating",
            "Product Reviews",
            "Dealer Rating",
            "Dealer Reviews",
            "Delivery Days",
            "Deliverable",
            "Delivery Status",
            "Return Days",
            "Warranty Months",
            "In Stock",
            "Cost Score",
            "Review & Trust Score",
            "Overall Score",
            "Source Mode",
            "Filtered Out",
            "Filter Reason",
            "Product URL",
        ]
    )

    for prod in response.products:
        for item in prod.offers:
            o = item.offer
            row = [
                prod.query.name,
                o.brand,
                prod.query.quantity,
                item.rank if not item.filtered_out else "-",
                " | ".join(item.badges),
                o.site_name,
                o.dealer_name,
                o.fulfillment_badge,
                o.listed_price,
                o.shipping_fee,
                o.bank_discount,
                item.effective_unit_cost,
                item.effective_total_cost,
                o.mrp,
                item.savings_vs_mrp,
                o.product_rating,
                o.product_review_count,
                o.dealer_rating,
                o.dealer_review_count,
                item.location_adjusted_delivery_days or o.delivery_days,
                "Yes" if item.is_deliverable else "No",
                item.delivery_status_label,
                o.return_days,
                o.warranty_months,
                "Yes" if o.in_stock else "No",
                item.cost_score,
                item.review_trust_score,
                item.total_score,
                o.source_mode,
                "Yes" if item.filtered_out else "No",
                item.filter_reason,
                o.product_url,
            ]
            writer.writerow([_csv_safe_cell(cell) for cell in row])
    return output.getvalue()
