"""aiohttp REST API and static web server for ShopEasy."""

from __future__ import annotations

import json
import secrets
import uuid
from pathlib import Path
from typing import Optional

import httpx
from aiohttp import web
from pydantic import ValidationError

from app.agent_search import analyze_search_queries
from app.assistant import answer_chat_query
from app.auth import (
    GUEST_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    build_google_auth_url,
    consume_new_guest_cookie,
    exchange_code_for_google_user,
    get_current_user,
    get_guest_visitor_id,
    get_or_create_hmac_secret,
    sign_session_cookie,
    verify_google_id_token,
    verify_session_cookie,
)
from app.config import APP_NAME, DB_PATH, DEFAULT_CURRENCY, HOST, PORT, SCORING_PRESETS
from app.connectors.browser_engine import (
    ChromiumEngine,
    get_browser_engine,
    shutdown_browser_engine,
)
from app.connectors.demo_catalog import SAMPLE_BASKETS, get_catalog_suggestions
from app.connectors.url_metadata import parse_product_url
from app.db import Database
from app.engine.location import (
    detect_location,
    evaluate_site_category_compatibility,
    evaluate_site_serviceability,
    resolve_location,
    resolve_location_smart_async,
    resolve_pincode_async,
)
from app.engine.matcher import normalize_text
from app.models import (
    ChatRequest,
    CompareRequest,
    ComparisonResponse,
    CustomOfferCreate,
    CustomSiteCreate,
    DealerOffer,
    DeliveryLocation,
    GoogleIdTokenRequest,
    ParseUrlRequest,
    RescoreRequest,
    SavedListCreate,
    SearchAnalyzeRequest,
    SettingsUpdate,
    UserPreferencesUpdate,
    VerifyLiveOfferRequest,
    VisualDesignSearchRequest,
)
from app.service import ComparisonService, comparison_to_csv

STATIC_DIR = Path(__file__).resolve().parent / "static"
DB_KEY = web.AppKey("db", Database)
SERVICE_KEY = web.AppKey("service", ComparisonService)


def _json_error(message: str, status: int = 400, details: object = None) -> web.Response:
    body: dict[str, object] = {"error": message}
    if details is not None:
        body["details"] = details
    return web.json_response(body, status=status)


async def _parse_model(request: web.Request, model_cls):
    try:
        raw = await request.json()
    except json.JSONDecodeError:
        raise web.HTTPBadRequest(
            text=json.dumps({"error": "Invalid JSON request body"}),
            content_type="application/json",
        )
    try:
        return model_cls.model_validate(raw)
    except ValidationError as exc:
        raise web.HTTPBadRequest(
            text=json.dumps({"error": "Validation failed", "details": exc.errors()}),
            content_type="application/json",
        )


