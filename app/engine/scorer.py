"""Transparent multi-criteria scoring engine for site and dealer offers."""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from app.config import (
    BAYESIAN_DEALER_MIN_REVIEWS,
    BAYESIAN_DEALER_PRIOR,
    BAYESIAN_PRODUCT_MIN_REVIEWS,
    BAYESIAN_PRODUCT_PRIOR,
    CURRENCY_SYMBOL,
)
from app.engine.location import ResolvedLocation, evaluate_deliverability, resolve_location
from app.engine.matcher import normalize_text
from app.models import (
    ComparisonFilters,
    DealerOffer,
    DeliveryLocation,
    FulfillmentTier,
    MarketplaceInfo,
    ProductComparison,
    ProductQuery,
    ScoredOffer,
    ScoringWeights,
    SiteSummary,
)

_FULFILLMENT_SCORES: dict[FulfillmentTier, float] = {
    "brand_official": 100.0,
    "platform_assured": 92.0,
    "verified_seller": 78.0,
    "third_party": 56.0,
}


def compute_effective_unit_cost(
    offer: DealerOffer,
    apply_bank_discount: bool,
    extra_shipping_fee: float = 0.0,
    waive_small_order_fee: bool = False,
) -> float:
    """Calculate landed unit price including shipping & remote surcharges minus optional bank discount."""
    discount = offer.bank_discount if apply_bank_discount else 0.0
    base_shipping = 0.0 if (waive_small_order_fee and offer.shipping_fee <= 49.0) else offer.shipping_fee
    return round(max(1.0, offer.listed_price + base_shipping + extra_shipping_fee - discount), 2)


def compute_bayesian_rating(rating: float, count: int, prior: float, min_reviews: int) -> float:
    """Compute Bayesian shrinkage rating so tiny sample sizes don't dominate proven ratings."""
    if rating <= 0 or count <= 0:
        # Unrated listings fall below moderately rated reviewed listings
        return round(max(2.0, prior - 1.5), 3)
    smoothed = (count * rating + min_reviews * prior) / (count + min_reviews)
    return round(smoothed, 3)


def compute_dealer_trust_score(
    offer: DealerOffer,
    bayesian_dealer_rating: float,
    adjusted_delivery_days: Optional[int] = None,
) -> float:
    """Score dealer trustworthiness across rating, fulfillment tier, return window, warranty & ETA."""
    rating_component = (bayesian_dealer_rating / 5.0) * 100.0
    tier_component = _FULFILLMENT_SCORES.get(offer.fulfillment_tier, 70.0)

    eta = offer.delivery_days if adjusted_delivery_days is None else adjusted_delivery_days
    return_pts = min(50.0, (offer.return_days / 14.0) * 50.0)
    warranty_pts = min(25.0, (offer.warranty_months / 12.0) * 25.0)
    speed_pts = max(0.0, 25.0 - max(0, eta - 1) * 3.0)
    policy_component = return_pts + warranty_pts + speed_pts

    score = 0.65 * rating_component + 0.20 * tier_component + 0.15 * policy_component
    return round(min(100.0, max(0.0, score)), 2)


def compute_cost_score(effective_cost: float, min_cost: float, max_cost: float) -> float:
    """Scale effective cost onto 0-100 without exaggerating tiny price differences."""
    if min_cost <= 0 or max_cost <= min_cost:
        return 100.0
    premium_ratio = (effective_cost - min_cost) / min_cost
    spread_ratio = (max_cost - min_cost) / min_cost
    denominator = max(0.35, spread_ratio)
    raw = 100.0 * (1.0 - min(1.0, premium_ratio / denominator))
    return round(max(0.0, min(100.0, raw)), 2)


def _is_offer_in_stock(offer: DealerOffer) -> bool:
    return offer.in_stock and (offer.stock_count is None or offer.stock_count > 0)


