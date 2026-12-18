"""Inner dynamic Chromium (CDP) engine for live storefront loading & product verification.

Strictly adheres to site access controls: never bypasses CAPTCHAs, Cloudflare/AWS WAF
challenges, HTTP 403/429 gates, or login walls. Stops immediately and reports blocks cleanly.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qsl, quote, quote_plus, urlencode, urljoin, urlparse, urlunparse

import aiohttp
from bs4 import BeautifulSoup

from app.connectors.serpapi_shopping import (
    _parse_pack_metadata_from_title,
    has_out_of_stock_jsonld_availability,
    infer_design_style,
    looks_out_of_stock,
    parse_delivery_fee,
    parse_price,
)
from app.engine.matcher import match_score, normalize_text, split_core_and_unit_tokens
from app.models import DealerOffer, MarketplaceInfo, ProductQuery

_BOT_TITLE_MARKERS = (
    "access denied",
    "just a moment",
    "attention required",
    "robot check",
    "verify you are human",
    "pardon our interruption",
    "are you a human",
    "security check",
    "service unavailable",
)

_BOT_BODY_MARKERS = (
    "verify you are human",
    "robot check",
    "are you a human",
    "errors.edgesuite.net",
    "cf-challenge",
    "__cf_chl_",
    "enable javascript and cookies to continue",
    "pardon our interruption",
    "enter the characters you see below",
    "sorry, you have been blocked",
)

# Stores known to enforce Akamai/Cloudflare WAF challenges on automated browsers.
# Skipped automatically during bulk compare (never bypassed); direct links let the user view them.
_WAF_GATED_DOMAINS = (
    "bigbasket.com",
    "bbdaily.com",
    "zepto.com",
    "zeptonow.com",
    "croma.com",
    "reliancedigital.in",
    "meesho.com",
    "ajio.com",
    "tatacliq.com",
    "jiomart.com",
    "swiggy.com",
    "myntra.com",
)

_GROCERY_SNACK_STOPWORDS = {
    "ladoo",
    "laddoo",
    "laddu",
    "burfi",
    "barfi",
    "halwa",
    "namkeen",
    "bhujia",
    "sev",
    "papad",
    "facewash",
    "face",
    "shampoo",
    "serum",
    "soap",
    "cream",
    "scrub",
}

_SEARCH_URL_TEMPLATES = {
    "amazon_in": lambda q: f"https://www.amazon.in/s?k={quote_plus(q)}",
    "flipkart": lambda q: f"https://www.flipkart.com/search?q={quote_plus(q)}",
    "dmart_ready": lambda q: f"https://www.dmart.in/search?searchTerm={quote(q)}",
    "purplle": lambda q: f"https://www.purplle.com/search?q={quote_plus(q)}",
    "snapdeal": lambda q: f"https://www.snapdeal.com/search?keyword={quote_plus(q)}",
}

_CACHE_TTL_SECONDS = 180.0
_CACHE_MAX_ENTRIES = 240
_TAB_TIMEOUT_SECONDS = 11.0


@dataclass
class BrowserFetchResult:
    url: str
    html: str = ""
    status: str = "ok"  # ok | blocked | timeout | unavailable | error
    error: str = ""
    from_cache: bool = False


def find_chrome_binary() -> Optional[str]:
    """Locate a system Chromium/Google Chrome binary if available."""
    if os.environ.get("SHOPEASY_DISABLE_BROWSER_ENGINE", "").strip().lower() in ("1", "true", "yes"):
        return None
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        path = shutil.which(name)
        if path:
            return path
    return None


def is_waf_gated_domain(url_or_domain: str) -> bool:
    low = (url_or_domain or "").lower()
    host = urlparse(low).hostname or low
    host = host.removeprefix("www.")
    return any(host == d or host.endswith(f".{d}") for d in _WAF_GATED_DOMAINS)


def is_blocked_html(html: str, status_code: int = 200) -> bool:
    """Detect honest anti-bot / CAPTCHA / WAF gate pages without attempting evasion."""
    if status_code in (403, 429, 503):
        return True
    if not html:
        return status_code in (202, 401, 403, 429, 503)
    head_sample = html[:18000].lower()
    title_m = re.search(r"<title[^>]*>(.*?)</title>", head_sample, re.IGNORECASE | re.DOTALL)
    title_low = title_m.group(1).strip() if title_m else ""
    if any(marker in title_low for marker in _BOT_TITLE_MARKERS):
        return True
    if any(marker in head_sample for marker in _BOT_BODY_MARKERS):
        return True
    if len(html) < 4000 and ("access denied" in head_sample or "captcha" in head_sample):
        return True
    return False


def _parse_review_count_token(text: str) -> int:
    if not text:
        return 0
    m = re.search(r"(\d+(?:\.\d+)?)\s*([kKmM]?)", text.replace(",", "").strip())
    if not m:
        return 0
    val = float(m.group(1))
    suffix = m.group(2).lower()
    if suffix == "k":
        val *= 1000
    elif suffix == "m":
        val *= 1_000_000
    return max(0, int(round(val)))


_PRODUCE_TECH_EXCLUSIONS = {
    "adapter",
    "charger",
    "cable",
    "usb",
    "iphone",
    "ipad",
    "macbook",
    "airpods",
    "smartwatch",
    "case",
    "cover",
    "tempered",
    "earpods",
}


def _is_relevant_card(query: ProductQuery, card_title: str, category_group: str = "") -> bool:
    from app.agent_search import classify_product_category

    if not card_title:
        return False
    norm_q = normalize_text(query.name)
    norm_t = normalize_text(card_title)
    q_core, _ = split_core_and_unit_tokens(query.name)
    t_tokens = set(norm_t.split())
    if not q_core or not t_tokens:
        return match_score(query.name, card_title) >= 0.45

    if category_group.startswith("groceries"):
        if classify_product_category(card_title)["category_group"].startswith("electronics"):
            return False
        if category_group == "groceries_fruits_veg" and (t_tokens & _PRODUCE_TECH_EXCLUSIONS):
            return False
    if category_group.startswith("electronics"):
        if classify_product_category(card_title)["category_group"].startswith("groceries"):
            return False

    # Keep grocery staple searches (e.g. 'besan') away from 'besan ladoo' or 'besan facewash' unless asked
    if category_group.startswith("groceries"):
        for bad in _GROCERY_SNACK_STOPWORDS:
            if bad in t_tokens and bad not in q_core:
                return False

    # Short/specific searches need high core-token hit rate and product noun match
    hits = len(q_core & t_tokens)
    ordered_core = [tok for tok in norm_q.split() if tok in q_core]
    if len(ordered_core) >= 2 and ordered_core[-1] not in t_tokens:
        return False
    if len(q_core) <= 2:
        if hits < len(q_core):
            return False
    else:
        if hits / len(q_core) < 0.75:
            return False

    return match_score(query.name, card_title) >= 0.40


def _merge_brand_and_title(parts: list[str]) -> str:
    cleaned = [p.strip() for p in parts if p and p.strip()]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    first, rest = cleaned[0], " ".join(cleaned[1:])
    if rest.lower().startswith(first.lower()):
        return rest
    return f"{first} {rest}".strip()


def _select_distinct_ranked_offers(
    candidates: list[tuple[float, DealerOffer]],
    max_offers: int,
) -> list[DealerOffer]:
    """Sort candidates by relevance then price, removing identical URL/seller/title duplicates."""
    candidates.sort(key=lambda pair: (-round(pair[0], 3), pair[1].listed_price))
    selected: list[DealerOffer] = []
    seen_sig: set[tuple[str, float, str]] = set()
    for _, offer in candidates:
        url_path = (urlparse(offer.product_url).path or "").strip().lower()
        identity = url_path or (offer.dealer_name or "").strip().lower()
        sig = (normalize_text(offer.product_title), round(float(offer.listed_price), 2), identity)
        if sig in seen_sig:
            continue
        seen_sig.add(sig)
        selected.append(offer)
        if len(selected) >= max_offers:
            break
    return selected


def _clean_product_image_url(raw_url: str, base_url: str) -> str:
    """Validate and absolutize a real product photo URL, skipping badges/icons/sprites."""
    raw = (raw_url or "").strip()
    if not raw or raw.startswith("data:") or raw.startswith("blob:"):
        return ""
    if raw.startswith("//"):
        raw = "https:" + raw
    elif raw.startswith("/"):
        raw = urljoin(base_url, raw)
    if not raw.startswith(("http://", "https://")):
        return ""
    low = raw.lower()
    if low.endswith(".svg") or any(
        bad in low
        for bad in (
            "/fa_",
            "assured",
            "transparent-pixel",
            "grey-pixel",
            "sprite",
            "favicon",
            "/icon",
            "-icon",
            "placeholder",
            "badge",
            "promo",
            "1x1",
        )
    ):
        return ""
    return raw


def _extract_best_card_image(card: Any, base_url: str, priority_selectors: tuple[str, ...] = ()) -> str:
    if not card:
        return ""
    imgs: list[Any] = []
    for sel in priority_selectors:
        imgs.extend(card.select(sel))
    imgs.extend(card.select("img"))
    seen_imgs: set[int] = set()
    for img in imgs:
        if id(img) in seen_imgs:
            continue
        seen_imgs.add(id(img))
        for attr in ("src", "data-src", "data-lazy-src", "data-original"):
            cand = _clean_product_image_url(str(img.get(attr) or ""), base_url)
            if cand:
                return cand
        srcset = str(img.get("srcset") or "").strip()
        if srcset:
            first_part = srcset.split(",")[0].strip().split()[0]
            cand = _clean_product_image_url(first_part, base_url)
            if cand:
                return cand
    return ""


def _extract_pdp_image(soup: BeautifulSoup, ld: dict[str, Any], base_url: str) -> str:
    ld_img = ld.get("image")
    if isinstance(ld_img, list) and ld_img:
        ld_img = ld_img[0]
    if isinstance(ld_img, dict):
        ld_img = ld_img.get("url") or ld_img.get("contentUrl")
    if isinstance(ld_img, str):
        cleaned = _clean_product_image_url(ld_img, base_url)
        if cleaned:
            return cleaned
    og_img = soup.find("meta", attrs={"property": "og:image"}) or soup.find("meta", attrs={"name": "og:image"})
    if og_img and og_img.get("content"):
        cleaned = _clean_product_image_url(str(og_img["content"]), base_url)
        if cleaned:
            return cleaned
    return _extract_best_card_image(
        soup.find("main") or soup.body or soup,
        base_url,
        priority_selectors=("#landingImage", "#imgTagWrapperId img", "img[src*='rukminim']", "img[src*='m.media-amazon']"),
    )


def extract_amazon_search_offers(
    html: str,
    query: ProductQuery,
    site: MarketplaceInfo,
    max_offers: int = 3,
) -> list[DealerOffer]:
    """Parse live Amazon.in search result cards from rendered DOM."""
    if not html or is_blocked_html(html):
        return []

    soup = BeautifulSoup(html, "html.parser")
    loc_el = soup.select_one("#glow-ingress-block")
    detected_loc = loc_el.get_text(" ", strip=True) if loc_el else ""
    cat_group = (query.category_group or "").strip()

    candidates: list[tuple[float, DealerOffer]] = []
    seen_dps: set[str] = set()

    for card in soup.select('div[data-component-type="s-search-result"]'):
        h2_parts = [h.get_text(" ", strip=True) for h in card.select("h2")]
        title = _merge_brand_and_title(h2_parts)
        if not _is_relevant_card(query, title, cat_group):
            continue

        link_el = card.select_one('a.a-link-normal[href*="/dp/"], a[href*="/dp/"]')
        if not link_el or not link_el.get("href"):
            continue
        raw_href = str(link_el["href"]).split("?")[0]
        dp_match = re.search(r"(/dp/[A-Z0-9]{10})", raw_href)
        canonical_href = raw_href.split("/ref=")[0]
        if dp_match and canonical_href in seen_dps:
            continue
        product_url = urljoin("https://www.amazon.in", canonical_href)
        seen_dps.add(dp_match.group(1) if dp_match else canonical_href)

        price_el = card.select_one('.a-price:not(.a-text-price):not([data-a-strike="true"]) .a-offscreen')
        price = parse_price(price_el.get_text(strip=True) if price_el else "")
        if price is None:
            whole_el = card.select_one(".a-price-whole")
            price = parse_price(whole_el.get_text(strip=True) if whole_el else "")
        if price is None or price <= 0:
            continue

        mrp = price
        for cand_el in card.select('span[data-a-strike="true"] .a-offscreen, .a-price.a-text-price .a-offscreen'):
            cand_val = parse_price(cand_el.get_text(strip=True))
            if cand_val and cand_val > mrp:
                mrp = cand_val
                break

        rat_el = card.select_one("span.a-icon-alt")
        rating = 0.0
        if rat_el:
            rm = re.search(r"(\d+(?:\.\d+)?)\s+out of", rat_el.get_text(strip=True))
            if rm:
                rating = min(5.0, float(rm.group(1)))

        rev_el = card.select_one(
            'a[href*="#customerReviews"] span.a-size-base, '
            '.a-size-base.s-underline-text, '
            'span.a-size-mini.puis-normal-weight-text'
        )
        review_count = _parse_review_count_token(rev_el.get_text(strip=True) if rev_el else "")

        deliv_el = card.select_one('[data-cy="delivery-recipe"]')
        deliv_text = deliv_el.get_text(" ", strip=True) if deliv_el else ""
        deliv_low = deliv_text.lower()

        is_prime = bool(card.select_one("i.a-icon-prime, [aria-label*='Amazon Prime']"))
        if is_prime and "over" not in deliv_low and "delivery" in deliv_low:
            shipping_fee, ship_verified, ship_note = 0.0, True, "Amazon Prime free delivery"
        else:
            shipping_fee, ship_verified, ship_note = parse_delivery_fee(
                deliv_text, site.id, listed_price=price
            )
            if is_prime and not ship_verified:
                shipping_fee, ship_verified, ship_note = 0.0, True, "Amazon Prime free delivery"

        if "today" in deliv_low or "same day" in deliv_low or "hours" in deliv_low or "fresh" in raw_href.lower():
            delivery_days = 0
        elif "tomorrow" in deliv_low:
            delivery_days = 1
        else:
            delivery_days = 2

        stock_count: Optional[int] = None
        in_stock = True
        card_low = card.get_text(" ", strip=True).lower()
        if looks_out_of_stock(card_low):
            continue
        else:
            st_m = re.search(r"only\s+(\d+)\s+left in stock", card_low)
            if st_m:
                stock_count = int(st_m.group(1))

        bank_discount = 0.0
        bank_text = ""
        coup_m = re.search(r"save\s+₹\s*(\d+(?:\.\d+)?)\s*(?:with\s+coupon)?", card_low)
        if coup_m:
            bank_discount = float(coup_m.group(1))
            bank_text = f"Coupon: Save ₹{int(bank_discount) if bank_discount.is_integer() else bank_discount}"

        pack_label, pack_grams, unit_type = _parse_pack_metadata_from_title(title)
        brand = h2_parts[0] if len(h2_parts) >= 2 else (title.split()[0] if title.split() else "")
        sponsored = bool(card.select_one(".puis-sponsored-label-text"))
        image_url = _extract_best_card_image(card, "https://www.amazon.in", priority_selectors=("img.s-image",))

        note = "Loaded live via inner Chromium engine from Amazon.in search"
        if detected_loc:
            note += f" ({detected_loc})"

        offer = DealerOffer(
            id=f"live_dom_{uuid.uuid4().hex[:10]}",
            product_key=normalize_text(query.name).replace(" ", "_"),
            product_title=title,
            brand=brand.strip(),
            site_id=site.id,
            site_name=site.name,
            dealer_name="Amazon Verified Seller",
            fulfillment_tier="platform_assured" if is_prime else "verified_seller",
            fulfillment_badge="Prime Assured" if is_prime else "Amazon Seller",
            mrp=mrp,
            listed_price=price,
            shipping_fee=shipping_fee,
            shipping_fee_verified=ship_verified,
            shipping_fee_note=ship_note,
            bank_discount=bank_discount,
            bank_offer_text=bank_text,
            currency="INR",
            product_rating=rating,
            product_review_count=review_count,
            dealer_rating=4.5 if is_prime else 4.2,
            dealer_review_count=max(25, review_count),
            delivery_days=delivery_days,
            return_days=7,
            warranty_months=0 if cat_group.startswith("groceries") else 12,
            in_stock=in_stock,
            stock_count=stock_count,
            cod_available=True,
            product_url=product_url,
            is_direct_product_url=True,
            image_url=image_url,
            design_style=infer_design_style(title),
            price_source_label="Live Store Page",
            source_mode="live_api",
            notes=note,
            pack_weight_label=pack_label,
            pack_weight_grams=pack_grams,
            unit_measure_type=unit_type,
        )

        pref_w = normalize_text(str((query.preferences or {}).get("weight") or ""))
        w_bonus = 0.3 if (pref_w and pref_w != "any" and normalize_text(pack_label) == pref_w) else 0.0
        rel = match_score(query.name, title) + w_bonus - (0.08 if sponsored else 0.0)
        candidates.append((rel, offer))

    return _select_distinct_ranked_offers(candidates, max_offers)


def extract_flipkart_search_offers(
    html: str,
    query: ProductQuery,
    site: MarketplaceInfo,
    max_offers: int = 3,
) -> list[DealerOffer]:
    """Parse live Flipkart search product cards cleanly, preserving ?pid= variant URLs."""
    if not html or is_blocked_html(html):
        return []

    soup = BeautifulSoup(html, "html.parser")
    cat_group = (query.category_group or "").strip()
    candidates: list[tuple[float, DealerOffer]] = []
    seen_keys: set[str] = set()

    for link_el in soup.select('a[href*="/p/"]'):
        href = str(link_el.get("href") or "").strip()
        if not href:
            continue
        parsed_fk = urlparse(href)
        kept_fk = [(k, v) for k, v in parse_qsl(parsed_fk.query) if k in ("pid", "marketplace")]
        clean_path = urlunparse(parsed_fk._replace(query=urlencode(kept_fk)))
        dedup_key = parsed_fk.path
        if dedup_key in seen_keys:
            continue

        card = link_el.find_parent("div", attrs={"data-id": True}) or link_el.parent
        for _ in range(4):
            if card and "₹" not in card.get_text(" ", strip=True) and card.parent:
                card = card.parent
        if not card:
            continue

        card_text = card.get_text(" | ", strip=True)
        if "₹" not in card_text or len(card_text) > 850:
            continue

        title_candidates = [
            link_el.get("title") or "",
            link_el.get_text(" ", strip=True),
        ]
        # Exclude price-only anchor wrappers and pick descriptive title anchor text
        title = ""
        for cand in title_candidates:
            c_clean = cand.strip()
            if c_clean and not c_clean.startswith("₹") and len(c_clean) >= 6:
                title = c_clean
                break
        if not title:
            for alt_a in card.select('a[href*="/p/"]'):
                t_cand = (alt_a.get("title") or alt_a.get_text(" ", strip=True)).strip()
                if t_cand and not t_cand.startswith("₹") and len(t_cand) >= 6:
                    title = t_cand
                    break
        title = re.sub(r"\.\.\.$", "", title).strip()
        if not _is_relevant_card(query, title, cat_group):
            continue

        seen_keys.add(dedup_key)

        # Pick selling price & MRP (strip any percentage off / per-unit suffix first)
        stripped = re.sub(r"₹\s*\d+(?:,\d+)*(?:\.\d+)?\s*/\s*\d*\s*(?:kg|g|ml|l)", " ", card_text, flags=re.I)
        price_vals: list[float] = []
        for m in re.finditer(r"₹\s*(\d+(?:,\d+)*(?:\.\d+)?)", stripped):
            val = parse_price(m.group(1))
            if val is not None and val >= 10:
                price_vals.append(val)
        if not price_vals:
            continue

        listed_price = price_vals[0]
        mrp = listed_price
        if len(price_vals) >= 2 and price_vals[1] > listed_price and price_vals[1] <= listed_price * 4.5:
            mrp = price_vals[1]

        rating = 0.0
        review_count = 0
        rat_m = re.search(r"\b([1-4]\.\d|5\.0)\b\s*\|\s*\(([0-9,]+)\)", card_text)
        if not rat_m:
            rat_m = re.search(r"\b([1-4]\.\d|5\.0)\s*\(([0-9,]+)\)", card_text)
        if rat_m:
            rating = float(rat_m.group(1))
            review_count = _parse_review_count_token(rat_m.group(2))

        pack_label, pack_grams, unit_type = _parse_pack_metadata_from_title(f"{title} {card_text[:220]}")
        if pack_label and normalize_text(pack_label) not in normalize_text(title):
            title = f"{title} ({pack_label})"

        low_card = card_text.lower()
        if looks_out_of_stock(low_card):
            continue
        in_stock = True
        is_assured = bool(card.select_one('img[src*="fa_"]')) or "assured" in low_card
        product_url = urljoin("https://www.flipkart.com", clean_path)
        brand = title.split()[0] if title.split() else ""
        image_url = _extract_best_card_image(
            card,
            "https://www.flipkart.com",
            priority_selectors=("img[src*='rukminim']", "img[src*='/image/']"),
        )
        ship_ctx = " ".join(
            m.group(0)
            for m in re.finditer(r"[^|]*(?:delivery|shipping|assured|free)[^|]*", card_text, re.I)
        )
        fk_ship_fee, fk_ship_ver, fk_ship_note = parse_delivery_fee(
            ship_ctx or ("Free delivery" if is_assured else ""), site.id, listed_price=listed_price
        )

        offer = DealerOffer(
            id=f"live_dom_{uuid.uuid4().hex[:10]}",
            product_key=normalize_text(query.name).replace(" ", "_"),
            product_title=title,
            brand=brand,
            site_id=site.id,
            site_name=site.name,
            dealer_name="Flipkart Verified Seller",
            fulfillment_tier="platform_assured" if is_assured else "verified_seller",
            fulfillment_badge="F-Assured" if is_assured else "Flipkart Seller",
            mrp=mrp,
            listed_price=listed_price,
            shipping_fee=fk_ship_fee,
            shipping_fee_verified=fk_ship_ver,
            shipping_fee_note=fk_ship_note,
            bank_discount=0.0,
            currency="INR",
            product_rating=rating,
            product_review_count=review_count,
            dealer_rating=4.4 if is_assured else 4.1,
            dealer_review_count=max(20, review_count),
            delivery_days=2,
            return_days=7,
            warranty_months=0 if cat_group.startswith("groceries") else 12,
            in_stock=in_stock,
            stock_count=0 if not in_stock else None,
            cod_available=True,
            product_url=product_url,
            is_direct_product_url=True,
            image_url=image_url,
            design_style=infer_design_style(title),
            price_source_label="Live Store Page",
            source_mode="live_api",
            notes="Loaded live via inner Chromium engine from Flipkart search",
            pack_weight_label=pack_label,
            pack_weight_grams=pack_grams,
            unit_measure_type=unit_type,
        )

        pref_w = normalize_text(str((query.preferences or {}).get("weight") or ""))
        w_bonus = 0.3 if (pref_w and pref_w != "any" and normalize_text(pack_label) == pref_w) else 0.0
        rel = match_score(query.name, title) + w_bonus
        candidates.append((rel, offer))

    return _select_distinct_ranked_offers(candidates, max_offers)


def extract_dmart_search_offers(
    html: str,
    query: ProductQuery,
    site: MarketplaceInfo,
    max_offers: int = 3,
) -> list[DealerOffer]:
    """Parse live DMart Ready search product cards (MRP, DMart price, weight, stock)."""
    if not html or is_blocked_html(html):
        return []

    soup = BeautifulSoup(html, "html.parser")
    hdr = soup.find("header")
    hdr_text = hdr.get_text(" ", strip=True) if hdr else ""
    store_city_hint = ""
    if "mumbai" in hdr_text.lower():
        store_city_hint = "DMart web Mumbai storefront"
    elif "bengaluru" in hdr_text.lower() or "bangalore" in hdr_text.lower():
        store_city_hint = "DMart web Bengaluru storefront"

    cat_group = (query.category_group or "").strip()
    candidates: list[tuple[float, DealerOffer]] = []
    seen_hrefs: set[str] = set()

    for link_el in soup.select('a[href*="/product/"]'):
        raw_title = link_el.get_text(" ", strip=True)
        href = str(link_el.get("href") or "").strip()
        if not raw_title or not href or href in seen_hrefs:
            continue
        if not _is_relevant_card(query, raw_title, cat_group):
            continue

        parent = link_el.parent
        card_text = ""
        for _ in range(6):
            if not parent:
                break
            txt = parent.get_text(" | ", strip=True)
            if "MRP" in txt and "DMart" in txt:
                card_text = txt
                break
            parent = parent.parent
        if not card_text:
            continue

        seen_hrefs.add(href)
        dm_m = re.search(r"DMart\s*\|\s*₹\s*\|\s*(\d+(?:,\d+)*(?:\.\d+)?)|DMart\s*₹\s*(\d+(?:,\d+)*(?:\.\d+)?)", card_text, re.I)
        mrp_m = re.search(r"MRP\s*\|\s*₹\s*\|\s*(\d+(?:,\d+)*(?:\.\d+)?)|MRP\s*₹\s*(\d+(?:,\d+)*(?:\.\d+)?)", card_text, re.I)
        listed_price = parse_price((dm_m.group(1) or dm_m.group(2)) if dm_m else None)
        mrp = parse_price((mrp_m.group(1) or mrp_m.group(2)) if mrp_m else None)
        if listed_price is None:
            continue
        if mrp is None or mrp < listed_price:
            mrp = listed_price

        low_card = card_text.lower()
        if looks_out_of_stock(low_card):
            continue
        in_stock = True
        pack_label, pack_grams, unit_type = _parse_pack_metadata_from_title(raw_title)
        product_url = urljoin("https://www.dmart.in", href)
        brand = raw_title.split()[0] if raw_title.split() else ""
        image_url = _extract_best_card_image(parent, "https://www.dmart.in")

        note = "Loaded live via inner Chromium engine from DMart Ready"
        if store_city_hint:
            note += f" ({store_city_hint}; confirm exact local PIN inside DMart)"

        dm_ship_fee, dm_ship_ver, dm_ship_note = parse_delivery_fee("", site.id, listed_price=listed_price)
        offer = DealerOffer(
            id=f"live_dom_{uuid.uuid4().hex[:10]}",
            product_key=normalize_text(query.name).replace(" ", "_"),
            product_title=raw_title,
            brand=brand,
            site_id=site.id,
            site_name=site.name,
            dealer_name="DMart Ready Official",
            fulfillment_tier="platform_assured",
            fulfillment_badge="DMart Verified",
            mrp=mrp,
            listed_price=listed_price,
            shipping_fee=dm_ship_fee,
            shipping_fee_verified=dm_ship_ver,
            shipping_fee_note=dm_ship_note,
            bank_discount=0.0,
            currency="INR",
            product_rating=4.5,
            product_review_count=0,
            dealer_rating=4.5,
            dealer_review_count=500,
            delivery_days=1,
            return_days=3,
            warranty_months=0,
            in_stock=in_stock,
            stock_count=0 if not in_stock else None,
            cod_available=True,
            product_url=product_url,
            is_direct_product_url=True,
            image_url=image_url,
            design_style=infer_design_style(raw_title),
            price_source_label="Live Store Page",
            source_mode="live_api",
            notes=note,
            pack_weight_label=pack_label,
            pack_weight_grams=pack_grams,
            unit_measure_type=unit_type,
        )

        pref_w = normalize_text(str((query.preferences or {}).get("weight") or ""))
        w_bonus = 0.3 if (pref_w and pref_w != "any" and normalize_text(pack_label) == pref_w) else 0.0
        rel = match_score(query.name, raw_title) + w_bonus
        candidates.append((rel, offer))

    return _select_distinct_ranked_offers(candidates, max_offers)


def extract_purplle_search_offers(
    html: str,
    query: ProductQuery,
    site: MarketplaceInfo,
    max_offers: int = 3,
) -> list[DealerOffer]:
    """Parse live Purplle search cards (title, ₹ selling/MRP, ratings & delivery threshold)."""
    if not html or is_blocked_html(html):
        return []

    soup = BeautifulSoup(html, "html.parser")
    cat_group = (query.category_group or "").strip()
    candidates: list[tuple[float, DealerOffer]] = []
    seen_hrefs: set[str] = set()

    for link_el in soup.select('a[href*="/product/"]'):
        href = str(link_el.get("href") or "").split("?")[0].strip()
        if not href or href in seen_hrefs:
            continue
        card = link_el.find_parent("div")
        for _ in range(4):
            if card and "₹" not in card.get_text(" ", strip=True) and card.parent:
                card = card.parent
        if not card:
            continue
        card_text = card.get_text(" | ", strip=True)
        if "₹" not in card_text or len(card_text) > 700:
            continue

        title = (link_el.get("title") or "").strip()
        if len(title) < 6:
            # Purplle places promo prefix ('2 offers | ', 'CHOOSE A FREE GIFT | ') before full product title
            segments = [
                s.strip()
                for s in card_text.split("|")
                if len(s.strip()) >= 12
                and "₹" not in s
                and not re.search(r"\b\d+\s*%\s*off\b", s, re.I)
                and not re.match(r"^(?:choose a free gift|\d+\s+offers?|free gift|bestseller|ad)\b", s.strip(), re.I)
            ]
            title = max(segments, key=len) if segments else link_el.get_text(" ", strip=True).strip()
        title = re.sub(r"^(?:choose a free gift|\d+\s+offers?|free gift)\s*", "", title, flags=re.I).strip()
        if not _is_relevant_card(query, title, cat_group):
            continue
        seen_hrefs.add(href)

        low_card = card_text.lower()
        if looks_out_of_stock(low_card):
            continue

        prices = [parse_price(m.group(1)) for m in re.finditer(r"₹\s*(\d+(?:,\d+)*(?:\.\d+)?)", card_text)]
        prices = [p for p in prices if p is not None and p >= 20]
        if not prices:
            continue
        listed_price = prices[0]
        mrp = prices[1] if len(prices) >= 2 and prices[1] > listed_price else listed_price

        rat_m = re.search(r"\b([1-4]\.\d|5\.0)\b(?:\s*\|\s*\(([0-9,]+)\))?", card_text)
        rating = float(rat_m.group(1)) if rat_m else 0.0
        review_count = _parse_review_count_token(rat_m.group(2)) if (rat_m and rat_m.group(2)) else 0

        ship_fee, ship_ver, ship_note = parse_delivery_fee(
            "Free delivery above ₹499", site.id, listed_price=listed_price
        )
        image_url = _extract_best_card_image(card, "https://www.purplle.com")
        offer = DealerOffer(
            id=f"live_dom_{uuid.uuid4().hex[:10]}",
            product_key=normalize_text(query.name).replace(" ", "_"),
            product_title=title,
            brand=title.split()[0] if title.split() else "",
            site_id=site.id,
            site_name=site.name,
            dealer_name="Purplle Official",
            fulfillment_tier="platform_assured",
            fulfillment_badge="Purplle Verified",
            mrp=mrp,
            listed_price=listed_price,
            shipping_fee=ship_fee,
            shipping_fee_verified=ship_ver,
            shipping_fee_note=ship_note,
            currency="INR",
            product_rating=rating,
            product_review_count=review_count,
            dealer_rating=4.5,
            dealer_review_count=max(25, review_count),
            delivery_days=2,
            return_days=7,
            warranty_months=0,
            in_stock=True,
            cod_available=True,
            product_url=urljoin("https://www.purplle.com", href),
            is_direct_product_url=True,
            image_url=image_url,
            design_style=infer_design_style(title),
            price_source_label="Live Store Page",
            source_mode="live_api",
            notes="Loaded live via inner Chromium engine from Purplle",
        )
        candidates.append((match_score(query.name, title), offer))

    return _select_distinct_ranked_offers(candidates, max_offers)


def extract_snapdeal_search_offers(
    html: str,
    query: ProductQuery,
    site: MarketplaceInfo,
    max_offers: int = 3,
) -> list[DealerOffer]:
    """Parse live Snapdeal search cards (/product/... URLs, MRP vs Rs. selling price, ratings)."""
    if not html or is_blocked_html(html):
        return []

    soup = BeautifulSoup(html, "html.parser")
    cat_group = (query.category_group or "").strip()
    candidates: list[tuple[float, DealerOffer]] = []
    seen_hrefs: set[str] = set()

    for link_el in soup.select('a[href*="/product/"]'):
        raw_href = str(link_el.get("href") or "").split("#")[0].strip()
        if not raw_href or raw_href in seen_hrefs:
            continue
        card = link_el.find_parent("div", class_=re.compile("product-tuple|product", re.I)) or link_el.find_parent("div")
        for _ in range(3):
            if card and "Rs." not in card.get_text(" ", strip=True) and card.parent:
                card = card.parent
        if not card:
            continue
        card_text = card.get_text(" | ", strip=True)
        if ("Rs." not in card_text and "₹" not in card_text) or len(card_text) > 550:
            continue

        title = (link_el.get("title") or link_el.get_text(" ", strip=True)).strip()
        if len(title) < 6:
            segments = [
                s.strip()
                for s in card_text.split("|")
                if len(s.strip()) >= 8 and "quick view" not in s.lower() and "rs." not in s.lower() and "off" not in s.lower()
            ]
            title = segments[0] if segments else title
        if not _is_relevant_card(query, title, cat_group):
            continue
        seen_hrefs.add(raw_href)

        low_card = card_text.lower()
        if looks_out_of_stock(low_card):
            continue

        vals = [parse_price(m.group(1)) for m in re.finditer(r"(?:Rs\.?|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)", card_text)]
        vals = [v for v in vals if v is not None and v >= 20]
        if not vals:
            continue
        # Snapdeal lists MRP first then discounted Rs. price (e.g. 'Rs. 279 | Rs. 210 | 25% Off')
        if len(vals) >= 2:
            listed_price = min(vals[0], vals[1])
            mrp = max(vals[0], vals[1])
        else:
            listed_price = vals[0]
            mrp = vals[0]

        rev_m = re.search(r"\(([0-9,]+)\)", card_text)
        review_count = _parse_review_count_token(rev_m.group(1)) if rev_m else 0
        pack_label, pack_grams, unit_type = _parse_pack_metadata_from_title(title)

        ship_fee, ship_ver, ship_note = parse_delivery_fee(
            "", site.id, listed_price=listed_price
        )
        image_url = _extract_best_card_image(card, "https://www.snapdeal.com")
        offer = DealerOffer(
            id=f"live_dom_{uuid.uuid4().hex[:10]}",
            product_key=normalize_text(query.name).replace(" ", "_"),
            product_title=title,
            brand=title.split()[0] if title.split() else "",
            site_id=site.id,
            site_name=site.name,
            dealer_name="Snapdeal Seller",
            fulfillment_tier="verified_seller",
            fulfillment_badge="Snapdeal Assured",
            mrp=mrp,
            listed_price=listed_price,
            shipping_fee=ship_fee,
            shipping_fee_verified=ship_ver,
            shipping_fee_note=ship_note,
            currency="INR",
            product_rating=4.1 if review_count else 0.0,
            product_review_count=review_count,
            dealer_rating=4.1,
            dealer_review_count=max(20, review_count),
            delivery_days=4,
            return_days=7,
            warranty_months=0 if cat_group.startswith("groceries") else 12,
            in_stock=True,
            cod_available=True,
            product_url=urljoin("https://www.snapdeal.com", raw_href),
            is_direct_product_url=True,
            image_url=image_url,
            design_style=infer_design_style(title),
            price_source_label="Live Store Page",
            source_mode="live_api",
            notes="Loaded live via inner Chromium engine from Snapdeal",
            pack_weight_label=pack_label,
            pack_weight_grams=pack_grams,
            unit_measure_type=unit_type,
        )
        candidates.append((match_score(query.name, title), offer))

    return _select_distinct_ranked_offers(candidates, max_offers)


def _extract_product_json_ld(soup: BeautifulSoup) -> dict[str, Any]:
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
            else (data.get("@graph", []) if isinstance(data, dict) and isinstance(data.get("@graph"), list) else ([data] if isinstance(data, dict) else []))
        )
        for node in nodes:
            if isinstance(node, dict) and "product" in str(node.get("@type", "")).lower():
                return node
    return {}


_SPEC_UI_NOISE = (
    "my profile",
    "become a seller",
    "add to cart",
    "buy now",
    "show more",
    "view details",
    "see other sellers",
    "login",
    "sign in",
    "cookie",
    "copyright",
    "all rights reserved",
    "skip to main",
    "notify me",
    "recently viewed",
    "sponsored",
    "ratings & reviews",
    "questions and answers",
    "free delivery",
    "apply",
)


def _clean_spec_item(raw: str) -> str:
    txt = re.sub(r"\s+", " ", (raw or "").replace("\xa0", " ")).strip(" |-•·:\t\n")
    if not txt or len(txt) < 4 or len(txt) > 115:
        return ""
    low = txt.lower()
    if any(noise in low for noise in _SPEC_UI_NOISE):
        return ""
    if "₹" in txt or re.search(r"\b\d+\s*%\s*off\b", low):
        return ""
    return txt


def _add_spec(specs: list[str], seen: set[str], raw: str, limit: int = 10) -> None:
    if len(specs) >= limit:
        return
    cleaned = _clean_spec_item(raw)
    if not cleaned:
        return
    key = re.sub(r"[^a-z0-9]+", "", cleaned.lower())
    if len(key) < 4 or key in seen:
        return
    seen.add(key)
    specs.append(cleaned)


def _extract_bank_discount_and_offer(
    soup: BeautifulSoup,
    host: str,
    page_text: str,
    listed_price: Optional[float],
) -> tuple[float, str]:
    """Extract live coupon / bank card cashback or instant discounts from rendered PDP."""
    snippets: list[str] = []
    if "amazon." in host:
        for el in soup.select(
            "#sopp_feature_div, #promoPriceBlockMessage_feature_div, "
            "#couponBadgeRegularVpc, #itembox-InstantBankDiscount, .vsx-offers-desktop-item"
        )[:6]:
            t = el.get_text(" ", strip=True)
            if t:
                snippets.append(t[:260])

    for marker in ("Bank offers", "Available offers", "Available Offers", "Instant Discount", "Offers | Coupons"):
        idx = page_text.find(marker)
        if idx != -1:
            snippets.append(page_text[idx : idx + 650])

    # Case-insensitive fallback scan for bank offer / coupon phrases
    if not snippets:
        for m in re.finditer(
            r"(?:save\s*₹\s*\d+[^|]{0,50}coupon|"
            r"(?:flat|get)\s*(?:₹|rs\.?)\s*\d+(?:,\d+)*[^|]{0,70}(?:bank|card|upi|cashback|instant discount)|"
            r"\d+(?:\.\d+)?%\s*(?:instant discount|cashback)[^|]{0,80}(?:bank|card|emi|axis|sbi|hdfc|icici|kotak))",
            page_text[:18000],
            re.I,
        ):
            snippets.append(m.group(0))
            if len(snippets) >= 4:
                break

    combined = " | ".join(snippets)
    if not combined:
        return 0.0, ""

    best_amt = 0.0
    best_label = ""
    max_cap = min(15000.0, (listed_price * 0.45) if listed_price and listed_price > 0 else 5000.0)

    def _consider(amt: Optional[float], label: str) -> None:
        nonlocal best_amt, best_label
        if amt is None or amt <= 0 or amt > max_cap:
            return
        if amt > best_amt:
            best_amt = round(amt, 2)
            best_label = re.sub(r"\s+", " ", label).strip(" |-•")[:90]

    # 1. Flipkart style: "₹80 off | Apply | Flipkart Axis | Credit Card • Cashback"
    for m in re.finditer(
        r"(?:₹|rs\.?)\s*(\d+(?:,\d+)*)\s*off\s*\|\s*(?:Apply\s*\|\s*)?([^|]{3,40}(?:\|\s*Credit Card[^|]{0,30}|\|\s*Debit Card[^|]{0,30})?)",
        combined,
        re.I,
    ):
        val = parse_price(m.group(1))
        desc = m.group(2).replace("|", " ").strip()
        _consider(val, f"{desc} (₹{int(val) if val else 0} off)")

    # 2. Percentage + cap + bank (e.g. Vijay Sales / Amazon): "7.5% Instant Discount Upto Rs.2,000 on American Express"
    for m in re.finditer(
        r"(\d+(?:\.\d+)?)\s*%\s*(?:Instant\s+Discount|Cashback)\s*(?:Up\s*to|Upto|Max)\s*(?:₹|Rs\.?)\s*(\d+(?:,\d+)*)(?:\s+on\s+([^|.]{3,45}))?",
        combined,
        re.I,
    ):
        pct = float(m.group(1))
        cap_v = parse_price(m.group(2))
        bank = (m.group(3) or "Eligible Card").strip()
        if cap_v and listed_price and 0 < pct <= 35:
            est = min(round(listed_price * (pct / 100.0), 0), cap_v)
            _consider(est, f"{pct:g}% instant discount up to ₹{int(cap_v)} on {bank}")
        elif cap_v and 0 < pct <= 35:
            _consider(cap_v, f"{pct:g}% instant discount up to ₹{int(cap_v)} on {bank}")

    # 3. Flat Rs/₹ instant discount or cashback: "Flat Rs.1500 Instant Discount on ICICI Bank Credit Card"
    for m in re.finditer(
        r"(?:flat|get|extra)\s*(?:₹|rs\.?)\s*(\d+(?:,\d+)*)\s*(?:instant\s+)?(?:discount|off|cashback)(?:\s+(?:on|with)\s+([^|.]{3,48}))?",
        combined,
        re.I,
    ):
        val = parse_price(m.group(1))
        bank = (m.group(2) or "Bank / Card Offer").strip()
        _consider(val, f"₹{int(val) if val else 0} off on {bank}")

    # 4. Coupon savings: "Save ₹50 with coupon" / "Apply ₹100 coupon"
    for m in re.finditer(
        r"(?:save|apply)\s*(?:₹|rs\.?)\s*(\d+(?:,\d+)*)\s*(?:with\s+)?coupon",
        combined,
        re.I,
    ):
        val = parse_price(m.group(1))
        _consider(val, f"Store Coupon: Save ₹{int(val) if val else 0}")

    if best_amt > 0:
        return best_amt, best_label
    return 0.0, ""


_FLIPKART_SPEC_STOPWORDS = (
    "questions and answers",
    "ratings & reviews",
    "similar products",
    "might be interested",
    "frequently bought",
    "you might also like",
    "manufacturer, packer",
)


def _extract_product_specifications(
    soup: BeautifulSoup,
    host: str,
    ld: dict[str, Any],
    page_text: str,
    title: str,
) -> list[str]:
    """Extract clean, high-signal product specifications & highlights from live PDP DOM."""
    specs: list[str] = []
    seen: set[str] = set()

    # 0. Structured JSON-LD additionalProperty / attributes when present
    add_props = ld.get("additionalProperty")
    if isinstance(add_props, list):
        for prop in add_props[:10]:
            if isinstance(prop, dict):
                k = str(prop.get("name") or "").strip()
                v = str(prop.get("value") or "").strip()
                if k and v:
                    _add_spec(specs, seen, f"{k}: {v}")

    if "amazon." in host:
        for tr in soup.select(
            "#productOverview_feature_div tr, #productDetails_techSpec_section_1 tr, "
            "#productDetails_detailBullets_sections1 tr"
        )[:12]:
            cells = tr.select("th, td")
            if len(cells) >= 2:
                k = cells[0].get_text(" ", strip=True)
                v = cells[1].get_text(" ", strip=True)
                if k and v and len(k) <= 45 and len(v) <= 80:
                    _add_spec(specs, seen, f"{k}: {v}")
        for li in soup.select("#feature-bullets li, #detailBullets_feature_div li")[:8]:
            _add_spec(specs, seen, li.get_text(" ", strip=True))

    elif "flipkart." in host:
        main_txt = (soup.find("main") or soup.body or soup).get_text(" | ", strip=True)
        spec_m = re.search(
            r"\bSpecifications\b\s*\|(.*?)(?:Questions and Answers|Ratings & Reviews|Similar products|$)",
            main_txt,
            re.I,
        )
        if spec_m:
            block = spec_m.group(1)[:1600]
            segs = [s.strip() for s in block.split("|") if s.strip()]
            known_keys = {
                "brand", "model", "model id", "model name", "model number", "color", "brand color",
                "headphone type", "connectivity", "type", "ideal for", "fabric", "fit", "pattern",
                "sleeve", "pack of", "sales package", "in the box", "capacity", "ram", "internal storage",
                "storage", "processor", "operating system", "display size", "battery capacity",
                "battery life", "battery", "bluetooth version", "driver size", "noise cancellation",
                "play time", "charging time", "water resistant", "deep bass", "inline remote",
                "microphone", "shelf life", "quantity", "weight", "flavor", "organic", "warranty",
                "material", "size", "ingredients", "domestic warranty", "warranty summary",
            }
            skip_headers = {"description", "warranty", "manufacturer info", "show more", "general", "in the box"}
            i = 0
            while i < len(segs) and len(specs) < 10:
                seg_low = segs[i].lower()
                if any(st in seg_low for st in _FLIPKART_SPEC_STOPWORDS):
                    break
                if seg_low in skip_headers:
                    i += 1
                    continue
                if seg_low in known_keys and i + 1 < len(segs):
                    val = segs[i + 1]
                    if val.lower() not in skip_headers and len(val) <= 75 and "₹" not in val:
                        _add_spec(specs, seen, f"{segs[i]}: {val}")
                        i += 2
                        continue
                i += 1
        # Highlight bullets when available
        for ul in soup.select("div.xFVion ul, ul._7eSDEz, ul.G4BRas")[:2]:
            for li in ul.select("li")[:6]:
                _add_spec(specs, seen, li.get_text(" ", strip=True))

    elif "dmart." in host:
        main_txt = (soup.find("main") or soup.body or soup).get_text(" | ", strip=True)
        hl_m = re.search(
            r"(?:Product Highlights|Highlights)\s*:\s*\|(.*?)(?:Disclaimer|Frequently Bought|Similar Products|$)",
            main_txt,
            re.I,
        )
        if hl_m:
            raw_block = hl_m.group(1)[:900]
            for seg in raw_block.split("|"):
                s = seg.strip()
                if s.startswith("-") or ":" in s:
                    _add_spec(specs, seen, s)
        for kv_m in re.finditer(
            r"\b(Country Of Origin|Shelf Life|Net Weight|Pack Type|Food Preference)\b\s*[:|]\s*([^|]{2,40})",
            main_txt,
            re.I,
        ):
            _add_spec(specs, seen, f"{kv_m.group(1)}: {kv_m.group(2)}")

    elif "snapdeal." in host:
        for li in soup.select("div.spec-body li, ul.dtls-list li, .product-spec li")[:10]:
            _add_spec(specs, seen, li.get_text(" ", strip=True))
        if len(specs) < 4:
            hl_m = re.search(r"\bHighlights\b\s*\|(.*?)(?:Specifications|Description|Delivery|$)", page_text, re.I)
            if hl_m:
                for seg in hl_m.group(1)[:900].split("|"):
                    if ":" in seg or len(seg.strip()) >= 8:
                        _add_spec(specs, seen, seg)
        sp_m = re.search(r"\bSpecifications\b\s*\|(.*?)(?:Delivery|Return|$)", page_text, re.I)
        if sp_m:
            segs = [s.strip() for s in sp_m.group(1)[:700].split("|") if s.strip()]
            for i in range(len(segs) - 1):
                if any(k in segs[i].lower() for k in ("country of origin", "generic name", "net contents", "brand")):
                    _add_spec(specs, seen, f"{segs[i]}: {segs[i+1]}")

    elif "purplle." in host:
        bb_m = re.search(r"Best Before\s*:?\s*\|?\s*([0-9]{1,2}\s+[A-Za-z]+\s+\d{4})", page_text, re.I)
        if bb_m:
            _add_spec(specs, seen, f"Best Before: {bb_m.group(1)}")
        cat_m = re.search(r"(#\d+\s+Best Seller(?:\s+In\s+[^|]{3,30})?)", page_text, re.I)
        if cat_m:
            _add_spec(specs, seen, cat_m.group(1))
        for kv_m in re.finditer(
            r"\b(Skin Type|Hair Type|Concern|Benefits|Key Ingredients|Formulation|Container Type|Finish)\b\s*[:|]\s*([^|]{3,65})",
            page_text[:12000],
            re.I,
        ):
            _add_spec(specs, seen, f"{kv_m.group(1)}: {kv_m.group(2)}")

    elif "vijaysales." in host:
        kf_m = re.search(r"\bKey Features\b\s*\|(.*?)(?:Specification|Warranty|Offers|$)", page_text, re.I)
        if kf_m:
            segs = [s.strip() for s in kf_m.group(1)[:900].split("|") if s.strip()]
            i = 0
            while i < len(segs) and len(specs) < 8:
                if i + 1 < len(segs) and segs[i + 1].startswith(":"):
                    _add_spec(specs, seen, f"{segs[i]} {segs[i + 1]}")
                    i += 2
                else:
                    _add_spec(specs, seen, segs[i])
                    i += 1
        sp_m = re.search(r"\bWarranty\b\s*\|\s*(\d+\s*(?:Year|Month)[^|]{0,50})", page_text, re.I)
        if sp_m:
            _add_spec(specs, seen, f"Warranty: {sp_m.group(1)}")

    # Universal JSON-LD attributes & concise description fallback
    for attr_key, label in (("model", "Model"), ("color", "Color"), ("material", "Material"), ("size", "Size")):
        val = ld.get(attr_key)
        if isinstance(val, str) and val.strip():
            _add_spec(specs, seen, f"{label}: {val.strip()}")

    if len(specs) < 3:
        desc = str(ld.get("description") or "").strip()
        if desc:
            for sent in re.split(r"[.;\n]+", desc):
                s = sent.strip()
                if len(s) >= 15 and title.lower()[:20] not in s.lower() and not re.match(r"^(?:buy|shop|order)\b", s, re.I):
                    _add_spec(specs, seen, s)
                    if len(specs) >= 5:
                        break

    return specs


def _extract_policy_and_eta(
    page_text: str,
    deliv_extract_text: str,
    host: str,
    cat_group_hint: str = "",
) -> dict[str, Any]:
    """Extract warranty months, return policy days, COD flag, and delivery ETA days."""
    result: dict[str, Any] = {}
    sample = f"{deliv_extract_text} | {page_text[:18000]}"

    if "no warranty" in sample.lower() or "without warranty" in sample.lower():
        result["warranty_months"] = 0
    else:
        wm = re.search(
            r"(?:warranty(?:\s+summary)?|warranty\s*:|with\s+.*?\bwarranty)[^|]{0,35}?\b(\d+)\s*(years?|yrs?|months?|mos?)\b|"
            r"\b(\d+)\s*(years?|months?)\s+(?:manufacturer\s+|brand\s+|product\s+|domestic\s+)?warranty\b|"
            r"\b(\d+)\s+year\s+with\s+(?:flipkart|brand|amazon)\b",
            sample,
            re.I,
        )
        if wm:
            num_str = wm.group(1) or wm.group(3) or wm.group(5)
            unit_str = (wm.group(2) or wm.group(4) or "year").lower()
            if num_str:
                months = int(num_str) * (12 if unit_str.startswith("y") else 1)
                if 0 <= months <= 120:
                    result["warranty_months"] = months
        elif cat_group_hint.startswith("groceries"):
            result["warranty_months"] = 0

    if "non-returnable" in sample.lower() or "no return" in sample.lower():
        result["return_days"] = 0
    else:
        rm = re.search(
            r"\b(\d+)\s*[- ]*days?\s*(?:replacement|return|exchange)(?:\s+policy|\s+guarantee)?\b",
            sample,
            re.I,
        )
        if rm:
            rdays = int(rm.group(1))
            if 0 <= rdays <= 90:
                result["return_days"] = rdays

    low_sample = sample.lower()
    if "cash on delivery not available" in low_sample or "cod not available" in low_sample or "prepaid only" in low_sample:
        result["cod_available"] = False
    elif "cash on delivery" in low_sample or "pay on delivery" in low_sample:
        result["cod_available"] = True

    d_low = f"{deliv_extract_text} {page_text[:6000]}".lower()
    if "blinkit." in host or "today" in d_low or "same day" in d_low or re.search(r"\b\d+\s*mins?\b", d_low):
        result["delivery_days"] = 0
    elif "tomorrow" in d_low:
        result["delivery_days"] = 1
    else:
        dm_range = re.search(r"(?:deliver(?:ed|y)\s+in|arrives\s+in)\s*(\d+)(?:\s*-\s*(\d+))?\s*days?", d_low)
        if dm_range:
            d1 = int(dm_range.group(1))
            d2 = int(dm_range.group(2)) if dm_range.group(2) else d1
            result["delivery_days"] = min(30, round((d1 + d2) / 2))
        else:
            dt_m = re.search(
                r"delivery\s+by\s*\|?\s*(?:[a-z]+,\s*)?(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)",
                d_low,
            )
            if dt_m:
                months_map = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
                day_num = int(dt_m.group(1))
                mon_num = months_map[dt_m.group(2)]
                now = datetime.now()
                try:
                    target = datetime(now.year, mon_num, day_num)
                    if (target - now).days < -30:
                        target = datetime(now.year + 1, mon_num, day_num)
                    diff = max(1, min(14, (target.date() - now.date()).days))
                    result["delivery_days"] = diff
                except ValueError:
                    pass

    return result


def _detect_dom_out_of_stock(
    soup: BeautifulSoup,
    host: str,
    offers_node: dict[str, Any],
    page_text: str,
) -> bool:
    """Multi-signal stock check: Schema.org availability, buy-box buttons, and store DOM text."""
    if has_out_of_stock_jsonld_availability(offers_node.get("availability")):
        return True

    # Primary CTA buttons scoped to buy-box/main product area (avoid related carousel false OOS)
    buybox_root = (
        soup.select_one(
            "#desktop_buybox, #buybox, #addToCart_feature_div, #ppd, "
            "[data-testid='add-to-cart'], [data-testid='buy-box'], main"
        )
        or soup.body
        or soup
    )
    has_add_cart = False
    has_oos_cta = False
    for btn in buybox_root.select("button, a[role='button'], input[type='submit']")[:25]:
        b_txt = (btn.get("value") or btn.get("title") or btn.get_text(" ", strip=True) or "").strip().lower()
        if not b_txt or len(b_txt) > 45:
            continue
        if any(k in b_txt for k in ("add to cart", "buy now", "add to bag", "add item")):
            has_add_cart = True
        if b_txt in ("notify me", "sold out", "out of stock", "currently unavailable") or (
            any(k in b_txt for k in ("notify me", "out of stock", "sold out"))
            and "add" not in b_txt
        ):
            has_oos_cta = True
    if has_oos_cta and not has_add_cart:
        return True

    main_el = soup.find("main") or soup.body or soup
    hero_txt = main_el.get_text(" ", strip=True)[:6500].lower()

    if "amazon." in host:
        av_el = soup.select_one("#availability, #outOfStock, #outOfStockBuyBox_feature_div")
        if av_el and looks_out_of_stock(av_el.get_text(" ", strip=True)):
            return True
    elif "flipkart." in host:
        if any(
            m in hero_txt
            for m in ("currently out of stock", "temporarily unavailable", "coming soon", "sold out")
        ):
            return True
    elif "dmart." in host:
        if looks_out_of_stock(hero_txt) and not has_add_cart:
            return True
        if "out of stock" in hero_txt[:4000] or "currently unavailable" in hero_txt[:4000]:
            return True
    else:
        if any(
            m in hero_txt[:5000]
            for m in ("out of stock", "currently unavailable", "temporarily unavailable", "sold out")
        ) and not has_add_cart:
            return True

    return False


def extract_live_product_page(
    html: str,
    url: str,
    matched_site: Optional[MarketplaceInfo] = None,
) -> dict[str, Any]:
    """Extract live price, MRP, stock, ratings, and seller from a dynamically loaded product page."""
    parsed = urlparse(url)
    site_name = matched_site.name if matched_site else (parsed.netloc or "")
    site_id = matched_site.id if matched_site else ""

    if is_blocked_html(html):
        return {
            "status": "blocked",
            "site_id": site_id,
            "site_name": site_name,
            "message": f"{site_name} returned an anti-bot/Access Denied gate. Open the link directly in your browser.",
        }

    soup = BeautifulSoup(html, "html.parser")
    ld = _extract_product_json_ld(soup)

    title = str(ld.get("name", "")).strip()
    offers_node = ld.get("offers", {})
    if isinstance(offers_node, list):
        offers_node = offers_node[0] if offers_node else {}
    if not isinstance(offers_node, dict):
        offers_node = {}

    price = parse_price(offers_node.get("price") or offers_node.get("lowPrice"))
    mrp = parse_price(offers_node.get("highPrice"))
    agg_rating = ld.get("aggregateRating", {}) if isinstance(ld.get("aggregateRating"), dict) else {}
    rating = parse_price(agg_rating.get("ratingValue"))
    review_count = int(parse_price(agg_rating.get("reviewCount") or agg_rating.get("ratingCount")) or 0)

    seller_node = offers_node.get("seller", {})
    dealer_name = (seller_node.get("name", "") if isinstance(seller_node, dict) else str(seller_node or "")).strip()
    brand_node = ld.get("brand", {})
    brand = (brand_node.get("name", "") if isinstance(brand_node, dict) else str(brand_node or "")).strip()

    availability = str(offers_node.get("availability", "")).lower()
    host = (parsed.hostname or "").lower()
    page_text = soup.get_text(" ", strip=True)
    in_stock = not _detect_dom_out_of_stock(soup, host, offers_node, page_text)
    deliv_extract_text = ""
    shipping_rate_val: Optional[float] = None
    ship_node = offers_node.get("shippingDetails")
    if isinstance(ship_node, dict):
        rate_node = ship_node.get("shippingRate")
        if isinstance(rate_node, dict):
            parsed_rate = parse_price(rate_node.get("value"))
            if parsed_rate is not None:
                shipping_rate_val = parsed_rate
            elif str(rate_node.get("value", "")).strip() == "0":
                shipping_rate_val = 0.0

    # Store-specific rich selectors when JSON-LD omits dynamic price/MRP/reviews
    if "amazon." in host:
        h1 = soup.select_one("#productTitle")
        if h1 and h1.get_text(strip=True):
            title = h1.get_text(" ", strip=True)
        pw = soup.select_one("#corePriceDisplay_desktop_feature_div .a-price:not(.a-text-price) .a-offscreen, .a-price:not(.a-text-price) .a-offscreen")
        if pw and price is None:
            price = parse_price(pw.get_text(strip=True))
        elif pw:
            dom_p = parse_price(pw.get_text(strip=True))
            if dom_p:
                price = dom_p
        mrp_el = soup.select_one(".basisPrice .a-offscreen, span[data-a-strike='true'] .a-offscreen")
        if mrp_el:
            mrp = parse_price(mrp_el.get_text(strip=True)) or mrp
        sel_el = soup.select_one("#sellerProfileTriggerId, #merchant-info")
        if sel_el and not dealer_name:
            dealer_name = sel_el.get_text(" ", strip=True)[:80]
        rat_el = soup.select_one("#acrPopover span.a-icon-alt")
        if rat_el and rating is None:
            rm = re.search(r"(\d+(?:\.\d+)?)\s+out of", rat_el.get_text(strip=True))
            if rm:
                rating = float(rm.group(1))
        rev_el = soup.select_one("#acrCustomerReviewText")
        if rev_el and not review_count:
            review_count = _parse_review_count_token(rev_el.get_text(strip=True))
        del_el = soup.select_one("#mir-layout-DELIVERY_BLOCK, #deliveryBlockMessage")
        if del_el:
            deliv_extract_text = del_el.get_text(" ", strip=True)

    elif "blinkit." in host:
        mrp_m = re.search(r"\bMRP\s*₹\s*(\d+(?:,\d+)*(?:\.\d+)?)", page_text[:5000], re.I)
        if mrp_m:
            dom_m = parse_price(mrp_m.group(1))
            if dom_m and (price is None or dom_m >= price):
                mrp = dom_m
        elif price is not None:
            # Blinkit displays selling price immediately followed by strikethrough MRP (e.g. ₹227 ₹253)
            p_vals = [
                parse_price(m.group(1))
                for m in re.finditer(r"₹\s*(\d+(?:,\d+)*(?:\.\d+)?)(?!\s*/)", page_text[:4500])
            ]
            for idx_p, pv in enumerate(p_vals):
                if pv == price and idx_p + 1 < len(p_vals):
                    cand_mrp = p_vals[idx_p + 1]
                    if cand_mrp and price < cand_mrp <= price * 2.5:
                        mrp = cand_mrp
                        break

    elif "dmart." in host:
        h1 = soup.select_one("h1")
        h1_text = h1.get_text(" ", strip=True) if h1 else ""
        if h1_text:
            title = h1_text
        if not title and not h1_text:
            return {
                "status": "partial",
                "site_id": site_id,
                "site_name": site_name,
                "message": "Product is unavailable or not listed at this DMart storefront.",
            }
        # Extract DMart price/MRP from product region (avoid carousel noise when product unavailable)
        main_txt = (soup.find("main") or soup.body or soup).get_text(" ", strip=True)
        dm_m = re.search(r"DMart\s*₹\s*(\d+(?:,\d+)*(?:\.\d+)?)", main_txt, re.I)
        mrp_m = re.search(r"MRP\s*₹\s*(\d+(?:,\d+)*(?:\.\d+)?)", main_txt, re.I)
        if dm_m:
            dom_p = parse_price(dm_m.group(1))
            if dom_p:
                price = dom_p
        if mrp_m:
            dom_m = parse_price(mrp_m.group(1))
            if dom_m:
                mrp = dom_m

    elif "flipkart." in host:
        h1 = soup.select_one("h1, span.VU-ZEz, span.B_NuCI")
        if h1 and h1.get_text(strip=True):
            title = h1.get_text(" ", strip=True)
        fk_price_el = soup.select_one("div.Nx9bqj, div._30jeq3")
        if fk_price_el:
            dom_p = parse_price(fk_price_el.get_text(strip=True))
            if dom_p:
                price = dom_p
        fk_mrp_el = soup.select_one("div.yRaY8j, div._3I9_wc")
        if fk_mrp_el:
            dom_m = parse_price(fk_mrp_el.get_text(strip=True))
            if dom_m:
                mrp = dom_m
        sel_el = soup.select_one("#sellerName span, #sellerName")
        if sel_el and not dealer_name:
            dealer_name = sel_el.get_text(" ", strip=True).split()[0]
        if not dealer_name:
            sel_m = re.search(
                r"\bSeller:\s*([A-Za-z0-9][A-Za-z0-9 .&_-]{1,35}?)(?:\s*\||\s*See other|\s*[1-5]\.\d|$)",
                page_text,
            )
            if sel_m:
                dealer_name = sel_m.group(1).strip()
        del_el = soup.select_one("[id*='delivery'], div.hVvnXm")
        if del_el:
            deliv_extract_text = del_el.get_text(" ", strip=True)
        if not deliv_extract_text:
            dd_m = re.search(
                r"Delivery details[^|]{0,80}(?:\|[^|]{1,45}){0,3}|Free\s+(?:Delivery|Shipping)\b[^|]{0,40}",
                page_text,
                re.I,
            )
            if dd_m:
                deliv_extract_text = dd_m.group(0)

    elif "vijaysales." in host or "purplle." in host or "snapdeal." in host or "firstcry." in host:
        h1 = soup.select_one("h1")
        if h1 and h1.get_text(strip=True) and not title:
            title = h1.get_text(" ", strip=True)
        mrp_m = re.search(r"\bMRP\s*₹\s*(\d+(?:,\d+)*(?:\.\d+)?)", page_text[:5000], re.I)
        if mrp_m:
            dom_m = parse_price(mrp_m.group(1))
            if dom_m and (price is None or dom_m >= price):
                mrp = dom_m
        del_m = re.search(
            r"(?:Free\s+(?:Delivery|Shipping)[^|]{0,50}|(?:Delivery|Shipping)[^|]{0,50}(?:₹|rs\.?)\s*\d+[^|]{0,30})",
            page_text,
            re.I,
        )
        if del_m:
            deliv_extract_text = del_m.group(0)

    if not title:
        og_t = soup.find("meta", attrs={"property": "og:title"})
        if og_t and og_t.get("content"):
            title = str(og_t["content"]).strip()
        elif soup.title and soup.title.string:
            title = re.sub(r"\s*[-|:]\s*(?:Buy|Price|Online).*$", "", soup.title.string.strip(), flags=re.I).strip()

    if price is None:
        og_p = soup.find("meta", attrs={"property": "product:price:amount"}) or soup.find("meta", attrs={"property": "og:price:amount"})
        if og_p and og_p.get("content"):
            price = parse_price(og_p["content"])

    if "amazon." in host and not title and price is None and not soup.select_one("#productTitle"):
        return {
            "status": "blocked",
            "site_id": site_id,
            "site_name": site_name,
            "message": "Amazon returned a verification page instead of product details.",
        }

    if not title and price is None:
        return {
            "status": "partial",
            "site_id": site_id,
            "site_name": site_name,
            "message": "No structured product schema or price rendered on this page.",
        }

    if mrp is None or (price is not None and mrp < price):
        mrp = price

    pack_label, pack_grams, unit_type = _parse_pack_metadata_from_title(title)
    shipping_fee, ship_verified, ship_note = parse_delivery_fee(
        deliv_extract_text,
        site_id,
        listed_price=price,
        shipping_rate_value=shipping_rate_val,
    )
    bank_discount, bank_offer_text = _extract_bank_discount_and_offer(soup, host, page_text, price)
    key_specs = _extract_product_specifications(soup, host, ld, page_text, title)
    policy_eta = _extract_policy_and_eta(page_text, deliv_extract_text, host)
    pdp_image = _extract_pdp_image(soup, ld, url.strip())

    return {
        "status": "ok",
        "site_id": site_id,
        "site_name": site_name,
        "product_title": title,
        "brand": brand or (title.split()[0] if title.split() else ""),
        "listed_price": price,
        "mrp": mrp,
        "image_url": pdp_image,
        "design_style": infer_design_style(f"{title} {' '.join(key_specs)}"),
        "shipping_fee": shipping_fee,
        "shipping_fee_verified": ship_verified,
        "shipping_fee_note": ship_note,
        "bank_discount": bank_discount,
        "bank_offer_text": bank_offer_text,
        "key_specs": key_specs,
        "warranty_months": policy_eta.get("warranty_months"),
        "return_days": policy_eta.get("return_days"),
        "cod_available": policy_eta.get("cod_available"),
        "delivery_days": policy_eta.get("delivery_days"),
        "product_rating": min(5.0, float(rating)) if rating is not None else None,
        "product_review_count": review_count or None,
        "dealer_name": dealer_name or site_name,
        "in_stock": in_stock,
        "product_url": url.strip(),
        "pack_weight_label": pack_label,
        "pack_weight_grams": pack_grams,
        "unit_measure_type": unit_type,
        "message": "Verified dynamically from live website DOM.",
    }


class ChromiumEngine:
    """Async persistent headless Chromium CDP driver with strict anti-bot compliance."""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen[str]] = None
        self._tmp_dir: Optional[str] = None
        self._ws_browser: Optional[str] = None
        self._start_lock = asyncio.Lock()
        self._tab_sem = asyncio.Semaphore(5)
        self._http_sess: Optional[aiohttp.ClientSession] = None
        self._cache: dict[str, tuple[float, BrowserFetchResult]] = {}

    @property
    def available(self) -> bool:
        return find_chrome_binary() is not None

    async def _ensure_started(self) -> str:
        async with self._start_lock:
            if self._proc and self._proc.poll() is None and self._ws_browser:
                if self._http_sess is None or self._http_sess.closed:
                    self._http_sess = aiohttp.ClientSession()
                return self._ws_browser

            binary = find_chrome_binary()
            if not binary:
                raise RuntimeError("No Chromium/Google Chrome binary installed.")

            self._cleanup_process_sync()
            self._tmp_dir = tempfile.mkdtemp(prefix="shopeasy_cdp_")
            self._proc = subprocess.Popen(
                [
                    binary,
                    "--headless=new",
                    "--no-sandbox",
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                    "--window-size=1280,900",
                    "--remote-debugging-port=0",
                    f"--user-data-dir={self._tmp_dir}",
                    "about:blank",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )

            port_file = Path(self._tmp_dir) / "DevToolsActivePort"
            for _ in range(60):
                if self._proc.poll() is not None:
                    raise RuntimeError("Headless Chromium exited unexpectedly on startup.")
                if port_file.exists():
                    lines = port_file.read_text().strip().splitlines()
                    if len(lines) >= 2:
                        self._ws_browser = f"ws://127.0.0.1:{int(lines[0])}{lines[1]}"
                        if self._http_sess is None or self._http_sess.closed:
                            self._http_sess = aiohttp.ClientSession()
                        return self._ws_browser
                await asyncio.sleep(0.05)

            self._cleanup_process_sync()
            raise RuntimeError("Timed out waiting for headless Chromium DevTools port.")

    def _cleanup_process_sync(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        self._ws_browser = None
        if self._tmp_dir:
            shutil.rmtree(self._tmp_dir, ignore_errors=True)
            self._tmp_dir = None

    async def close(self) -> None:
        if self._http_sess and not self._http_sess.closed:
            await self._http_sess.close()
        self._http_sess = None
        self._cleanup_process_sync()

    def _readiness_js(self, mode: str) -> str:
        if mode == "dmart_pdp":
            return (
                "JSON.stringify({"
                "rs: document.readyState,"
                "title: (document.title || '').toLowerCase(),"
                "ready: Boolean(document.querySelector('h1')) && ("
                "  (document.body?.textContent || '').includes('Highlights')"
                "  || (document.body?.textContent || '').includes('Disclaimer')"
                ")"
                "})"
            )
        if mode == "dmart":
            return (
                "JSON.stringify({"
                "rs: document.readyState,"
                "title: (document.title || '').toLowerCase(),"
                "ready: Boolean(document.querySelector('a[href*=\"/product/\"]')) && (document.body?.textContent || '').includes('MRP')"
                "})"
            )
        if mode == "amazon":
            return (
                "JSON.stringify({"
                "rs: document.readyState,"
                "title: (document.title || '').toLowerCase(),"
                "ready: Boolean(document.querySelector('div[data-component-type=\"s-search-result\"]')) && /₹\\s*[1-9]\\d*/.test(document.body?.textContent || '')"
                "})"
            )
        if mode == "flipkart":
            return (
                "JSON.stringify({"
                "rs: document.readyState,"
                "title: (document.title || '').toLowerCase(),"
                "ready: Boolean(document.querySelector('a[href*=\"/p/\"]')) && /₹\\s*[1-9]\\d*/.test(document.body?.textContent || '')"
                "})"
            )
        if mode == "purplle":
            return (
                "JSON.stringify({"
                "rs: document.readyState,"
                "title: (document.title || '').toLowerCase(),"
                "ready: Boolean(document.querySelector('a[href*=\"/product/\"]')) && /₹\\s*[1-9]\\d*/.test(document.body?.textContent || '')"
                "})"
            )
        if mode == "snapdeal":
            return (
                "JSON.stringify({"
                "rs: document.readyState,"
                "title: (document.title || '').toLowerCase(),"
                "ready: Boolean(document.querySelector('a[href*=\"/product/\"]')) && /Rs\\.?\\s*[1-9]\\d*/i.test(document.body?.textContent || '')"
                "})"
            )
        return (
            "JSON.stringify({"
            "rs: document.readyState,"
            "title: (document.title || '').toLowerCase(),"
            "ready: document.readyState === 'complete' && ("
            "  Array.from(document.querySelectorAll('script[type=\"application/ld+json\"]')).some(s => (s.textContent || '').includes('Product'))"
            "  || /₹\\s*[1-9]\\d*/.test(document.body?.textContent || '')"
            ")"
            "})"
        )

    async def fetch_dom(
        self,
        url: str,
        wait_mode: str = "product",
        force_refresh: bool = False,
        allow_gated_domain: bool = False,
    ) -> BrowserFetchResult:
        """Load a public webpage inside an isolated headless Chrome tab and return rendered DOM."""
        clean_url = url.strip()
        if not allow_gated_domain and is_waf_gated_domain(clean_url):
            return BrowserFetchResult(
                url=clean_url,
                status="blocked",
                error="Store uses anti-bot protection against headless browsers.",
            )

        now = time.monotonic()
        cache_key = f"{wait_mode}:{clean_url}"
        if not force_refresh:
            cached = self._cache.get(cache_key)
            if cached and (now - cached[0]) <= _CACHE_TTL_SECONDS:
                return BrowserFetchResult(
                    url=clean_url,
                    html=cached[1].html,
                    status=cached[1].status,
                    error=cached[1].error,
                    from_cache=True,
                )

        if not self.available:
            return BrowserFetchResult(url=clean_url, status="unavailable", error="Chromium binary unavailable.")

        try:
            ws_url = await self._ensure_started()
        except Exception as exc:
            return BrowserFetchResult(url=clean_url, status="unavailable", error=str(exc))

        assert self._http_sess is not None

        async def _run_tab() -> BrowserFetchResult:
            async with self._http_sess.ws_connect(ws_url, max_msg_size=32 * 1024 * 1024) as bws:
                cid = 0

                async def cmd(method: str, params: Optional[dict[str, Any]] = None, sid: Optional[str] = None) -> dict[str, Any]:
                    nonlocal cid
                    cid += 1
                    my_id = cid
                    payload: dict[str, Any] = {"id": my_id, "method": method, "params": params or {}}
                    if sid:
                        payload["sessionId"] = sid
                    await bws.send_json(payload)
                    while True:
                        msg = await bws.receive_json()
                        if msg.get("id") == my_id:
                            return msg.get("result", {})

                tid = (await cmd("Target.createTarget", {"url": "about:blank"})).get("targetId")
                if not tid:
                    return BrowserFetchResult(url=clean_url, status="error", error="Failed to open Chrome tab.")
                try:
                    sid = (await cmd("Target.attachToTarget", {"targetId": tid, "flatten": True})).get("sessionId")
                    await cmd("Page.enable", {}, sid)
                    await cmd("Page.navigate", {"url": clean_url}, sid)

                    expr = self._readiness_js(wait_mode)
                    for step in range(22):
                        await asyncio.sleep(0.3)
                        ev = await cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True}, sid)
                        try:
                            meta = json.loads(ev.get("result", {}).get("value", "{}"))
                        except Exception:
                            meta = {}
                        t_low = str(meta.get("title") or "")
                        if any(m in t_low for m in _BOT_TITLE_MARKERS):
                            return BrowserFetchResult(
                                url=clean_url,
                                status="blocked",
                                error=f"Store presented anti-bot verification ({meta.get('title', 'Access Denied')}).",
                            )
                        if step >= 3 and meta.get("rs") == "complete" and meta.get("ready"):
                            await asyncio.sleep(0.45)
                            break

                    full = await cmd(
                        "Runtime.evaluate",
                        {"expression": "document.documentElement.outerHTML", "returnByValue": True},
                        sid,
                    )
                    html = str(full.get("result", {}).get("value") or "")
                    if is_blocked_html(html):
                        return BrowserFetchResult(
                            url=clean_url,
                            status="blocked",
                            error="Store returned anti-bot/CAPTCHA gate.",
                        )
                    return BrowserFetchResult(url=clean_url, html=html, status="ok")
                finally:
                    try:
                        await cmd("Target.closeTarget", {"targetId": tid})
                    except Exception:
                        pass

        async with self._tab_sem:
            try:
                res = await asyncio.wait_for(_run_tab(), timeout=_TAB_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                res = BrowserFetchResult(url=clean_url, status="timeout", error="Timed out loading storefront page.")
            except Exception as exc:
                res = BrowserFetchResult(url=clean_url, status="error", error=str(exc) or type(exc).__name__)

        if len(self._cache) >= _CACHE_MAX_ENTRIES:
            oldest = min(self._cache, key=lambda k: self._cache[k][0])
            self._cache.pop(oldest, None)
        if res.status in ("ok", "blocked"):
            self._cache[cache_key] = (time.monotonic(), res)
        return res

    async def search_store(
        self,
        query: ProductQuery,
        site: MarketplaceInfo,
        force_refresh: bool = False,
        max_offers: int = 3,
    ) -> tuple[list[DealerOffer], list[str]]:
        """Dynamically load a store's live search page and extract real offers."""
        builder = _SEARCH_URL_TEMPLATES.get(site.id)
        if not builder:
            return [], []

        prefs = query.preferences or {}
        pref_w = str(prefs.get("weight") or "").strip()
        base_q = (query.resolved_intent or query.name).strip()
        if "_" in base_q or "(" in base_q:
            base_q = query.name.strip()
        search_tokens = [base_q]
        low_base = base_q.lower()
        # DMart Algolia search returns all pack sizes when queried cleanly by base product name
        if (
            site.id != "dmart_ready"
            and pref_w
            and pref_w.lower() != "any"
            and pref_w.lower() not in low_base
        ):
            search_tokens.append(pref_w)
        # Apparel / design qualifiers help live search return matching styles & images
        for p_key in ("color", "design", "fit"):
            p_val = str(prefs.get(p_key) or "").strip()
            if p_val and p_val.lower() != "any":
                tok = p_val.split("/")[0].split()[0].strip()
                if tok and tok.lower() not in low_base and tok.lower() not in " ".join(search_tokens).lower():
                    search_tokens.append(tok)
        search_q = " ".join(search_tokens).strip()

        wait_mode = (
            "amazon"
            if site.id == "amazon_in"
            else (
                "flipkart"
                if site.id == "flipkart"
                else (
                    "dmart"
                    if site.id == "dmart_ready"
                    else (
                        "purplle"
                        if site.id == "purplle"
                        else ("snapdeal" if site.id == "snapdeal" else "product")
                    )
                )
            )
        )
        res = await self.fetch_dom(builder(search_q), wait_mode=wait_mode, force_refresh=force_refresh)
        if res.status != "ok" or not res.html:
            if res.status == "blocked":
                return [], [f"{site.name} blocked automated lookup; click Search on {site.name} to verify."]
            return [], []

        if site.id == "amazon_in":
            offers = extract_amazon_search_offers(res.html, query, site, max_offers=max_offers)
        elif site.id == "flipkart":
            offers = extract_flipkart_search_offers(res.html, query, site, max_offers=max_offers)
        elif site.id == "dmart_ready":
            offers = extract_dmart_search_offers(res.html, query, site, max_offers=max_offers)
        elif site.id == "purplle":
            offers = extract_purplle_search_offers(res.html, query, site, max_offers=max_offers)
        elif site.id == "snapdeal":
            offers = extract_snapdeal_search_offers(res.html, query, site, max_offers=max_offers)
        else:
            offers = []

        return offers, []

    async def verify_offer(
        self,
        offer: DealerOffer,
        matched_site: Optional[MarketplaceInfo] = None,
        force_refresh: bool = False,
    ) -> tuple[DealerOffer, dict[str, Any]]:
        """Verify an existing direct-URL offer against its live dynamically loaded storefront page."""
        url = (offer.product_url or "").strip()
        if not url or not offer.is_direct_product_url:
            return offer, {"status": "skipped", "message": "No direct product URL available on this quote."}
        if is_waf_gated_domain(url):
            return offer, {
                "status": "blocked",
                "message": f"{offer.site_name} enforces anti-bot protection against headless browsers. Click Open Product to verify your local PIN price in your browser.",
            }

        wait_mode = "dmart_pdp" if "dmart." in url.lower() else "product"
        res = await self.fetch_dom(url, wait_mode=wait_mode, force_refresh=force_refresh)
        if res.status != "ok" or not res.html:
            return offer, {
                "status": res.status,
                "message": res.error or f"Could not load live page for {offer.site_name}.",
            }

        details = extract_live_product_page(res.html, url, matched_site)
        if details.get("status") != "ok":
            return offer, details

        updates: dict[str, Any] = {
            "price_source_label": "Live Store Page",
            "source_mode": "live_api",
            "notes": f"Live DOM verified from {offer.site_name} page ({details.get('message', '')})",
        }
        new_price = details.get("listed_price")
        if isinstance(new_price, (int, float)) and new_price > 0:
            updates["listed_price"] = float(new_price)
            new_mrp = details.get("mrp")
            updates["mrp"] = float(new_mrp) if isinstance(new_mrp, (int, float)) and new_mrp >= new_price else max(float(new_price), float(offer.mrp or new_price))
        if isinstance(details.get("shipping_fee"), (int, float)):
            new_ship_ver = bool(details.get("shipping_fee_verified", False))
            if new_ship_ver or not offer.shipping_fee_verified or offer.shipping_fee == 0.0:
                updates["shipping_fee"] = float(details["shipping_fee"])
                updates["shipping_fee_verified"] = new_ship_ver
                updates["shipping_fee_note"] = str(details.get("shipping_fee_note") or "")
        new_bank = details.get("bank_discount")
        if isinstance(new_bank, (int, float)) and new_bank >= 0:
            updates["bank_discount"] = float(new_bank)
            updates["bank_offer_text"] = str(details.get("bank_offer_text") or "") if new_bank > 0 else ""
        if isinstance(details.get("key_specs"), list) and details["key_specs"]:
            updates["key_specs"] = [str(s) for s in details["key_specs"][:10] if s]
        if details.get("image_url") and not offer.image_url:
            updates["image_url"] = str(details["image_url"])
        if details.get("design_style") and not offer.design_style:
            updates["design_style"] = str(details["design_style"])
        if isinstance(details.get("warranty_months"), int):
            updates["warranty_months"] = details["warranty_months"]
        if isinstance(details.get("return_days"), int):
            updates["return_days"] = details["return_days"]
        if isinstance(details.get("cod_available"), bool):
            updates["cod_available"] = details["cod_available"]
        if isinstance(details.get("delivery_days"), int):
            updates["delivery_days"] = details["delivery_days"]
        if details.get("in_stock") is False:
            updates["in_stock"] = False
            updates["stock_count"] = 0
        else:
            updates["in_stock"] = True
        if isinstance(details.get("product_rating"), (int, float)) and details["product_rating"] > 0 and offer.product_rating <= 0:
            updates["product_rating"] = float(details["product_rating"])
        if isinstance(details.get("product_review_count"), int) and details["product_review_count"] > offer.product_review_count:
            updates["product_review_count"] = details["product_review_count"]
        generic_dealers = {
            offer.site_name,
            "Online Merchant",
            "Amazon Verified Seller",
            "Flipkart Verified Seller",
            "DMart Ready Official",
            "Purplle Official",
            "Snapdeal Seller",
            "",
        }
        if details.get("dealer_name") and offer.dealer_name in generic_dealers:
            updates["dealer_name"] = str(details["dealer_name"])

        # Keep pack weight aligned if verified page explicitly sells another size
        page_pack = str(details.get("pack_weight_label") or "").strip()
        if page_pack and details.get("pack_weight_grams"):
            updates["pack_weight_label"] = page_pack
            updates["pack_weight_grams"] = float(details["pack_weight_grams"])
            updates["unit_measure_type"] = str(details.get("unit_measure_type") or "")
            if details.get("product_title"):
                updates["product_title"] = str(details["product_title"])

        updated_offer = offer.model_copy(update=updates)
        return updated_offer, {
            "status": "ok",
            "message": f"Updated live {offer.site_name} page price: ₹{updated_offer.listed_price:g}"
            + (" (Out of Stock on site)" if not updated_offer.in_stock else ""),
            "offer": updated_offer.model_dump(),
        }


_DEFAULT_BROWSER_ENGINE: Optional[ChromiumEngine] = None


def get_browser_engine() -> ChromiumEngine:
    global _DEFAULT_BROWSER_ENGINE
    if _DEFAULT_BROWSER_ENGINE is None:
        _DEFAULT_BROWSER_ENGINE = ChromiumEngine()
    return _DEFAULT_BROWSER_ENGINE


async def shutdown_browser_engine() -> None:
    global _DEFAULT_BROWSER_ENGINE
    if _DEFAULT_BROWSER_ENGINE is not None:
        await _DEFAULT_BROWSER_ENGINE.close()
        _DEFAULT_BROWSER_ENGINE = None
