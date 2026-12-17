"""Unit tests for Bayesian review smoothing, landed cost math, filtering, and ranking."""

from __future__ import annotations

from app.config import DEFAULT_SITES
from app.engine.scorer import (
    compute_bayesian_rating,
    compute_cost_score,
    compute_effective_unit_cost,
    score_product_offers,
)
from app.models import (
    ComparisonFilters,
    DealerOffer,
    MarketplaceInfo,
    ProductQuery,
    ScoringWeights,
)


def _site_map() -> dict[str, MarketplaceInfo]:
    return {s["id"]: MarketplaceInfo(**s) for s in DEFAULT_SITES}


def _make_offer(
    offer_id: str,
    site_id: str = "flipkart",
    site_name: str = "Flipkart",
    dealer_name: str = "RetailNet",
    listed_price: float = 50000.0,
    shipping_fee: float = 0.0,
    bank_discount: float = 0.0,
    product_rating: float = 4.5,
    product_review_count: int = 1000,
    dealer_rating: float = 4.6,
    dealer_review_count: int = 500,
    fulfillment_tier: str = "platform_assured",
    delivery_days: int = 2,
    return_days: int = 7,
    in_stock: bool = True,
) -> DealerOffer:
    return DealerOffer(
        id=offer_id,
        product_key="test_phone",
        product_title="Test Phone 5G",
        site_id=site_id,
        site_name=site_name,
        dealer_name=dealer_name,
        fulfillment_tier=fulfillment_tier,  # type: ignore[arg-type]
        fulfillment_badge="Assured",
        mrp=60000.0,
        listed_price=listed_price,
        shipping_fee=shipping_fee,
        bank_discount=bank_discount,
        product_rating=product_rating,
        product_review_count=product_review_count,
        dealer_rating=dealer_rating,
        dealer_review_count=dealer_review_count,
        delivery_days=delivery_days,
        return_days=return_days,
        in_stock=in_stock,
        source_mode="demo",
    )


def test_effective_unit_cost_applies_shipping_and_optional_bank_discount() -> None:
    offer = _make_offer("o1", listed_price=20000, shipping_fee=150, bank_discount=1500)
    assert compute_effective_unit_cost(offer, apply_bank_discount=True) == 18650.0
    assert compute_effective_unit_cost(offer, apply_bank_discount=False) == 20150.0


def test_bayesian_rating_prevents_low_sample_5_star_from_beating_proven_listing() -> None:
    two_review_five_star = compute_bayesian_rating(5.0, 2, prior=3.8, min_reviews=50)
    proven_four_six = compute_bayesian_rating(4.6, 5000, prior=3.8, min_reviews=50)
    assert proven_four_six > two_review_five_star


def test_cost_score_does_not_crush_tiny_price_differences() -> None:
    score_min = compute_cost_score(10000.0, 10000.0, 10200.0)
    score_close = compute_cost_score(10200.0, 10000.0, 10200.0)
    assert score_min == 100.0
    assert score_close > 90.0


def test_priority_weights_flip_winner_appropriately() -> None:
    query = ProductQuery(name="Test Phone", quantity=2)
    cheap_risky = _make_offer(
        "cheap",
        site_id="meesho",
        site_name="Meesho",
        dealer_name="DiscountMart",
        listed_price=18000,
        product_rating=3.9,
        product_review_count=40,
        dealer_rating=3.7,
        dealer_review_count=20,
        fulfillment_tier="third_party",
        delivery_days=6,
        return_days=3,
    )
    trusted_premium = _make_offer(
        "trusted",
        site_id="amazon_in",
        site_name="Amazon.in",
        dealer_name="Appario Retail",
        listed_price=24500,
        product_rating=4.7,
        product_review_count=4200,
        dealer_rating=4.8,
        dealer_review_count=3500,
        fulfillment_tier="platform_assured",
        delivery_days=1,
        return_days=10,
    )

    budget_res = score_product_offers(
        query,
        "Test Phone",
        [cheap_risky, trusted_premium],
        ["meesho", "amazon_in"],
        _site_map(),
        ScoringWeights(cost_weight=0.85, review_weight=0.15),
        ComparisonFilters(),
    )
    assert budget_res.best_overall is not None
    assert budget_res.best_overall.offer.id == "cheap"
    assert budget_res.best_overall.effective_total_cost == 36000.0

    trust_res = score_product_offers(
        query,
        "Test Phone",
        [cheap_risky, trusted_premium],
        ["meesho", "amazon_in"],
        _site_map(),
        ScoringWeights(cost_weight=0.15, review_weight=0.85),
        ComparisonFilters(),
    )
    assert trust_res.best_overall is not None
    assert trust_res.best_overall.offer.id == "trusted"


def test_out_of_stock_and_rating_filters_exclude_ineligible_offers() -> None:
    query = ProductQuery(name="Test Phone")
    oos = _make_offer("oos", listed_price=10000, in_stock=False)
    low_rated = _make_offer("low", listed_price=12000, product_rating=3.4)
    valid = _make_offer("ok", listed_price=15000, product_rating=4.4)

    comp = score_product_offers(
        query,
        "Test Phone",
        [oos, low_rated, valid],
        ["flipkart", "amazon_in"],
        _site_map(),
        ScoringWeights(),
        ComparisonFilters(in_stock_only=True, min_product_rating=4.0),
    )
    assert comp.eligible_offers == 1
    assert comp.best_overall is not None
    assert comp.best_overall.offer.id == "ok"
    assert [o.filtered_out for o in comp.offers] == [False, True, True]
