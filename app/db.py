"""SQLite database persistence layer with per-Google-account isolation, sessions, and migrations."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from app.config import DB_PATH, DEFAULT_CURRENCY, DEFAULT_SITES
from app.models import DealerOffer, MarketplaceInfo, UserProfile


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Database:
    """Thin SQLite manager supporting isolated multi-user storage per Google account."""

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _ensure_column(self, conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    name TEXT NOT NULL,
                    picture_url TEXT NOT NULL DEFAULT '',
                    email_verified INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    last_login_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS oauth_states (
                    state TEXT PRIMARY KEY,
                    redirect_uri TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_preferences (
                    user_id TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    PRIMARY KEY (user_id, key)
                );

                CREATE TABLE IF NOT EXISTS custom_sites (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT 'guest',
                    name TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    color TEXT NOT NULL DEFAULT '#6366f1',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS custom_offers (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT 'guest',
                    query_pattern TEXT NOT NULL,
                    offer_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS saved_lists (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT 'guest',
                    name TEXT NOT NULL,
                    products_json TEXT NOT NULL,
                    selected_sites_json TEXT NOT NULL,
                    weights_json TEXT NOT NULL,
                    location_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS comparison_history (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT 'guest',
                    summary TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Safe migrations for pre-existing local DB files
            self._ensure_column(conn, "custom_sites", "user_id", "TEXT NOT NULL DEFAULT 'guest'")
            self._ensure_column(conn, "custom_offers", "user_id", "TEXT NOT NULL DEFAULT 'guest'")
            self._ensure_column(conn, "saved_lists", "user_id", "TEXT NOT NULL DEFAULT 'guest'")
            self._ensure_column(conn, "saved_lists", "location_json", "TEXT NOT NULL DEFAULT '{}'")
            self._ensure_column(conn, "comparison_history", "user_id", "TEXT NOT NULL DEFAULT 'guest'")

    # --- Google Accounts & Sessions ---
    def upsert_google_user(
        self,
        google_sub: str,
        email: str,
        name: str,
        picture_url: str = "",
        email_verified: bool = True,
    ) -> UserProfile:
        now = _utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO users (id, email, name, picture_url, email_verified, created_at, last_login_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    email = excluded.email,
                    name = excluded.name,
                    picture_url = excluded.picture_url,
                    email_verified = excluded.email_verified,
                    last_login_at = excluded.last_login_at
                """,
                (google_sub, email, name, picture_url, 1 if email_verified else 0, now, now),
            )
        return UserProfile(
            id=google_sub,
            email=email,
            name=name,
            picture_url=picture_url,
            is_authenticated=True,
        )

    def get_user(self, user_id: str) -> Optional[UserProfile]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id, email, name, picture_url FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        if not row:
            return None
        return UserProfile(
            id=row["id"],
            email=row["email"],
            name=row["name"],
            picture_url=row["picture_url"],
            is_authenticated=True,
        )

    def create_session(self, raw_token: str, user_id: str, ttl_days: int = 14) -> None:
        now = datetime.now(timezone.utc)
        expires = (now + timedelta(days=ttl_days)).isoformat()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (_hash_token(raw_token), user_id, expires, now.isoformat()),
            )

    def get_session_user(self, raw_token: str) -> Optional[UserProfile]:
        if not raw_token:
            return None
        token_hash = _hash_token(raw_token)
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT s.expires_at, u.id, u.email, u.name, u.picture_url
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            if not row:
                return None
            if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
                return None
        return UserProfile(
            id=row["id"],
            email=row["email"],
            name=row["name"],
            picture_url=row["picture_url"],
            is_authenticated=True,
        )

    def delete_session(self, raw_token: str) -> None:
        if not raw_token:
            return
        with self.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(raw_token),))

    def save_oauth_state(self, state: str, redirect_uri: str, ttl_minutes: int = 10) -> None:
        expires = (datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).isoformat()
        with self.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO oauth_states (state, redirect_uri, expires_at) VALUES (?, ?, ?)",
                (state, redirect_uri, expires),
            )

    def consume_oauth_state(self, state: str) -> Optional[str]:
        if not state:
            return None
        with self.connect() as conn:
            row = conn.execute(
                "SELECT redirect_uri, expires_at FROM oauth_states WHERE state = ?",
                (state,),
            ).fetchone()
            conn.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
        if not row:
            return None
        if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
            return None
        return row["redirect_uri"]

    def count_guest_items(self, guest_user_id: str = "guest") -> dict[str, int]:
        if not guest_user_id or not guest_user_id.startswith("guest"):
            return {"saved_lists": 0, "custom_offers": 0, "custom_sites": 0, "history": 0, "total": 0}
        with self.connect() as conn:
            lists_c = conn.execute("SELECT COUNT(*) FROM saved_lists WHERE user_id = ?", (guest_user_id,)).fetchone()[0]
            offers_c = conn.execute("SELECT COUNT(*) FROM custom_offers WHERE user_id = ?", (guest_user_id,)).fetchone()[0]
            sites_c = conn.execute("SELECT COUNT(*) FROM custom_sites WHERE user_id = ?", (guest_user_id,)).fetchone()[0]
            hist_c = conn.execute("SELECT COUNT(*) FROM comparison_history WHERE user_id = ?", (guest_user_id,)).fetchone()[0]
        return {
            "saved_lists": int(lists_c),
            "custom_offers": int(offers_c),
            "custom_sites": int(sites_c),
            "history": int(hist_c),
            "total": int(lists_c + offers_c + sites_c + hist_c),
        }

    def migrate_guest_data_to_user(self, user_id: str, guest_user_id: str = "guest") -> dict[str, int]:
        if not user_id or user_id.startswith("guest") or not guest_user_id or not guest_user_id.startswith("guest"):
            return {"migrated": 0}
        counts = self.count_guest_items(guest_user_id)
        with self.connect() as conn:
            conn.execute("UPDATE saved_lists SET user_id = ? WHERE user_id = ?", (user_id, guest_user_id))
            conn.execute("UPDATE custom_offers SET user_id = ? WHERE user_id = ?", (user_id, guest_user_id))
            conn.execute("UPDATE custom_sites SET user_id = ? WHERE user_id = ?", (user_id, guest_user_id))
            conn.execute("UPDATE comparison_history SET user_id = ? WHERE user_id = ?", (user_id, guest_user_id))
            # Move guest preferences if user doesn't have them yet
            guest_prefs = conn.execute(
                "SELECT key, value FROM user_preferences WHERE user_id = ?",
                (guest_user_id,),
            ).fetchall()
            for pref in guest_prefs:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO user_preferences (user_id, key, value)
                    VALUES (?, ?, ?)
                    """,
                    (user_id, pref["key"], pref["value"]),
                )
            conn.execute("DELETE FROM user_preferences WHERE user_id = ?", (guest_user_id,))
        return {"migrated": counts["total"]}

    # --- Per-User Preferences ---
    def get_user_preferences(self, user_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT key, value FROM user_preferences WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        prefs: dict[str, Any] = {r["key"]: r["value"] for r in rows}
        location = {}
        if "location" in prefs:
            try:
                location = json.loads(prefs["location"])
            except json.JSONDecodeError:
                location = {}
        default_sites: list[str] = []
        if "default_sites" in prefs:
            try:
                loaded_sites = json.loads(prefs["default_sites"])
                if isinstance(loaded_sites, list):
                    default_sites = [str(s).strip() for s in loaded_sites if str(s).strip()]
            except json.JSONDecodeError:
                default_sites = []
        priority_preset = prefs.get("priority_preset", "balanced")
        if priority_preset not in ("balanced", "budget", "trust"):
            priority_preset = "balanced"
        apply_bank_raw = prefs.get("apply_bank_discount", "1")
        apply_bank_discount = str(apply_bank_raw).lower() not in ("0", "false", "no")
        return {
            "location": location,
            "default_sites": default_sites,
            "priority_preset": priority_preset,
            "apply_bank_discount": apply_bank_discount,
            "currency": DEFAULT_CURRENCY,
        }

    def set_user_preference(self, user_id: str, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO user_preferences (user_id, key, value) VALUES (?, ?, ?)
                ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value
                """,
                (user_id, key, value),
            )

    # --- Marketplaces / Sites ---
    def list_sites(self, user_id: str = "guest") -> list[MarketplaceInfo]:
        sites = [MarketplaceInfo(**s) for s in DEFAULT_SITES]
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, name, domain, color FROM custom_sites WHERE user_id = ? ORDER BY created_at ASC",
                (user_id,),
            ).fetchall()
        for row in rows:
            sites.append(
                MarketplaceInfo(
                    id=row["id"],
                    name=row["name"],
                    domain=row["domain"],
                    color=row["color"],
                    category="Custom",
                    is_custom=True,
                    supports_demo=False,
                    supports_url_metadata=True,
                    supports_live_api=False,
                )
            )
        return sites

    def get_site_map(self, user_id: str = "guest") -> dict[str, MarketplaceInfo]:
        return {site.id: site for site in self.list_sites(user_id)}

    def add_custom_site(
        self, name: str, domain: str, color: str = "#6366f1", user_id: str = "guest"
    ) -> MarketplaceInfo:
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or f"site_{uuid.uuid4().hex[:6]}"
        existing = self.get_site_map(user_id)
        if slug in existing or user_id != "guest":
            slug = f"{slug}_{uuid.uuid4().hex[:4]}"
        clean_domain = (
            re.sub(r"^https?://(www\.)?", "", domain.strip(), flags=re.IGNORECASE)
            .split("/")[0]
            .lower()
        )
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO custom_sites (id, user_id, name, domain, color, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (slug, user_id, name.strip(), clean_domain, color, _utc_now_iso()),
            )
        return MarketplaceInfo(
            id=slug,
            name=name.strip(),
            domain=clean_domain,
            color=color,
            category="Custom",
            is_custom=True,
            supports_demo=False,
            supports_url_metadata=True,
            supports_live_api=False,
        )

    def delete_custom_site(self, site_id: str, user_id: str = "guest") -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM custom_sites WHERE id = ? AND user_id = ?",
                (site_id, user_id),
            )
            return cur.rowcount > 0

    # --- Custom Offers ---
    def save_custom_offer(
        self, query_pattern: str, offer: DealerOffer, user_id: str = "guest"
    ) -> DealerOffer:
        now = _utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO custom_offers (id, user_id, query_pattern, offer_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    query_pattern = excluded.query_pattern,
                    offer_json = excluded.offer_json,
                    updated_at = excluded.updated_at
                WHERE custom_offers.user_id = excluded.user_id
                """,
                (offer.id, user_id, query_pattern.strip().lower(), offer.model_dump_json(), now, now),
            )
        return offer

    def list_custom_offers(self, user_id: str = "guest") -> list[tuple[str, DealerOffer]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT query_pattern, offer_json FROM custom_offers WHERE user_id = ? ORDER BY updated_at DESC",
                (user_id,),
            ).fetchall()
        return [(row["query_pattern"], DealerOffer.model_validate_json(row["offer_json"])) for row in rows]

    def delete_custom_offer(self, offer_id: str, user_id: str = "guest") -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM custom_offers WHERE id = ? AND user_id = ?",
                (offer_id, user_id),
            )
            return cur.rowcount > 0

    # --- Saved Lists ---
    def save_list(
        self,
        name: str,
        products: list[dict[str, Any]],
        selected_sites: list[str],
        weights: dict[str, Any],
        location: Optional[dict[str, Any]] = None,
        user_id: str = "guest",
    ) -> dict[str, Any]:
        list_id = f"list_{uuid.uuid4().hex[:8]}"
        created_at = _utc_now_iso()
        loc_data = location or {}
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO saved_lists (id, user_id, name, products_json, selected_sites_json, weights_json, location_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    list_id,
                    user_id,
                    name.strip(),
                    json.dumps(products),
                    json.dumps(selected_sites),
                    json.dumps(weights),
                    json.dumps(loc_data),
                    created_at,
                ),
            )
        return {
            "id": list_id,
            "name": name.strip(),
            "products": products,
            "selected_sites": selected_sites,
            "weights": weights,
            "location": loc_data,
            "created_at": created_at,
        }

    def get_saved_lists(self, user_id: str = "guest") -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, products_json, selected_sites_json, weights_json, location_json, created_at
                FROM saved_lists
                WHERE user_id = ?
                ORDER BY created_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "products": json.loads(row["products_json"]),
                "selected_sites": json.loads(row["selected_sites_json"]),
                "weights": json.loads(row["weights_json"]),
                "location": json.loads(row["location_json"] or "{}"),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def delete_saved_list(self, list_id: str, user_id: str = "guest") -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM saved_lists WHERE id = ? AND user_id = ?",
                (list_id, user_id),
            )
            return cur.rowcount > 0

    # --- Settings ---
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def delete_setting(self, key: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))

    def get_serpapi_key(self) -> str:
        return (self.get_setting("serpapi_key") or os.environ.get("SERPAPI_KEY", "")).strip()

    def get_serper_key(self) -> str:
        return (self.get_setting("serper_key") or os.environ.get("SERPER_API_KEY", "")).strip()

    def get_google_oauth_config(self) -> tuple[str, str]:
        client_id = self.get_setting("google_client_id") or os.environ.get("GOOGLE_CLIENT_ID", "")
        client_secret = (
            self.get_setting("google_client_secret") or os.environ.get("GOOGLE_CLIENT_SECRET", "")
        )
        return client_id.strip(), client_secret.strip()

    def get_llm_config(self) -> dict[str, str]:
        gemini_key = (
            self.get_setting("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")
        ).strip()
        groq_key = (self.get_setting("groq_api_key") or os.environ.get("GROQ_API_KEY", "")).strip()
        openrouter_key = (
            self.get_setting("openrouter_api_key") or os.environ.get("OPENROUTER_API_KEY", "")
        ).strip()
        ollama_url = (
            self.get_setting("ollama_url") or os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
        ).strip()
        ollama_model = (
            self.get_setting("ollama_model") or os.environ.get("OLLAMA_MODEL", "")
        ).strip()
        return {
            "gemini_api_key": gemini_key,
            "groq_api_key": groq_key,
            "openrouter_api_key": openrouter_key,
            "ollama_url": ollama_url,
            "ollama_model": ollama_model,
        }

    def get_public_settings(self) -> dict[str, Any]:
        key = self.get_serpapi_key()
        masked = f"••••{key[-4:]}" if len(key) >= 4 else ("••••" if key else "")
        serper_key = self.get_serper_key()
        serper_masked = f"••••{serper_key[-4:]}" if len(serper_key) >= 4 else ("••••" if serper_key else "")
        google_id, google_secret = self.get_google_oauth_config()
        masked_secret = (
            f"••••{google_secret[-4:]}"
            if len(google_secret) >= 4
            else ("••••" if google_secret else "")
        )
        llm = self.get_llm_config()
        gk = llm["gemini_api_key"]
        qk = llm["groq_api_key"]
        ok = llm["openrouter_api_key"]
        return {
            "currency": DEFAULT_CURRENCY,
            "has_serpapi_key": bool(key),
            "serpapi_key_masked": masked,
            "has_serper_key": bool(serper_key),
            "serper_key_masked": serper_masked,
            "google_oauth_configured": bool(google_id and google_secret),
            "google_gis_configured": bool(google_id),
            "google_client_id": google_id,
            "google_client_secret_masked": masked_secret,
            "has_gemini_key": bool(gk),
            "gemini_key_masked": f"••••{gk[-4:]}" if len(gk) >= 4 else ("••••" if gk else ""),
            "has_groq_key": bool(qk),
            "groq_key_masked": f"••••{qk[-4:]}" if len(qk) >= 4 else ("••••" if qk else ""),
            "has_openrouter_key": bool(ok),
            "openrouter_key_masked": f"••••{ok[-4:]}" if len(ok) >= 4 else ("••••" if ok else ""),
            "ollama_model": llm["ollama_model"],
        }

    # --- Comparison History ---
    def save_comparison(
        self,
        comparison_id: str,
        summary: str,
        payload_json: str,
        user_id: str = "guest",
    ) -> None:
        created_at = _utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO comparison_history (id, user_id, summary, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    summary = excluded.summary,
                    payload_json = excluded.payload_json
                WHERE comparison_history.user_id = excluded.user_id
                """,
                (comparison_id, user_id, summary, payload_json, created_at),
            )
            conn.execute(
                """
                DELETE FROM comparison_history
                WHERE user_id = ?
                  AND id NOT IN (
                    SELECT id FROM comparison_history
                    WHERE user_id = ?
                    ORDER BY created_at DESC LIMIT 30
                )
                """,
                (user_id, user_id),
            )

    def get_comparison(self, comparison_id: str, user_id: str = "guest") -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id, summary, payload_json, created_at FROM comparison_history WHERE id = ? AND user_id = ?",
                (comparison_id, user_id),
            ).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "summary": row["summary"],
            "payload": json.loads(row["payload_json"]),
            "created_at": row["created_at"],
        }

    def list_comparisons(self, user_id: str = "guest", limit: int = 15) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, summary, created_at FROM comparison_history WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [
            {"id": row["id"], "summary": row["summary"], "created_at": row["created_at"]}
            for row in rows
        ]
