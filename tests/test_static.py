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
        html = await resp.text()
        assert "ShopEasy" in html

        # Verify stylesheet & root entrypoint
        css_resp = await client.get("/static/styles.css")
        assert css_resp.status == 200
        assert "text/css" in css_resp.headers.get("Content-Type", "")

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
