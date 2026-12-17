"""Integration tests for REST API routes, persistence, custom offers, rescoring, and export."""

from __future__ import annotations

from pathlib import Path
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "test.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    return client


async def test_sites_and_suggestions_endpoints(tmp_path: Path) -> None:
    client = await _make_client(tmp_path)
    try:
        resp = await client.get("/api/sites")
        assert resp.status == 200
        data = await resp.json()
        site_ids = {s["id"] for s in data["sites"]}
        assert {
            "flipkart",
            "amazon_in",
            "zepto",
            "blinkit",
            "swiggy_instamart",
            "bigbasket",
            "croma",
            "myntra",
            "ajio",
            "nykaa",
            "snapdeal",
        }.issubset(site_ids)

        add_resp = await client.post(
            "/api/sites",
            json={"name": "Nykaa Tech", "domain": "https://www.nykaa.com/electronics"},
        )
        assert add_resp.status == 201
        added = (await add_resp.json())["site"]
        assert added["domain"] == "nykaa.com"
        assert added["is_custom"] is True

        sug_resp = await client.get("/api/catalog/suggestions?q=iphone")
        assert sug_resp.status == 200
        sug_data = await sug_resp.json()
        assert any("iPhone 16" in s["title"] for s in sug_data["suggestions"])
        assert len(sug_data["sample_baskets"]) >= 2
    finally:
        await client.close()


async def test_compare_rescore_custom_offer_and_export_flow(tmp_path: Path) -> None:
    client = await _make_client(tmp_path)
    try:
        # 1. Add a custom dealer offer for a brand new custom product
        custom_resp = await client.post(
            "/api/offers/custom",
            json={
                "product_query": "Keychron K2 Pro",
                "product_title": "Keychron K2 Pro Wireless Mechanical Keyboard",
                "site_id": "amazon_in",
                "dealer_name": "Meckeys Official",
                "fulfillment_tier": "brand_official",
                "fulfillment_badge": "Brand Authorized",
                "mrp": 10999,
                "listed_price": 8999,
                "shipping_fee": 0,
                "bank_discount": 500,
                "product_rating": 4.8,
                "product_review_count": 640,
                "dealer_rating": 4.9,
                "dealer_review_count": 820,
                "delivery_days": 2,
                "return_days": 7,
            },
        )
        assert custom_resp.status == 201

        # 2. Run multi-product comparison (1 catalog item + 1 custom item)
        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [
                    {"name": "Sony WH-1000XM5", "quantity": 1},
                    {"name": "Keychron K2 Pro", "quantity": 1},
                ],
                "selected_sites": ["flipkart", "amazon_in", "croma"],
                "weights": {"cost_weight": 0.5, "review_weight": 0.5},
            },
        )
        assert cmp_resp.status == 200
        cmp_data = await cmp_resp.json()
        cid = cmp_data["comparison_id"]
        assert len(cmp_data["products"]) == 2
        assert cmp_data["products"][0]["best_overall"] is not None
        assert cmp_data["products"][1]["best_overall"]["offer"]["dealer_name"] == "Meckeys Official"
        assert len(cmp_data["basket_strategies"]) >= 3

        # 3. Live rescore with lowest-cost preference
        rescore_resp = await client.post(
            "/api/rescore",
            json={
                "comparison_id": cid,
                "weights": {"cost_weight": 0.9, "review_weight": 0.1},
                "filters": {"in_stock_only": True, "min_product_rating": 0.0},
            },
        )
        assert rescore_resp.status == 200
        rescored = await rescore_resp.json()
        assert rescored["weights"]["cost_weight"] == 0.9

        # 4. Export CSV & JSON
        csv_resp = await client.get(f"/api/export/{cid}?format=csv")
        assert csv_resp.status == 200
        csv_text = await csv_resp.text()
        assert "Meckeys Official" in csv_text
        assert "Sony WH-1000XM5" in csv_text

        json_resp = await client.get(f"/api/export/{cid}?format=json")
        assert json_resp.status == 200
    finally:
        await client.close()


async def test_saved_lists_and_settings_masking(tmp_path: Path) -> None:
    client = await _make_client(tmp_path)
    try:
        save_resp = await client.post(
            "/api/lists",
            json={
                "name": "Office Gear",
                "products": [{"name": "Logitech MX Master 3S", "quantity": 2}],
                "selected_sites": ["amazon_in", "flipkart"],
            },
        )
        assert save_resp.status == 201
        list_id = (await save_resp.json())["list"]["id"]

        lists_resp = await client.get("/api/lists")
        assert lists_resp.status == 200
        assert len((await lists_resp.json())["lists"]) == 1

        del_resp = await client.delete(f"/api/lists/{list_id}")
        assert del_resp.status == 200

        set_resp = await client.post("/api/settings", json={"serpapi_key": "secret_12345678"})
        assert set_resp.status == 200
        set_data = (await set_resp.json())["settings"]
        assert set_data["has_serpapi_key"] is True
        assert "secret_12345678" not in str(set_data)
        assert set_data["serpapi_key_masked"].endswith("5678")
    finally:
        await client.close()
