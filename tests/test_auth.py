"""Tests for Google OAuth / ID-token sign-in, session cookies, DB migration, and per-account isolation."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.auth import SESSION_COOKIE_NAME
from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _mock_google_transport(client_id: str) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://oauth2.googleapis.com/tokeninfo"):
            token = request.url.params.get("id_token", "")
            if token == "valid_alice_id_token_12345":
                return httpx.Response(
                    200,
                    json={
                        "aud": client_id,
                        "iss": "https://accounts.google.com",
                        "sub": "google_sub_alice",
                        "email": "alice@example.com",
                        "email_verified": "true",
                        "name": "Alice Shopper",
                        "picture": "https://example.com/alice.png",
                    },
                )
            if token == "valid_bob_id_token_123456":
                return httpx.Response(
                    200,
                    json={
                        "aud": client_id,
                        "iss": "https://accounts.google.com",
                        "sub": "google_sub_bob",
                        "email": "bob@example.com",
                        "email_verified": "true",
                        "name": "Bob Buyer",
                    },
                )
            if token == "wrong_aud_id_token_123456":
                return httpx.Response(
                    200,
                    json={
                        "aud": "different-client.apps.googleusercontent.com",
                        "iss": "https://accounts.google.com",
                        "sub": "attacker",
                        "email": "x@example.com",
                        "email_verified": "true",
                    },
                )
            return httpx.Response(400, json={"error_description": "Invalid Value"})

        if url == "https://oauth2.googleapis.com/token":
            body = request.content.decode("utf-8")
            if "code=good_alice_code" in body:
                return httpx.Response(200, json={"id_token": "valid_alice_id_token_12345"})
            return httpx.Response(400, json={"error": "invalid_grant"})

        return httpx.Response(404)

    return httpx.MockTransport(handler)


async def test_google_oauth_flow_and_strict_account_isolation(tmp_path: Path) -> None:
    client_id = "test-client-id.apps.googleusercontent.com"
    client_secret = "test-client-secret"
    mock_http = httpx.AsyncClient(transport=_mock_google_transport(client_id))

    app = create_app(db_path=tmp_path / "auth.db", google_http_client=mock_http)
    client_alice = TestClient(TestServer(app))
    await client_alice.start_server()
    client_bob = TestClient(TestServer(app))
    await client_bob.start_server()

    try:
        # Unauthenticated guests cannot overwrite instance-wide settings
        unauth_set_resp = await client_alice.post(
            "/api/settings",
            json={"google_client_id": client_id, "google_client_secret": client_secret},
        )
        assert unauth_set_resp.status == 401

        # Configure Google OAuth settings on the server database (admin / env level)
        from app.main import DB_KEY

        app[DB_KEY].set_setting("google_client_id", client_id)
        app[DB_KEY].set_setting("google_client_secret", client_secret)
        health_data = await (await client_alice.get("/api/health")).json()
        assert health_data["settings"]["google_oauth_configured"] is True

        # Bob creates an anonymous guest list in his own browser session; Alice's import must NOT steal it
        bob_guest_resp = await client_bob.post(
            "/api/lists",
            json={
                "name": "Bob Private Guest List",
                "products": [{"name": "Sony WH-1000XM5", "quantity": 1}],
                "selected_sites": ["amazon_in"],
            },
        )
        assert bob_guest_resp.status == 201

        # Guest creates a shopping list before signing in
        guest_list_resp = await client_alice.post(
            "/api/lists",
            json={
                "name": "Guest Pre-Login List",
                "products": [{"name": "Apple iPhone 16", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in"],
            },
        )
        assert guest_list_resp.status == 201

        # Alice initiates OAuth login (don't follow external Google redirect)
        login_resp = await client_alice.get("/api/auth/google/login", allow_redirects=False)
        assert login_resp.status == 302
        location_hdr = login_resp.headers["Location"]
        assert location_hdr.startswith("https://accounts.google.com/o/oauth2/v2/auth")
        qs = parse_qs(urlparse(location_hdr).query)
        state = qs["state"][0]

        # Google redirects back to callback with code & state
        cb_resp = await client_alice.get(
            f"/api/auth/google/callback?code=good_alice_code&state={state}",
            allow_redirects=False,
        )
        assert cb_resp.status == 302
        assert SESSION_COOKIE_NAME in cb_resp.cookies

        # Alice is authenticated via /api/auth/me
        me_alice = await (await client_alice.get("/api/auth/me")).json()
        assert me_alice["user"]["is_authenticated"] is True
        assert me_alice["user"]["email"] == "alice@example.com"
        assert me_alice["guest_item_counts"]["saved_lists"] == 1

        # Alice imports her guest list, adds a custom offer, saves a new list, and runs comparison
        imp_resp = await client_alice.post("/api/auth/import-guest")
        assert imp_resp.status == 200
        assert (await imp_resp.json())["migrated"] == 1

        await client_alice.post(
            "/api/offers/custom",
            json={
                "product_query": "Alice Private Item",
                "product_title": "Alice Private Mechanical Keyboard",
                "brand": "Keychron",
                "site_id": "amazon_in",
                "dealer_name": "AliceDealer",
                "listed_price": 7500,
            },
        )
        cmp_alice = await client_alice.post(
            "/api/compare",
            json={
                "products": [{"name": "Alice Private Item", "quantity": 1}],
                "selected_sites": ["amazon_in"],
            },
        )
        assert cmp_alice.status == 200
        alice_cid = (await cmp_alice.json())["comparison_id"]

        # Bob signs in via Google ID-token flow on a separate client session
        bob_login = await client_bob.post(
            "/api/auth/google/id-token", json={"credential": "valid_bob_id_token_123456"}
        )
        assert bob_login.status == 200
        assert (await bob_login.json())["user"]["email"] == "bob@example.com"

        # Bob MUST NOT see Alice's lists, custom offers, or comparisons
        bob_lists = await (await client_bob.get("/api/lists")).json()
        assert bob_lists["lists"] == []

        bob_offers = await (await client_bob.get("/api/offers/custom")).json()
        assert bob_offers["offers"] == []

        bob_hist = await (await client_bob.get("/api/history")).json()
        assert bob_hist["history"] == []

        bob_export_alice = await client_bob.get(f"/api/export/{alice_cid}?format=csv")
        assert bob_export_alice.status == 404

        # Wrong-audience token is rejected
        bad_login = await client_bob.post(
            "/api/auth/google/id-token", json={"credential": "wrong_aud_id_token_123456"}
        )
        assert bad_login.status == 401

        # Alice logs out and loses access to her authenticated session
        await client_alice.post("/api/auth/logout")
        me_after = await (await client_alice.get("/api/auth/me")).json()
        assert me_after["user"]["is_authenticated"] is False
    finally:
        await client_alice.close()
        await client_bob.close()
        await mock_http.aclose()


async def test_tampered_session_cookie_is_rejected(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "tamper.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        client.session.cookie_jar.update_cookies({SESSION_COOKIE_NAME: "fake_token.bad_sig"})
        me = await (await client.get("/api/auth/me")).json()
        assert me["user"]["is_authenticated"] is False
        assert me["user"]["id"].startswith("guest:")
    finally:
        await client.close()


async def test_legacy_sqlite_schema_migrates_cleanly(tmp_path: Path) -> None:
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        CREATE TABLE saved_lists (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            products_json TEXT NOT NULL,
            selected_sites_json TEXT NOT NULL,
            weights_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE custom_offers (
            id TEXT PRIMARY KEY,
            query_pattern TEXT NOT NULL,
            offer_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE custom_sites (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            domain TEXT NOT NULL,
            color TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE comparison_history (
            id TEXT PRIMARY KEY,
            summary TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        INSERT INTO saved_lists VALUES ('l1', 'Old List', '[{"name":"iPhone 16","quantity":1}]', '["flipkart"]', '{}', '2026-01-01T00:00:00Z');
        """
    )
    conn.commit()
    conn.close()

    app = create_app(db_path=legacy_db)
    from app.main import DB_KEY

    migrated_lists = app[DB_KEY].get_saved_lists(user_id="guest")
    assert len(migrated_lists) == 1
    assert migrated_lists[0]["name"] == "Old List"

    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        lists = await (await client.get("/api/lists")).json()
        assert lists["lists"] == []
    finally:
        await client.close()
