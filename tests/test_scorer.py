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
    stock_count: int | None = None,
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
        stock_count=stock_count,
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


def test_stock_alert_only_appears_for_limited_or_out_of_stock_offers() -> None:
    query = ProductQuery(name="Test Phone")
    abundant = _make_offer("abundant", listed_price=15000, stock_count=None)
    high_stock = _make_offer("high", listed_price=15200, stock_count=25)
    limited = _make_offer("limited", listed_price=14900, stock_count=2)
    zero_stock = _make_offer("zero", listed_price=14000, stock_count=0)

    comp = score_product_offers(
        query,
        "Test Phone",
        [abundant, high_stock, limited, zero_stock],
        ["flipkart"],
        _site_map(),
        ScoringWeights(),
        ComparisonFilters(in_stock_only=True),
    )
    alerts = {item.offer.id: item.stock_alert for item in comp.offers}
    filtered = {item.offer.id: item.filtered_out for item in comp.offers}

    assert alerts["abundant"] == ""
    assert alerts["high"] == ""
    assert alerts["limited"] == "Only 2 left"
    assert alerts["zero"] == "Out of stock"
    assert filtered["limited"] is False
    assert filtered["zero"] is True


def test_pack_weight_filtering_and_per_pack_savings_prevent_cross_weight_inflation() -> None:
    one_kg_a = _make_offer("rice_1kg_a", listed_price=149, product_rating=4.5).model_copy(
        update={
            "product_key": "india_gate_1kg",
            "pack_weight_label": "1 kg",
            "pack_weight_grams": 1000.0,
            "mrp": 210.0,
        }
    )
    one_kg_b = _make_offer("rice_1kg_b", site_id="bigbasket", site_name="BigBasket", listed_price=205, product_rating=4.6).model_copy(
        update={
            "product_key": "india_gate_1kg",
            "pack_weight_label": "1 kg",
            "pack_weight_grams": 1000.0,
            "mrp": 245.0,
        }
    )
    five_kg = _make_offer("rice_5kg", site_id="amazon_in", site_name="Amazon.in", listed_price=984, product_rating=4.6).model_copy(
        update={
            "product_key": "india_gate_5kg",
            "pack_weight_label": "5 kg",
            "pack_weight_grams": 5000.0,
            "mrp": 1150.0,
        }
    )

    # Selecting "1 kg" excludes the 5 kg bag and computes savings strictly against 1 kg (205 - 149 = ₹56)
    comp_1kg = score_product_offers(
        ProductQuery(name="basmati rice", preferences={"weight": "1 kg"}),
        "Basmati Rice",
        [one_kg_a, one_kg_b, five_kg],
        ["flipkart", "bigbasket", "amazon_in"],
        _site_map(),
        ScoringWeights(),
        ComparisonFilters(),
    )
    by_id = {s.offer.id: s for s in comp_1kg.offers}
    assert by_id["rice_5kg"].filtered_out is True
    assert "5 kg" in by_id["rice_5kg"].filter_reason
    assert by_id["rice_1kg_a"].savings_vs_max_offer == 56.0

    # Even with "Any" weight selected, 1 kg savings only compare against 1 kg max (never 984 - 149 = ₹835)
    comp_any = score_product_offers(
        ProductQuery(name="basmati rice"),
        "Basmati Rice",
        [one_kg_a, one_kg_b, five_kg],
        ["flipkart", "bigbasket", "amazon_in"],
        _site_map(),
        ScoringWeights(),
        ComparisonFilters(),
    )
    any_by_id = {s.offer.id: s for s in comp_any.offers}
    assert any_by_id["rice_5kg"].filtered_out is False
    assert any_by_id["rice_1kg_a"].savings_vs_max_offer == 56.0
    assert any_by_id["rice_5kg"].savings_vs_max_offer == 0.0


