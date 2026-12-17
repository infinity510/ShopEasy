"""Tests for location resolution, deliverability checks, ETA adjustments, and filtering."""

from __future__ import annotations

from pathlib import Path
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.config import DEFAULT_SITES
from app.engine.location import evaluate_deliverability, resolve_location
from app.engine.scorer import score_product_offers
from app.main import create_app
from app.models import (
    ComparisonFilters,
    DealerOffer,
    DeliveryLocation,
    MarketplaceInfo,
    ProductQuery,
    ScoringWeights,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _site_map() -> dict[str, MarketplaceInfo]:
    return {s["id"]: MarketplaceInfo(**s) for s in DEFAULT_SITES}


def test_resolve_location_identifies_metro_tier2_and_remote_zones() -> None:
    blr = resolve_location(DeliveryLocation(pincode="560001"))
    assert blr.zone == "metro"
    assert blr.city == "Bengaluru"

    jpr = resolve_location(DeliveryLocation(city="Jaipur"))
    assert jpr.zone == "tier2"
    assert jpr.pincode == "302001"

    shl = resolve_location(DeliveryLocation(pincode="793001"))
    assert shl.zone == "tier3_remote"
    assert shl.region == "northeast"


def test_regional_and_zone_deliverability_excludes_non_deliverable_offers() -> None:
    regional_offer = DealerOffer(
        id="vs_1",
        product_key="iphone_16",
        product_title="Apple iPhone 16",
        site_id="vijay_sales",
        site_name="Vijay Sales",
        dealer_name="Vijay Sales Authorized",
        fulfillment_tier="brand_official",
        fulfillment_badge="Brand Authorized",
        mrp=79900,
        listed_price=72000,
        product_rating=4.8,
        product_review_count=1200,
        dealer_rating=4.7,
        dealer_review_count=900,
        delivery_days=1,
        source_mode="demo",
        serviceable_zones=["metro", "tier2"],
        serviceable_regions=["west", "north", "hyderabad"],
    )
    national_offer = DealerOffer(
        id="amz_1",
        product_key="iphone_16",
        product_title="Apple iPhone 16",
        site_id="amazon_in",
        site_name="Amazon.in",
        dealer_name="Appario Retail",
        fulfillment_tier="platform_assured",
        fulfillment_badge="Amazon Prime",
        mrp=79900,
        listed_price=74000,
        product_rating=4.7,
        product_review_count=9000,
        dealer_rating=4.8,
        dealer_review_count=11000,
        delivery_days=1,
        source_mode="demo",
    )

    kolkata = DeliveryLocation(pincode="700001")
    comp_kol = score_product_offers(
        ProductQuery(name="Apple iPhone 16"),
        "Apple iPhone 16",
        [regional_offer, national_offer],
        ["vijay_sales", "amazon_in"],
        _site_map(),
        ScoringWeights(),
        ComparisonFilters(deliverable_only=True),
        location=kolkata,
    )
    assert comp_kol.best_overall is not None
    assert comp_kol.best_overall.offer.id == "amz_1"
    vs_scored = [o for o in comp_kol.offers if o.offer.id == "vs_1"][0]
    assert vs_scored.is_deliverable is False
    assert vs_scored.filtered_out is True

    mumbai = DeliveryLocation(pincode="400001")
    comp_bom = score_product_offers(
        ProductQuery(name="Apple iPhone 16"),
        "Apple iPhone 16",
        [regional_offer, national_offer],
        ["vijay_sales", "amazon_in"],
        _site_map(),
        ScoringWeights(),
        ComparisonFilters(deliverable_only=True),
        location=mumbai,
    )
    vs_bom = [o for o in comp_bom.offers if o.offer.id == "vs_1"][0]
    assert vs_bom.is_deliverable is True
    assert vs_bom.filtered_out is False


async def test_api_compare_and_rescore_with_location(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "loc.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "Apple iPhone 16", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in", "croma", "vijay_sales"],
                "location": {"pincode": "700001", "city": "Kolkata"},
            },
        )
        assert resp.status == 200
        data = await resp.json()
        assert "Kolkata" in data["resolved_location_label"]
        offers = data["products"][0]["offers"]
        vijay = [o for o in offers if o["offer"]["site_id"] == "vijay_sales"]
        assert vijay and vijay[0]["is_deliverable"] is False

        # Rescore after switching location to Mumbai
        rescore = await client.post(
            "/api/rescore",
            json={
                "comparison_id": data["comparison_id"],
                "location": {"pincode": "400001", "city": "Mumbai"},
                "weights": {"cost_weight": 0.5, "review_weight": 0.5},
                "filters": {"in_stock_only": True, "deliverable_only": True},
            },
        )
        assert rescore.status == 200
        rescored_data = await rescore.json()
        assert "Mumbai" in rescored_data["resolved_location_label"]
        vijay_bom = [o for o in rescored_data["products"][0]["offers"] if o["offer"]["site_id"] == "vijay_sales"]
        assert vijay_bom and vijay_bom[0]["is_deliverable"] is True
    finally:
        await client.close()


async def test_quick_commerce_same_day_metro_vs_remote_deliverability(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "qcom.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        metro_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "Apple 20W USB-C Power Adapter", "quantity": 1}],
                "selected_sites": ["zepto", "blinkit", "swiggy_instamart", "amazon_in"],
                "location": {"pincode": "560001", "city": "Bengaluru"},
            },
        )
        assert metro_resp.status == 200
        metro_offers = (await metro_resp.json())["products"][0]["offers"]
        zepto_metro = [o for o in metro_offers if o["offer"]["site_id"] == "zepto"][0]
        assert zepto_metro["is_deliverable"] is True
        assert zepto_metro["location_adjusted_delivery_days"] == 0
        assert "Same-day" in zepto_metro["delivery_status_label"]

        remote_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "Apple 20W USB-C Power Adapter", "quantity": 1}],
                "selected_sites": ["zepto", "blinkit", "amazon_in"],
                "location": {"pincode": "793001", "city": "Shillong"},
            },
        )
        assert remote_resp.status == 200
        remote_offers = (await remote_resp.json())["products"][0]["offers"]
        zepto_remote = [o for o in remote_offers if o["offer"]["site_id"] == "zepto"][0]
        assert zepto_remote["is_deliverable"] is False
    finally:
        await client.close()
