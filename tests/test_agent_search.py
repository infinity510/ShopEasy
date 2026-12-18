"""Tests for automatic category option detection, apparel size/grocery weight scoring, and AI pick agent."""

from __future__ import annotations

import json
from pathlib import Path
import httpx
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_search_analyze_detects_clothes_groceries_and_inline_defaults(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "analyze.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        resp = await client.post(
            "/api/search/analyze",
            json={
                "products": [
                    {"name": "cotton black tshirt", "quantity": 1},
                    {"name": "5kg basmati rice", "quantity": 1},
                    {"name": "sunflower oil", "quantity": 1},
                    {"name": "levis jeans 32", "quantity": 1},
                    {"name": "running shoes uk 9", "quantity": 1},
                ],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["has_customizable"] is True
        items = data["products"]
        assert len(items) == 5

        tshirt = items[0]
        assert tshirt["category_group"] == "apparel_top"
        assert tshirt["needs_preferences"] is True
        assert tshirt["supports_visual_designs"] is True
        assert tshirt["defaults"]["fabric"] == "100% Cotton"
        assert tshirt["defaults"]["color"] == "Black"
        keys = [g["key"] for g in tshirt["option_groups"]]
        assert set(keys) >= {"design", "size", "fit", "fabric", "color", "occasion"}

        rice = items[1]
        assert rice["category_group"] == "groceries_staples"
        assert rice["defaults"]["weight"] == "5 kg"
        assert "5 kg" in rice["option_groups"][0]["options"]

        oil = items[2]
        assert oil["category_group"] == "groceries_liquid"
        assert "1 L" in oil["option_groups"][0]["options"]

        jeans = items[3]
        assert jeans["category_group"] == "apparel_bottom"
        assert jeans["defaults"]["size"] == "32"

        shoes = items[4]
        assert shoes["category_group"] == "footwear"
        assert shoes["defaults"]["size"] == "UK 9"
    finally:
        await client.close()


async def test_preferences_filter_sizes_rank_grocery_weights_and_llm_makes_choice(tmp_path: Path) -> None:
    seen_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen_calls.append(url)
        if "generativelanguage.googleapis.com/v1/interactions" in url:
            body = json.loads(request.content.decode("utf-8"))
            txt = body.get("input", "")
            if "Classify each Indian shopping" in txt:
                return httpx.Response(
                    200,
                    json={
                        "steps": [
                            {
                                "type": "model_output",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": json.dumps(
                                            [{"category_group": "apparel_top", "defaults": {"fit": "Regular Fit"}}]
                                        ),
                                    }
                                ],
                            }
                        ]
                    },
                )
            # AI Choice response picking the first candidate offer_id
            m = json.loads(txt.split("Candidate offers (use ONLY these exact facts):\n")[1].split("\nPick the smartest")[0])
            pick_id = m[0]["offer_id"]
            return httpx.Response(
                200,
                json={
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {
                                    "type": "text",
                                    "text": json.dumps(
                                        {
                                            "chosen_offer_id": pick_id,
                                            "headline": f"AI Top Choice: {m[0]['site']} · ₹{int(m[0]['price_inr'])}",
                                            "reasoning": "Best balance of your selected options, ratings, and delivery speed.",
                                            "backup_tip": "Amazon.in offers quick 1-day Prime fallback.",
                                        }
                                    ),
                                }
                            ],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app(db_path=tmp_path / "agent.db", llm_http_client=mock_http)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        # Configure Gemini Free key on server side
        from app.main import DB_KEY

        app[DB_KEY].set_setting("gemini_api_key", "test_gemini_key")

        # 1. Ambiguous slang query classified via Gemini LLM agent
        analyze = await client.post(
            "/api/search/analyze",
            json={"products": [{"name": "winter cozy wear", "quantity": 1}]},
        )
        assert analyze.status == 200
        an_data = await analyze.json()
        assert an_data["provider"] == "gemini_free"
        assert an_data["products"][0]["category_group"] == "apparel_top"

        # 2. Clothes search with Size XL excludes sellers missing Size XL, and AI chooses top valid match
        cmp_cloth = await client.post(
            "/api/compare",
            json={
                "products": [
                    {
                        "name": "tshirt",
                        "quantity": 1,
                        "preferences": {"size": "XL", "fit": "Oversized"},
                    }
                ],
                "selected_sites": ["myntra", "ajio", "amazon_in", "flipkart", "snapdeal", "blinkit"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert cmp_cloth.status == 200
        cloth_prod = (await cmp_cloth.json())["products"][0]
        assert cloth_prod["ai_decision"] is not None
        assert cloth_prod["ai_decision"]["provider"] == "gemini_free"
        eligible_ids = {o["offer"]["id"] for o in cloth_prod["offers"] if not o["filtered_out"]}
        assert cloth_prod["ai_decision"]["chosen_offer_id"] in eligible_ids
        # 3P Snapdeal missing Size XL must be excluded
        snap = [o for o in cloth_prod["offers"] if o["offer"]["site_id"] == "snapdeal"]
        assert snap and all(o["filtered_out"] for o in snap)

        # 3. Grocery search choosing 1 kg ranks 1 kg pack at #1 with unit ₹/kg label
        cmp_rice = await client.post(
            "/api/compare",
            json={
                "products": [
                    {
                        "name": "rice",
                        "quantity": 1,
                        "preferences": {"weight": "1 kg"},
                    }
                ],
                "selected_sites": ["bigbasket", "zepto", "blinkit", "jiomart", "amazon_in", "flipkart"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert cmp_rice.status == 200
        rice_prod = (await cmp_rice.json())["products"][0]
        best = rice_prod["best_overall"]
        assert best is not None
        assert best["offer"]["pack_weight_label"] == "1 kg"
        assert "/ kg" in best["unit_price_label"]
        assert "Exact 1 kg pack" in best["preference_matches"]
    finally:
        await client.close()
        await mock_http.aclose()


async def test_product_typos_auto_detect_options_and_match_closest_deals(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "typo_search.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        analyze = await client.post(
            "/api/search/analyze",
            json={
                "products": [
                    {"name": "blck cotn tshrt", "quantity": 1},
                    {"name": "basmatti rce 5kg", "quantity": 1},
                    {"name": "snakers uk 9", "quantity": 1},
                ],
                "location": {"city": "Banglore"},
            },
        )
        assert analyze.status == 200
        prods = (await analyze.json())["products"]
        assert prods[0]["category_group"] == "apparel_top"
        assert prods[0]["defaults"]["color"] == "Black"
        assert prods[0]["defaults"]["fabric"] == "100% Cotton"
        assert prods[1]["category_group"] == "groceries_staples"
        assert prods[1]["defaults"]["weight"] == "5 kg"
        assert prods[2]["category_group"] == "footwear"
        assert prods[2]["defaults"]["size"] == "UK 9"

        # Autocomplete suggestions still return helpful matches for typos
        sug = await (await client.get("/api/catalog/suggestions?q=tshrt")).json()
        assert sug["suggestions"]
        assert any("T-Shirt" in item["title"] for item in sug["suggestions"])

        # Compare works with typos in both product & city name
        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "tshrt", "quantity": 1, "preferences": {"size": "M"}}],
                "selected_sites": ["myntra", "ajio", "amazon_in", "flipkart"],
                "location": {"city": "Banglore"},
            },
        )
        assert cmp_resp.status == 200
        cmp_data = await cmp_resp.json()
        assert "Bengaluru" in cmp_data["resolved_location_label"]
        assert cmp_data["products"][0]["best_overall"] is not None
    finally:
        await client.close()


async def test_hinglish_queries_analyzed_and_detected_via_llm_and_rules(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "generativelanguage.googleapis.com/v1/interactions" in url:
            body = json.loads(request.content.decode("utf-8"))
            txt = body.get("input", "")
            if "Classify each Indian shopping" in txt:
                return httpx.Response(
                    200,
                    json={
                        "steps": [
                            {
                                "type": "model_output",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": json.dumps(
                                            [
                                                {
                                                    "category_group": "apparel_top",
                                                    "corrected_query": "black cotton oversized tshirt",
                                                    "defaults": {"color": "Black", "fabric": "100% Cotton", "fit": "Oversized"},
                                                },
                                                {
                                                    "category_group": "apparel_bottom",
                                                    "corrected_query": "blue jeans",
                                                    "defaults": {"color": "Blue"},
                                                },
                                                {
                                                    "category_group": "groceries_liquid",
                                                    "corrected_query": "sunflower cooking oil",
                                                    "defaults": {"weight": "1 L"},
                                                },
                                                {
                                                    "category_group": "electronics_audio",
                                                    "corrected_query": "wireless earbuds",
                                                    "defaults": {},
                                                },
                                            ]
                                        ),
                                    }
                                ],
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {"type": "text", "text": '{"corrected_query": "Samsung Galaxy S24 Ultra"}'}
                            ],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app(db_path=tmp_path / "hinglish_agent.db", llm_http_client=mock_http)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        from app.main import DB_KEY

        app[DB_KEY].set_setting("gemini_api_key", "test_gemini_key")

        resp = await client.post(
            "/api/search/analyze",
            json={
                "products": [
                    {"name": "kaala suti dhila tshirt", "quantity": 1},
                    {"name": "neela patloon lena hai", "quantity": 1},
                    {"name": "khaane wala surajmukhi tel 1 ltr", "quantity": 1},
                    {"name": "kaan me lagane wale gaane ke buds", "quantity": 1},
                ],
                "location": {"city": "Bengaluru"},
            },
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["provider"] == "gemini_free"
        items = data["products"]
        assert items[0]["category_group"] == "apparel_top"
        assert items[0]["corrected_query"] == "black cotton oversized tshirt"
        assert items[0]["typo_corrected"] is True
        assert items[0]["defaults"]["color"] == "Black"
        assert items[0]["defaults"]["fabric"] == "100% Cotton"
        assert items[0]["defaults"]["fit"] == "Oversized"

        # Multiple clothes (top + bottom) both generate sequential customizable option steps
        customizable = [p for p in items if p["needs_preferences"]]
        assert len(customizable) == 3
        assert items[1]["category_group"] == "apparel_bottom"
        assert items[1]["corrected_query"] == "blue jeans"
        assert items[2]["category_group"] == "groceries_liquid"
        assert items[2]["defaults"]["weight"] == "1 L"

        # Searching "sugar", "cheeni", or "chini" must classify as Groceries & Staples and return sugar offers (never clothes)
        for sugar_term in ("sugar", "chini"):
            sug_an = await client.post(
                "/api/search/analyze",
                json={"products": [{"name": sugar_term, "quantity": 1}], "location": {"city": "Bengaluru"}},
            )
            assert sug_an.status == 200
            sug_item = (await sug_an.json())["products"][0]
            assert sug_item["category_group"] == "groceries_staples"
            assert sug_item["category_label"] == "Groceries & Staples"

            sug_cmp = await client.post(
                "/api/compare",
                json={
                    "products": [{"name": sugar_term, "quantity": 1, "preferences": {"weight": "1 kg"}}],
                    "selected_sites": ["bigbasket", "zepto", "blinkit", "jiomart", "myntra", "ajio"],
                    "location": {"city": "Bengaluru"},
                },
            )
            assert sug_cmp.status == 200
            sug_offers = (await sug_cmp.json())["products"][0]["offers"]
            assert sug_offers
            assert all("Sugar" in o["offer"]["product_title"] for o in sug_offers)
    finally:
        await client.close()
        await mock_http.aclose()


async def test_visual_designs_endpoint_returns_apparel_options_and_tags(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "designs_test.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        an_resp = await client.post(
            "/api/search/analyze",
            json={"products": [{"name": "striped mens tshirt", "quantity": 1}]},
        )
        assert an_resp.status == 200
        an_item = (await an_resp.json())["products"][0]
        assert an_item["defaults"]["design"] == "Striped"
        assert an_item["supports_visual_designs"] is True

        vis_resp = await client.post(
            "/api/search/visual-designs",
            json={
                "query": {"name": "Polo T-Shirt", "category_group": "apparel_top", "preferences": {}},
                "selected_sites": ["myntra", "ajio", "amazon_in", "flipkart"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert vis_resp.status == 200
        vis_data = await vis_resp.json()
        assert isinstance(vis_data["designs"], list)
        assert len(vis_data["designs"]) >= 1
        assert vis_data["designs"][0]["clean_query"]
    finally:
        await client.close()