def test_pack_weight_relaxes_when_unavailable_or_rare() -> None:
    o_1kg_a = DealerOffer(
        id="besan_1kg_a",
        product_key="besan_1kg",
        product_title="Tata Sampann 100% Chana Dal Fine Besan (1 kg)",
        brand="Tata Sampann",
        pack_weight_label="1 kg",
        pack_weight_grams=1000,
        site_id="flipkart",
        site_name="Flipkart",
        dealer_name="SuperComNet",
        mrp=175.0,
        listed_price=125.0,
        product_rating=4.5,
        product_review_count=5000,
        source_mode="demo",
    )
    o_1kg_b = DealerOffer(
        id="besan_1kg_b",
        product_key="besan_1kg",
        product_title="Tata Sampann 100% Chana Dal Fine Besan (1 kg)",
        brand="Tata Sampann",
        pack_weight_label="1 kg",
        pack_weight_grams=1000,
        site_id="bigbasket",
        site_name="BigBasket",
        dealer_name="BigBasket Express",
        mrp=175.0,
        listed_price=135.0,
        product_rating=4.6,
        product_review_count=4000,
        source_mode="demo",
    )
    o_5kg = DealerOffer(
        id="besan_5kg",
        product_key="besan_5kg",
        product_title="Rajdhani Besan (5 kg)",
        brand="Rajdhani",
        pack_weight_label="5 kg",
        pack_weight_grams=5000,
        site_id="amazon_in",
        site_name="Amazon.in",
        dealer_name="More Retail",
        mrp=750.0,
        listed_price=580.0,
        product_rating=4.4,
        product_review_count=1200,
        source_mode="demo",
    )

    # Case 1: Requested 500 g is unavailable -> relax automatically so 1 kg and 5 kg remain eligible
    comp_missing = score_product_offers(
        ProductQuery(name="besan", preferences={"weight": "500 g"}, variant="500 g"),
        "Besan",
        [o_1kg_a, o_1kg_b, o_5kg],
        ["flipkart", "bigbasket", "amazon_in"],
        _site_map(),
        ScoringWeights(),
        ComparisonFilters(),
    )
    assert comp_missing.eligible_offers == 3
    assert all(not s.filtered_out for s in comp_missing.offers)
    assert any("showing available pack weights" in w for w in comp_missing.warnings)

    # Case 2: Only 1 of 3 weighted stores lists 500 g -> keep all available pack weights eligible
    o_500g_only = DealerOffer(
        id="besan_500g_c",
        product_key="besan_500g",
        product_title="Tata Sampann 100% Chana Dal Fine Besan (500 g)",
        brand="Tata Sampann",
        pack_weight_label="500 g",
        pack_weight_grams=500,
        site_id="amazon_in",
        site_name="Amazon.in",
        dealer_name="More Retail",
        mrp=95.0,
        listed_price=72.0,
        product_rating=4.5,
        product_review_count=2000,
        source_mode="demo",
    )
    comp_rare = score_product_offers(
        ProductQuery(name="besan", preferences={"weight": "500 g"}, variant="500 g"),
        "Besan",
        [o_1kg_a, o_1kg_b, o_500g_only],
        ["flipkart", "bigbasket", "amazon_in"],
        _site_map(),
        ScoringWeights(),
        ComparisonFilters(),
    )
    assert comp_rare.eligible_offers == 3
    assert all(not s.filtered_out for s in comp_rare.offers)
    assert any("showing all available pack weights" in w for w in comp_rare.warnings)


def test_waive_small_order_fee_only_waives_quick_commerce_fee() -> None:
    qc_offer = _make_offer("qc1", site_id="blinkit", site_name="Blinkit", listed_price=115.0, shipping_fee=15.0)
    heavy_ship_offer = _make_offer("sh1", site_id="snapdeal", site_name="Snapdeal", listed_price=100.0, shipping_fee=99.0)

    assert compute_effective_unit_cost(qc_offer, apply_bank_discount=True, waive_small_order_fee=False) == 130.0
    assert compute_effective_unit_cost(qc_offer, apply_bank_discount=True, waive_small_order_fee=True) == 115.0
    # Shipping > ₹49 is not waived
    assert compute_effective_unit_cost(heavy_ship_offer, apply_bank_discount=True, waive_small_order_fee=True) == 199.0

    comp = score_product_offers(
        ProductQuery(name="test_phone"),
        "Test Item",
        [qc_offer, heavy_ship_offer],
        ["blinkit", "snapdeal"],
        _site_map(),
        ScoringWeights(waive_small_order_fee=True),
        ComparisonFilters(),
    )
    by_id = {s.offer.id: s for s in comp.offers}
    assert by_id["qc1"].effective_unit_cost == 115.0
    assert by_id["sh1"].effective_unit_cost == 199.0
