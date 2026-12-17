"""Multi-product basket optimization: Split-Cart Optimal vs Single-Site Consolidated plans."""

from __future__ import annotations

from collections import Counter
from typing import Callable, Optional

from app.config import CURRENCY_SYMBOL
from app.models import (
    BasketPlanItem,
    BasketStrategy,
    MarketplaceInfo,
    ProductComparison,
    ScoredOffer,
)


def _summarize_plan(
    strategy_name: str,
    strategy_type: str,
    items: list[BasketPlanItem],
    missing_products: list[str],
    summary_note: str,
) -> BasketStrategy:
    total_cost = round(sum(item.scored_offer.effective_total_cost for item in items), 2)
    total_mrp = round(sum(item.scored_offer.offer.mrp * item.quantity for item in items), 2)
    total_savings = round(max(0.0, total_mrp - total_cost), 2)

    if items:
        avg_score = round(sum(item.scored_offer.total_score for item in items) / len(items), 2)
        avg_prod = round(sum(item.scored_offer.offer.product_rating for item in items) / len(items), 2)
        avg_dealer = round(sum(item.scored_offer.offer.dealer_rating for item in items) / len(items), 2)
    else:
        avg_score = 0.0
        avg_prod = 0.0
        avg_dealer = 0.0

    site_counts = Counter(item.scored_offer.offer.site_name for item in items)

    return BasketStrategy(
        strategy_name=strategy_name,
        strategy_type=strategy_type,  # type: ignore[arg-type]
        total_cost=total_cost,
        total_mrp=total_mrp,
        total_savings_vs_mrp=total_savings,
        avg_score=avg_score,
        avg_product_rating=avg_prod,
        avg_dealer_rating=avg_dealer,
        site_breakdown=dict(site_counts),
        items=items,
        missing_products=missing_products,
        summary_note=summary_note,
    )


def _pick_per_product(
    comparisons: list[ProductComparison],
    selector: Callable[[ProductComparison], Optional[ScoredOffer]],
) -> tuple[list[BasketPlanItem], list[str]]:
    items: list[BasketPlanItem] = []
    missing: list[str] = []
    for comp in comparisons:
        chosen = selector(comp)
        if chosen is None:
            missing.append(comp.query.name)
        else:
            items.append(
                BasketPlanItem(
                    product_name=comp.query.name,
                    quantity=comp.query.quantity,
                    scored_offer=chosen,
                )
            )
    return items, missing


def optimize_basket(
    comparisons: list[ProductComparison],
    selected_sites: list[str],
    site_map: dict[str, MarketplaceInfo],
) -> list[BasketStrategy]:
    """Compute Split-Cart Optimal, Best Single-Site, Lowest Cost, and Highest Trust basket plans."""
    if not comparisons:
        return []

    strategies: list[BasketStrategy] = []

    # 1. Optimal Split-Cart (best overall offer per product independently)
    split_items, split_missing = _pick_per_product(comparisons, lambda c: c.best_overall)
    split_note = (
        f"Picks the #1 Review + Cost dealer per item across {len({i.scored_offer.offer.site_name for i in split_items})} site(s)."
        if split_items
        else "No eligible offers matched your filters."
    )
    strategies.append(
        _summarize_plan(
            "Optimal Split-Cart (Recommended)",
            "split_optimal",
            split_items,
            split_missing,
            split_note,
        )
    )

    # 2. Best Single-Site Consolidated Plan
    best_site_candidate: Optional[tuple[int, float, float, str, list[BasketPlanItem], list[str]]] = None
    for site_id in selected_sites:
        site_items: list[BasketPlanItem] = []
        site_missing: list[str] = []
        for comp in comparisons:
            eligible_on_site = [
                o for o in comp.offers if not o.filtered_out and o.offer.site_id == site_id
            ]
            if eligible_on_site:
                top_offer = max(
                    eligible_on_site,
                    key=lambda s: (s.total_score, -s.effective_unit_cost),
                )
                site_items.append(
                    BasketPlanItem(
                        product_name=comp.query.name,
                        quantity=comp.query.quantity,
                        scored_offer=top_offer,
                    )
                )
            else:
                site_missing.append(comp.query.name)

        if not site_items:
            continue
        coverage = len(site_items)
        avg_sc = sum(i.scored_offer.total_score for i in site_items) / coverage
        tot_cost = sum(i.scored_offer.effective_total_cost for i in site_items)
        candidate = (coverage, avg_sc, -tot_cost, site_id, site_items, site_missing)
        if best_site_candidate is None or candidate[:3] > best_site_candidate[:3]:
            best_site_candidate = candidate

    if best_site_candidate is not None:
        _, _, _, site_id, site_items, site_missing = best_site_candidate
        site_name = site_map[site_id].name if site_id in site_map else site_id
        single_cost = sum(i.scored_offer.effective_total_cost for i in site_items)
        split_cost = strategies[0].total_cost
        diff_msg = ""
        if not site_missing and not split_missing and split_items:
            delta = single_cost - split_cost
            if delta > 0:
                diff_msg = f" Costs {CURRENCY_SYMBOL}{delta:,.0f} more than Split-Cart."
            elif delta < 0:
                diff_msg = f" Saves {CURRENCY_SYMBOL}{-delta:,.0f} vs Split-Cart!"
            else:
                diff_msg = " Same total price as Split-Cart!"
        note = (
            f"All available items checked out on {site_name}.{diff_msg}"
            if not site_missing
            else f"{site_name} covers {len(site_items)}/{len(comparisons)} items.{diff_msg}"
        )
        strategies.append(
            _summarize_plan(
                f"Best Single-Site ({site_name})",
                "single_site",
                site_items,
                site_missing,
                note,
            )
        )

    # 3. Lowest Total Cost Plan
    low_items, low_missing = _pick_per_product(comparisons, lambda c: c.lowest_cost)
    strategies.append(
        _summarize_plan(
            "Lowest Total Cost",
            "lowest_cost",
            low_items,
            low_missing,
            "Minimizes total landed spend across all dealers regardless of review margin.",
        )
    )

    # 4. Highest Review & Seller Trust Plan
    trust_items, trust_missing = _pick_per_product(comparisons, lambda c: c.highest_trusted)
    strategies.append(
        _summarize_plan(
            "Highest Reviews & Dealer Trust",
            "highest_trust",
            trust_items,
            trust_missing,
            "Maximizes product review confidence, seller rating, fulfillment tier, and return safety.",
        )
    )

    return strategies