def create_app(
    db_path: Path | str = DB_PATH,
    google_http_client: Optional[httpx.AsyncClient] = None,
    llm_http_client: Optional[httpx.AsyncClient] = None,
    location_http_client: Optional[httpx.AsyncClient] = None,
    shopping_http_client: Optional[httpx.AsyncClient] = None,
    browser_engine: Optional[ChromiumEngine] = None,
) -> web.Application:
    db = Database(db_path)
    service = ComparisonService(
        db,
        llm_http_client=llm_http_client,
        shopping_http_client=shopping_http_client,
        browser_engine=browser_engine,
    )

    @web.middleware
    async def _guest_cookie_middleware(
        request: web.Request,
        handler: Any,
    ) -> web.StreamResponse:
        response = await handler(request)
        new_guest_cookie = consume_new_guest_cookie(request)
        if new_guest_cookie and GUEST_COOKIE_NAME not in response.cookies:
            response.set_cookie(
                GUEST_COOKIE_NAME,
                str(new_guest_cookie),
                max_age=30 * 24 * 3600,
                httponly=True,
                samesite="Lax",
                path="/",
            )
        return response

    app = web.Application(middlewares=[_guest_cookie_middleware])
    app[DB_KEY] = db
    app[SERVICE_KEY] = service

    async def _add_no_cache_headers(request: web.Request, response: web.StreamResponse) -> None:
        if request.path == "/" or request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"

    app.on_response_prepare.append(_add_no_cache_headers)

    def _set_session_cookie(response: web.StreamResponse, user_id: str) -> None:
        raw_token = secrets.token_urlsafe(32)
        db.create_session(raw_token, user_id)
        secret = get_or_create_hmac_secret(db)
        signed = sign_session_cookie(raw_token, secret)
        response.set_cookie(
            SESSION_COOKIE_NAME,
            signed,
            max_age=14 * 24 * 3600,
            httponly=True,
            samesite="Lax",
            path="/",
        )

    def _redirect_uri(request: web.Request) -> str:
        return f"{request.scheme}://{request.host}/api/auth/google/callback"

    async def index(_: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC_DIR / "index.html")

    async def health(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        settings = db.get_public_settings()
        return web.json_response(
            {
                "status": "ok",
                "app": APP_NAME,
                "presets": SCORING_PRESETS,
                "user": user.model_dump(),
                "capabilities": {
                    "demo_catalog": True,
                    "manual_entry": True,
                    "url_metadata": True,
                    "live_api": settings["has_serpapi_key"] or settings["has_serper_key"],
                    "browser_engine": (browser_engine or get_browser_engine()).available,
                    "google_oauth": settings["google_oauth_configured"],
                    "google_gis": settings["google_gis_configured"],
                },
                "settings": settings,
            }
        )

    # --- Google Authentication & Customer Accounts ---
    async def auth_me(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        client_id, client_secret = db.get_google_oauth_config()
        prefs = db.get_user_preferences(user.id)
        guest_id = get_guest_visitor_id(request, db) if user.is_authenticated else None
        guest_counts = (
            db.count_guest_items(guest_id)
            if (user.is_authenticated and guest_id)
            else {"saved_lists": 0, "custom_offers": 0, "custom_sites": 0, "history": 0, "total": 0}
        )
        return web.json_response(
            {
                "user": user.model_dump(),
                "google_oauth_configured": bool(client_id and client_secret),
                "google_gis_configured": bool(client_id),
                "google_client_id": client_id,
                "redirect_uri": _redirect_uri(request),
                "preferences": prefs,
                "guest_item_counts": guest_counts,
            }
        )

    async def google_login(request: web.Request) -> web.Response:
        client_id, client_secret = db.get_google_oauth_config()
        if not client_id or not client_secret:
            return _json_error(
                "Google OAuth 2.0 Client ID and Client Secret are not configured yet. Open Settings to configure them.",
                400,
            )
        state = secrets.token_urlsafe(24)
        redirect_uri = _redirect_uri(request)
        db.save_oauth_state(state, redirect_uri)
        auth_url = build_google_auth_url(client_id, redirect_uri, state)
        raise web.HTTPFound(auth_url)

    async def google_callback(request: web.Request) -> web.Response:
        if request.query.get("error"):
            raise web.HTTPFound(f"/?auth_error={request.query.get('error')}")
        code = request.query.get("code", "")
        state = request.query.get("state", "")
        redirect_uri = db.consume_oauth_state(state)
        if not redirect_uri or not code:
            return _json_error("Invalid or expired OAuth state parameter.", 400)

        client_id, client_secret = db.get_google_oauth_config()
        if not client_id or not client_secret:
            return _json_error("Google OAuth is not configured.", 400)

        try:
            claims = await exchange_code_for_google_user(
                code, client_id, client_secret, redirect_uri, http_client=google_http_client
            )
        except ValueError as exc:
            return _json_error(str(exc), 401)

        user = db.upsert_google_user(
            google_sub=claims["sub"],
            email=claims["email"],
            name=claims["name"],
            picture_url=claims["picture"],
            email_verified=claims["email_verified"],
        )
        resp = web.HTTPFound("/")
        _set_session_cookie(resp, user.id)
        raise resp

    async def google_id_token_login(request: web.Request) -> web.Response:
        payload = await _parse_model(request, GoogleIdTokenRequest)
        client_id, _ = db.get_google_oauth_config()
        if not client_id:
            return _json_error("Google Client ID is not configured.", 400)
        try:
            claims = await verify_google_id_token(
                payload.credential, client_id, http_client=google_http_client
            )
        except ValueError as exc:
            return _json_error(str(exc), 401)

        user = db.upsert_google_user(
            google_sub=claims["sub"],
            email=claims["email"],
            name=claims["name"],
            picture_url=claims["picture"],
            email_verified=claims["email_verified"],
        )
        resp = web.json_response({"user": user.model_dump()})
        _set_session_cookie(resp, user.id)
        return resp

    async def auth_logout(request: web.Request) -> web.Response:
        cookie_val = request.cookies.get(SESSION_COOKIE_NAME, "")
        if cookie_val:
            secret = get_or_create_hmac_secret(db)
            raw_token = verify_session_cookie(cookie_val, secret)
            if raw_token:
                db.delete_session(raw_token)
        resp = web.json_response({"logged_out": True})
        resp.del_cookie(SESSION_COOKIE_NAME, path="/")
        return resp

    async def import_guest_data(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        if not user.is_authenticated:
            return _json_error("Sign in with Google first to import guest data.", 401)
        guest_id = get_guest_visitor_id(request, db)
        result = db.migrate_guest_data_to_user(user.id, guest_user_id=guest_id) if guest_id else {"migrated": 0}
        resp = web.json_response(result)
        if guest_id:
            resp.del_cookie(GUEST_COOKIE_NAME, path="/")
        return resp

    async def get_preferences(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        return web.json_response({"preferences": db.get_user_preferences(user.id)})

    async def update_preferences(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        payload = await _parse_model(request, UserPreferencesUpdate)
        if payload.location is not None:
            loc_pin = (payload.location.pincode or "").strip()
            loc_city = (payload.location.city or "").strip()
            if loc_pin or loc_city:
                resolved, _ = await resolve_location_smart_async(
                    pincode=loc_pin,
                    city=loc_city,
                    db=db,
                    location_http_client=location_http_client,
                    llm_http_client=llm_http_client,
                )
                normalized = DeliveryLocation(
                    pincode=resolved.pincode or loc_pin,
                    city=resolved.city or loc_city,
                )
                db.set_user_preference(user.id, "location", normalized.model_dump_json())
            else:
                db.set_user_preference(user.id, "location", DeliveryLocation().model_dump_json())
        if payload.default_sites is not None:
            valid_site_ids = set(db.get_site_map(user.id).keys())
            cleaned_sites = [
                sid for sid in dict.fromkeys(payload.default_sites) if sid in valid_site_ids
            ]
            db.set_user_preference(user.id, "default_sites", json.dumps(cleaned_sites))
        if payload.priority_preset is not None:
            db.set_user_preference(user.id, "priority_preset", payload.priority_preset)
        if payload.apply_bank_discount is not None:
            db.set_user_preference(
                user.id, "apply_bank_discount", "1" if payload.apply_bank_discount else "0"
            )
        if payload.currency:
            db.set_user_preference(user.id, "currency", DEFAULT_CURRENCY)
        return web.json_response({"preferences": db.get_user_preferences(user.id)})

    # --- Location Resolution & Auto-Detection ---
    async def resolve_location_endpoint(request: web.Request) -> web.Response:
        raw_q = request.query.get("q", "").strip()
        pin = request.query.get("pincode", "").strip()
        city = request.query.get("city", "").strip()
        if not (raw_q or pin or city):
            resolved = resolve_location(None)
            return web.json_response(
                {
                    "pincode": "",
                    "city": "",
                    "state": "",
                    "zone": resolved.zone,
                    "region": resolved.region,
                    "label": "All India",
                    "corrected_from": "",
                    "is_specified": False,
                }
            )
        resolved, meta = await resolve_location_smart_async(
            query=raw_q,
            pincode=pin,
            city=city,
            db=db,
            location_http_client=location_http_client,
            llm_http_client=llm_http_client,
        )
        return web.json_response(
            {
                "pincode": resolved.pincode,
                "city": resolved.city,
                "state": resolved.state,
                "zone": resolved.zone,
                "region": resolved.region,
                "label": resolved.label,
                "corrected_from": meta.get("corrected_from", ""),
                "provider": meta.get("provider", ""),
                "is_specified": resolved.is_specified,
            }
        )

    async def detect_location_endpoint(request: web.Request) -> web.Response:
        lat_raw = request.query.get("lat", "").strip()
        lon_raw = request.query.get("lon", "").strip()
        mode = request.query.get("mode", "auto").strip().lower()
        if mode not in {"auto", "gps", "ip"}:
            mode = "auto"

        lat: Optional[float] = None
        lon: Optional[float] = None
        if lat_raw or lon_raw:
            if not (lat_raw and lon_raw):
                return _json_error("Both lat and lon coordinates are required", 400)
            try:
                lat = float(lat_raw)
                lon = float(lon_raw)
            except ValueError:
                return _json_error("Invalid latitude/longitude coordinates", 400)
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                return _json_error("Latitude/longitude out of range", 400)

        forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        client_ip = forwarded or (request.remote or "")
        result = await detect_location(
            lat=lat,
            lon=lon,
            mode=mode,
            client_ip=client_ip,
            http_client=location_http_client,
        )
        return web.json_response(result)

    # --- Sites ---
    async def list_sites(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        raw_q = request.query.get("q", "").strip()
        pincode = request.query.get("pincode", "").strip()
        city = request.query.get("city", "").strip()
        raw_cats = request.query.get("categories", "").strip()
        requested_categories = [c.strip() for c in raw_cats.split(",") if c.strip()]
        if raw_q or pincode or city:
            resolved, _ = await resolve_location_smart_async(
                query=raw_q,
                pincode=pincode,
                city=city,
                db=db,
                location_http_client=location_http_client,
                llm_http_client=llm_http_client,
            )
        else:
            resolved = resolve_location(None)

        sites_out = []
        for s in db.list_sites(user.id):
            deliverable, note = evaluate_site_serviceability(s.id, resolved)
            if s.is_custom:
                deliverable = True
                note = "Custom store"
            cat_ok, cat_note = evaluate_site_category_compatibility(
                s.supported_categories,
                requested_categories,
                is_custom=s.is_custom,
            )
            item = s.model_dump()
            item["is_deliverable"] = deliverable
            item["delivery_note"] = note
            item["is_category_compatible"] = cat_ok
            item["category_note"] = cat_note
            sites_out.append(item)

        eligible_count = sum(
            1 for item in sites_out if item["is_deliverable"] and item["is_category_compatible"]
        )
        return web.json_response(
            {
                "sites": sites_out,
                "resolved_location_label": resolved.label,
                "requested_categories": requested_categories,
                "deliverable_count": sum(1 for item in sites_out if item["is_deliverable"]),
                "eligible_count": eligible_count,
            }
        )

    async def add_site(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        payload = await _parse_model(request, CustomSiteCreate)
        site = db.add_custom_site(payload.name, payload.domain, payload.color, user_id=user.id)
        return web.json_response({"site": site.model_dump()}, status=201)

    async def delete_site(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        site_id = request.match_info["site_id"]
        if not db.delete_custom_site(site_id, user_id=user.id):
            return _json_error("Custom site not found or built-in site cannot be removed", 404)
        return web.json_response({"deleted": site_id})

    # --- Suggestions & Sample Baskets ---
    async def catalog_suggestions(request: web.Request) -> web.Response:
        q = request.query.get("q", "")
        return web.json_response(
            {
                "suggestions": get_catalog_suggestions(q),
                "sample_baskets": SAMPLE_BASKETS,
            }
        )

    # --- Smart Search Intent & Category Options Analysis ---
    async def search_analyze(request: web.Request) -> web.Response:
        req = await _parse_model(request, SearchAnalyzeRequest)
        analysis = await analyze_search_queries(
            db, req.products, req.location, http_client=llm_http_client
        )
        return web.json_response(analysis)

    async def search_visual_designs(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        req = await _parse_model(request, VisualDesignSearchRequest)
        result = await service.find_visual_designs(req, user_id=user.id)
        return web.json_response(result)

    # --- Comparison & Rescore ---
    async def compare(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        req = await _parse_model(request, CompareRequest)
        resp = await service.compare(req, user_id=user.id)
        return web.json_response(resp.model_dump())

    async def rescore(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        req = await _parse_model(request, RescoreRequest)
        updated = service.rescore(
            req.comparison_id, req.weights, req.filters, req.location, user_id=user.id
        )
        if updated is None:
            return _json_error("Comparison ID not found", 404)
        return web.json_response(updated.model_dump())

    async def verify_live_offer(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        req = await _parse_model(request, VerifyLiveOfferRequest)
        result = await service.verify_live_offer(req, user_id=user.id)
        if result.get("status") == "not_found":
            return _json_error(str(result.get("message") or "Offer not found"), 404)
        return web.json_response(result)

    # --- URL Metadata & Custom Offers ---
    async def parse_url(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        req = await _parse_model(request, ParseUrlRequest)
        result = await parse_product_url(req.url, db.get_site_map(user.id))
        return web.json_response(result)

    async def list_custom_offers(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        rows = db.list_custom_offers(user_id=user.id)
        return web.json_response(
            {
                "offers": [
                    {"query_pattern": pat, "offer": offer.model_dump()} for pat, offer in rows
                ]
            }
        )

    async def add_custom_offer(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        payload = await _parse_model(request, CustomOfferCreate)
        site_map = db.get_site_map(user.id)
        site = site_map.get(payload.site_id)
        if not site:
            return _json_error(f"Unknown site_id '{payload.site_id}'", 400)

        offer_id = f"manual_{uuid.uuid4().hex[:10]}"
        mrp = payload.mrp if (payload.mrp and payload.mrp >= payload.listed_price) else payload.listed_price
        inferred_brand = payload.brand.strip() or (
            payload.product_title.strip().split()[0] if payload.product_title.strip() else ""
        )
        offer = DealerOffer(
            id=offer_id,
            product_key=normalize_text(payload.product_query).replace(" ", "_"),
            product_title=payload.product_title.strip(),
            brand=inferred_brand,
            site_id=site.id,
            site_name=site.name,
            dealer_name=payload.dealer_name.strip(),
            fulfillment_tier=payload.fulfillment_tier,
            fulfillment_badge=payload.fulfillment_badge.strip() or "Custom Quote",
            mrp=mrp,
            listed_price=payload.listed_price,
            shipping_fee=payload.shipping_fee,
            bank_discount=payload.bank_discount,
            bank_offer_text=payload.bank_offer_text.strip(),
            currency=db.get_user_preferences(user.id).get("currency") or "INR",
            product_rating=payload.product_rating,
            product_review_count=payload.product_review_count,
            dealer_rating=payload.dealer_rating,
            dealer_review_count=payload.dealer_review_count,
            delivery_days=payload.delivery_days,
            return_days=payload.return_days,
            warranty_months=payload.warranty_months,
            in_stock=payload.in_stock,
            stock_count=payload.stock_count,
            cod_available=payload.cod_available,
            product_url=payload.product_url.strip(),
            source_mode="manual",
            notes=payload.notes.strip(),
            serviceable_zones=payload.serviceable_zones,
            serviceable_pincodes=payload.serviceable_pincodes,
        )
        db.save_custom_offer(payload.product_query, offer, user_id=user.id)
        return web.json_response({"offer": offer.model_dump()}, status=201)

    async def delete_custom_offer(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        offer_id = request.match_info["offer_id"]
        if not db.delete_custom_offer(offer_id, user_id=user.id):
            return _json_error("Custom offer not found", 404)
        return web.json_response({"deleted": offer_id})

    # --- Saved Lists ---
    async def get_lists(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        return web.json_response({"lists": db.get_saved_lists(user_id=user.id)})

    async def save_list(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        payload = await _parse_model(request, SavedListCreate)
        saved = db.save_list(
            payload.name,
            [p.model_dump() for p in payload.products],
            payload.selected_sites,
            payload.weights.model_dump(),
            payload.location.model_dump(),
            user_id=user.id,
        )
        return web.json_response({"list": saved}, status=201)

    async def delete_list(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        list_id = request.match_info["list_id"]
        if not db.delete_saved_list(list_id, user_id=user.id):
            return _json_error("Saved list not found", 404)
        return web.json_response({"deleted": list_id})

    # --- History & Export ---
    async def list_history(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        return web.json_response({"history": db.list_comparisons(user_id=user.id)})

    async def get_history_item(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        cid = request.match_info["comparison_id"]
        item = db.get_comparison(cid, user_id=user.id)
        if not item:
            return _json_error("Comparison not found", 404)
        return web.json_response(item["payload"])

    async def export_comparison(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        cid = request.match_info["comparison_id"]
        fmt = request.query.get("format", "csv").lower()
        item = db.get_comparison(cid, user_id=user.id)
        if not item:
            return _json_error("Comparison not found", 404)
        model = ComparisonResponse.model_validate(item["payload"])
        if fmt == "json":
            return web.Response(
                text=model.model_dump_json(indent=2),
                content_type="application/json",
                headers={"Content-Disposition": f'attachment; filename="{cid}.json"'},
            )
        csv_text = comparison_to_csv(model)
        return web.Response(
            text=csv_text,
            content_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{cid}.csv"'},
        )

    # --- Chat / Free LLM Assistant ---
    async def chat_endpoint(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        payload = await _parse_model(request, ChatRequest)
        comparison = None
        if payload.comparison_id:
            saved = db.get_comparison(payload.comparison_id, user_id=user.id)
            if saved:
                comparison = ComparisonResponse.model_validate(saved["payload"])
        result = await answer_chat_query(
            db,
            payload.message,
            comparison,
            payload.history,
            http_client=llm_http_client,
        )
        return web.json_response(result)

    # --- Settings ---
    async def get_settings(_: web.Request) -> web.Response:
        return web.json_response({"settings": db.get_public_settings()})

    async def update_settings(request: web.Request) -> web.Response:
        user = get_current_user(request, db)
        if not user.is_authenticated:
            return _json_error("Authentication required to modify server settings.", 401)
        payload = await _parse_model(request, SettingsUpdate)
        if payload.currency:
            db.set_setting("currency", DEFAULT_CURRENCY)
            db.set_user_preference(user.id, "currency", DEFAULT_CURRENCY)
        if payload.clear_serpapi_key:
            db.delete_setting("serpapi_key")
        elif payload.serpapi_key is not None:
            cleaned = payload.serpapi_key.strip()
            if cleaned:
                db.set_setting("serpapi_key", cleaned)
        if payload.clear_serper_key:
            db.delete_setting("serper_key")
        elif payload.serper_key is not None:
            cleaned_serper = payload.serper_key.strip()
            if cleaned_serper:
                db.set_setting("serper_key", cleaned_serper)
        if payload.clear_google_oauth:
            db.delete_setting("google_client_id")
            db.delete_setting("google_client_secret")
        else:
            if payload.google_client_id is not None and payload.google_client_id.strip():
                db.set_setting("google_client_id", payload.google_client_id.strip())
            if payload.google_client_secret is not None and payload.google_client_secret.strip():
                db.set_setting("google_client_secret", payload.google_client_secret.strip())
        if payload.clear_llm_keys:
            db.delete_setting("gemini_api_key")
            db.delete_setting("groq_api_key")
            db.delete_setting("openrouter_api_key")
            db.delete_setting("ollama_model")
        else:
            if payload.gemini_api_key is not None and payload.gemini_api_key.strip():
                db.set_setting("gemini_api_key", payload.gemini_api_key.strip())
            if payload.groq_api_key is not None and payload.groq_api_key.strip():
                db.set_setting("groq_api_key", payload.groq_api_key.strip())
            if payload.openrouter_api_key is not None and payload.openrouter_api_key.strip():
                db.set_setting("openrouter_api_key", payload.openrouter_api_key.strip())
            if payload.ollama_model is not None:
                db.set_setting("ollama_model", payload.ollama_model.strip())
        return web.json_response({"settings": db.get_public_settings()})

    app.router.add_get("/", index)
    app.router.add_get("/api/health", health)
    app.router.add_get("/api/auth/me", auth_me)
    app.router.add_get("/api/auth/google/login", google_login)
    app.router.add_get("/api/auth/google/callback", google_callback)
    app.router.add_post("/api/auth/google/id-token", google_id_token_login)
    app.router.add_post("/api/auth/logout", auth_logout)
    app.router.add_post("/api/auth/import-guest", import_guest_data)
    app.router.add_get("/api/preferences", get_preferences)
    app.router.add_post("/api/preferences", update_preferences)
    app.router.add_get("/api/location/resolve", resolve_location_endpoint)
    app.router.add_get("/api/location/detect", detect_location_endpoint)
    app.router.add_get("/api/sites", list_sites)
    app.router.add_post("/api/sites", add_site)
    app.router.add_delete("/api/sites/{site_id}", delete_site)
    app.router.add_get("/api/catalog/suggestions", catalog_suggestions)
    app.router.add_post("/api/search/analyze", search_analyze)
    app.router.add_post("/api/search/visual-designs", search_visual_designs)
    app.router.add_post("/api/compare", compare)
    app.router.add_post("/api/rescore", rescore)
    app.router.add_post("/api/offers/parse-url", parse_url)
    app.router.add_post("/api/offers/verify-live", verify_live_offer)
    app.router.add_get("/api/offers/custom", list_custom_offers)
    app.router.add_post("/api/offers/custom", add_custom_offer)
    app.router.add_delete("/api/offers/custom/{offer_id}", delete_custom_offer)
    app.router.add_get("/api/lists", get_lists)
    app.router.add_post("/api/lists", save_list)
    app.router.add_delete("/api/lists/{list_id}", delete_list)
    app.router.add_get("/api/history", list_history)
    app.router.add_get("/api/history/{comparison_id}", get_history_item)
    app.router.add_get("/api/export/{comparison_id}", export_comparison)
    app.router.add_post("/api/chat", chat_endpoint)
    app.router.add_get("/api/settings", get_settings)
    app.router.add_post("/api/settings", update_settings)
    app.router.add_static("/static/", STATIC_DIR, show_index=False)

    async def _shutdown_browser(_: web.Application) -> None:
        if browser_engine is not None:
            await browser_engine.close()
        else:
            await shutdown_browser_engine()

    app.on_cleanup.append(_shutdown_browser)
    return app


def run() -> None:
    app = create_app()
    web.run_app(app, host=HOST, port=PORT)


if __name__ == "__main__":
    run()
