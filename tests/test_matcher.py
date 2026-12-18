"""Tests for keyword, prefix, typo-tolerant, and synonym matching across catalog searches."""

from __future__ import annotations

from pathlib import Path
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.engine.matcher import match_score
from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_matcher_handles_prefixes_typos_and_synonyms() -> None:
    assert match_score("rice", "India Gate Classic Basmati Rice (5 kg)") >= 0.85
    assert match_score("ric", "India Gate Classic Basmati Rice (5 kg)") >= 0.70
    assert match_score("basamti", "Daawat Rozana Gold Basmati Rice (5 kg)") >= 0.70
    assert match_score("chawal", "India Gate Classic Basmati Rice (5 kg)", ["rice", "chawal"]) >= 0.85
    assert match_score("flour", "Aashirvaad Shudh Chakki Whole Wheat Atta (10 kg)") >= 0.55
    assert match_score("earbuds", "boAt Airdopes 141 ANC TWS Earbuds") >= 0.85
    # Single-letter tokens like "s" (from "Men's", "Levi's") must never match "sugar"
    assert match_score("sugar", "U.S. Polo Assn. Pure Cotton Crew Neck T-Shirt", ["tshirt", "Fashion"]) < 0.35
    assert match_score("sugar", "Nike Air Force 1 '07 Men's Sneakers (White)", ["shoes", "Fashion"]) < 0.35
    # Specific grocery items must never cross-match unrelated groceries via category aliases
    assert match_score("rice", "Tata Salt Vacuum Evaporated Iodised Salt (1 kg)", ["salt", "namak", "grocery"]) < 0.35
    assert match_score("india gate basmati rice 1kg", "Tata Salt Vacuum Evaporated Iodised Salt (1 kg)", ["salt", "1kg salt", "grocery"]) < 0.35
    assert match_score("sugar", "Amul Taaza Toned Milk (1 L Tetra Pack)", ["milk", "dairy", "grocery"]) < 0.35
    # Besan must not cross-match wheat flour / maida / pizza flour, and paneer must not match cheese
    assert match_score("besan", "Sakas Sihor Wheat Flour 1 kg Carton") < 0.35
    assert match_score("besan", "VFPL Maida 500 g") < 0.35
    assert match_score("besan", "TWF Neapolitan Pizza Flour 1 kg") < 0.35
    assert match_score("besan", "Tata Sampann 100% Chana Dal Fine Besan (1 kg)") >= 0.85
    assert match_score("paneer", "Amul Processed Cheese 200 g") < 0.35

    from app.agent_search import _clean_resolved_intent, classify_product_category

    assert _clean_resolved_intent("ambiguous", fallback="fresh apple") == "fresh apple"
    assert not classify_product_category("fresho! Royal Gala Apple 4 pcs")["category_group"].startswith("electronics")