def _check_filter(
    offer: DealerOffer,
    filters: ComparisonFilters,
    effective_unit_cost: float,
    max_budget: Optional[float],
    is_deliverable: bool,
    delivery_status_label: str,
    adjusted_delivery_days: int,
    cod_available_at_location: bool,
) -> tuple[bool, str]:
    """Return (is_eligible, rejection_reason)."""
    if filters.deliverable_only and not is_deliverable:
        return False, delivery_status_label
    if filters.in_stock_only and not _is_offer_in_stock(offer):
        return False, "Out of stock"
    if filters.cod_only and not cod_available_at_location:
        return False, "Cash on Delivery unavailable"
    if not filters.include_demo and offer.source_mode == "demo":
        return False, "Demo catalog hidden by filter"
    if not filters.include_live_api and offer.source_mode == "live_api":
        return False, "Live API offers hidden by filter"
    if not filters.include_manual and offer.source_mode in ("manual", "url_metadata"):
        return False, "Manual offers hidden by filter"

    if filters.selected_brands:
        allowed_brands = {b.strip().lower() for b in filters.selected_brands if b.strip()}
        if allowed_brands:
            offer_brand = offer.brand.strip().lower()
            title_lower = offer.product_title.lower()
            brand_match = (
                offer_brand in allowed_brands
                if offer_brand
                else any(b in title_lower for b in allowed_brands)
            )
            if not brand_match:
                return False, f"Brand '{offer.brand or 'Other'}' excluded by brand filter"

    if filters.fulfillment_tiers and offer.fulfillment_tier not in filters.fulfillment_tiers:
        return False, f"Tier '{offer.fulfillment_badge}' excluded by fulfillment filter"
    if filters.assured_only and offer.fulfillment_tier not in ("brand_official", "platform_assured"):
        return False, "Not platform-assured or official"

    if offer.product_review_count < filters.min_product_reviews:
        return (
            False,
            f"{offer.product_review_count:,} reviews < {filters.min_product_reviews:,} min",
        )

    r_min = min(filters.min_product_rating, filters.max_product_rating)
    r_max = max(filters.min_product_rating, filters.max_product_rating)
    if offer.product_rating < r_min or offer.product_rating > r_max:
        return False, f"Product rating {offer.product_rating:.1f}★ outside {r_min:.1f}–{r_max:.1f}★"

    if offer.dealer_rating < filters.min_dealer_rating:
        return False, f"Dealer rating {offer.dealer_rating:.1f}★ < {filters.min_dealer_rating:.1f}★"

    p_min = filters.min_price
    p_max = filters.max_price
    if p_min is not None and p_max is not None and p_min > p_max:
        p_min, p_max = p_max, p_min
    if p_min is not None and p_min > 0 and effective_unit_cost < p_min:
        return False, f"Below min price ({CURRENCY_SYMBOL}{p_min:,.0f})"
    if p_max is not None and p_max > 0 and effective_unit_cost > p_max:
        return False, f"Above max price ({CURRENCY_SYMBOL}{p_max:,.0f})"

    if filters.max_delivery_days is not None and adjusted_delivery_days > filters.max_delivery_days:
        return False, f"Delivery {adjusted_delivery_days}d > {filters.max_delivery_days}d limit"
    if max_budget is not None and max_budget > 0 and effective_unit_cost > max_budget:
        return False, f"Exceeds budget ({CURRENCY_SYMBOL}{max_budget:,.0f})"
    return True, ""


