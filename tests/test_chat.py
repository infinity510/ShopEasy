"""Tests for bottom-right shopping chatbot and free LLM integrations (Gemini, Groq, Ollama, Built-in)."""

from __future__ import annotations

from pathlib import Path
import json
import httpx
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_builtin_chatbot_answers_grounded_questions(tmp_path: Path) -> None:
    # Mock transport that refuses connections so Ollama probe fails fast and uses Built-in Assistant
    def fail_transport(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("No local Ollama in unit test", request=request)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(fail_transport))
    app = create_app(db_path=tmp_path / "chat_builtin.db", llm_http_client=mock_http)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "rice", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in", "zepto", "blinkit", "bigbasket"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert cmp_resp.status == 200
        cid = (await cmp_resp.json())["comparison_id"]

        for q, expected_word in [
            ("Which option is best overall?", "₹"),
            ("What is the cheapest price?", "lowest landed cost"),
            ("Does it deliver fast to my pincode?", "Bengaluru"),
            ("Compare Flipkart vs Amazon.in", "Flipkart"),
            ("How are scores calculated?", "Bayesian"),
        ]:
            r = await client.post("/api/chat", json={"message": q, "comparison_id": cid})
            assert r.status == 200
            data = await r.json()
            assert data["provider"] == "builtin"
            assert expected_word.lower() in data["reply"].lower()
    finally:
        await client.close()
        await mock_http.aclose()


async def test_gemini_groq_and_ollama_free_llm_providers_and_fallback(tmp_path: Path) -> None:
    seen_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "generativelanguage.googleapis.com/v1/interactions" in url:
            body = json.loads(request.content.decode("utf-8"))
            seen_models.append(body["model"])
            assert "Bengaluru" in body["system_instruction"]
            if request.headers.get("x-goog-api-key") == "bad_key":
                return httpx.Response(429, json={"error": "rate_limited"})
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {"type": "text", "text": "Gemini recommends Amazon.in based on your data."}
                            ],
                        }
                    ],
                },
            )
        if "api.groq.com/openai/v1/chat/completions" in url:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": "Groq says Flipkart SuperComNet is cheapest."}}
                    ]
                },
            )
        if url.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "llama3.2:latest"}]})
        if url.endswith("/api/chat"):
            return httpx.Response(
                200,
                json={"message": {"content": "Ollama local model says Zepto delivers today."}},
            )
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app(db_path=tmp_path / "chat_llm.db", llm_http_client=mock_http)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "Sony WH-1000XM5", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in", "zepto"],
                "location": {"pincode": "560001", "city": "Bengaluru"},
            },
        )
        cid = (await cmp_resp.json())["comparison_id"]

        # 1. Gemini Free key
        from app.main import DB_KEY

        app[DB_KEY].set_setting("gemini_api_key", "valid_gemini_1234")
        assert (await (await client.get("/api/settings")).json())["settings"]["has_gemini_key"] is True
        g_chat = await (
            await client.post("/api/chat", json={"message": "Best deal?", "comparison_id": cid})
        ).json()
        assert g_chat["provider"] == "gemini_free"
        assert "Gemini recommends" in g_chat["reply"]
        assert seen_models[-1] == "gemini-3.5-flash-lite"

        # 2. Gemini fails (429) + Groq key configured -> falls over to Groq Free
        app[DB_KEY].set_setting("gemini_api_key", "bad_key")
        app[DB_KEY].set_setting("groq_api_key", "gsk_valid_9999")
        q_chat = await (
            await client.post("/api/chat", json={"message": "Cheapest?", "comparison_id": cid})
        ).json()
        assert q_chat["provider"] == "groq_free"
        assert "Groq says" in q_chat["reply"]

        # 3. Clear cloud keys -> auto-detects local Ollama when available
        app[DB_KEY].delete_setting("gemini_api_key")
        app[DB_KEY].delete_setting("groq_api_key")
        app[DB_KEY].delete_setting("openrouter_api_key")
        o_chat = await (
            await client.post("/api/chat", json={"message": "Fastest?", "comparison_id": cid})
        ).json()
        assert o_chat["provider"] == "ollama_local"
        assert "Ollama local" in o_chat["reply"]
    finally:
        await client.close()
        await mock_http.aclose()


