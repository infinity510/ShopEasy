"""Best-effort public product metadata extraction from pasted URLs (respects site blocks/CAPTCHAs)."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.models import MarketplaceInfo

_MAX_HTML_BYTES = 1_500_000
_MAX_REDIRECTS = 3
_BLOCKED_HOSTNAMES = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"})


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return bool(
        ip_obj.is_global
        and not ip_obj.is_private
        and not ip_obj.is_loopback
        and not ip_obj.is_link_local
        and not ip_obj.is_multicast
        and not ip_obj.is_reserved
        and not ip_obj.is_unspecified
    )


def validate_public_http_url(raw_url: str) -> tuple[bool, str]:
    """Ensure URL is http/https and resolves strictly to public, non-internal IP addresses."""
    parsed = urlparse((raw_url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        return False, "Please enter a valid http/https product URL."
    if parsed.username or parsed.password:
        return False, "URLs with embedded credentials are not allowed."

    host = parsed.hostname.strip().lower().rstrip(".")
    if not host or host in _BLOCKED_HOSTNAMES or host.endswith((".local", ".internal", ".localhost")):
        return False, "Internal or local hostnames are not allowed."

    # Check literal IP directly if provided
    try:
        ipaddress.ip_address(host)
        if not _is_public_ip(host):
            return False, "Private or loopback IP addresses are not allowed."
        return True, ""
    except ValueError:
        pass

    try:
        addr_infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        # Let httpx report unreachable if DNS fails or offline
        return True, ""

    resolved_ips = {info[4][0] for info in addr_infos if info[4]}
    if not resolved_ips or not all(_is_public_ip(ip) for ip in resolved_ips):
        return False, "URLs resolving to private or internal networks are not allowed."
    return True, ""

_BOT_MARKERS = (
    "captcha",
    "verify you are human",
    "robot check",
    "access denied",
    "cloudflare",
    "are you a human",
)


def detect_site_from_url(url: str, site_map: dict[str, MarketplaceInfo]) -> Optional[MarketplaceInfo]:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    for site in site_map.values():
        domain = site.domain.lower().removeprefix("www.")
        if host == domain or host.endswith(f".{domain}"):
            return site
    return None


def _parse_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = re.sub(r"[^\d.]", "", str(value))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def _parse_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    cleaned = re.sub(r"[^\d]", "", str(value))
    try:
        return int(cleaned) if cleaned else None
    except ValueError:
        return None


def _extract_json_ld_product(soup: BeautifulSoup) -> dict[str, Any]:
    """Extract schema.org Product + Offer fields from JSON-LD scripts if present."""
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        nodes = (
            data
            if isinstance(data, list)
            else (
                data["@graph"]
                if isinstance(data, dict) and isinstance(data.get("@graph"), list)
                else ([data] if isinstance(data, dict) else [])
            )
        )
        for node in nodes:
            if not isinstance(node, dict):
                continue
            node_type = str(node.get("@type", "")).lower()
            if "product" in node_type:
                return node
    return {}


async def parse_product_url(url: str, site_map: dict[str, MarketplaceInfo]) -> dict[str, Any]:
    """Fetch public page metadata honestly; never bypasses anti-bot/CAPTCHA gates or internal SSRF."""
    current_url = url.strip()
    is_safe, err_msg = validate_public_http_url(current_url)
    if not is_safe:
        return {"status": "invalid", "message": err_msg}

    parsed = urlparse(current_url)
    matched_site = detect_site_from_url(current_url, site_map)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-IN,en;q=0.9",
    }

    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
            resp: Optional[httpx.Response] = None
            for _ in range(_MAX_REDIRECTS + 1):
                resp = await client.get(current_url, headers=headers)
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = (resp.headers.get("location") or "").strip()
                    if not loc:
                        break
                    next_url = urljoin(current_url, loc)
                    next_safe, next_err = validate_public_http_url(next_url)
                    if not next_safe:
                        return {"status": "invalid", "message": next_err}
                    current_url = next_url
                    matched_site = detect_site_from_url(current_url, site_map) or matched_site
                    continue
                break
            assert resp is not None
    except httpx.HTTPError as exc:
        return {
            "status": "unreachable",
            "site_id": matched_site.id if matched_site else "",
            "site_name": matched_site.name if matched_site else parsed.netloc,
            "message": f"Could not reach URL ({type(exc).__name__}). Enter offer details manually below.",
        }

    html = (resp.text or "")[:_MAX_HTML_BYTES]
    lower_html = html[:12000].lower()

    if resp.status_code in (403, 429, 503) or any(marker in lower_html for marker in _BOT_MARKERS):
        return {
            "status": "blocked",
            "http_status": resp.status_code,
            "site_id": matched_site.id if matched_site else "",
            "site_name": matched_site.name if matched_site else parsed.netloc,
            "message": (
                f"{matched_site.name if matched_site else parsed.netloc} returned HTTP {resp.status_code} "
                "or an anti-bot verification gate. Please enter the price, seller, and rating manually below."
            ),
        }

    if resp.status_code >= 400:
        return {
            "status": "error",
            "http_status": resp.status_code,
            "site_id": matched_site.id if matched_site else "",
            "site_name": matched_site.name if matched_site else parsed.netloc,
            "message": f"Site returned HTTP {resp.status_code}. Enter offer details manually.",
        }

    soup = BeautifulSoup(html, "lxml")
    ld = _extract_json_ld_product(soup)

    title = str(ld.get("name", "")).strip()
    if not title:
        og_title = soup.find("meta", attrs={"property": "og:title"})
        if og_title and og_title.get("content"):
            title = str(og_title["content"]).strip()
        elif soup.title and soup.title.string:
            title = soup.title.string.strip()

    offers_node = ld.get("offers", {})
    if isinstance(offers_node, list):
        offers_node = offers_node[0] if offers_node else {}
    if not isinstance(offers_node, dict):
        offers_node = {}

    price = _parse_float(offers_node.get("price") or offers_node.get("lowPrice"))
    if price is None:
        og_price = soup.find("meta", attrs={"property": "product:price:amount"}) or soup.find(
            "meta", attrs={"property": "og:price:amount"}
        )
        if og_price and og_price.get("content"):
            price = _parse_float(og_price["content"])

    agg_rating = ld.get("aggregateRating", {}) if isinstance(ld.get("aggregateRating"), dict) else {}
    rating = _parse_float(agg_rating.get("ratingValue"))
    review_count = _parse_int(agg_rating.get("reviewCount") or agg_rating.get("ratingCount"))

    seller_node = offers_node.get("seller", {})
    dealer_name = (
        seller_node.get("name", "") if isinstance(seller_node, dict) else str(seller_node or "")
    ).strip()

    brand_node = ld.get("brand", {})
    brand = (
        brand_node.get("name", "") if isinstance(brand_node, dict) else str(brand_node or "")
    ).strip()

    availability = str(offers_node.get("availability", "")).lower()
    in_stock = "outofstock" not in availability

    if not title and price is None:
        from app.connectors.browser_engine import extract_live_product_page, get_browser_engine

        engine = get_browser_engine()
        if engine.available:
            dom_res = await engine.fetch_dom(url.strip(), wait_mode="product")
            if dom_res.status == "blocked":
                return {
                    "status": "blocked",
                    "site_id": matched_site.id if matched_site else "",
                    "site_name": matched_site.name if matched_site else parsed.netloc,
                    "message": dom_res.error
                    or f"{matched_site.name if matched_site else parsed.netloc} returned an anti-bot verification gate. Please enter the price manually below.",
                }
            if dom_res.status == "ok" and dom_res.html:
                extracted = extract_live_product_page(dom_res.html, url.strip(), matched_site)
                if extracted.get("status") == "ok":
                    return extracted
        return {
            "status": "partial",
            "site_id": matched_site.id if matched_site else "",
            "site_name": matched_site.name if matched_site else parsed.netloc,
            "message": "No structured product schema found on this page. Please fill in the offer details below.",
        }

    return {
        "status": "ok",
        "site_id": matched_site.id if matched_site else "",
        "site_name": matched_site.name if matched_site else parsed.netloc,
        "product_title": title,
        "brand": brand,
        "listed_price": price,
        "product_rating": rating,
        "product_review_count": review_count,
        "dealer_name": dealer_name or (matched_site.name if matched_site else ""),
        "in_stock": in_stock,
        "product_url": url.strip(),
        "message": "Extracted public metadata. Review and adjust seller/discount fields before saving.",
    }