async def test_rice_and_similar_keyword_searches_via_api(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "search.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        # 1. User searches "rice" at Bengaluru 560043 across popular sites
        resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "rice", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in", "zepto", "blinkit", "bigbasket"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert resp.status == 200
        data = await resp.json()
        prod = data["products"][0]
        assert prod["eligible_offers"] > 5
        assert prod["best_overall"] is not None
        assert set(prod["available_brands"]) >= {"India Gate", "Daawat", "24 Mantra"}

        # 2. Typo & synonym search ("basamti", "chai", "flour")
        for kw in ("basamti", "chai", "flour"):
            r = await client.post(
                "/api/compare",
                json={
                    "products": [{"name": kw, "quantity": 1}],
                    "selected_sites": ["flipkart", "amazon_in", "zepto", "blinkit", "bigbasket"],
                    "location": {"pincode": "560043", "city": "Bengaluru"},
                },
            )
            assert r.status == 200
            d = await r.json()
            assert d["products"][0]["eligible_offers"] > 0, f"Expected matches for '{kw}'"

        # 3. Electronics-only sites selected while searching "rice" returns suggested_sites
        el_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "rice", "quantity": 1}],
                "selected_sites": ["croma", "reliance_digital", "vijay_sales"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert el_resp.status == 200
        el_prod = (await el_resp.json())["products"][0]
        assert "zepto" in el_prod["suggested_sites"]
        assert "blinkit" in el_prod["suggested_sites"]
        assert "bigbasket" in el_prod["suggested_sites"]

        # 4. Everyday fashion/accessory keywords ("tshirt", "jeans", "backpack") across deliverable sites
        for kw in ("tshirt", "t-shirt", "jeans", "backpack"):
            r_apparel = await client.post(
                "/api/compare",
                json={
                    "products": [{"name": kw, "quantity": 1}],
                    "selected_sites": [
                        "flipkart",
                        "amazon_in",
                        "myntra",
                        "ajio",
                        "meesho",
                        "zepto",
                        "blinkit",
                    ],
                    "location": {"pincode": "560043", "city": "Bengaluru"},
                },
            )
            assert r_apparel.status == 200
            ap_data = await r_apparel.json()
            assert ap_data["products"][0]["eligible_offers"] > 0, f"Expected matches for '{kw}'"

        # 5. Hinglish phrases ("khane ka tel", "gehu ka atta", "daudne ke jute", "chaipatti", "pitthu bag")
        for hinglish in ("khane ka tel", "gehu ka atta", "daudne ke jute", "chaipatti", "pitthu bag"):
            r_hi = await client.post(
                "/api/compare",
                json={
                    "products": [{"name": hinglish, "quantity": 1}],
                    "selected_sites": [
                        "flipkart",
                        "amazon_in",
                        "myntra",
                        "bigbasket",
                        "zepto",
                        "blinkit",
                        "jiomart",
                    ],
                    "location": {"pincode": "560043", "city": "Bengaluru"},
                },
            )
            assert r_hi.status == 200
            hi_data = await r_hi.json()
            assert hi_data["products"][0]["eligible_offers"] > 0, f"Expected Hinglish match for '{hinglish}'"

        # 6. Natural budget-qualified & colloquial queries ("wireless earbuds under 2000", "good cotton black tshirt", "namak")
        for nat_q in ("wireless earbuds under 2000", "good cotton black tshirt", "namak"):
            r_nat = await client.post(
                "/api/compare",
                json={
                    "products": [{"name": nat_q, "quantity": 1}],
                    "selected_sites": ["flipkart", "amazon_in", "myntra", "bigbasket", "zepto", "jiomart"],
                    "location": {"city": "Bengaluru"},
                },
            )
            assert r_nat.status == 200
            nat_prod = (await r_nat.json())["products"][0]
            assert nat_prod["eligible_offers"] > 0, f"Expected match for '{nat_q}'"
            if "under 2000" in nat_q:
                assert nat_prod["query"]["max_budget"] == 2000.0
                assert all(
                    o["effective_unit_cost"] <= 2000.0
                    for o in nat_prod["offers"]
                    if not o["filtered_out"]
                )

        # 7. Brand + pack-weight specific search isolates matching brand and pack size cleanly
        r_ig = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "india gate basmati rice 1kg", "preferences": {"weight": "1 kg"}, "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in", "bigbasket", "milkbasket", "dmart_ready", "jiomart"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert r_ig.status == 200
        ig_prod = (await r_ig.json())["products"][0]
        ig_eligible = [o for o in ig_prod["offers"] if not o["filtered_out"]]
        assert len(ig_eligible) >= 5
        assert all(o["offer"]["brand"] == "India Gate" for o in ig_eligible)
        assert all(o["offer"]["pack_weight_label"] == "1 kg" for o in ig_eligible)
        fk_ig = next(o for o in ig_eligible if o["offer"]["site_id"] == "flipkart")
        assert "/p/" in fk_ig["offer"]["product_url"]
        assert fk_ig["offer"]["price_source_label"] == "Catalog Estimate"

        # 8. Core Indian staples match exact products without cross-item contamination
        staple_expectations = [
            ("besan", "Tata Sampann 100% Chana Dal Fine Besan", ("Tata Tea", "American Tourister")),
            ("ghee", "Amul Pure Cow Ghee", ("Tea", "Sugar")),
            ("paneer", "Amul Fresh Malai Paneer", ("Tea", "Sugar")),
            ("makkhan", "Amul Pasteurised Butter", ("Tea", "Sugar")),
            ("sarson ka tel", "Fortune Premium Kachi Ghani Mustard Oil", ("Shampoo", "Tea")),
            ("poha", "Tata Sampann High in Fibre Thick Poha", ("Tea", "Rice")),
            ("sooji", "Rajdhani Sooji", ("Tea", "Atta")),
        ]
        for query_text, expected_substr, forbidden_terms in staple_expectations:
            r_staple = await client.post(
                "/api/compare",
                json={
                    "products": [{"name": query_text, "quantity": 1}],
                    "selected_sites": ["flipkart", "amazon_in", "bigbasket", "blinkit", "zepto", "jiomart"],
                    "location": {"pincode": "560043", "city": "Bengaluru"},
                },
            )
            assert r_staple.status == 200
            staple_prod = (await r_staple.json())["products"][0]
            assert staple_prod["eligible_offers"] >= 3, f"Expected >=3 offers for '{query_text}'"
            titles = [o["offer"]["product_title"] for o in staple_prod["offers"] if not o["filtered_out"]]
            assert any(expected_substr in title for title in titles), f"Missing '{expected_substr}' in {titles}"
            for forbidden in forbidden_terms:
                assert all(forbidden not in title for title in titles), f"Unexpected '{forbidden}' for '{query_text}': {titles}"

        # 9. Unlisted products return 0 hallucinated catalog offers and provide clickable direct store links
        for unlisted_query, expected_site_ids in [
            ("organic chia seeds", {"flipkart", "amazon_in", "bigbasket", "blinkit", "zepto", "jiomart"}),
            ("casio g-shock", {"flipkart", "amazon_in", "croma"}),
            ("apple 1kg", {"flipkart", "amazon_in", "bigbasket", "blinkit", "zepto", "jiomart"}),
            ("fresh shimla apple", {"flipkart", "amazon_in", "bigbasket", "blinkit", "zepto", "jiomart"}),
        ]:
            r_unlisted = await client.post(
                "/api/compare",
                json={
                    "products": [{"name": unlisted_query, "quantity": 1}],
                    "selected_sites": ["flipkart", "amazon_in", "bigbasket", "blinkit", "zepto", "jiomart", "croma"],
                    "location": {"pincode": "560043", "city": "Bengaluru"},
                },
            )
            assert r_unlisted.status == 200
            unlisted_prod = (await r_unlisted.json())["products"][0]
            assert unlisted_prod["total_offers"] == 0, f"Expected no false match for '{unlisted_query}', got {unlisted_prod['offers']}"
            link_sites = {link["site_id"] for link in unlisted_prod["direct_store_links"]}
            assert expected_site_ids.issubset(link_sites)
            assert all(link["url"].startswith("https://") for link in unlisted_prod["direct_store_links"])

        # 10. Pack unit tokens ('1kg', '500g') must never match unrelated staples
        assert match_score("apple 1kg", "Tata Salt Vacuum Evaporated Iodised Salt (1 kg)") < 0.20
    finally:
        await client.close()


async def test_ai_disambiguation_separates_fruit_apple_from_apple_electronics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    import httpx
    from aiohttp.test_utils import TestClient, TestServer
    from app.main import create_app

    monkeypatch.setenv("GEMINI_API_KEY", "")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "openrouter.ai/api/v1/chat/completions" in url:
            body = json.loads(request.content.decode("utf-8"))
            txt = body["messages"][-1]["content"]
            if "Classify each Indian shopping" in txt:
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        [
                                            {
                                                "category_group": "groceries_staples",
                                                "corrected_query": "apple",
                                                "defaults": {},
                                                "resolved_intent": "fresh apple fruit",
                                                "is_ambiguous": True,
                                                "intent_options": [
                                                    {
                                                        "label": "Fresh Apples (Fruit)",
                                                        "query": "fresh apple fruit",
                                                        "category_group": "groceries_staples",
                                                    },
                                                    {
                                                        "label": "Apple Electronics",
                                                        "query": "Apple electronics",
                                                        "category_group": "electronics_storage",
                                                    },
                                                ],
                                            }
                                        ]
                                    )
                                }
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "matching_keys": [],
                                        "intended_category_group": "groceries_staples",
                                        "resolved_intent": "fresh apple fruit",
                                        "is_ambiguous": True,
                                        "intent_options": [
                                            {
                                                "label": "Fresh Apples (Fruit)",
                                                "query": "fresh apple fruit",
                                                "category_group": "groceries_staples",
                                            },
                                            {
                                                "label": "Apple Electronics (iPhone, Watch, MacBook)",
                                                "query": "Apple electronics",
                                                "category_group": "general",
                                            },
                                        ],
                                        "note": "Showing grocery store links for fresh apples. Switch to Apple Electronics anytime.",
                                    }
                                )
                            }
                        }
                    ]
                },
            )
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app(db_path=tmp_path / "disambig.db", llm_http_client=mock_http)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        await client.post(
            "/api/settings",
            json={"clear_llm_keys": True},
        )
        await client.post(
            "/api/settings",
            json={"openrouter_api_key": "or_test_free_1234"},
        )

        # Analyze detects ambiguity cleanly across OpenRouter Free without hardcoding
        r_an = await client.post(
            "/api/search/analyze",
            json={"products": [{"name": "apple", "quantity": 1}], "location": {"pincode": "560043"}},
        )
        assert r_an.status == 200
        an = await r_an.json()
        assert an["provider"] == "openrouter_free"
        item = an["products"][0]
        assert item["is_ambiguous"] is True
        assert item["intent_options"][1]["query"] == "Apple"
        assert item["intent_options"][1]["category_group"] == "electronics_storage"

        # Default compare for bare 'apple' rejects Apple iPhone & provides grocery store links + switcher
        r_fruit = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "apple", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in", "bigbasket", "blinkit", "croma"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert r_fruit.status == 200
        fruit_prod = (await r_fruit.json())["products"][0]
        assert fruit_prod["total_offers"] == 0
        assert len(fruit_prod["intent_choices"]) == 2
        assert "croma" not in {l["site_id"] for l in fruit_prod["direct_store_links"]}
        assert {"bigbasket", "blinkit", "flipkart", "amazon_in"}.issubset(
            {l["site_id"] for l in fruit_prod["direct_store_links"]}
        )

        # Explicitly choosing Apple Electronics switches cleanly to Apple devices
        r_elec = await client.post(
            "/api/compare",
            json={
                "products": [
                    {
                        "name": "Apple",
                        "category_group": "electronics_storage",
                        "resolved_intent": "Apple Electronics",
                        "quantity": 1,
                    }
                ],
                "selected_sites": ["flipkart", "amazon_in", "croma"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert r_elec.status == 200
        elec_prod = (await r_elec.json())["products"][0]
        assert elec_prod["eligible_offers"] > 0
        assert any("Apple" in o["offer"]["product_title"] for o in elec_prod["offers"])
    finally:
        await client.close()
        await mock_http.aclose()


async def test_all_21_stores_work_without_product_not_found_errors(tmp_path: Path) -> None:
    from app.config import DEFAULT_SITES
    from app.connectors.serpapi_shopping import match_site
    from app.models import MarketplaceInfo

    site_map = {s["id"]: MarketplaceInfo(**s) for s in DEFAULT_SITES}
    assert match_site("tatacliq.com", "https://www.google.com/shopping", site_map).id == "tata_cliq"
    assert match_site("D-Mart", "https://www.dmart.in/product/123", site_map).id == "dmart_ready"
    assert match_site("Nykaa Fashion", "https://www.nykaafashion.com/p/1", site_map).id == "nykaa"
    assert match_site("BB Daily", "https://www.bigbasket.com/pd/1", site_map).id == "bigbasket"
    assert match_site("FirstCry India", "https://www.firstcry.com/p/1", site_map).id == "firstcry"
    assert match_site("Country Delight", "https://countrydelight.in/ghee", site_map).id == "country_delight"
    assert match_site("Reliance JioMart", "https://www.jiomart.com/p/1", site_map).id == "jiomart"
    # Short ambiguous strings must never mis-map onto JioMart/BigBasket
    assert match_site("Mart", "https://example.com", site_map) is None

    store_cases = {
        "flipkart": ("besan", {"pincode": "560043", "city": "Bengaluru"}),
        "amazon_in": ("besan", {"pincode": "560043", "city": "Bengaluru"}),
        "milkbasket": ("milk", {"pincode": "560043", "city": "Bengaluru"}),
        "dmart_ready": ("besan", {"pincode": "560043", "city": "Bengaluru"}),
        "country_delight": ("ghee", {"pincode": "560043", "city": "Bengaluru"}),
        "zepto": ("besan", {"pincode": "560043", "city": "Bengaluru"}),
        "blinkit": ("besan", {"pincode": "560043", "city": "Bengaluru"}),
        "swiggy_instamart": ("besan", {"pincode": "560043", "city": "Bengaluru"}),
        "bigbasket": ("besan", {"pincode": "560043", "city": "Bengaluru"}),
        "croma": ("iphone", {"pincode": "560043", "city": "Bengaluru"}),
        "reliance_digital": ("iphone", {"pincode": "560043", "city": "Bengaluru"}),
        "vijay_sales": ("iphone", {"pincode": "302001", "city": "Jaipur"}),
        "tata_cliq": ("kurta", {"pincode": "560043", "city": "Bengaluru"}),
        "jiomart": ("besan", {"pincode": "560043", "city": "Bengaluru"}),
        "meesho": ("kurta", {"pincode": "560043", "city": "Bengaluru"}),
        "snapdeal": ("kurta", {"pincode": "560043", "city": "Bengaluru"}),
        "myntra": ("kurta", {"pincode": "560043", "city": "Bengaluru"}),
        "ajio": ("kurta", {"pincode": "560043", "city": "Bengaluru"}),
        "nykaa": ("kurta", {"pincode": "560043", "city": "Bengaluru"}),
        "purplle": ("serum", {"pincode": "560043", "city": "Bengaluru"}),
        "firstcry": ("diapers", {"pincode": "560043", "city": "Bengaluru"}),
    }
    assert set(store_cases.keys()) == set(site_map.keys())

    app = create_app(db_path=tmp_path / "all_21_stores.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        for site_id, (q, loc) in store_cases.items():
            resp = await client.post(
                "/api/compare",
                json={"products": [{"name": q, "quantity": 1}], "selected_sites": [site_id], "location": loc},
            )
            assert resp.status == 200
            prod = (await resp.json())["products"][0]
            assert prod["eligible_offers"] >= 1, f"Expected >=1 eligible offer on {site_id} for {q!r}"
            assert not any("no matching products" in w.lower() for w in prod["warnings"])

            # Unlisted item never shows a 'No matching products found' error and always returns store search links
            unlisted_resp = await client.post(
                "/api/compare",
                json={
                    "products": [{"name": "exotic dragonfruit", "quantity": 1}],
                    "selected_sites": [site_id],
                    "location": loc,
                },
            )
            assert unlisted_resp.status == 200
            unlisted = (await unlisted_resp.json())["products"][0]
            assert not any("no matching products" in w.lower() for w in unlisted["warnings"])
            assert not any("none matched your currently selected stores" in w.lower() for w in unlisted["warnings"])
            assert len(unlisted["direct_store_links"]) >= 1
            assert all(lnk["url"].startswith("https://") for lnk in unlisted["direct_store_links"])
    finally:
        await client.close()
