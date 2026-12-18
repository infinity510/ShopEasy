"""Google OAuth 2.0 / Identity Services verification and signed session cookie handling."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from typing import Any, Optional
from urllib.parse import urlencode

import httpx
from aiohttp import web

from app.db import Database
from app.models import UserProfile

SESSION_COOKIE_NAME = "shopeasy_session"
GUEST_COOKIE_NAME = "shopeasy_guest"
_REQ_GUEST_ID_KEY = web.RequestKey("shopeasy_guest_id", str)
_REQ_NEW_GUEST_COOKIE_KEY = web.RequestKey("shopeasy_new_guest_cookie", str)
_GOOGLE_AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
_GOOGLE_TOKENINFO_ENDPOINT = "https://oauth2.googleapis.com/tokeninfo"
_GOOGLE_USERINFO_ENDPOINT = "https://openidconnect.googleapis.com/v1/userinfo"
_VALID_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


def get_or_create_hmac_secret(db: Database) -> str:
    env_secret = os.environ.get("AUTH_SECRET", "").strip()
    if env_secret:
        return env_secret
    stored = db.get_setting("auth_hmac_secret")
    if stored:
        return stored
    generated = secrets.token_hex(32)
    db.set_setting("auth_hmac_secret", generated)
    return generated


def sign_session_cookie(raw_token: str, secret: str) -> str:
    sig = hmac.new(secret.encode("utf-8"), raw_token.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw_token}.{sig}"


def verify_session_cookie(cookie_value: str, secret: str) -> Optional[str]:
    if not cookie_value or "." not in cookie_value:
        return None
    raw_token, provided_sig = cookie_value.rsplit(".", 1)
    if not raw_token or not provided_sig:
        return None
    expected_sig = hmac.new(
        secret.encode("utf-8"), raw_token.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None
    return raw_token


def build_google_auth_url(client_id: str, redirect_uri: str, state: str) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return f"{_GOOGLE_AUTH_ENDPOINT}?{urlencode(params)}"


def _validate_google_claims(claims: dict[str, Any], expected_client_id: str) -> dict[str, Any]:
    aud = str(claims.get("aud", "")).strip()
    if aud != expected_client_id:
        raise ValueError("Google token audience mismatch")
    iss = str(claims.get("iss", "")).strip()
    if iss and iss not in _VALID_ISSUERS:
        raise ValueError("Untrusted Google token issuer")
    verified_raw = claims.get("email_verified")
    email_verified = verified_raw is True or str(verified_raw).lower() == "true"
    if not email_verified:
        raise ValueError("Google account email is not verified")
    sub = str(claims.get("sub", "")).strip()
    email = str(claims.get("email", "")).strip()
    if not sub or not email:
        raise ValueError("Missing Google account subject or email")
    name = str(claims.get("name") or email.split("@")[0]).strip()
    picture = str(claims.get("picture", "")).strip()
    return {
        "sub": sub,
        "email": email,
        "name": name,
        "picture": picture,
        "email_verified": True,
    }


async def verify_google_id_token(
    id_token: str,
    expected_client_id: str,
    http_client: Optional[httpx.AsyncClient] = None,
) -> dict[str, Any]:
    """Verify a Google ID token against Google's tokeninfo endpoint."""
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=10.0)
    try:
        resp = await client.get(_GOOGLE_TOKENINFO_ENDPOINT, params={"id_token": id_token})
        if resp.status_code != 200:
            raise ValueError(f"Google rejected ID token (HTTP {resp.status_code})")
        claims = resp.json()
        return _validate_google_claims(claims, expected_client_id)
    finally:
        if owns_client:
            await client.aclose()


async def exchange_code_for_google_user(
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    http_client: Optional[httpx.AsyncClient] = None,
) -> dict[str, Any]:
    """Exchange OAuth authorization code for verified Google user claims."""
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=10.0)
    try:
        token_resp = await client.post(
            _GOOGLE_TOKEN_ENDPOINT,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code != 200:
            raise ValueError(f"OAuth token exchange failed (HTTP {token_resp.status_code})")
        tokens = token_resp.json()

        id_token = tokens.get("id_token")
        if id_token:
            return await verify_google_id_token(id_token, client_id, http_client=client)

        access_token = tokens.get("access_token")
        if not access_token:
            raise ValueError("Google OAuth response contained neither id_token nor access_token")

        ui_resp = await client.get(
            _GOOGLE_USERINFO_ENDPOINT,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if ui_resp.status_code != 200:
            raise ValueError("Failed to fetch Google user profile")
        profile = ui_resp.json()
        # Userinfo doesn't return aud/iss, so attach expected_client_id after access_token check
        profile["aud"] = client_id
        return _validate_google_claims(profile, client_id)
    finally:
        if owns_client:
            await client.aclose()


def get_guest_visitor_id(request: web.Request, db: Database) -> Optional[str]:
    """Return verified anonymous visitor ID from signed guest cookie, or None."""
    guest_cookie = request.cookies.get(GUEST_COOKIE_NAME, "")
    if not guest_cookie:
        return None
    secret = get_or_create_hmac_secret(db)
    raw_guest = verify_session_cookie(guest_cookie, secret)
    if raw_guest and raw_guest.startswith("guest:") and len(raw_guest) >= 12:
        return raw_guest
    return None


def resolve_visitor_user(request: web.Request, db: Database) -> tuple[UserProfile, Optional[str]]:
    """Resolve authenticated user or per-browser isolated guest user; returns (UserProfile, new_signed_guest_cookie)."""
    cookie_val = request.cookies.get(SESSION_COOKIE_NAME, "")
    if cookie_val:
        secret = get_or_create_hmac_secret(db)
        raw_token = verify_session_cookie(cookie_val, secret)
        if raw_token:
            user = db.get_session_user(raw_token)
            if user is not None:
                return user, None

    cached_guest = request.get(_REQ_GUEST_ID_KEY)
    if isinstance(cached_guest, str) and cached_guest.startswith("guest:"):
        return UserProfile(id=cached_guest, email="", name="Guest", picture_url="", is_authenticated=False), None

    existing_guest = get_guest_visitor_id(request, db)
    if existing_guest:
        request[_REQ_GUEST_ID_KEY] = existing_guest
        return UserProfile(id=existing_guest, email="", name="Guest", picture_url="", is_authenticated=False), None

    new_guest = f"guest:{secrets.token_urlsafe(16)}"
    request[_REQ_GUEST_ID_KEY] = new_guest
    secret = get_or_create_hmac_secret(db)
    signed_guest = sign_session_cookie(new_guest, secret)
    return UserProfile(id=new_guest, email="", name="Guest", picture_url="", is_authenticated=False), signed_guest


def get_current_user(request: web.Request, db: Database) -> UserProfile:
    """Resolve authenticated Google user or isolated guest visitor profile."""
    user, signed_guest = resolve_visitor_user(request, db)
    if signed_guest:
        request[_REQ_NEW_GUEST_COOKIE_KEY] = signed_guest
    return user


def consume_new_guest_cookie(request: web.Request) -> Optional[str]:
    return request.pop(_REQ_NEW_GUEST_COOKIE_KEY, None)
