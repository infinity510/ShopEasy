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
    finally:
        await client.close()