def _build_why_reasons(
    scored: ScoredOffer,
    avg_cost: float,
    best_cost: float,
    fastest_days: int,
) -> list[str]:
    reasons: list[str] = []
    offer = scored.offer
    eff = scored.effective_unit_cost

    if eff <= best_cost + 0.01:
        reasons.append(f"Lowest landed unit cost at {CURRENCY_SYMBOL}{eff:,.0f}")
    elif avg_cost > eff:
        diff = avg_cost - eff
        reasons.append(f"Saves {CURRENCY_SYMBOL}{diff:,.0f} vs average offer")

    if offer.product_review_count > 0:
        reasons.append(
            f"{offer.product_rating:.1f}★ product rating across {offer.product_review_count:,} reviews "
            f"(Bayesian {scored.bayesian_product_rating:.2f}★)"
        )
    else:
        reasons.append("No verified product reviews yet")

    reasons.append(
        f"{offer.dealer_name} ({offer.dealer_rating:.1f}★ seller) · {offer.fulfillment_badge}"
    )

    eta = scored.location_adjusted_delivery_days
    eta_label = "Same-day (15–30 min)" if eta == 0 else f"{eta}-day delivery"
    policy_parts: list[str] = []
    if not scored.is_deliverable:
        policy_parts.append(scored.delivery_status_label)
    elif eta <= fastest_days:
        policy_parts.append(f"Fastest ({eta_label})")
    else:
        policy_parts.append(eta_label)
    if offer.return_days > 0:
        policy_parts.append(f"{offer.return_days}-day return")
    if offer.warranty_months > 0:
        policy_parts.append(f"{offer.warranty_months}m warranty")
    reasons.append(" · ".join(policy_parts))
    return reasons


def _compute_unit_price_label(offer: DealerOffer, eff_unit: float) -> str:
    if offer.pack_weight_grams <= 0:
        return ""
    units = offer.pack_weight_grams / 1000.0
    if units <= 0:
        return ""
    unit_cost = eff_unit / units
    suffix = "L" if offer.unit_measure_type == "volume" else "kg"
    return f"{CURRENCY_SYMBOL}{unit_cost:,.0f} / {suffix}"


def _evaluate_query_preferences(
    offer: DealerOffer,
    query: ProductQuery,
    adjusted_delivery_days: int,
) -> tuple[bool, str, float, list[str]]:
    """
    Evaluate buyer category preferences (size, fit, fabric, color, weight, quality, specs)
    against a dealer offer.
    Returns: (is_eligible, exclusion_reason, score_adjustment, preference_match_tags).
    """
    prefs = query.preferences or {}
    if not prefs:
        return True, "", 0.0, []

    bonus = 0.0
    tags: list[str] = []

    pref_size = str(prefs.get("size") or "").strip()
    if pref_size and pref_size.lower() != "any" and offer.available_sizes:
        norm_target = pref_size.lower()
        if any(s.lower() == norm_target for s in offer.available_sizes):
            tags.append(f"Size {pref_size} available")
            bonus += 5.0
        else:
            return (
                False,
                f"Size {pref_size} out of stock (available: {', '.join(offer.available_sizes[:4])})",
                -25.0,
                [],
            )

    pref_fit = str(prefs.get("fit") or "").strip()
    if pref_fit and pref_fit.lower() != "any" and offer.fit_type:
        if pref_fit.lower() in offer.fit_type.lower() or offer.fit_type.lower() in pref_fit.lower():
            tags.append(offer.fit_type)
            bonus += 7.0
        else:
            bonus -= 6.0

    pref_fabric = str(prefs.get("fabric") or "").strip()
    if pref_fabric and pref_fabric.lower() != "any" and offer.fabric_type:
        if pref_fabric.lower() in offer.fabric_type.lower() or offer.fabric_type.lower() in pref_fabric.lower():
            tags.append(offer.fabric_type)
            bonus += 5.0
        else:
            bonus -= 3.0

    pref_color = str(prefs.get("color") or "").strip()
    if pref_color and pref_color.lower() != "any" and offer.color_options:
        if any(pref_color.lower() == c.lower() for c in offer.color_options):
            tags.append(f"{pref_color} color")
            bonus += 5.0
        else:
            bonus -= 4.0

    pref_weight = str(prefs.get("weight") or "").strip()
    if pref_weight and pref_weight.lower() != "any" and offer.pack_weight_label:
        if normalize_text(pref_weight) == normalize_text(offer.pack_weight_label):
            tags.append(f"Exact {offer.pack_weight_label} pack")
            bonus += 22.0
        else:
            bonus -= 4.0

    pref_quality = str(prefs.get("quality") or "").strip().lower()
    if pref_quality == "organic":
        if offer.is_organic:
            tags.append("Certified Organic")
            bonus += 10.0
        else:
            bonus -= 6.0
    elif pref_quality == "premium" and (
        offer.fulfillment_tier == "brand_official" or "classic" in offer.product_title.lower()
    ):
        tags.append("Premium Grade")
        bonus += 4.0

    pref_delivery = str(prefs.get("delivery_pref") or "").strip().lower()
    if pref_delivery == "quick" and adjusted_delivery_days == 0:
        tags.append("Quick 10–30m delivery")
        bonus += 8.0
    elif pref_delivery == "bulk" and offer.pack_weight_grams >= 5000:
        tags.append("Bulk Value Pack")
        bonus += 5.0

    pref_spec = str(prefs.get("spec") or "").strip()
    if pref_spec and pref_spec.lower() != "any":
        haystack = f"{offer.product_title} {' '.join(offer.key_specs)}".lower()
        if pref_spec.lower() in haystack:
            tags.append(pref_spec)
            bonus += 12.0

    pref_design = str(prefs.get("design") or "").strip()
    if pref_design and pref_design.lower() != "any":
        design_hay = f"{offer.product_title} {offer.design_style} {' '.join(offer.key_specs)}".lower()
        design_toks = [t.strip() for t in re.split(r"[/·,]+", pref_design.lower()) if len(t.strip()) >= 3]
        if any(tok in design_hay for tok in design_toks):
            tags.append(pref_design)
            bonus += 10.0
        elif offer.design_style:
            bonus -= 4.0

    pref_occasion = str(prefs.get("occasion") or "").strip()
    if pref_occasion and pref_occasion.lower() != "any":
        occ_hay = f"{offer.product_title} {' '.join(offer.key_specs)}".lower()
        occ_toks = [t.strip() for t in re.split(r"[/·, ]+", pref_occasion.lower()) if len(t.strip()) >= 4]
        if any(tok in occ_hay for tok in occ_toks):
            tags.append(pref_occasion)
            bonus += 6.0

    return True, "", bonus, tags


