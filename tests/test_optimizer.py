"""Unit tests for multi-product Split-Cart vs Single-Site basket optimization."""

from __future__ import annotations

from app.config import DEFAULT_SITES
from app.engine.optimizer import optimize_basket
from app.engine.scorer import score_product_offers
from app.models import (
    ComparisonFilters,
    DealerOffer,
    MarketplaceInfo,
    ProductQuery,
    ScoringWeights,
)


def _site_map() -> dict[str, MarketplaceInfo]:
    return {s["id"]: MarketplaceInfo(**s) for s in DEFAULT_SITES}


def _offer(
    oid: str,
    product_key: str,
    site_id: str,
    site_name: str,
    dealer: str,
    price: float,
    rating: float = 4.6,
    reviews: int = 1200,
) -> DealerOffer:
    return DealerOffer(
        id=oid,
        product_key=product_key,
        product_title=product_key,
        site_id=site_id,
        site_name=site_name,
        dealer_name=dealer,
        fulfillment_tier="platform_assured",
        fulfillment_badge="Assured",
        mrp=price + 2000,
        listed_price=price,
        product_rating=rating,
        product_review_count=reviews,
        dealer_rating=rating,
        dealer_review_count=500,
        delivery_days=2,
        return_days=7,
        source_mode="demo",
    )


def test_split_cart_beats_single_site_when_each_site_leads_one_product() -> None:
    smap = _site_map()
    weights = ScoringWeights(cost_weight=0.6, review_weight=0.4)
    filters = ComparisonFilters()

    comp_a = score_product_offers(
        ProductQuery(name="Phone", quantity=1),
        "Phone",
        [
            _offer("a_fk", "phone", "flipkart", "Flipkart", "SuperComNet", 28000, 4.7, 3000),
            _offer("a_amz", "phone", "amazon_in", "Amazon.in", "Appario", 31000, 4.5, 2000),
        ],
        ["flipkart", "amazon_in"],
        smap,
        weights,
        filters,
    )
    comp_b = score_product_offers(
        ProductQuery(name="Headphones", quantity=2),
        "Headphones",
        [
            _offer("b_fk", "hp", "flipkart", "Flipkart", "RetailNet", 14000, 4.4, 800),
            _offer("b_amz", "hp", "amazon_in", "Amazon.in", "Cocoblu", 11000, 4.7, 2500),
        ],
        ["flipkart", "amazon_in"],
        smap,
        weights,
        filters,
    )

    strategies = optimize_basket([comp_a, comp_b], ["flipkart", "amazon_in"], smap)
    by_type = {s.strategy_type: s for s in strategies}

    split = by_type["split_optimal"]
    single = by_type["single_site"]

    # Split picks Flipkart for Phone (28000) + Amazon for 2x Headphones (22000) = 50000
    assert split.total_cost == 50000.0
    assert split.site_breakdown == {"Flipkart": 1, "Amazon.in": 1}
    assert single.missing_products == []
    assert split.total_cost < single.total_cost
