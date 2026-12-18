"""Verify HTML, CSS, and ES module static assets referenced by the frontend are served cleanly."""

from __future__ import annotations

import re
from pathlib import Path
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.main import STATIC_DIR, create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_index_and_all_static_modules_served(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "static_test.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        resp = await client.get("/")
        assert resp.status == 200
        assert "no-store" in resp.headers.get("Cache-Control", "")
        html = await resp.text()
        assert "ShopEasy" in html

        # Verify stylesheet & root entrypoint
        css_resp = await client.get("/static/styles.css")
        assert css_resp.status == 200
        assert "no-store" in css_resp.headers.get("Cache-Control", "")
        assert "text/css" in css_resp.headers.get("Content-Type", "")
        css_text = await css_resp.text()
        assert "/static/assets/hero-bg.jpg" in css_text
        assert "/static/assets/hero-bg-dark.jpg" in css_text

        for asset_name in (
            "hero-bg.jpg",
            "hero-bg-dark.jpg",
            "hero-showcase.jpg",
            "cat-groceries.jpg",
            "cat-fashion.jpg",
            "cat-electronics.jpg",
            "cat-beauty.jpg",
        ):
            asset_resp = await client.get(f"/static/assets/{asset_name}")
            assert asset_resp.status == 200, f"Missing static asset {asset_name}"
            assert "image/jpeg" in asset_resp.headers.get("Content-Type", "")

        js_resp = await client.get("/static/app.js")
        assert js_resp.status == 200
        app_js = await js_resp.text()

        # Verify every imported module in app.js and components/ resolves with HTTP 200
        rel_imports = re.findall(r'from\s+"(\./[^"]+)"', app_js)
        assert len(rel_imports) >= 8
        for rel in rel_imports:
            path = rel.lstrip("./")
            mod_resp = await client.get(f"/static/{path}")
            assert mod_resp.status == 200, f"Missing static module /static/{path}"
            assert "javascript" in mod_resp.headers.get("Content-Type", "")

        # Verify all files in static/components exist, are non-empty, and all relative imports resolve
        for comp_file in (STATIC_DIR / "components").glob("*.js"):
            comp_resp = await client.get(f"/static/components/{comp_file.name}")
            assert comp_resp.status == 200
            comp_text = await comp_resp.text()
            assert len(comp_text) > 50
            for sub_imp in re.findall(r'from\s+"(\.\.?/[^"]+)"', comp_text):
                resolved = (comp_file.parent / sub_imp).resolve()
                assert resolved.exists(), f"Broken import {sub_imp} in {comp_file.name}"

        pq_resp = await client.get("/static/components/productQueue.js")
        assert pq_resp.status == 200
        pq_text = await pq_resp.text()
        assert 'id="loc-pincode"' in pq_text
        assert 'id="btn-detect-loc"' in pq_text
        assert 'id="loc-city"' not in pq_text
        assert "QUICK_LOCATIONS" not in pq_text
        assert 'id="prod-qty-input"' not in pq_text
        assert 'data-action="inc"' not in pq_text
        assert 'data-action="dec"' not in pq_text
        assert "limited_stock_label" in pq_text
        assert "Quick Bundles" not in pq_text
        assert "search-stage-card" in pq_text
        assert "hero-banner-card" in pq_text
        assert "category-showcase-grid" in pq_text
        assert "/static/assets/hero-showcase.jpg" in pq_text
        assert "PIN Code or City" in pq_text
        assert "quick-example-chip" not in pq_text
        assert "Popular searches" not in pq_text
        assert "store-preview-strip" in pq_text
        assert 'replace(/\\D/g' not in pq_text

        site_resp = await client.get("/static/components/siteSelector.js")
        assert site_resp.status == 200
        site_text = await site_resp.text()
        assert "is_deliverable" in site_text
        assert "is_category_compatible" in site_text
        assert "btn-toggle-unavailable-sites" not in site_text
        assert "p.quantity > 1" in site_text
        assert "renderSiteMonogram" in site_text

        logos_resp = await client.get("/static/components/siteLogos.js")
        assert logos_resp.status == 200
        logos_text = await logos_resp.text()
        for sid in (
            "flipkart",
            "amazon_in",
            "milkbasket",
            "dmart_ready",
            "country_delight",
            "zepto",
            "blinkit",
            "swiggy_instamart",
            "bigbasket",
            "croma",
            "reliance_digital",
            "vijay_sales",
            "tata_cliq",
            "jiomart",
            "meesho",
            "snapdeal",
            "myntra",
            "ajio",
            "nykaa",
            "purplle",
            "firstcry",
        ):
            assert f"{sid}:" in logos_text
        assert "<svg" in logos_text

        # Ensure general-public UI hides developer/API key config sections
        for fname, forbidden in [
            ("settingsModal.js", ["set-serpapi", "set-gemini-key", "set-google-client-secret"]),
            ("authModal.js", ["auth-google-client-secret", "google-oauth-config-form"]),
            ("chatWidget.js", ["btn-chat-setup-llm"]),
        ]:
            txt = await (await client.get(f"/static/components/{fname}")).text()
            for marker in forbidden:
                assert marker not in txt, f"Unexpected API config marker '{marker}' in {fname}"

        # Verify India-only INR formatting and zero foreign currency options in frontend UI
        utils_text = await (await client.get("/static/utils.js")).text()
        for foreign in ("USD", "EUR", "€"):
            assert foreign not in utils_text
        settings_text = await (await client.get("/static/components/settingsModal.js")).text()
        for foreign in ("USD", "EUR", "€"):
            assert foreign not in settings_text
        assert "Country &amp; Currency" not in settings_text
        assert "Saved Custom Seller Quotes" not in settings_text
        assert 'id="pref-location-input"' in settings_text
        assert "Default Shopping Websites" in settings_text
        assert 'id="btn-save-preferences"' in settings_text
        assert "/api/location/resolve?q=" in app_js
        assert "default_sites" in app_js

        # Verify Option 2 layout + Page 4 Deal Details + Page 3 inline PIN Auto-detect
        ws_text = await (await client.get("/static/components/winnerSummary.js")).text()
        assert "podium-grid" in ws_text
        assert "stock_alert" in ws_text
        dm_text = await (await client.get("/static/components/dealerMatrix.js")).text()
        assert "deal-strip-list" in dm_text
        assert "stock_alert" in dm_text
        assert "is_direct_product_url" in dm_text
        assert "All Stores (" not in dm_text
        dd_text = await (await client.get("/static/components/dealDetails.js")).text()
        assert "All Discounts" in dd_text
        assert "Check at Checkout" in dd_text
        assert "shipping_fee_verified" in dd_text
        assert "chk-detail-bank-discount" in dd_text
        assert "stock_alert" in dd_text
        assert "Price Authenticity" in dd_text
        assert "is_direct_product_url" in dd_text
        assert 'id="res-pin-input"' in app_js
        assert 'id="btn-res-detect-loc"' in app_js
        for removed_id in ("btn-res-add-quote", "btn-res-csv", "btn-res-json", "btn-empty-add-quote"):
            assert removed_id not in app_js
        assert not (STATIC_DIR / "components" / "customOfferModal.js").exists()
        co_text = await (await client.get("/static/components/categoryOptions.js")).text()
        assert "AI Search Setup" not in co_text
        assert "opt-choice-pill" in co_text
        assert "opt-intent-pill" in co_text
        assert "btn-switch-intent" in ws_text
        assert "btn-show-all-weights" in ws_text
        assert "btn-show-all-weights" in app_js
        assert "ShopEasy AI Choice" not in ws_text
        assert "blocked automated lookup" in ws_text
        assert "~Est." in utils_text
        assert "Live Page" in utils_text
        assert "renderSpecsGrid" in utils_text
        assert "renderOfferThumb" in utils_text
        assert "formatShippingShort" in utils_text
        assert "Browse All Unique Designs" in co_text
        assert "design-gallery-scroll" in co_text
        assert "design-filter-bar" in co_text
        assert ".design-gallery-scroll" in css_text
        assert "Virtual Browser" not in ws_text
        assert "browser-scan-bar" not in ws_text
        assert "Chromium" not in dd_text
        assert "DOM" not in utils_text
        assert "Product Details" in dd_text
        assert "renderSearchLoadingBanner" in utils_text
        assert "ai-loop-orb" in utils_text
        assert "renderPriceSourceBadge" in ws_text
        assert "renderPriceSourceBadge" in dm_text
        assert "safeHttpUrl" in utils_text
        assert "safeHttpUrl" in dm_text
        assert "safeHttpUrl" in dd_text
        assert "Direct Store Search Links Ready" in ws_text
        assert "directLinks.length > 0" in dm_text
        assert "chk-detail-waive-fee" in dd_text
        assert "btn-verify-live-offer" in dd_text
        assert "/api/offers/verify-live" in app_js
        fb_text = await (await client.get("/static/components/filterBar.js")).text()
        assert "Chromium" not in fb_text
        assert "Dynamic Website Engine" not in fb_text
        assert "btn-toggle-live-only" in fb_text
        assert "btn-refresh-live-prices" in fb_text
        assert "chip-browser-engine" in fb_text
        assert "chip-waive-fee" in fb_text
    finally:
        await client.close()


async def test_parse_url_rejects_invalid_scheme(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "url_test.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        resp = await client.post("/api/offers/parse-url", json={"url": "ftp://example.com/item"})
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "invalid"
    finally:
        await client.close()