async def test_openrouter_free_and_serper_live_shopping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Ensure env Gemini key doesn't intercept OpenRouter test
    monkeypatch.setenv("GEMINI_API_KEY", "")

    def llm_handler(request: httpx.Request) -> httpx.Response:
        if "openrouter.ai/api/v1/chat/completions" in str(request.url):
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == "openrouter/free"
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "OpenRouter recommends BigBasket for Fresh Shimla Apples."}}]},
            )
        return httpx.Response(404)

    def shop_handler(request: httpx.Request) -> httpx.Response:
        if "google.serper.dev/shopping" in str(request.url):
            body = json.loads(request.content.decode("utf-8"))
            assert body["gl"] == "in"
            q = body["q"]
            if "timeout" in q:
                raise httpx.ReadTimeout("")
            if "variantonly" in q:
                if "500 g" in q:
                    return httpx.Response(
                        200,
                        json={
                            "shopping": [
                                {"title": "Kashmiri VariantOnly Apples (500 g)", "source": "JioMart Grocery", "price": "₹120"}
                            ]
                        },
                    )
                return httpx.Response(
                    200,
                    json={
                        "shopping": [
                            {"title": "Kashmiri VariantOnly Apples", "source": "Zepto", "price": "₹160"},
                            {"title": "Kashmiri VariantOnly Apples (1 kg)", "source": "BB Now", "price": "₹210"},
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "shopping": [
                        {
                            "title": "Fresh Shimla Apples (1 kg)",
                            "source": "BigBasket",
                            "link": "https://www.bigbasket.com/pd/10000005/fresho-apple-shimla/",
                            "price": "₹169",
                            "originalPrice": "₹210",
                            "delivery": "Free delivery in 1h ₹199+",
                            "rating": 4.4,
                            "ratingCount": 1450,
                        },
                        {
                            "title": "Fresh Shimla Apples (1 kg)",
                            "source": "BigBasket",
                            "link": "https://www.bigbasket.com/pd/10000005/fresho-apple-shimla/",
                            "price": "₹169",
                        },
                        {
                            "title": "Shimla Royal Apples (500 g)",
                            "source": "Zepto",
                            "link": None,
                            "price": "₹95",
                        },
                        {
                            "title": "Shimla Royal Apples (1 kg)",
                            "source": "Amazon.in",
                            "link": "https://www.google.com/search?ibp=oshop&q=shimla",
                            "price": "₹185",
                            "delivery": "Free delivery",
                            "rating": 4.3,
                            "ratingCount": 620,
                        },
                        {
                            "title": "Unrelated Whole Wheat Flour (1 kg)",
                            "source": "Amazon.in",
                            "link": "https://www.amazon.in/dp/B00FLOUR99",
                            "price": "₹55",
                        },
                    ]
                },
            )
        return httpx.Response(404)

    llm_client = httpx.AsyncClient(transport=httpx.MockTransport(llm_handler))
    shop_client = httpx.AsyncClient(transport=httpx.MockTransport(shop_handler))
    app = create_app(
        db_path=tmp_path / "openrouter_serper.db",
        llm_http_client=llm_client,
        shopping_http_client=shop_client,
    )
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        from app.main import DB_KEY

        app[DB_KEY].set_setting("openrouter_api_key", "sk-or-test-5678")
        app[DB_KEY].set_setting("serper_key", "serper-test-9012")
        s_resp = await client.get("/api/settings")
        assert s_resp.status == 200
        pub = (await s_resp.json())["settings"]
        assert pub["has_openrouter_key"] is True
        assert pub["openrouter_key_masked"] == "••••5678"
        assert pub["has_serper_key"] is True
        assert pub["serper_key_masked"] == "••••9012"

        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "fresh shimla apple 1kg", "quantity": 1}],
                "selected_sites": ["bigbasket", "amazon_in", "zepto"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert cmp_resp.status == 200
        cmp_data = await cmp_resp.json()
        assert "live_api" in cmp_data["data_sources_used"]
        prod = cmp_data["products"][0]
        assert prod["eligible_offers"] == 3
        titles = [o["offer"]["product_title"] for o in prod["offers"]]
        assert all("Wheat Flour" not in t for t in titles)
        zepto_offer = next(o for o in prod["offers"] if o["offer"]["site_id"] == "zepto")
        assert zepto_offer["offer"]["product_url"].startswith("https://www.zepto")
        assert "kg" not in zepto_offer["offer"]["product_url"].lower()
        assert zepto_offer["offer"]["pack_weight_label"] == "500 g"
        amz_offer = next(o for o in prod["offers"] if o["offer"]["site_id"] == "amazon_in")
        assert amz_offer["offer"]["product_url"].startswith("https://www.amazon.in/")
        assert prod["best_overall"]["offer"]["site_id"] == "bigbasket"
        assert prod["best_overall"]["effective_unit_cost"] == 169.0
        assert prod["best_overall"]["offer"]["mrp"] == 210.0
        assert prod["best_overall"]["offer"]["delivery_days"] == 0
        assert prod["best_overall"]["offer"]["price_source_label"] == "Live Store Quote"

        chat_resp = await (
            await client.post("/api/chat", json={"message": "Which is cheapest?", "comparison_id": cmp_data["comparison_id"]})
        ).json()
        assert chat_resp["provider"] == "openrouter_free"
        assert "OpenRouter recommends" in chat_resp["reply"]

        # Verify Serper variant fallback + suggested_sites (JioMart, BB Now -> BigBasket)
        var_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "variantonly apples", "variant": "500 g", "quantity": 1}],
                "selected_sites": ["zepto", "flipkart"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert var_resp.status == 200
        var_prod = (await var_resp.json())["products"][0]
        assert var_prod["eligible_offers"] == 1
        assert var_prod["offers"][0]["offer"]["site_id"] == "zepto"
        assert set(var_prod["suggested_sites"]) >= {"jiomart", "bigbasket"}

        # Verify Serper live quote overrides stale demo catalog price for the same store
        live_pref_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "fresh shimla apple 1kg", "quantity": 1}],
                "selected_sites": ["bigbasket"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert live_pref_resp.status == 200
        live_offers = (await live_pref_resp.json())["products"][0]["offers"]
        assert all(o["offer"]["source_mode"] == "live_api" for o in live_offers)

        # Verify transient Serper timeout never shows scary API warnings when catalog deals match
        timeout_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "besan", "variant": "timeout", "quantity": 1}],
                "selected_sites": ["bigbasket", "flipkart"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert timeout_resp.status == 200
        timeout_prod = (await timeout_resp.json())["products"][0]
        assert timeout_prod["eligible_offers"] >= 2
        assert not any("Serper" in w or "temporarily unavailable" in w for w in timeout_prod["warnings"])

        # Verify internal category IDs like 'groceries_staples' never leak into direct store URLs
        leak_resp = await client.post(
            "/api/compare",
            json={
                "products": [
                    {
                        "name": "exotic heirloom dragonfruit",
                        "category_group": "groceries_staples",
                        "resolved_intent": "groceries_staples",
                        "quantity": 1,
                    }
                ],
                "selected_sites": ["zepto"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert leak_resp.status == 200
        leak_links = (await leak_resp.json())["products"][0]["direct_store_links"]
        assert leak_links and "groceries_staples" not in leak_links[0]["url"]
        assert "dragonfruit" in leak_links[0]["url"]

        # Verify resolved_intent live Serper retry finds fresh apples instead of showing product-not-found
        async def apple_shop_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            q = body.get("q", "")
            if q.lower() == "apple":
                return httpx.Response(
                    200,
                    json={
                        "shopping": [
                            {"title": "Apple iPhone 16 (128GB)", "source": "Flipkart", "price": "₹74,900"},
                            {"title": "Apple Watch Series 10", "source": "Croma", "price": "₹46,900"},
                        ]
                    },
                )
            if "fresh apple fruit" in q.lower():
                return httpx.Response(
                    200,
                    json={
                        "shopping": [
                            {
                                "title": "Apple Shimla 1 kg (Value Pack)",
                                "source": "JioMart Grocery",
                                "link": "https://www.jiomart.com/p/groceries/apple-shimla-1kg/123",
                                "price": "₹99",
                            },
                            {
                                "title": "fresho! Royal Gala Apple 4 pcs",
                                "source": "BigBasket",
                                "link": "https://www.bigbasket.com/pd/10000005/fresho-apple/",
                                "price": "₹169",
                            },
                        ]
                    },
                )
            return httpx.Response(200, json={"shopping": []})

        apple_shop = httpx.AsyncClient(transport=httpx.MockTransport(apple_shop_handler))
        apple_app = create_app(db_path=tmp_path / "apple_retry.db", shopping_http_client=apple_shop)
        apple_client = TestClient(TestServer(apple_app))
        await apple_client.start_server()
        try:
            apple_app[DB_KEY].set_setting("serper_key", "serper-test-apple")
            apple_resp = await apple_client.post(
                "/api/compare",
                json={
                    "products": [
                        {
                            "name": "apple",
                            "category_group": "groceries_staples",
                            "resolved_intent": "fresh apple fruit",
                            "quantity": 1,
                        }
                    ],
                    "selected_sites": ["jiomart", "bigbasket", "flipkart"],
                    "location": {"pincode": "560043", "city": "Bengaluru"},
                },
            )
            assert apple_resp.status == 200
            ap = (await apple_resp.json())["products"][0]
            assert ap["eligible_offers"] == 2
            titles = {o["offer"]["product_title"] for o in ap["offers"]}
            assert "Apple Shimla 1 kg (Value Pack)" in titles
            assert "fresho! Royal Gala Apple 4 pcs" in titles
            assert not any("no matching products" in w.lower() or "none matched" in w.lower() for w in ap["warnings"])
        finally:
            await apple_client.close()
            await apple_shop.aclose()

        # Verify Google Web-Index store fallback extracts Blinkit/BigBasket indexed prices & direct URLs
        from app.connectors.serper_shopping import _extract_web_price_and_mrp

        assert _extract_web_price_and_mrp(
            "Daawat Rozana Gold Basmati Rice (Medium Grain). Select Unit. 1 kg. ₹124. MRP ₹125. 22% OFF. 2 x 1 kg. ₹193.",
            "1 kg",
        ) == (124.0, 125.0, "1 kg")
        assert _extract_web_price_and_mrp(
            "Fortune 100% Chana Dal Besan (1 kg) 12 mins 24% OFF ₹68 MRP ₹90.",
            "1 kg",
            query_name="besan",
        ) == (68.0, 90.0, "1 kg")
        # Must ignore 'People Also Bought' carousel prices like '500 g. Desi Tomato ... ₹21' when querying paneer
        assert _extract_web_price_and_mrp(
            "Heritage Fresh Paneer ... Country Delight 40 g Paneer. 8 mins. ₹136. ... 500 g. Desi Tomato (Tamatar). 8 mins. 16% OFF. ₹21. MRP ₹25.",
            "500 g",
            query_name="paneer",
        )[:2] == (136.0, None)
        assert _extract_web_price_and_mrp(
            "Buy Daawat Rozana Super Basmati Rice for Rs.75 online. 1 kg (₹72/1kg) 5 kg (₹85/1kg)",
            "1 kg",
        )[:2] == (75.0, None)
        assert _extract_web_price_and_mrp("Daawat Rozana Gold 1 kg ₹12400₹12400")[:2] == (None, None)

        from app.connectors.demo_catalog import build_store_search_url

        zepto_url = build_store_search_url("zepto", "Farmley California Almonds 1 kg")
        assert zepto_url == "https://www.zepto.com/search?query=Farmley+California+Almonds"
        assert "+kg" not in zepto_url

        async def web_index_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            q = body.get("q", "")
            if "/shopping" in str(request.url):
                return httpx.Response(200, json={"shopping": []})
            if "site:zepto.com" in q:
                return httpx.Response(
                    200,
                    json={
                        "organic": [
                            {
                                "title": "Farmley Premium California Almonds (Badam) - Zepto",
                                "link": "https://www.zepto.com/pn/farmley-premium-california-almonds-badam/pvid/3f4492da-fe0a-411b-9e6c-eb6328850feb?srsltid=abc",
                                "snippet": "Net quantity - 1 pack (1 kg) ₹840 MRP ₹1359.",
                            },
                            {
                                "title": "Farmley California Almonds - Zepto",
                                "link": "https://www.zepto.com/pn/oos/pvid/000",
                                "snippet": "1 kg ₹799 Currently Out of Stock.",
                            },
                        ]
                    },
                )
            if "site:blinkit.com" in q:
                return httpx.Response(
                    200,
                    json={
                        "organic": [
                            {
                                "title": "Daawat Rozana Gold Basmati Rice (Medium Grain) Price",
                                "link": "https://blinkit.com/prn/daawat-rozana-gold-basmati-rice-tibar-medium-grain/prid/10973?srsltid=abc123",
                                "snippet": "Daawat Rozana Gold Basmati Rice. Select Unit. 1 kg. ₹124. MRP ₹125. 22% OFF. 2 x 1 kg. ₹193.",
                            }
                        ]
                    },
                )
            if "site:bigbasket.com" in q:
                return httpx.Response(
                    200,
                    json={
                        "organic": [
                            {
                                "title": "Daawat Rozana Gold Basmati Rice 1 kg Pouch",
                                "link": "https://www.bigbasket.com/pd/255849/daawat-basmati-rice-rozana-gold-1-kg-pouch/",
                                "rating": 4.0,
                                "ratingCount": 9782,
                                "snippet": "Rs 114 Pouch MRP: Rs 125.",
                            }
                        ]
                    },
                )
            return httpx.Response(200, json={"organic": []})

        idx_shop = httpx.AsyncClient(transport=httpx.MockTransport(web_index_handler))
        idx_app = create_app(db_path=tmp_path / "web_index.db", shopping_http_client=idx_shop)
        idx_client = TestClient(TestServer(idx_app))
        await idx_client.start_server()
        try:
            idx_app[DB_KEY].set_setting("serper_key", "serper-test-idx")
            idx_resp = await idx_client.post(
                "/api/compare",
                json={
                    "products": [{"name": "Daawat Rozana Gold Basmati Rice 1 kg", "preferences": {"weight": "1 kg"}, "quantity": 1}],
                    "selected_sites": ["blinkit", "bigbasket"],
                    "location": {"pincode": "560043", "city": "Bengaluru"},
                },
            )
            assert idx_resp.status == 200
            idx_prod = (await idx_resp.json())["products"][0]
            by_site = {o["offer"]["site_id"]: o["offer"] for o in idx_prod["offers"] if not o["filtered_out"]}
            assert by_site["blinkit"]["source_mode"] == "live_api"
            assert by_site["blinkit"]["price_source_label"] == "Store Index Quote"
            assert by_site["blinkit"]["listed_price"] == 124.0
            assert by_site["blinkit"]["mrp"] == 125.0
            assert by_site["blinkit"]["product_url"] == "https://blinkit.com/prn/daawat-rozana-gold-basmati-rice-tibar-medium-grain/prid/10973"
            assert by_site["bigbasket"]["listed_price"] == 114.0
            assert by_site["bigbasket"]["product_review_count"] == 9782

            z_resp = await idx_client.post(
                "/api/compare",
                json={
                    "products": [{"name": "Farmley California Almonds 1 kg", "preferences": {"weight": "1 kg"}, "quantity": 1}],
                    "selected_sites": ["zepto"],
                    "location": {"pincode": "560043", "city": "Bengaluru"},
                },
            )
            assert z_resp.status == 200
            z_prod = (await z_resp.json())["products"][0]
            assert z_prod["eligible_offers"] == 1
            zo = z_prod["offers"][0]["offer"]
            assert zo["listed_price"] == 840.0
            assert zo["mrp"] == 1359.0
            assert zo["in_stock"] is True
            assert zo["product_url"] == "https://www.zepto.com/pn/farmley-premium-california-almonds-badam/pvid/3f4492da-fe0a-411b-9e6c-eb6328850feb"
        finally:
            await idx_client.close()
            await idx_shop.aclose()
    finally:
        await client.close()
        await llm_client.aclose()
        await shop_client.aclose()
