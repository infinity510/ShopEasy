"""Tests for expanded comparison filters: review count, brand, fulfillment tiers, price & rating ranges, COD."""

from __future__ import annotations

from pathlib import Path
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_brand_review_count_tier_price_and_rating_range_filters(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "filters.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        # Broad category search "Headphones" returns both Sony and Bose listings
        base_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "Headphones", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in", "croma", "tata_cliq"],
                "location": {"city": "Bengaluru", "pincode": "560001"},
            },
        )
        assert base_resp.status == 200
        base_data = await base_resp.json()
        cid = base_data["comparison_id"]
        prod = base_data["products"][0]
        assert set(prod["available_brands"]) == {"Bose", "Sony"}
        assert prod["price_range"]["min"] > 0

        # 1. Brand filter: Bose only
        bose_resp = await client.post(
            "/api/rescore",
            json={
                "comparison_id": cid,
                "weights": {"cost_weight": 0.5, "review_weight": 0.5},
                "filters": {
                    "selected_brands": ["Bose"],
                    "in_stock_only": True,
                    "deliverable_only": True,
                },
            },
        )
        assert bose_resp.status == 200
        bose_offers = (await bose_resp.json())["products"][0]["offers"]
        eligible_bose = [o for o in bose_offers if not o["filtered_out"]]
        assert eligible_bose
        assert all(o["offer"]["brand"] == "Bose" for o in eligible_bose)

        # 2. Min review count >= 5000 + fulfillment tier = platform_assured (Prime / F-Assured)
        rev_resp = await client.post(
            "/api/rescore",
            json={
                "comparison_id": cid,
                "weights": {"cost_weight": 0.5, "review_weight": 0.5},
                "filters": {
                    "min_product_reviews": 5000,
                    "fulfillment_tiers": ["platform_assured"],
                    "in_stock_only": True,
                    "deliverable_only": True,
                },
            },
        )
        assert rev_resp.status == 200
        rev_offers = (await rev_resp.json())["products"][0]["offers"]
        eligible_rev = [o for o in rev_offers if not o["filtered_out"]]
        assert eligible_rev
        assert all(o["offer"]["product_review_count"] >= 5000 for o in eligible_rev)
        assert all(o["offer"]["fulfillment_tier"] == "platform_assured" for o in eligible_rev)

        # 3. Price range + Rating range filter
        rng_resp = await client.post(
            "/api/rescore",
            json={
                "comparison_id": cid,
                "weights": {"cost_weight": 0.5, "review_weight": 0.5},
                "filters": {
                    "min_price": 23000,
                    "max_price": 27000,
                    "min_product_rating": 4.5,
                    "max_product_rating": 4.7,
                    "in_stock_only": True,
                    "deliverable_only": True,
                },
            },
        )
        assert rng_resp.status == 200
        rng_offers = (await rng_resp.json())["products"][0]["offers"]
        eligible_rng = [o for o in rng_offers if not o["filtered_out"]]
        assert eligible_rng
        assert all(23000 <= o["effective_unit_cost"] <= 27000 for o in eligible_rng)
        assert all(4.5 <= o["offer"]["product_rating"] <= 4.7 for o in eligible_rng)

        # 4. COD-only filter in remote Tier-3 PIN excludes high-value items where COD is off
        cod_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "Apple iPhone 16", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in"],
                "location": {"city": "Shillong", "pincode": "793001"},
                "filters": {"cod_only": True, "in_stock_only": True, "deliverable_only": True},
            },
        )
        assert cod_resp.status == 200
        cod_prod = (await cod_resp.json())["products"][0]
        assert cod_prod["eligible_offers"] == 0
        assert any("Cash on Delivery" in o["filter_reason"] for o in cod_prod["offers"])
    finally:
        await client.close()
