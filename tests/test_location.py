"""Tests for location resolution, deliverability checks, ETA adjustments, and filtering."""

from __future__ import annotations

from pathlib import Path
import httpx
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


async def test_api_location_resolve_and_auto_detect(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "nominatim.openstreetmap.org/reverse" in url:
            return httpx.Response(
                200,
                json={
                    "address": {
                        "country_code": "in",
                        "postcode": "560043",
                        "city": "Bengaluru",
                        "state": "Karnataka",
                    }
                },
            )
        if "api.postalpincode.in/pincode/403001" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "Status": "Success",
                        "PostOffice": [{"District": "North Goa", "State": "Goa"}],
                    }
                ],
            )
        if "ipwho.is" in url:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "country_code": "IN",
                    "city": "Mumbai",
                    "region": "Maharashtra",
                    "postal": "400001",
                },
            )
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app(db_path=tmp_path / "detect.db", location_http_client=mock_http)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        # 1. Local PIN resolution (metro 560043)
        r1 = await client.get("/api/location/resolve?pincode=560043")
        assert r1.status == 200
        d1 = await r1.json()
        assert d1["pincode"] == "560043"
        assert d1["city"] == "Bengaluru"
        assert d1["zone"] == "metro"
        assert d1["label"] == "Bengaluru (560043)"
        assert "Metro" not in d1["label"]

        # 2. Enriched PIN resolution via India Post mock (403001)
        r2 = await client.get("/api/location/resolve?pincode=403001")
        assert r2.status == 200
        d2 = await r2.json()
        assert d2["pincode"] == "403001"
        assert "Goa" in d2["city"]

        # 3. Blank PIN -> All India
        r_empty = await client.get("/api/location/resolve")
        assert r_empty.status == 200
        assert (await r_empty.json())["label"] == "All India"

        # 4. GPS reverse geocode detection
        r_gps = await client.get("/api/location/detect?lat=13.021&lon=77.654")
        assert r_gps.status == 200
        dgps = await r_gps.json()
        assert dgps["detected"] is True
        assert dgps["source"] == "gps"
        assert dgps["pincode"] == "560043"
        assert dgps["city"] == "Bengaluru"

        # 5. IP fallback detection
        r_ip = await client.get("/api/location/detect?mode=ip")
        assert r_ip.status == 200
        dip = await r_ip.json()
        assert dip["detected"] is True
        assert dip["source"] == "ip"
        assert dip["pincode"] == "400001"
        assert dip["city"] == "Mumbai"

        # 6. Validation of malformed coordinates
        r_bad = await client.get("/api/location/detect?lat=abc&lon=77")
        assert r_bad.status == 400
    finally:
        await client.close()
        await mock_http.aclose()


async def test_api_location_detect_handles_offline_gracefully(tmp_path: Path) -> None:
    def offline_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(offline_handler))
    app = create_app(db_path=tmp_path / "offline.db", location_http_client=mock_http)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        r = await client.get("/api/location/detect?mode=ip")
        assert r.status == 200
        data = await r.json()
        assert data["detected"] is False
        assert data["label"] == "All India"
    finally:
        await client.close()
        await mock_http.aclose()


