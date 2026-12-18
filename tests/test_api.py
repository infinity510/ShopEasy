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


async def test_suggestions_and_compare_only_flag_limited_stock(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "stock_api.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        nike_sug = await (await client.get("/api/catalog/suggestions?q=nike+air+force+1")).json()
        assert nike_sug["suggestions"]
        assert nike_sug["suggestions"][0]["limited_stock_label"] == ""

        ps5_sug = await (await client.get("/api/catalog/suggestions?q=ps5+slim")).json()
        assert ps5_sug["suggestions"]
        assert "Limited stock" in ps5_sug["suggestions"][0]["limited_stock_label"]

        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [
                    {
                        "name": "Nike Air Force 1",
                        "quantity": 1,
                        "limited_stock_label": "",
                    },
                    {
                        "name": "Sony PlayStation 5 Slim",
                        "quantity": 1,
                        "limited_stock_label": ps5_sug["suggestions"][0]["limited_stock_label"],
                    },
                ],
                "selected_sites": ["myntra", "flipkart", "snapdeal", "amazon_in"],
            },
        )
        assert cmp_resp.status == 200
        data = await cmp_resp.json()
        nike_comp, ps5_comp = data["products"]

        nike_by_site = {item["offer"]["site_id"]: item for item in nike_comp["offers"]}
        assert nike_by_site["myntra"]["stock_alert"] == ""
        assert nike_by_site["snapdeal"]["stock_alert"] == "Only 2 left"

        assert all("left" in item["stock_alert"] for item in ps5_comp["offers"])
    finally:
        await client.close()


