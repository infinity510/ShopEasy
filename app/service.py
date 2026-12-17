"""Core orchestration service tying connectors, scoring, basket optimization, and DB history together."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.connectors.demo_catalog import DemoCatalogProvider
from app.connectors.manual_store import ManualOfferProvider
from app.connectors.serpapi_shopping import SerpApiShoppingProvider
from app.db import Database
from app.engine.location import evaluate_site_serviceability, resolve_location
from app.engine.optimizer import optimize_basket
from app.engine.scorer import score_product_offers
from app.models import (
    CompareRequest,
    ComparisonFilters,
    ComparisonResponse,
    DealerOffer,
    DeliveryLocation,
    ProductComparison,
    ScoringWeights,
)


class ComparisonService:
    """Executes multi-site, multi-dealer product comparisons and live rescoring."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.demo_provider = DemoCatalogProvider()

    async def compare(self, req: CompareRequest, user_id: str = "guest") -> ComparisonResponse:
        site_map = self.db.get_site_map(user_id=user_id)
        valid_sites = [s for s in req.selected_sites if s in site_map]
        if not valid_sites:
            valid_sites = list(site_map.keys())

        manual_provider = ManualOfferProvider(self.db, user_id=user_id)
        serpapi_key = self.db.get_serpapi_key()
        live_provider = SerpApiShoppingProvider(serpapi_key) if serpapi_key else None

        sources_used: set[str] = set()
        global_warnings: list[str] = []
        comparisons: list[ProductComparison] = []
        resolved_loc = resolve_location(req.location)

        async def _evaluate_query(query):
            tasks = []
            if req.filters.include_manual:
                tasks.append(manual_provider.search(query, valid_sites, site_map))
            if live_provider and req.filters.include_live_api:
                tasks.append(live_provider.search(query, valid_sites, site_map))
            if req.filters.include_demo:
                tasks.append(self.demo_provider.search(query, valid_sites, site_map))

            results = await asyncio.gather(*tasks) if tasks else []

            seen_ids: set[str] = set()
            merged_offers: list[DealerOffer] = []
            suggested_sites: list[str] = []
            matched_title = query.name
            demo_warnings: list[str] = []
            other_warnings: list[str] = []

            for res in results:
                if res.offers:
                    sources_used.add(res.source_name)
                if res.source_name == "demo" and (res.offers or res.suggested_sites):
                    matched_title = res.matched_title or matched_title
                for sid in res.suggested_sites:
                    if sid not in suggested_sites:
                        can_ship, _ = evaluate_site_serviceability(sid, resolved_loc)
                        if can_ship:
                            suggested_sites.append(sid)
                for offer in res.offers:
                    if offer.id not in seen_ids:
                        seen_ids.add(offer.id)
                        merged_offers.append(offer)
                if res.source_name == "demo":
                    demo_warnings.extend(res.warnings)
                else:
                    other_warnings.extend(res.warnings)

            # Avoid confusing demo-miss warnings if manual or live offers already matched
            effective_warnings = list(other_warnings)
            if not merged_offers:
                effective_warnings.extend(demo_warnings)

            return score_product_offers(
                query=query,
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
            recomputed.append(
                score_product_offers(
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
            )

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
            writer.writerow(
                [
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
            )
    return output.getvalue()