async def test_api_sites_filtered_by_location_deliverability(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "sites_loc.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        # Without location -> all 21 built-in Indian stores deliverable
        r_all = await client.get("/api/sites")
        assert r_all.status == 200
        d_all = await r_all.json()
        assert len(d_all["sites"]) == 21
        assert d_all["deliverable_count"] == 21

        # Bengaluru metro (560043): Zepto & Milkbasket deliver; Vijay Sales does not (west/north/hyderabad)
        r_blr = await client.get("/api/sites?pincode=560043")
        assert r_blr.status == 200
        blr_map = {s["id"]: s for s in (await r_blr.json())["sites"]}
        assert blr_map["zepto"]["is_deliverable"] is True
        assert blr_map["milkbasket"]["is_deliverable"] is True
        assert blr_map["dmart_ready"]["is_deliverable"] is True
        assert blr_map["country_delight"]["is_deliverable"] is True
        assert blr_map["vijay_sales"]["is_deliverable"] is False

        # Category filtering: groceries exclude Myntra/Ajio/Croma while keeping Milkbasket/BigBasket/DMart/Flipkart
        r_groc = await client.get("/api/sites?pincode=560043&categories=groceries_staples")
        assert r_groc.status == 200
        groc_map = {s["id"]: s for s in (await r_groc.json())["sites"]}
        assert groc_map["milkbasket"]["is_deliverable"] is True
        assert groc_map["milkbasket"]["is_category_compatible"] is True
        assert groc_map["bigbasket"]["is_category_compatible"] is True
        assert groc_map["myntra"]["is_category_compatible"] is False
        assert groc_map["ajio"]["is_category_compatible"] is False
        assert groc_map["croma"]["is_category_compatible"] is False

        # Category filtering: apparel excludes grocery-only apps (BigBasket/Milkbasket/DMart/Country Delight)
        r_cloth = await client.get("/api/sites?pincode=560043&categories=apparel_top")
        assert r_cloth.status == 200
        cloth_map = {s["id"]: s for s in (await r_cloth.json())["sites"]}
        assert cloth_map["myntra"]["is_category_compatible"] is True
        assert cloth_map["ajio"]["is_category_compatible"] is True
        assert cloth_map["firstcry"]["is_category_compatible"] is True
        assert cloth_map["bigbasket"]["is_category_compatible"] is False
        assert cloth_map["milkbasket"]["is_category_compatible"] is False
        assert cloth_map["country_delight"]["is_category_compatible"] is False

        # Jaipur tier-2 (302001): Vijay Sales delivers (north) and Blinkit delivers; Zepto is metro-only
        r_jpr = await client.get("/api/sites?pincode=302001")
        assert r_jpr.status == 200
        jpr_map = {s["id"]: s for s in (await r_jpr.json())["sites"]}
        assert jpr_map["vijay_sales"]["is_deliverable"] is True
        assert jpr_map["blinkit"]["is_deliverable"] is True
        assert jpr_map["zepto"]["is_deliverable"] is False

        # Shillong remote (793001): quick commerce & electronics excluded; Pan-India marketplaces remain
        r_shl = await client.get("/api/sites?pincode=793001")
        assert r_shl.status == 200
        shl_data = await r_shl.json()
        shl_map = {s["id"]: s for s in shl_data["sites"]}
        assert shl_map["flipkart"]["is_deliverable"] is True
        assert shl_map["amazon_in"]["is_deliverable"] is True
        assert shl_map["zepto"]["is_deliverable"] is False
        assert shl_map["blinkit"]["is_deliverable"] is False
        assert shl_map["milkbasket"]["is_deliverable"] is False
        assert shl_map["croma"]["is_deliverable"] is False
        assert shl_data["deliverable_count"] == 9

        # Suggested unselected sites in compare also respect location serviceability
        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "rice", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in"],
                "location": {"pincode": "793001", "city": "Shillong"},
            },
        )
        assert cmp_resp.status == 200
        suggested = (await cmp_resp.json())["products"][0]["suggested_sites"]
        assert "zepto" not in suggested
        assert "blinkit" not in suggested
        assert "bigbasket" not in suggested
    finally:
        await client.close()


async def test_city_names_and_typos_resolve_with_fuzzy_and_llm_agent(tmp_path: Path) -> None:
    def llm_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "generativelanguage.googleapis.com/v1/interactions" in url:
            body = json.loads(request.content.decode("utf-8"))
            txt = body.get("input", "")
            if "Silicon city of india" in txt:
                return httpx.Response(
                    200,
                    json={
                        "steps": [
                            {
                                "type": "model_output",
                                "content": [
                                    {"type": "text", "text": '{"city": "Bengaluru", "pincode": "560001"}'}
                                ],
                            }
                        ]
                    },
                )
        return httpx.Response(404)

    import json

    mock_llm = httpx.AsyncClient(transport=httpx.MockTransport(llm_handler))
    app = create_app(db_path=tmp_path / "city_typo.db", llm_http_client=mock_llm)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        from app.main import DB_KEY

        app[DB_KEY].set_setting("gemini_api_key", "test_gemini_key")

        # Exact & typo city names resolve deterministically to canonical city + PIN
        for raw, expected_city, expected_pin in [
            ("Banglore", "Bengaluru", "560001"),
            ("Mubai", "Mumbai", "400001"),
            ("Dehlhi", "New Delhi", "110001"),
            ("Hydrabad", "Hyderabad", "500001"),
            ("Kolkatta", "Kolkata", "700001"),
            ("jaipur", "Jaipur", "302001"),
        ]:
            res = await client.get(f"/api/location/resolve?q={raw}")
            assert res.status == 200
            d = await res.json()
            assert d["city"] == expected_city, f"Failed for {raw}: {d}"
            assert d["pincode"] == expected_pin

        # Sites endpoint filters cleanly by city name too
        s_resp = await client.get("/api/sites?q=Shillong")
        assert s_resp.status == 200
        s_data = await s_resp.json()
        assert "Shillong" in s_data["resolved_location_label"]
        assert s_data["deliverable_count"] == 9

        # Heavy nickname/descriptive input falls back to integrated LLM agent
        ai_res = await client.get("/api/location/resolve?q=Silicon%20city%20of%20india")
        assert ai_res.status == 200
        ai_data = await ai_res.json()
        assert ai_data["city"] == "Bengaluru"
        assert ai_data["pincode"] == "560001"
        assert ai_data["provider"] == "gemini_free"
    finally:
        await client.close()
        await mock_llm.aclose()