async def test_user_shopping_preferences_persist_default_stores_and_city_pincode(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "prefs_api.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        # Save shopping preferences using a city name with typo + preferred stores + priority
        save_resp = await client.post(
            "/api/preferences",
            json={
                "location": {"city": "Mubai", "pincode": ""},
                "default_sites": ["flipkart", "amazon_in", "blinkit", "nonexistent_site"],
                "priority_preset": "budget",
                "apply_bank_discount": False,
            },
        )
        assert save_resp.status == 200
        prefs = (await save_resp.json())["preferences"]
        assert prefs["location"]["city"] == "Mumbai"
        assert prefs["location"]["pincode"] == "400001"
        assert prefs["default_sites"] == ["flipkart", "amazon_in", "blinkit"]
        assert prefs["priority_preset"] == "budget"
        assert prefs["apply_bank_discount"] is False

        # Verify GET /api/preferences and /api/auth/me expose saved preferences
        got = await (await client.get("/api/preferences")).json()
        assert got["preferences"]["default_sites"] == ["flipkart", "amazon_in", "blinkit"]
        me = await (await client.get("/api/auth/me")).json()
        assert me["preferences"]["location"]["city"] == "Mumbai"
        assert me["preferences"]["default_sites"] == ["flipkart", "amazon_in", "blinkit"]
    finally:
        await client.close()


def test_store_search_urls_are_well_formed_and_encoded() -> None:
    from urllib.parse import urlparse
    from app.config import DEFAULT_SITES
    from app.connectors.demo_catalog import build_store_search_url

    titles = [
        "Daawat Rozana Gold Basmati Rice (1 kg)",
        "Tata Sampann Unpolished Toor Dal / Arhar Dal (1 kg)",
        "Minimalist 10% Niacinamide Face Serum (30 ml)",
        "Madhur Pure & Hygienic Sulphur-Free Sugar (1 kg)",
        "Nike Air Force 1 '07 Men's Sneakers (White)",
    ]
    for site in DEFAULT_SITES:
        sid = site["id"]
        for title in titles:
            url = build_store_search_url(sid, title)
            assert url.startswith("https://"), f"Bad scheme for {sid}: {url}"
            parsed = urlparse(url)
            assert parsed.netloc
            # No raw parentheses, unescaped apostrophes, or raw '&' breaking query strings inside parameter value
            for forbidden in ("(", ")", "'", "%30ml"):
                assert forbidden not in url, f"Malformed token '{forbidden}' in {sid} URL: {url}"

    jio_url = build_store_search_url("jiomart", "Daawat Rozana Gold Basmati Rice (1 kg)")
    assert jio_url.startswith("https://www.jiomart.com/search?q=")
    assert "+(" not in jio_url

    vs_url = build_store_search_url("vijay_sales", "Apple iPhone 16 (128GB, Ultramarine)")
    assert vs_url.startswith("https://www.vijaysales.com/search?q=")

    my_url = build_store_search_url("myntra", "Nike Air Force 1 '07 Men's Sneakers (White)")
    assert my_url.startswith("https://www.myntra.com/nike-air-force-1-")
    assert "?rawQuery=" in my_url

    # Milkbasket direct catalog domain & stripped noise phrases on sugar search fallback
    mb_url = build_store_search_url("milkbasket", "Madhur Pure & Hygienic Sulphur-Free Sugar (1 kg)")
    assert mb_url == "https://www.milkbasket.com/"
    fk_sugar_fallback = build_store_search_url("flipkart", "Madhur Pure & Hygienic Sulphur-Free Sugar (1 kg)")
    assert "Pure" not in fk_sugar_fallback
    assert "Sugar+1+kg" in fk_sugar_fallback

    jio_besan_fallback = build_store_search_url("jiomart", "Tata Sampann 100% Chana Dal Fine Besan (1 kg)")
    assert "100+" not in jio_besan_fallback
    assert "Fine" not in jio_besan_fallback
    assert "Besan" in jio_besan_fallback


async def test_direct_product_destination_urls_and_env_gemini_masking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Verify .env/env GEMINI_API_KEY loads as default and stays masked in /api/health & /api/settings
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.TestMaskedKeyEnding1234")
    app = create_app(db_path=tmp_path / "direct_urls.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        health = await (await client.get("/api/health")).json()
        assert health["settings"]["has_gemini_key"] is True
        assert health["settings"]["gemini_key_masked"] == "••••1234"
        assert "AQ.TestMaskedKeyEnding1234" not in str(health)

        # Verify Flipkart, BigBasket, JioMart, Blinkit, Zepto, Amazon direct product URLs on staples
        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [
                    {"name": "sugar", "quantity": 1, "preferences": {"weight": "1 kg"}},
                    {"name": "india gate classic basmati rice 1kg", "quantity": 1, "preferences": {"weight": "1 kg"}},
                    {"name": "besan", "quantity": 1, "preferences": {"weight": "1 kg"}},
                ],
                "selected_sites": [
                    "flipkart",
                    "bigbasket",
                    "zepto",
                    "blinkit",
                    "dmart_ready",
                    "jiomart",
                    "milkbasket",
                    "amazon_in",
                ],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert cmp_resp.status == 200
        prods = (await cmp_resp.json())["products"]

        sugar_urls = {o["offer"]["site_id"]: o["offer"]["product_url"] for o in prods[0]["offers"] if not o["filtered_out"]}
        assert "/p/" in sugar_urls["flipkart"]
        assert "/pd/" in sugar_urls["bigbasket"]
        assert "/prn/" in sugar_urls["blinkit"]
        assert "/pn/" in sugar_urls["zepto"]
        assert sugar_urls["dmart_ready"] == "https://www.dmart.in/product/madhur-pure-and-hygienic-sugar"

        rice_offers = [o for o in prods[1]["offers"] if not o["filtered_out"]]
        assert all(o["offer"]["pack_weight_label"] == "1 kg" for o in rice_offers)
        # Ensure 1 kg rice savings never inflate against 5 kg or 10 kg packs (must stay under ₹150!)
        assert all(o["savings_vs_max_offer"] < 150 for o in rice_offers)
        rice_urls = {o["offer"]["site_id"]: o["offer"]["product_url"] for o in rice_offers}
        assert "/p/" in rice_urls["flipkart"]
        assert "/dp/" in rice_urls["amazon_in"]
        assert "/p/groceries/" in rice_urls["jiomart"]

        besan_offers = {o["offer"]["site_id"]: o["offer"] for o in prods[2]["offers"] if not o["filtered_out"]}
        assert "/p/groceries/" in besan_offers["jiomart"]["product_url"]
        assert besan_offers["jiomart"]["is_direct_product_url"] is True
        assert "/prn/" in besan_offers["blinkit"]["product_url"]
        assert "/pn/" in besan_offers["zepto"]["product_url"]
        assert "/product/" in besan_offers["dmart_ready"]["product_url"]
        assert "/pd/" in besan_offers["bigbasket"]["product_url"]
        assert "/p/" in besan_offers["flipkart"]["product_url"]
    finally:
        await client.close()