def score_product_offers(
    query: ProductQuery,
    matched_catalog_name: str,
    offers: list[DealerOffer],
    selected_sites: list[str],
    site_map: dict[str, MarketplaceInfo],
    weights: ScoringWeights,
    filters: ComparisonFilters,
    warnings: Optional[list[str]] = None,
    location: Optional[DeliveryLocation] = None,
    suggested_sites: Optional[list[str]] = None,
) -> ProductComparison:
    """Filter, score, rank, and summarize all dealer offers for a single product query."""
    local_warnings = list(warnings or [])
    resolved_loc: ResolvedLocation = resolve_location(location)
    w_cost, w_review = weights.normalized_pair()
    prod_split = weights.product_vs_dealer_split
    dealer_split = 1.0 - prod_split

    prelim: list[tuple[DealerOffer, float, bool, str, bool, str, int, float, bool, float, list[str]]] = []
    for offer in offers:
        is_deliv, deliv_label, adj_eta, surcharge, cod_ok = evaluate_deliverability(offer, resolved_loc)
        eff_unit = compute_effective_unit_cost(
            offer,
            weights.apply_bank_discount,
            surcharge,
            waive_small_order_fee=weights.waive_small_order_fee,
        )
        eligible, reason = _check_filter(
            offer, filters, eff_unit, query.max_budget, is_deliv, deliv_label, adj_eta, cod_ok
        )
        pref_ok, pref_reason, pref_bonus, pref_tags = _evaluate_query_preferences(offer, query, adj_eta)
        if eligible and not pref_ok:
            eligible = False
            reason = pref_reason
        prelim.append(
            (offer, eff_unit, eligible, reason, is_deliv, deliv_label, adj_eta, surcharge, cod_ok, pref_bonus, pref_tags)
        )

    # Filter mismatched pack weights only when >=2 deliverable stores carry the requested weight
    # (and at least half of weighted stores); otherwise relax automatically so available weights stay visible.
    pref_weight = str((query.preferences or {}).get("weight") or "").strip()
    if pref_weight and pref_weight.lower() != "any":
        norm_target_weight = normalize_text(pref_weight)
        exact_sites = {
            offer.site_id
            for offer, _, eligible, *_ in prelim
            if eligible and offer.pack_weight_label and normalize_text(offer.pack_weight_label) == norm_target_weight
        }
        weighted_sites = {
            offer.site_id
            for offer, _, eligible, *_ in prelim
            if eligible and offer.pack_weight_label
        }
        has_broad_exact_pack = (
            len(exact_sites) >= 2 and len(exact_sites) * 2 >= len(weighted_sites)
        )
        if has_broad_exact_pack:
            updated_prelim = []
            for entry in prelim:
                offer, eff_unit, eligible, reason, *rest = entry
                if (
                    eligible
                    and offer.pack_weight_label
                    and normalize_text(offer.pack_weight_label) != norm_target_weight
                ):
                    eligible = False
                    reason = f"Pack weight {offer.pack_weight_label} (you selected {pref_weight})"
                updated_prelim.append((offer, eff_unit, eligible, reason, *rest))
            prelim = updated_prelim
        else:
            available_labels: list[str] = []
            seen_w: set[str] = set()
            for offer, _, eligible, *_ in prelim:
                if eligible and offer.pack_weight_label:
                    key = normalize_text(offer.pack_weight_label)
                    if key not in seen_w:
                        seen_w.add(key)
                        available_labels.append(offer.pack_weight_label)
            if available_labels:
                avail_str = ", ".join(available_labels[:4])
                if not exact_sites:
                    local_warnings.append(
                        f"{pref_weight} pack isn't listed across your stores — showing available pack weights ({avail_str})."
                    )
                else:
                    local_warnings.append(
                        f"Only {len(exact_sites)} store lists {pref_weight} — showing all available pack weights ({avail_str}) too."
                    )

    eligible_rows = [row for row in prelim if row[2]]
    distinct_pack_labels = {
        normalize_text(row[0].pack_weight_label)
        for row in eligible_rows
        if row[0].pack_weight_label
    }
    compare_by_unit_rate = len(distinct_pack_labels) > 1 and all(
        row[0].pack_weight_grams > 0 for row in eligible_rows
    )

    def _comparable_cost(offer: DealerOffer, eff: float) -> float:
        if compare_by_unit_rate and offer.pack_weight_grams > 0:
            return round(eff / (offer.pack_weight_grams / 1000.0), 4)
        return eff

    eligible_comp_costs = [_comparable_cost(row[0], row[1]) for row in eligible_rows]
    all_comp_costs = [_comparable_cost(row[0], row[1]) for row in prelim]

    min_cost = (
        min(eligible_comp_costs)
        if eligible_comp_costs
        else (min(all_comp_costs) if all_comp_costs else 0.0)
    )
    max_cost = (
        max(eligible_comp_costs)
        if eligible_comp_costs
        else (max(all_comp_costs) if all_comp_costs else 0.0)
    )

    # Group eligible offers by pack weight (or uniform pool) so savings never compare 1 kg vs 5 kg
    pack_costs: dict[str, list[float]] = defaultdict(list)
    for row in eligible_rows:
        pack_key = normalize_text(row[0].pack_weight_label) or "__default__"
        pack_costs[pack_key].append(row[1])
    pack_stats: dict[str, tuple[float, float, float]] = {
        pk: (min(vals), max(vals), sum(vals) / len(vals))
        for pk, vals in pack_costs.items()
    }

    all_costs = [eff for _, eff, *_ in prelim]
    fastest_days = min(
        (adj_eta for _, _, eligible, _, is_deliv, _, adj_eta, *_ in prelim if eligible and is_deliv),
        default=0,
    )

    scored_eligible: list[ScoredOffer] = []
    scored_filtered: list[ScoredOffer] = []

    for (
        offer,
        eff_unit,
        eligible,
        reason,
        is_deliv,
        deliv_label,
        adj_eta,
        surcharge,
        cod_ok,
        pref_bonus,
        pref_tags,
    ) in prelim:
        b_prod = compute_bayesian_rating(
            offer.product_rating,
            offer.product_review_count,
            BAYESIAN_PRODUCT_PRIOR,
            BAYESIAN_PRODUCT_MIN_REVIEWS,
        )
        b_dealer = compute_bayesian_rating(
            offer.dealer_rating,
            offer.dealer_review_count,
            BAYESIAN_DEALER_PRIOR,
            BAYESIAN_DEALER_MIN_REVIEWS,
        )

        prod_score = round((b_prod / 5.0) * 100.0, 2)
        dealer_score = compute_dealer_trust_score(offer, b_dealer, adj_eta)
        review_trust_score = round(prod_split * prod_score + dealer_split * dealer_score, 2)

        comp_val = _comparable_cost(offer, eff_unit)
        c_score = compute_cost_score(comp_val, min_cost, max_cost) if eligible else 0.0
        raw_total = w_cost * c_score + w_review * review_trust_score + pref_bonus
        total_score = round(min(100.0, max(0.0, raw_total)), 2) if eligible else 0.0

        pk = normalize_text(offer.pack_weight_label) or "__default__"
        pk_min, pk_max, pk_avg = pack_stats.get(pk, (eff_unit, eff_unit, eff_unit))
        savings_vs_mrp = round(max(0.0, offer.mrp - eff_unit), 2)
        savings_pct = round((savings_vs_mrp / offer.mrp) * 100.0, 1) if offer.mrp > 0 else 0.0
        savings_vs_max = round(max(0.0, pk_max - eff_unit), 2)

        if not _is_offer_in_stock(offer):
            stock_alert = "Out of stock"
        elif offer.stock_count is not None and offer.stock_count <= 5:
            stock_alert = f"Only {offer.stock_count} left"
        else:
            stock_alert = ""

        scored = ScoredOffer(
            offer=offer,
            effective_unit_cost=eff_unit,
            effective_total_cost=round(eff_unit * query.quantity, 2),
            savings_vs_mrp=savings_vs_mrp,
            savings_pct_vs_mrp=savings_pct,
            savings_vs_max_offer=savings_vs_max,
            bayesian_product_rating=b_prod,
            bayesian_dealer_rating=b_dealer,
            cost_score=c_score,
            product_review_score=prod_score,
            dealer_trust_score=dealer_score,
            review_trust_score=review_trust_score,
            total_score=total_score,
            rank=0,
            badges=[],
            why_reasons=[],
            filtered_out=not eligible,
            filter_reason=reason,
            is_deliverable=is_deliv,
            delivery_status_label=deliv_label,
            location_adjusted_delivery_days=adj_eta,
            location_shipping_surcharge=surcharge,
            cod_available_at_location=cod_ok,
            preference_matches=pref_tags,
            unit_price_label=_compute_unit_price_label(offer, eff_unit),
            stock_alert=stock_alert,
        )
        scored.why_reasons = _build_why_reasons(scored, pk_avg, pk_min, fastest_days)
        if eligible:
            scored_eligible.append(scored)
        else:
            scored_filtered.append(scored)

    # Deliverable items always outrank undeliverable ones if deliverable_only was turned off
    scored_eligible.sort(
        key=lambda s: (
            not s.is_deliverable,
            -s.total_score,
            s.effective_unit_cost,
            -s.review_trust_score,
            s.location_adjusted_delivery_days,
            s.offer.dealer_name.lower(),
        )
    )
    for idx, item in enumerate(scored_eligible, start=1):
        item.rank = idx

    deliverable_eligible = [s for s in scored_eligible if s.is_deliverable]
    winner_pool = deliverable_eligible if deliverable_eligible else scored_eligible

    best_overall: Optional[ScoredOffer] = winner_pool[0] if winner_pool else None
    lowest_cost: Optional[ScoredOffer] = (
        min(winner_pool, key=lambda s: (s.effective_unit_cost, -s.total_score))
        if winner_pool
        else None
    )
    highest_trusted: Optional[ScoredOffer] = (
        max(winner_pool, key=lambda s: (s.review_trust_score, -s.effective_unit_cost))
        if winner_pool
        else None
    )

    if best_overall:
        best_overall.badges.append("Best Overall")
    if lowest_cost:
        lowest_cost.badges.append("Lowest Cost")
    if highest_trusted:
        highest_trusted.badges.append("Top Rated & Trusted")
    for s in deliverable_eligible:
        if s.location_adjusted_delivery_days == fastest_days and len(deliverable_eligible) > 1:
            s.badges.append("Fastest Delivery")

    if offers and not scored_eligible:
        undeliverable_cnt = sum(1 for s in scored_filtered if not s.is_deliverable)
        if undeliverable_cnt == len(offers) and resolved_loc.is_specified:
            local_warnings.append(
                f"None of the {len(offers)} dealer offers for '{query.name}' deliver to {resolved_loc.label}."
            )
        else:
            local_warnings.append(
                f"All {len(offers)} dealer offers for '{query.name}' were excluded by your active filters."
            )

    # Build per-site summaries across all selected sites
    offers_by_site: dict[str, list[ScoredOffer]] = defaultdict(list)
    for s in scored_eligible + scored_filtered:
        offers_by_site[s.offer.site_id].append(s)

    site_summaries: list[SiteSummary] = []
    best_site_id = best_overall.offer.site_id if best_overall else None

    for site_id in selected_sites:
        site_info = site_map.get(site_id)
        site_name = site_info.name if site_info else site_id
        site_offers = offers_by_site.get(site_id, [])
        site_eligible = [s for s in site_offers if not s.filtered_out]
        site_in_stock = [s for s in site_offers if _is_offer_in_stock(s.offer)]
        site_deliverable = [
            s for s in site_offers if s.is_deliverable and _is_offer_in_stock(s.offer)
        ]

        if site_eligible:
            top_site_offer = site_eligible[0]
            min_site_cost = min(s.effective_unit_cost for s in site_eligible)
            max_site_cost = max(s.effective_unit_cost for s in site_eligible)
            avg_prod = round(
                sum(s.offer.product_rating for s in site_eligible) / len(site_eligible), 2
            )
            avg_deal = round(
                sum(s.offer.dealer_rating for s in site_eligible) / len(site_eligible), 2
            )
            fastest = min(s.location_adjusted_delivery_days for s in site_eligible)
            site_summaries.append(
                SiteSummary(
                    site_id=site_id,
                    site_name=site_name,
                    offer_count=len(site_offers),
                    in_stock_count=len(site_in_stock),
                    deliverable_count=len(site_deliverable),
                    min_effective_cost=min_site_cost,
                    max_effective_cost=max_site_cost,
                    best_offer_id=top_site_offer.offer.id,
                    best_dealer_name=top_site_offer.offer.dealer_name,
                    best_total_score=top_site_offer.total_score,
                    avg_product_rating=avg_prod,
                    avg_dealer_rating=avg_deal,
                    fastest_delivery_days=fastest,
                    is_best_site=(site_id == best_site_id),
                )
            )
        else:
            site_summaries.append(
                SiteSummary(
                    site_id=site_id,
                    site_name=site_name,
                    offer_count=len(site_offers),
                    in_stock_count=len(site_in_stock),
                    deliverable_count=len(site_deliverable),
                )
            )

    all_offers = scored_eligible + scored_filtered
    available_brands = sorted({o.brand.strip() for o in offers if o.brand.strip()})
    price_range = (
        {"min": min(all_costs), "max": max(all_costs)} if all_costs else {}
    )
    return ProductComparison(
        query=query,
        matched_catalog_name=matched_catalog_name,
        total_offers=len(all_offers),
        eligible_offers=len(scored_eligible),
        best_overall=best_overall,
        lowest_cost=lowest_cost,
        highest_trusted=highest_trusted,
        site_summaries=site_summaries,
        offers=all_offers,
        available_brands=available_brands,
        price_range=price_range,
        suggested_sites=list(suggested_sites or []),
        warnings=local_warnings,
    )
