"""Rich multi-site, multi-dealer demo catalog for immediate comparison out of the box."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import quote, quote_plus

from app.connectors.base import MarketplaceProvider, ProviderResult
from app.engine.location import get_site_coverage
from app.engine.matcher import match_score, normalize_text
from app.models import DealerOffer, FulfillmentTier, MarketplaceInfo, ProductQuery


@dataclass
class _OfferSpec:
    site_id: str
    dealer_name: str
    tier: FulfillmentTier
    badge: str
    listed_price: float
    shipping_fee: float
    bank_discount: float
    bank_offer_text: str
    product_rating: float
    product_reviews: int
    dealer_rating: float
    dealer_reviews: int
    delivery_days: int
    return_days: int
    warranty_months: int
    in_stock: bool = True
    cod_available: bool = True
    notes: str = ""
    serviceable_zones: tuple[str, ...] = ("metro", "tier2", "tier3_remote")
    serviceable_regions: tuple[str, ...] = ()
    available_sizes: tuple[str, ...] = ()
    stock_count: Optional[int] = None
    product_url: str = ""


def _default_serviceability(spec: _OfferSpec, category: str) -> tuple[list[str], list[str]]:
    """Derive realistic zone & regional delivery coverage by site/dealer tier and category."""
    if spec.serviceable_regions or spec.serviceable_zones != ("metro", "tier2", "tier3_remote"):
        return list(spec.serviceable_zones), list(spec.serviceable_regions)
    if spec.tier == "third_party":
        return ["metro"], []
    zones, regions = get_site_coverage(spec.site_id)
    if regions or zones != ["metro", "tier2", "tier3_remote"]:
        return zones, regions
    if category in ("Television", "Home Appliances") and spec.tier == "verified_seller":
        return ["metro", "tier2"], []
    return zones, regions


@dataclass
class _CatalogProduct:
    key: str
    title: str
    brand: str
    category: str
    aliases: list[str]
    mrp: float
    offers: list[_OfferSpec]
    available_sizes: tuple[str, ...] = ()
    fit_type: str = ""
    fabric_type: str = ""
    color_options: tuple[str, ...] = ()
    pack_weight_label: str = ""
    pack_weight_grams: float = 0.0
    unit_measure_type: str = ""
    is_organic: bool = False
    key_specs: tuple[str, ...] = ()


_SITE_DOMAINS = {
    "flipkart": "https://www.flipkart.com/search?q=",
    "amazon_in": "https://www.amazon.in/s?k=",
    "milkbasket": "https://www.milkbasket.com/",
    "dmart_ready": "https://www.dmart.in/search?searchTerm=",
    "country_delight": "https://countrydelight.in/",
    "zepto": "https://www.zepto.com/search?query=",
    "blinkit": "https://blinkit.com/s/?q=",
    "swiggy_instamart": "https://www.swiggy.com/instamart/search?query=",
    "bigbasket": "https://www.bigbasket.com/ps/?q=",
    "croma": "https://www.croma.com/searchB?q=",
    "reliance_digital": "https://www.reliancedigital.in/search?q=",
    "tata_cliq": "https://www.tatacliq.com/search/?searchCategory=all&text=",
    "vijay_sales": "https://www.vijaysales.com/search?q=",
    "jiomart": "https://www.jiomart.com/search?q=",
    "meesho": "https://www.meesho.com/search?q=",
    "snapdeal": "https://www.snapdeal.com/search?keyword=",
    "myntra": "https://www.myntra.com/",
    "ajio": "https://www.ajio.com/search/?text=",
    "nykaa": "https://www.nykaa.com/search/result/?q=",
    "purplle": "https://www.purplle.com/search?q=",
    "firstcry": "https://www.firstcry.com/search?q=",
}

_SEARCH_NOISE_PHRASES = (
    "pure & hygienic",
    "pure and hygienic",
    "sulphur-free",
    "vacuum evaporated",
)


_QUICK_COMMERCE_SEARCH_SITES = {
    "jiomart",
    "zepto",
    "blinkit",
    "swiggy_instamart",
    "dmart_ready",
}

_SEARCH_FILLER_WORDS = {
    "fine",
    "popular",
    "classic",
    "rozana",
    "gold",
    "loose",
    "carton",
    "pouch",
    "bottle",
    "pet",
    "jar",
    "tin",
    "pack",
    "approx",
    "pcs",
    "pieces",
    "unpolished",
    "premium",
    "original",
    "fresh",
    "high",
    "in",
    "fibre",
    "fiber",
    "protein",
    "made",
    "from",
    "whole",
}


def _clean_store_search_query(title: str) -> str:
    """Strip punctuation & verbose packaging copy so store fallbacks hit the exact product."""
    cleaned = title
    for phrase in _SEARCH_NOISE_PHRASES:
        cleaned = re.sub(re.escape(phrase), " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b\d+(?:\.\d+)?%\s*", " ", cleaned)
    cleaned = cleaned.replace("'", "")
    cleaned = re.sub(r"[()\[\]{}/&%,:\"]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


_SEARCH_UNIT_WORDS = {
    "kg",
    "kgs",
    "g",
    "gm",
    "gms",
    "gram",
    "grams",
    "ml",
    "l",
    "lt",
    "ltr",
    "litre",
    "litres",
    "pc",
    "pcs",
    "piece",
    "pieces",
    "unit",
    "units",
    "pk",
    "packs",
    "pouches",
    "net",
    "qty",
    "quantity",
    "x",
}


def _compact_quick_commerce_query(title: str) -> str:
    """Return a concise 2-4 word query for strict quick-commerce/dark-store search engines."""
    # Drop parenthetical pack/variant copy and trailing storefront suffixes first
    base = re.sub(r"\([^)]*\)", " ", title)
    base = re.sub(r"\s*[-|:]\s*(?:Zepto|Blinkit|BigBasket|Amazon\.in|Flipkart|DMart).*$", "", base, flags=re.IGNORECASE)
    # Remove quantities like '1 kg', '500g', '2 x 1 kg' so bare 'kg' never leaks into quick-commerce searches
    base = re.sub(
        r"\b\d+(?:\.\d+)?\s*(?:kg|kgs|g|gm|gms|gram|grams|ml|l|lt|ltr|litre|litres|pcs|pc|piece|pieces|unit|units|pack|packs|pouch|pouches|tb|gb|mb|w|mah)\b",
        " ",
        base,
        flags=re.IGNORECASE,
    )
    base = _clean_store_search_query(base)
    words = [
        w
        for w in base.split()
        if w.lower() not in _SEARCH_FILLER_WORDS
        and w.lower() not in _SEARCH_UNIT_WORDS
        and not re.fullmatch(r"\d+(?:\.\d+)?", w)
    ]
    if not words:
        return _clean_store_search_query(title)
    if len(words) > 4:
        # Keep leading brand tokens + final core product words (e.g. 'Tata Sampann ... Besan' -> 'Tata Sampann Besan')
        words = words[:2] + words[-2:]
    return " ".join(words)


def build_store_search_url(site_id: str, product_title: str, category: str = "") -> str:
    """Build a properly encoded, working external destination URL for any built-in Indian store."""
    prefix = _SITE_DOMAINS.get(site_id, "")
    if not prefix:
        return ""
    if site_id in ("milkbasket", "country_delight"):
        return prefix
    if site_id in _QUICK_COMMERCE_SEARCH_SITES:
        clean_q = _compact_quick_commerce_query(product_title) or _clean_store_search_query(product_title)
    else:
        clean_q = _clean_store_search_query(product_title) or product_title.strip()
    if site_id == "myntra":
        slug = re.sub(r"[^a-z0-9]+", "-", clean_q.lower()).strip("-") or "fashion"
        return f"https://www.myntra.com/{slug}?rawQuery={quote(clean_q)}"
    return f"{prefix}{quote_plus(clean_q)}"

_CATALOG: list[_CatalogProduct] = [
    _CatalogProduct(
        key="iphone_16_128",
        title="Apple iPhone 16 (128GB, Ultramarine)",
        brand="Apple",
        category="Smartphones",
        aliases=["iphone 16", "apple iphone 16", "iphone16 128gb", "smartphone"],
        mrp=79900,
        offers=[
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 74900, 0, 4000, "₹4,000 HDFC/ICICI Credit Card", 4.7, 18420, 4.7, 94000, 1, 7, 12, notes="Open-box delivery verified", product_url="https://www.flipkart.com/apple-iphone-16-black-128-gb/p/itm3c9366c8c93cb"),
            _OfferSpec("flipkart", "RetailNet", "platform_assured", "Flipkart Assured", 75490, 0, 4000, "₹4,000 Axis Flipkart Card", 4.7, 18420, 4.6, 51200, 2, 7, 12, product_url="https://www.flipkart.com/apple-iphone-16-black-128-gb/p/itm3c9366c8c93cb"),
            _OfferSpec("flipkart", "MobileHub Deals", "third_party", "3P Seller", 72990, 149, 0, "", 4.3, 190, 3.8, 410, 5, 0, 12, notes="Seller replacement only, no open-box", product_url="https://www.flipkart.com/apple-iphone-16-black-128-gb/p/itm3c9366c8c93cb"),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 75900, 0, 4000, "₹4,000 SBI Card Instant", 4.6, 12350, 4.8, 112000, 1, 7, 12, product_url="https://www.amazon.in/dp/B0DGJ6Q9GF"),
            _OfferSpec("amazon_in", "Cocoblu Retail", "platform_assured", "Amazon Prime", 76490, 0, 3500, "₹3,500 Amazon Pay ICICI", 4.6, 12350, 4.6, 68500, 2, 7, 12, product_url="https://www.amazon.in/dp/B0DGJ6Q9GF"),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Apple Authorized", 77900, 0, 4000, "₹4,000 ICICI/Kotak Instant", 4.8, 2140, 4.8, 19500, 1, 7, 12, notes="Same-day store pickup available", product_url="https://www.croma.com/apple-iphone-16-128gb-black-/p/309621"),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Brand Authorized", 77900, 0, 4000, "₹4,000 SBI/ICICI Card", 4.7, 1680, 4.5, 14200, 2, 7, 12),
            _OfferSpec("vijay_sales", "Vijay Sales Authorized", "brand_official", "Brand Authorized", 76990, 0, 4000, "₹4,000 HDFC Card Offer", 4.7, 890, 4.6, 9800, 2, 7, 12),
            _OfferSpec("tata_cliq", "Tata CLiQ Luxury Tech", "verified_seller", "Tata Verified", 78400, 0, 3000, "₹3,000 NeuCard Off", 4.6, 540, 4.4, 6200, 3, 7, 12),
            _OfferSpec("jiomart", "Reliance JioMart Electronics", "verified_seller", "JioMart Verified", 77490, 0, 3000, "₹3,000 Bank Instant", 4.5, 420, 4.2, 4100, 3, 7, 12),
            _OfferSpec("blinkit", "Blinkit Express Electronics", "platform_assured", "15-Min Delivery", 77900, 29, 3000, "₹3,000 HDFC Card", 4.7, 940, 4.6, 15200, 0, 7, 12, notes="Delivered in ~15 mins via local dark store"),
            _OfferSpec("zepto", "Zepto SuperSaver Tech", "platform_assured", "10-Min Delivery", 78400, 25, 3000, "₹3,000 ICICI Card", 4.6, 610, 4.5, 11800, 0, 7, 12, notes="Delivered in ~12 mins in metro zones"),
        ],
    ),
    _CatalogProduct(
        key="samsung_s24_ultra",
        title="Samsung Galaxy S24 Ultra 5G (256GB, Titanium Gray)",
        brand="Samsung",
        category="Smartphones",
        aliases=["galaxy s24 ultra", "s24 ultra", "samsung s24 ultra", "smartphone"],
        mrp=129999,
        offers=[
            _OfferSpec("amazon_in", "Darshita Etel", "platform_assured", "Amazon Prime", 104999, 0, 6000, "₹6,000 HDFC/SBI Credit", 4.6, 9840, 4.7, 45200, 1, 7, 12),
            _OfferSpec("amazon_in", "STPL Exclusive Online", "brand_official", "Samsung Authorized", 107999, 0, 6000, "₹6,000 HDFC Instant", 4.7, 9840, 4.8, 38100, 2, 7, 12),
            _OfferSpec("flipkart", "TrueComRetail", "platform_assured", "Flipkart Assured", 106999, 0, 5000, "₹5,000 Flipkart Axis", 4.6, 7420, 4.5, 31000, 2, 7, 12),
            _OfferSpec("flipkart", "BTPL Mobile Mart", "third_party", "3P Seller", 99990, 199, 0, "", 4.2, 85, 3.7, 290, 6, 0, 12, notes="Imported unit check recommended"),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Samsung Authorized", 109999, 0, 8000, "₹8,000 HDFC Upgrade Bonus", 4.8, 1520, 4.8, 19500, 1, 7, 12),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Samsung Authorized", 108999, 0, 6000, "₹6,000 ICICI Card", 4.6, 1180, 4.5, 14200, 2, 7, 12),
            _OfferSpec("vijay_sales", "Vijay Sales Authorized", "brand_official", "Samsung Authorized", 107499, 0, 6000, "₹6,000 SBI Card", 4.7, 630, 4.6, 9800, 2, 7, 12),
        ],
    ),
    _CatalogProduct(
        key="oneplus_13_256",
        title="OnePlus 13 5G (12GB/256GB, Midnight Ocean)",
        brand="OnePlus",
        category="Smartphones",
        aliases=["oneplus 13", "one plus 13", "oneplus 13 256gb", "smartphone"],
        mrp=69999,
        offers=[
            _OfferSpec("amazon_in", "Darshita Electronics", "brand_official", "OnePlus Authorized", 66999, 0, 5000, "₹5,000 ICICI Instant", 4.6, 6120, 4.7, 52000, 1, 7, 12),
            _OfferSpec("amazon_in", "Rocket Kommerce LLP", "platform_assured", "Amazon Prime", 67499, 0, 4500, "₹4,500 Amazon Pay ICICI", 4.6, 6120, 4.6, 28900, 2, 7, 12),
            _OfferSpec("flipkart", "SuperComNet", "verified_seller", "Verified Seller", 68490, 0, 3000, "₹3,000 Axis Bank", 4.5, 1890, 4.6, 94000, 3, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Brand Authorized", 69999, 0, 5000, "₹5,000 ICICI Instant", 4.7, 740, 4.8, 19500, 1, 7, 12),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Brand Authorized", 69999, 0, 5000, "₹5,000 HDFC Card", 4.6, 510, 4.5, 14200, 2, 7, 12),
            _OfferSpec("jiomart", "Reliance JioMart Electronics", "verified_seller", "JioMart Verified", 68999, 0, 3500, "₹3,500 Bank Offer", 4.4, 240, 4.2, 4100, 3, 7, 12),
        ],
    ),
    _CatalogProduct(
        key="macbook_air_m3",
        title="Apple MacBook Air 13-inch M3 (16GB RAM, 512GB SSD)",
        brand="Apple",
        category="Laptops",
        aliases=["macbook air m3", "macbook m3", "apple macbook air", "macbook air 16gb 512gb", "laptop"],
        mrp=134900,
        offers=[
            _OfferSpec("amazon_in", "Clicktech Retail Private Ltd", "platform_assured", "Amazon Prime", 121900, 0, 8000, "₹8,000 ICICI/SBI Card", 4.8, 3420, 4.7, 74000, 1, 7, 12),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 122900, 0, 8000, "₹8,000 HDFC Card", 4.8, 3420, 4.8, 112000, 2, 7, 12),
            _OfferSpec("flipkart", "TREASURE HAUL ONLINE", "platform_assured", "Flipkart Assured", 119990, 0, 5000, "₹5,000 Flipkart Axis", 4.7, 2910, 4.5, 42100, 2, 7, 12),
            _OfferSpec("flipkart", "TBL Online", "verified_seller", "Verified Seller", 118490, 199, 3000, "₹3,000 Bank Off", 4.7, 2910, 4.2, 9800, 4, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Apple Authorized", 124900, 0, 10000, "₹10,000 ICICI Instant", 4.9, 980, 4.8, 19500, 1, 7, 12, notes="Student/AppleCare bundle eligible"),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Apple Authorized", 124900, 0, 8000, "₹8,000 SBI Card", 4.7, 640, 4.5, 14200, 2, 7, 12),
            _OfferSpec("vijay_sales", "Vijay Sales Authorized", "brand_official", "Apple Authorized", 123900, 0, 8000, "₹8,000 HDFC Instant", 4.8, 410, 4.6, 9800, 2, 7, 12),
            _OfferSpec("tata_cliq", "Tata CLiQ Official", "verified_seller", "Tata Verified", 125900, 0, 6000, "₹6,000 NeuCard", 4.6, 230, 4.4, 6200, 3, 7, 12, in_stock=False),
        ],
    ),
    _CatalogProduct(
        key="sony_wh1000xm5",
        title="Sony WH-1000XM5 Wireless Noise Cancelling Headphones",
        brand="Sony",
        category="Audio",
        aliases=["sony wh-1000xm5", "sony xm5", "wh1000xm5", "sony headphones xm5", "headphones"],
        mrp=34990,
        offers=[
            _OfferSpec("amazon_in", "Clicktech Retail Private Ltd", "platform_assured", "Amazon Prime", 24990, 0, 2000, "₹2,000 HDFC Card", 4.6, 14200, 4.7, 74000, 1, 7, 12, product_url="https://www.amazon.in/dp/B09XS7JWHH"),
            _OfferSpec("amazon_in", "AudioMart India", "third_party", "3P Seller", 22750, 150, 0, "", 4.6, 14200, 3.9, 620, 5, 7, 12, notes="Check seal on delivery", product_url="https://www.amazon.in/dp/B09XS7JWHH"),
            _OfferSpec("flipkart", "CORSECA", "platform_assured", "Flipkart Assured", 24490, 0, 1500, "₹1,500 Axis Card", 4.5, 8930, 4.5, 29400, 2, 7, 12, product_url="https://www.flipkart.com/sony-wh-1000xm5-wireless-industry-leading-active-noise-cancelling-headphones-mic-bluetooth-wired/p/itmb7d860129eb21"),
            _OfferSpec("flipkart", "RetailNet", "platform_assured", "Flipkart Assured", 25490, 0, 2000, "₹2,000 SBI Card", 4.5, 8930, 4.6, 51200, 2, 7, 12, product_url="https://www.flipkart.com/sony-wh-1000xm5-wireless-industry-leading-active-noise-cancelling-headphones-mic-bluetooth-wired/p/itmb7d860129eb21"),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Sony Authorized", 25990, 0, 2000, "₹2,000 ICICI Card", 4.7, 1240, 4.8, 19500, 1, 7, 12),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Sony Authorized", 26490, 0, 2500, "₹2,500 HDFC Card", 4.6, 780, 4.5, 14200, 2, 7, 12, product_url="https://www.reliancedigital.in/product/sony-wh-1000xm5-bluetooth-headphone-with-30-hours-battery-life-black-l88xiz"),
            _OfferSpec("tata_cliq", "Tata CLiQ Audio", "verified_seller", "Tata Verified", 25490, 0, 1500, "₹1,500 NeuCard", 4.5, 430, 4.4, 6200, 3, 7, 12),
            _OfferSpec("vijay_sales", "Vijay Sales Authorized", "brand_official", "Sony Authorized", 24990, 0, 1500, "₹1,500 Bank Offer", 4.6, 390, 4.6, 9800, 2, 7, 12),
            _OfferSpec("zepto", "Zepto Electronics Hub", "platform_assured", "10-Min Delivery", 25490, 25, 1500, "₹1,500 Axis Card", 4.6, 340, 4.5, 11800, 0, 7, 12),
            _OfferSpec("swiggy_instamart", "Instamart Tech Store", "platform_assured", "20-Min Delivery", 25990, 19, 1500, "₹1,500 Swiggy HDFC", 4.5, 290, 4.4, 9600, 0, 7, 12),
        ],
    ),
    _CatalogProduct(
        key="bose_qc_ultra",
        title="Bose QuietComfort Ultra Wireless ANC Headphones",
        brand="Bose",
        category="Audio",
        aliases=["bose quietcomfort ultra", "bose qc ultra", "bose headphones", "headphones"],
        mrp=35900,
        offers=[
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 28900, 0, 2500, "₹2,500 HDFC Card", 4.6, 4120, 4.8, 112000, 1, 7, 12),
            _OfferSpec("flipkart", "RetailNet", "platform_assured", "Flipkart Assured", 29490, 0, 2000, "₹2,000 Axis Card", 4.6, 2180, 4.6, 51200, 2, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Bose Authorized", 30900, 0, 3000, "₹3,000 ICICI Card", 4.7, 540, 4.8, 19500, 1, 7, 12),
            _OfferSpec("tata_cliq", "Tata CLiQ Audio", "verified_seller", "Tata Verified", 29990, 0, 1500, "₹1,500 NeuCard", 4.5, 290, 4.4, 6200, 3, 7, 12),
        ],
    ),
    _CatalogProduct(
        key="airpods_pro_2",
        title="Apple AirPods Pro (2nd Generation, USB-C)",
        brand="Apple",
        category="Audio",
        aliases=["airpods pro 2", "airpods pro", "apple airpods pro", "airpods pro usb c"],
        mrp=24900,
        offers=[
            _OfferSpec("flipkart", "TREASURE HAUL ONLINE", "platform_assured", "Flipkart Assured", 19490, 0, 1500, "₹1,500 Axis/HDFC", 4.7, 21800, 4.5, 42100, 1, 7, 12),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 19990, 0, 1500, "₹1,500 Flipkart Axis", 4.7, 21800, 4.7, 94000, 2, 7, 12),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 19900, 0, 1500, "₹1,500 ICICI Credit", 4.7, 19400, 4.8, 112000, 1, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Apple Authorized", 21900, 0, 2000, "₹2,000 ICICI Instant", 4.8, 1650, 4.8, 19500, 1, 7, 12),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Apple Authorized", 21490, 0, 1500, "₹1,500 SBI Card", 4.7, 920, 4.5, 14200, 2, 7, 12),
            _OfferSpec("blinkit", "Blinkit Apple Hub", "platform_assured", "15-Min Delivery", 20900, 29, 1500, "₹1,500 ICICI Credit", 4.7, 1240, 4.6, 15200, 0, 7, 12),
            _OfferSpec("zepto", "Zepto Tech Pod", "platform_assured", "10-Min Delivery", 20490, 25, 1000, "₹1,000 Zepto Pass", 4.7, 890, 4.5, 11800, 0, 7, 12),
            _OfferSpec("swiggy_instamart", "Instamart Digital", "platform_assured", "20-Min Delivery", 21290, 19, 1200, "₹1,200 Swiggy HDFC", 4.6, 540, 4.4, 9600, 0, 7, 12),
            _OfferSpec("meesho", "GadgetBazaar Value", "third_party", "3P Seller", 16990, 99, 0, "", 3.4, 28, 3.3, 95, 6, 3, 0, notes="Seller warranty only — verify authenticity"),
        ],
    ),
    _CatalogProduct(
        key="logitech_mx_master_3s",
        title="Logitech MX Master 3S Wireless Performance Mouse",
        brand="Logitech",
        category="Peripherals",
        aliases=["mx master 3s", "logitech mx master 3s", "logitech mx master"],
        mrp=10995,
        offers=[
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 8495, 0, 500, "₹500 Amazon Pay ICICI", 4.7, 11200, 4.8, 112000, 1, 7, 12),
            _OfferSpec("amazon_in", "Clicktech Retail Private Ltd", "platform_assured", "Amazon Prime", 8695, 0, 500, "₹500 SBI Card", 4.7, 11200, 4.7, 74000, 2, 7, 12),
            _OfferSpec("flipkart", "RetailNet", "platform_assured", "Flipkart Assured", 8799, 0, 440, "5% Flipkart Axis", 4.6, 4820, 4.6, 51200, 2, 7, 12),
            _OfferSpec("flipkart", "PCWorld Tech", "verified_seller", "Verified Seller", 8199, 80, 0, "", 4.6, 4820, 4.1, 1400, 4, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Logitech Authorized", 9299, 0, 500, "₹500 Bank Offer", 4.7, 610, 4.8, 19500, 2, 7, 12),
            _OfferSpec("tata_cliq", "Tata CLiQ Tech", "verified_seller", "Tata Verified", 9199, 0, 450, "₹450 NeuCard", 4.5, 290, 4.4, 6200, 3, 7, 12),
            _OfferSpec("blinkit", "Blinkit Work Essentials", "platform_assured", "15-Min Delivery", 8995, 25, 400, "₹400 Bank Offer", 4.7, 460, 4.6, 15200, 0, 7, 12),
            _OfferSpec("zepto", "Zepto Gadgets", "platform_assured", "10-Min Delivery", 8895, 25, 350, "₹350 ICICI Card", 4.6, 310, 4.5, 11800, 0, 7, 12),
        ],
    ),
    _CatalogProduct(
        key="lg_27_4k_monitor",
        title="LG 27-inch UltraFine 4K UHD IPS Monitor (27UP850N)",
        brand="LG",
        category="Monitors",
        aliases=["lg 27 4k monitor", "lg 4k monitor", "lg 27up850", "4k monitor"],
        mrp=45000,
        offers=[
            _OfferSpec("amazon_in", "Clicktech Retail Private Ltd", "platform_assured", "Amazon Prime", 29999, 0, 2000, "₹2,000 HDFC Card", 4.5, 3840, 4.7, 74000, 2, 7, 36),
            _OfferSpec("flipkart", "IWQN", "platform_assured", "Flipkart Assured", 28999, 0, 1450, "5% Flipkart Axis", 4.5, 2610, 4.5, 18900, 2, 7, 36),
            _OfferSpec("flipkart", "DisplayZone India", "third_party", "3P Seller", 27490, 499, 0, "", 4.2, 62, 3.8, 310, 5, 3, 36),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "LG Authorized", 31490, 0, 2500, "₹2,500 ICICI Card", 4.7, 420, 4.8, 19500, 2, 7, 36),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "LG Authorized", 30990, 0, 2000, "₹2,000 SBI Card", 4.6, 310, 4.5, 14200, 3, 7, 36),
        ],
    ),
    _CatalogProduct(
        key="samsung_55_qled",
        title="Samsung 55-inch 4K QLED Smart TV (QE1D Series)",
        brand="Samsung",
        category="Television",
        aliases=["samsung 55 qled", "samsung 55 inch tv", "55 inch 4k tv", "samsung qled tv"],
        mrp=89900,
        offers=[
            _OfferSpec("flipkart", "IWQN", "platform_assured", "Flipkart Assured", 57990, 0, 4000, "₹4,000 HDFC/SBI Card", 4.6, 5120, 4.5, 18900, 2, 10, 24, notes="Free wall-mount installation"),
            _OfferSpec("amazon_in", "DAWNTECH ELECTRONICS", "platform_assured", "Amazon Prime", 58990, 0, 4000, "₹4,000 ICICI Card", 4.5, 4390, 4.6, 34200, 2, 10, 24),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Samsung Authorized", 59990, 0, 5000, "₹5,000 Instant Bank", 4.8, 920, 4.8, 19500, 1, 10, 24),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Samsung Authorized", 59490, 0, 4500, "₹4,500 SBI Card", 4.6, 710, 4.5, 14200, 2, 10, 24),
            _OfferSpec("vijay_sales", "Vijay Sales Authorized", "brand_official", "Samsung Authorized", 58490, 0, 4500, "₹4,500 HDFC Card", 4.7, 540, 4.6, 9800, 2, 10, 24),
        ],
    ),
    _CatalogProduct(
        key="philips_air_fryer",
        title="Philips Digital Air Fryer HD9252/90 (4.1L, Rapid Air)",
        brand="Philips",
        category="Home Appliances",
        aliases=["philips air fryer", "air fryer", "philips hd9252"],
        mrp=11995,
        offers=[
            _OfferSpec("amazon_in", "Etrade Online", "platform_assured", "Amazon Prime", 7499, 0, 500, "₹500 SBI Instant", 4.5, 29400, 4.7, 68000, 1, 10, 24),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 7299, 0, 365, "5% Flipkart Axis", 4.5, 17600, 4.7, 94000, 2, 7, 24),
            _OfferSpec("jiomart", "Reliance JioMart Home", "verified_seller", "JioMart Verified", 7199, 0, 300, "₹300 Bank Offer", 4.4, 1840, 4.2, 4100, 3, 7, 24),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Philips Authorized", 7999, 0, 600, "₹600 ICICI Card", 4.6, 920, 4.8, 19500, 1, 7, 24),
            _OfferSpec("blinkit", "Blinkit Kitchen Express", "platform_assured", "15-Min Delivery", 7399, 25, 300, "₹300 Bank Offer", 4.5, 1420, 4.6, 15200, 0, 7, 24),
            _OfferSpec("bigbasket", "BBNow Appliances", "platform_assured", "BBNow 20-Min", 7449, 0, 350, "₹350 Tata Neu", 4.5, 980, 4.5, 22400, 0, 7, 24),
            _OfferSpec("swiggy_instamart", "Instamart Kitchen", "platform_assured", "20-Min Delivery", 7499, 19, 300, "₹300 Swiggy HDFC", 4.4, 680, 4.4, 9600, 0, 7, 24),
            _OfferSpec("snapdeal", "Snapdeal Home Hub", "verified_seller", "Verified Seller", 6999, 49, 0, "", 4.2, 410, 4.0, 3200, 4, 7, 24),
            _OfferSpec("meesho", "KitchenKraft India", "third_party", "3P Seller", 6699, 70, 0, "", 3.8, 72, 3.6, 210, 6, 5, 12),
        ],
    ),
    _CatalogProduct(
        key="dyson_v12_vacuum",
        title="Dyson V12 Detect Slim Cordless Vacuum Cleaner",
        brand="Dyson",
        category="Home Appliances",
        aliases=["dyson v12", "dyson vacuum", "dyson v12 detect slim"],
        mrp=58900,
        offers=[
            _OfferSpec("amazon_in", "Dyson Technology India", "brand_official", "Dyson Official", 49900, 0, 3000, "₹3,000 HDFC Card", 4.7, 2840, 4.9, 15200, 2, 10, 24),
            _OfferSpec("flipkart", "Dyson Official Store", "brand_official", "Dyson Official", 49900, 0, 2500, "₹2,500 Axis Card", 4.7, 1910, 4.8, 11400, 2, 10, 24),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Dyson Authorized", 51900, 0, 4000, "₹4,000 ICICI Card", 4.8, 410, 4.8, 19500, 1, 10, 24),
            _OfferSpec("tata_cliq", "Tata CLiQ Luxury", "verified_seller", "Tata Verified", 50900, 0, 2500, "₹2,500 NeuCard", 4.6, 280, 4.4, 6200, 3, 10, 24),
        ],
    ),
    _CatalogProduct(
        key="ps5_slim_disc",
        title="Sony PlayStation 5 Slim Console (1TB Disc Edition)",
        brand="Sony",
        category="Gaming",
        aliases=["ps5 slim", "playstation 5", "sony ps5", "ps5 disc"],
        mrp=54990,
        offers=[
            _OfferSpec("flipkart", "MPDSLERetail", "platform_assured", "Flipkart Assured", 49990, 0, 2500, "₹2,500 Flipkart Axis", 4.8, 11400, 4.7, 48000, 1, 7, 12, stock_count=2),
            _OfferSpec("amazon_in", "Electronics Bazaar Store", "platform_assured", "Amazon Prime", 50990, 0, 3000, "₹3,000 HDFC/ICICI", 4.8, 8750, 4.7, 63000, 1, 7, 12, stock_count=2),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Sony Authorized", 54990, 0, 4000, "₹4,000 ICICI Instant", 4.8, 1120, 4.8, 19500, 1, 7, 12, stock_count=3),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Sony Authorized", 53990, 0, 3000, "₹3,000 SBI Card", 4.7, 640, 4.5, 14200, 2, 7, 12, stock_count=3),
            _OfferSpec("vijay_sales", "Vijay Sales Authorized", "brand_official", "Sony Authorized", 52990, 0, 2500, "₹2,500 Bank Offer", 4.7, 420, 4.6, 9800, 2, 7, 12, stock_count=2),
        ],
    ),
    _CatalogProduct(
        key="apple_watch_s10",
        title="Apple Watch Series 10 (GPS, 46mm Jet Black)",
        brand="Apple",
        category="Wearables",
        aliases=["apple watch series 10", "apple watch 10", "watch series 10"],
        mrp=49900,
        offers=[
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 45900, 0, 2500, "₹2,500 ICICI Card", 4.7, 2410, 4.8, 112000, 1, 7, 12),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 45490, 0, 2000, "₹2,000 Axis Card", 4.7, 1980, 4.7, 94000, 2, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Apple Authorized", 46900, 0, 3000, "₹3,000 ICICI Instant", 4.8, 530, 4.8, 19500, 1, 7, 12),
            _OfferSpec("vijay_sales", "Vijay Sales Authorized", "brand_official", "Apple Authorized", 46490, 0, 2500, "₹2,500 HDFC Card", 4.7, 290, 4.6, 9800, 2, 7, 12),
        ],
    ),
    _CatalogProduct(
        key="hp_victus_laptop",
        title="HP Victus 16 Gaming Laptop (Ryzen 7, RTX 4060, 16GB/1TB)",
        brand="HP",
        category="Laptops",
        aliases=["hp victus", "hp victus 16", "victus rtx 4060", "gaming laptop", "laptop"],
        mrp=114999,
        offers=[
            _OfferSpec("amazon_in", "Clicktech Retail Private Ltd", "platform_assured", "Amazon Prime", 92990, 0, 5000, "₹5,000 SBI/HDFC Card", 4.5, 1890, 4.7, 74000, 2, 7, 12),
            _OfferSpec("flipkart", "SVPeripherals", "platform_assured", "Flipkart Assured", 91490, 0, 4000, "₹4,000 Axis Card", 4.4, 1520, 4.4, 24300, 2, 7, 12),
            _OfferSpec("flipkart", "LaptopBazaar Deals", "third_party", "3P Seller", 88490, 250, 0, "", 4.0, 38, 3.6, 180, 6, 3, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "HP Authorized", 94990, 0, 6000, "₹6,000 ICICI Instant", 4.6, 380, 4.8, 19500, 1, 7, 12),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "HP Authorized", 94490, 0, 5000, "₹5,000 HDFC Card", 4.5, 290, 4.5, 14200, 2, 7, 12),
        ],
    ),
    _CatalogProduct(
        key="apple_20w_adapter",
        title="Apple 20W USB-C Power Adapter (Original)",
        brand="Apple",
        category="Accessories",
        aliases=["apple 20w charger", "apple 20w adapter", "iphone charger", "usb c adapter"],
        mrp=1900,
        offers=[
            _OfferSpec("zepto", "Zepto Apple Express", "platform_assured", "10-Min Delivery", 1599, 15, 0, "", 4.7, 3420, 4.6, 11800, 0, 7, 12),
            _OfferSpec("blinkit", "Blinkit Tech Store", "platform_assured", "15-Min Delivery", 1549, 19, 0, "", 4.7, 4890, 4.6, 15200, 0, 7, 12),
            _OfferSpec("swiggy_instamart", "Instamart Digital", "platform_assured", "20-Min Delivery", 1649, 15, 100, "₹100 Swiggy HDFC", 4.6, 2140, 4.5, 9600, 0, 7, 12),
            _OfferSpec("bigbasket", "BBNow Electronics", "platform_assured", "BBNow 20-Min", 1629, 0, 0, "", 4.6, 1120, 4.5, 22400, 0, 7, 12),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 1599, 0, 0, "", 4.6, 64200, 4.8, 112000, 1, 7, 12),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 1599, 0, 80, "5% Flipkart Axis", 4.6, 42100, 4.7, 94000, 2, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Apple Authorized", 1699, 0, 0, "", 4.8, 1840, 4.8, 19500, 1, 7, 12),
            _OfferSpec("snapdeal", "MobileAccessoriesHub", "third_party", "3P Seller", 999, 40, 0, "", 3.3, 45, 3.4, 180, 5, 3, 0, notes="Verify OEM serial code"),
        ],
    ),
    _CatalogProduct(
        key="nike_air_force_1",
        title="Nike Air Force 1 '07 Men's Sneakers (White)",
        brand="Nike",
        category="Fashion",
        aliases=["nike air force 1", "nike sneakers", "nike shoes", "air force 1", "shoes", "sneakers"],
        mrp=7495,
        available_sizes=("UK 6", "UK 7", "UK 8", "UK 9", "UK 10", "UK 11"),
        fit_type="Regular Fit",
        fabric_type="Leather",
        color_options=("White", "Black"),
        offers=[
            _OfferSpec("myntra", "Nike India Official", "brand_official", "Myntra M-Express", 7195, 0, 700, "₹700 Myntra Kotak", 4.7, 8940, 4.8, 41200, 1, 14, 6, product_url="https://www.myntra.com/casual-shoes/nike/nike-men-perforated-air-force-1-07-sneakers/13327736/buy"),
            _OfferSpec("ajio", "Ajio Luxe / Reliance Brands", "brand_official", "Ajio Verified", 7295, 0, 750, "₹750 ICICI Instant", 4.6, 4210, 4.6, 26500, 2, 15, 6, product_url="https://www.ajio.com/nike-air-force-1-lace-up-sneakers/p/469695769003"),
            _OfferSpec("flipkart", "Nike Official Store", "brand_official", "Flipkart Assured", 7495, 0, 500, "₹500 Flipkart Axis", 4.6, 3120, 4.7, 19800, 2, 10, 6),
            _OfferSpec("amazon_in", "Cocoblu Retail", "platform_assured", "Amazon Prime", 7395, 0, 500, "₹500 SBI Card", 4.5, 2840, 4.6, 68500, 2, 10, 6, available_sizes=("UK 7", "UK 8", "UK 9", "UK 10")),
            _OfferSpec("tata_cliq", "Tata CLiQ Fashion", "verified_seller", "Tata Verified", 7495, 0, 600, "₹600 NeuCard", 4.6, 890, 4.5, 6200, 3, 14, 6),
            _OfferSpec("snapdeal", "SportZone Value", "third_party", "3P Seller", 5499, 99, 0, "", 3.6, 64, 3.5, 220, 6, 7, 0, available_sizes=("UK 6", "UK 7"), stock_count=2),
        ],
    ),
    _CatalogProduct(
        key="puma_velocity_shoes",
        title="Puma Velocity Nitro 2 Men's Running Shoes (Black)",
        brand="Puma",
        category="Fashion",
        aliases=["running shoes", "shoes", "puma shoes", "sneakers", "sports shoes"],
        mrp=10999,
        available_sizes=("UK 6", "UK 7", "UK 8", "UK 9", "UK 10"),
        fit_type="Regular Fit",
        fabric_type="Breathable Mesh",
        color_options=("Black", "Blue", "White"),
        offers=[
            _OfferSpec("myntra", "Puma Sports India", "brand_official", "Myntra M-Express", 6499, 0, 600, "₹600 HDFC Instant", 4.6, 5120, 4.8, 41200, 2, 14, 6),
            _OfferSpec("flipkart", "SuperComNet Sports", "platform_assured", "Flipkart Assured", 6299, 0, 315, "5% Flipkart Axis", 4.5, 4210, 4.7, 94000, 2, 10, 6),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 6599, 0, 500, "₹500 SBI Card", 4.6, 3890, 4.8, 112000, 1, 10, 6),
            _OfferSpec("ajio", "Puma Official Direct", "brand_official", "Ajio Assured", 6399, 0, 400, "₹400 ICICI Off", 4.5, 2140, 4.6, 24100, 2, 15, 6),
        ],
    ),
    _CatalogProduct(
        key="dyson_supersonic",
        title="Dyson Supersonic Hair Dryer (Iron/Fuchsia)",
        brand="Dyson",
        category="Beauty & Personal Care",
        aliases=["dyson supersonic", "dyson hair dryer", "hair dryer"],
        mrp=36900,
        offers=[
            _OfferSpec("nykaa", "Nykaa Luxe Official", "brand_official", "Nykaa Authentic", 34900, 0, 2500, "₹2,500 HDFC Card", 4.8, 4620, 4.8, 32100, 1, 15, 24),
            _OfferSpec("amazon_in", "Dyson Technology India", "brand_official", "Dyson Official", 34900, 0, 2000, "₹2,000 ICICI Card", 4.7, 3810, 4.9, 15200, 2, 10, 24),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Dyson Authorized", 35900, 0, 3000, "₹3,000 ICICI Instant", 4.8, 720, 4.8, 19500, 1, 10, 24),
            _OfferSpec("flipkart", "Dyson Official Store", "brand_official", "Dyson Official", 34900, 0, 1750, "5% Flipkart Axis", 4.7, 1940, 4.8, 11400, 2, 10, 24),
            _OfferSpec("tata_cliq", "Tata CLiQ Palette", "verified_seller", "Tata Verified", 35400, 0, 2000, "₹2,000 NeuCard", 4.7, 510, 4.5, 6200, 3, 10, 24),
            _OfferSpec("zepto", "Zepto Beauty Luxe", "platform_assured", "15-Min Delivery", 36900, 0, 2000, "₹2,000 HDFC Card", 4.8, 210, 4.6, 11800, 0, 7, 24),
            _OfferSpec("blinkit", "Blinkit Beauty & Tech", "platform_assured", "15-Min Delivery", 36900, 0, 2000, "₹2,000 ICICI Card", 4.7, 180, 4.6, 15200, 0, 7, 24),
        ],
    ),
    _CatalogProduct(
        key="india_gate_basmati_rice_1kg",
        title="India Gate Classic Basmati Rice (1 kg)",
        brand="India Gate",
        category="Groceries",
        aliases=["rice", "basmati rice", "india gate rice 1kg", "1kg rice", "chawal", "grocery"],
        mrp=245,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 205, 0, 10, "₹10 Tata Neu", 4.6, 12400, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/243336/india-gate-basmati-rice-classic-1-kg-pouch/", notes="Catalog reference for 1 kg Classic Pouch · confirm live checkout price"),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 209, 15, 0, "", 4.6, 9800, 4.6, 15200, 0, 3, 0, notes="Catalog reference for 1 kg · live price varies by city"),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 204, 15, 0, "", 4.6, 8100, 4.6, 11800, 0, 3, 0, product_url="https://www.zepto.com/pn/india-gate-classic-gold-standard-basmati-rice/pvid/5364fda4-3450-4e33-9d76-091e28555fee"),
            _OfferSpec("swiggy_instamart", "Instamart Kirana", "platform_assured", "20-Min Delivery", 212, 15, 0, "", 4.5, 5200, 4.5, 9600, 0, 3, 0),
            _OfferSpec("milkbasket", "Milkbasket Daily Grocery", "platform_assured", "7 AM Delivery", 198, 0, 0, "", 4.6, 4800, 4.6, 22400, 1, 3, 0, notes="Morning doorstep slot · subscription / wallet checkout"),
            _OfferSpec("dmart_ready", "DMart Ready Value", "brand_official", "DMart Verified", 185, 0, 0, "", 4.6, 6100, 4.5, 19400, 1, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 179, 0, 0, "", 4.5, 4900, 4.3, 18400, 1, 3, 0, product_url="https://www.jiomart.com/p/groceries/india-gate-super-basmati-rice-1-kg/490000004"),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 189, 0, 0, "", 4.6, 16200, 4.7, 68500, 1, 3, 0, product_url="https://www.amazon.in/dp/B0029EBU90"),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 149, 0, 0, "", 4.5, 8400, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/india-gate-classic-basmati-rice-long-grain/p/itmex3vw9tveyzrr", notes="Gold Standard / Classic 1 kg reference estimate · verify live Flipkart checkout"),
        ],
    ),
    _CatalogProduct(
        key="india_gate_basmati_rice",
        title="India Gate Classic Basmati Rice (5 kg)",
        brand="India Gate",
        category="Groceries",
        aliases=["rice", "basmati rice", "india gate rice", "5kg rice", "chawal", "white rice", "grocery", "staples"],
        mrp=1150,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 949, 0, 50, "₹50 Tata Neu", 4.6, 28400, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/204002/india-gate-basmati-rice-classic-5-kg-bag/"),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 965, 19, 0, "", 4.6, 19200, 4.6, 15200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 955, 15, 0, "", 4.6, 14300, 4.6, 11800, 0, 3, 0, product_url="https://www.zepto.com/pn/india-gate-classic-gold-standard-basmati-rice/pvid/bb3437d0-568b-41b5-81cd-d01db7af7804"),
            _OfferSpec("swiggy_instamart", "Instamart Kirana", "platform_assured", "20-Min Delivery", 979, 15, 50, "₹50 Swiggy HDFC", 4.5, 9800, 4.5, 9600, 0, 3, 0),
            _OfferSpec("milkbasket", "Milkbasket Daily Grocery", "platform_assured", "7 AM Delivery", 929, 0, 0, "", 4.6, 7200, 4.6, 22400, 1, 3, 0),
            _OfferSpec("dmart_ready", "DMart Ready Value", "brand_official", "DMart Verified", 889, 0, 0, "", 4.6, 9400, 4.5, 19400, 1, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 919, 0, 0, "", 4.5, 11200, 4.3, 18400, 1, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 939, 0, 45, "5% Amazon Pay", 4.6, 36800, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 929, 0, 45, "5% Flipkart Axis", 4.5, 22400, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/india-gate-basmati-rice-pouch-classic-5kg-long-grain-raw/p/itmfgdb8u9v5yhze"),
        ],
    ),
    _CatalogProduct(
        key="india_gate_basmati_rice_10kg",
        title="India Gate Super Basmati Rice Family Pack (10 kg)",
        brand="India Gate",
        category="Groceries",
        aliases=["rice", "basmati rice", "10kg rice", "bulk rice", "chawal", "grocery"],
        mrp=2200,
        offers=[
            _OfferSpec("jiomart", "JioMart Bulk Kirana", "verified_seller", "JioMart Verified", 1749, 0, 0, "", 4.5, 6400, 4.3, 18400, 1, 3, 0),
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 1799, 0, 90, "₹90 Tata Neu", 4.6, 11200, 4.7, 45200, 0, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 1779, 0, 85, "5% Amazon Pay", 4.6, 14800, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 1769, 0, 85, "5% Flipkart Axis", 4.5, 9200, 4.6, 94000, 2, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="daawat_rozana_rice_1kg",
        title="Daawat Rozana Gold Basmati Rice (1 kg)",
        brand="Daawat",
        category="Groceries",
        aliases=["rice", "basmati rice", "daawat 1kg", "1kg rice", "chawal"],
        mrp=135,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 108, 0, 0, "", 4.5, 6400, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/255849/daawat-basmati-rice-rozana-gold-1-kg-pouch/"),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 112, 15, 0, "", 4.5, 4200, 4.6, 11800, 0, 3, 0, product_url="https://www.zepto.com/pn/daawat-rozana-super-basmati-rice-medium-grain/pvid/6b78d070-ba4c-459c-9d4d-fe058f71d5cf"),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 115, 15, 0, "", 4.5, 5100, 4.6, 15200, 0, 3, 0, product_url="https://blinkit.com/prn/daawat-rozana-gold-basmati-rice-tibar-medium-grain/prid/10973"),
            _OfferSpec("milkbasket", "Milkbasket Daily Grocery", "platform_assured", "7 AM Delivery", 104, 0, 0, "", 4.5, 3100, 4.6, 22400, 1, 3, 0),
            _OfferSpec("dmart_ready", "DMart Ready Value", "brand_official", "DMart Verified", 98, 0, 0, "", 4.5, 4200, 4.5, 19400, 1, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 105, 0, 0, "", 4.4, 3800, 4.3, 18400, 1, 3, 0, product_url="https://www.jiomart.com/p/groceries/daawat-rozana-gold-basmati-rice-1-kg/490000002"),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 102, 0, 0, "", 4.4, 6100, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/daawat-rozana-super-basmati-rice-1kg-medium-grain-raw/p/itme77002123818e"),
        ],
    ),
    _CatalogProduct(
        key="daawat_rozana_rice",
        title="Daawat Rozana Gold Basmati Rice (5 kg)",
        brand="Daawat",
        category="Groceries",
        aliases=["rice", "basmati rice", "daawat rice", "chawal", "daily rice", "grocery", "staples"],
        mrp=625,
        offers=[
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 469, 0, 0, "", 4.4, 8400, 4.3, 18400, 1, 3, 0),
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 489, 0, 25, "₹25 Tata Neu", 4.5, 15600, 4.7, 45200, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 499, 19, 0, "", 4.5, 11200, 4.6, 15200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 495, 15, 0, "", 4.5, 8900, 4.6, 11800, 0, 3, 0),
            _OfferSpec("amazon_in", "Etrade Fresh", "platform_assured", "Amazon Prime", 485, 0, 0, "", 4.4, 19400, 4.7, 68000, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 479, 0, 0, "", 4.4, 12800, 4.6, 94000, 2, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="sona_masoori_rice",
        title="24 Mantra Organic Sona Masoori Rice (5 kg)",
        brand="24 Mantra",
        category="Groceries",
        aliases=["rice", "sona masoori", "organic rice", "chawal", "south indian rice", "grocery"],
        mrp=595,
        offers=[
            _OfferSpec("bigbasket", "BBNow Organic", "brand_official", "Organic Certified", 525, 0, 25, "₹25 Tata Neu", 4.6, 9400, 4.7, 45200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Organic", "platform_assured", "10-Min Delivery", 545, 15, 0, "", 4.6, 3200, 4.6, 11800, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Organic", "platform_assured", "15-Min Delivery", 549, 19, 0, "", 4.5, 4100, 4.6, 15200, 0, 3, 0),
            _OfferSpec("amazon_in", "24 Mantra Official", "brand_official", "Amazon Prime", 535, 0, 0, "", 4.5, 7600, 4.7, 24000, 1, 3, 0),
            _OfferSpec("flipkart", "OrganicHub India", "verified_seller", "Verified Seller", 515, 30, 0, "", 4.3, 1800, 4.2, 4100, 3, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="aashirvaad_atta_5kg",
        title="Aashirvaad Shudh Chakki Whole Wheat Atta (5 kg)",
        brand="Aashirvaad",
        category="Groceries",
        aliases=["atta", "wheat flour", "flour", "5kg atta", "aashirvaad atta", "grocery"],
        mrp=295,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 242, 0, 10, "₹10 Tata Neu", 4.6, 29400, 4.7, 45200, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 249, 15, 0, "", 4.6, 18100, 4.6, 15200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 245, 15, 0, "", 4.6, 12900, 4.6, 11800, 0, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 235, 0, 0, "", 4.6, 14200, 4.3, 18400, 1, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 244, 0, 0, "", 4.6, 31200, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 240, 0, 0, "", 4.5, 18400, 4.6, 94000, 2, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="aashirvaad_atta_10kg",
        title="Aashirvaad Shudh Chakki Whole Wheat Atta (10 kg)",
        brand="Aashirvaad",
        category="Groceries",
        aliases=["atta", "wheat flour", "flour", "10kg atta", "aashirvaad atta", "chakki atta", "grocery", "staples"],
        mrp=560,
        offers=[
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 449, 0, 0, "", 4.6, 21400, 4.3, 18400, 1, 3, 0),
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 465, 0, 20, "₹20 Tata Neu", 4.6, 42100, 4.7, 45200, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 475, 19, 0, "", 4.6, 28900, 4.6, 15200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 469, 15, 0, "", 4.6, 19400, 4.6, 11800, 0, 3, 0),
            _OfferSpec("swiggy_instamart", "Instamart Kirana", "platform_assured", "20-Min Delivery", 479, 15, 25, "₹25 Swiggy HDFC", 4.5, 14200, 4.5, 9600, 0, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 459, 0, 0, "", 4.6, 54000, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 455, 0, 0, "", 4.5, 31200, 4.6, 94000, 2, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="fortune_sunflower_oil_1l",
        title="Fortune Sunlite Refined Sunflower Oil (1 L Pouch)",
        brand="Fortune",
        category="Groceries",
        aliases=["oil", "cooking oil", "sunflower oil", "1l oil", "fortune oil", "grocery"],
        mrp=165,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 139, 0, 0, "", 4.5, 19200, 4.7, 45200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 142, 15, 0, "", 4.5, 9400, 4.6, 11800, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 145, 15, 0, "", 4.5, 11200, 4.6, 15200, 0, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 135, 0, 0, "", 4.5, 10800, 4.3, 18400, 1, 3, 0),
            _OfferSpec("amazon_in", "Etrade Fresh", "platform_assured", "Amazon Prime", 140, 0, 0, "", 4.5, 21400, 4.7, 68000, 1, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="fortune_sunflower_oil",
        title="Fortune Sunlite Refined Sunflower Oil (5 L Jar)",
        brand="Fortune",
        category="Groceries",
        aliases=["oil", "cooking oil", "sunflower oil", "fortune oil", "refined oil", "grocery", "staples"],
        mrp=875,
        offers=[
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 679, 0, 0, "", 4.5, 14200, 4.3, 18400, 1, 3, 0),
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 699, 0, 35, "₹35 Tata Neu", 4.5, 26400, 4.7, 45200, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 715, 19, 0, "", 4.5, 16800, 4.6, 15200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 709, 15, 0, "", 4.5, 11400, 4.6, 11800, 0, 3, 0),
            _OfferSpec("amazon_in", "Etrade Fresh", "platform_assured", "Amazon Prime", 695, 0, 0, "", 4.5, 38100, 4.7, 68000, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 689, 0, 0, "", 4.5, 21900, 4.6, 94000, 2, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="tata_sampann_toor_dal",
        title="Tata Sampann Unpolished Toor Dal / Arhar Dal (1 kg)",
        brand="Tata Sampann",
        category="Groceries",
        aliases=["dal", "toor dal", "arhar dal", "pulses", "lentils", "grocery", "staples"],
        mrp=235,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "brand_official", "Tata Official", 195, 0, 10, "₹10 Tata Neu", 4.6, 18400, 4.7, 45200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 199, 15, 0, "", 4.6, 9200, 4.6, 11800, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 202, 19, 0, "", 4.5, 11400, 4.6, 15200, 0, 3, 0),
            _OfferSpec("swiggy_instamart", "Instamart Kirana", "platform_assured", "20-Min Delivery", 205, 15, 0, "", 4.5, 6800, 4.5, 9600, 0, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 192, 0, 0, "", 4.5, 24100, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 189, 0, 0, "", 4.5, 14900, 4.6, 94000, 2, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="madhur_sugar_1kg",
        title="Madhur Pure & Hygienic Sulphur-Free Sugar (1 kg)",
        brand="Madhur",
        category="Groceries",
        aliases=["sugar", "cheeni", "chini", "shakkar", "white sugar", "1kg sugar", "grocery", "staples"],
        mrp=65,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 52, 0, 0, "", 4.6, 24100, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/40253563/madhur-sugar-pure-hygienic-fine-grain-natural-sulphur-free-1-kg/"),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 54, 15, 0, "", 4.6, 14200, 4.6, 11800, 0, 3, 0, product_url="https://www.zepto.com/pn/madhur-pure-hygienic-sugar/pvid/3fd95375-ca7f-4527-92fa-66758967c1b3"),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 55, 15, 0, "", 4.6, 18900, 4.6, 15200, 0, 3, 0, product_url="https://blinkit.com/prn/madhur-sugar/prid/14162"),
            _OfferSpec("swiggy_instamart", "Instamart Kirana", "platform_assured", "20-Min Delivery", 56, 15, 0, "", 4.5, 9800, 4.5, 9600, 0, 3, 0),
            _OfferSpec("milkbasket", "Milkbasket Daily Grocery", "platform_assured", "7 AM Delivery", 51, 0, 0, "", 4.6, 6200, 4.6, 22400, 1, 3, 0),
            _OfferSpec("dmart_ready", "DMart Ready Value", "brand_official", "DMart Verified", 49, 0, 0, "", 4.6, 9400, 4.5, 19400, 1, 3, 0, product_url="https://www.dmart.in/product/madhur-pure-and-hygienic-sugar"),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 50, 0, 0, "", 4.5, 11200, 4.3, 18400, 1, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 53, 0, 0, "", 4.6, 31200, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 52, 0, 0, "", 4.5, 15400, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/madhur-pure-hygienic-white-sugar/p/itmd1c7cbba7438c"),
        ],
    ),
    _CatalogProduct(
        key="madhur_sugar_5kg",
        title="Madhur Pure & Hygienic Sulphur-Free Sugar (5 kg)",
        brand="Madhur",
        category="Groceries",
        aliases=["sugar", "cheeni", "chini", "shakkar", "5kg sugar", "bulk sugar", "grocery", "staples"],
        mrp=310,
        offers=[
            _OfferSpec("jiomart", "JioMart Bulk Kirana", "verified_seller", "JioMart Verified", 245, 0, 0, "", 4.5, 9400, 4.3, 18400, 1, 3, 0, product_url="https://www.jiomart.com/p/groceries/madhur-pure-hygienic-sugar-5-kg/490861956"),
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 255, 0, 15, "₹15 Tata Neu", 4.6, 16200, 4.7, 45200, 0, 3, 0),
            _OfferSpec("milkbasket", "Milkbasket Daily Grocery", "platform_assured", "7 AM Delivery", 248, 0, 0, "", 4.6, 4100, 4.6, 22400, 1, 3, 0),
            _OfferSpec("dmart_ready", "DMart Ready Value", "brand_official", "DMart Verified", 239, 0, 0, "", 4.6, 7800, 4.5, 19400, 1, 3, 0, product_url="https://www.dmart.in/product/madhur-pure-and-hygienic-sugar"),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 259, 15, 0, "", 4.6, 5100, 4.6, 11800, 0, 3, 0, product_url="https://www.zepto.com/pn/madhur-pure-hygienic-sugar/pvid/665dbafa-e9ca-479a-89c9-a06c41e326c3"),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 252, 0, 0, "", 4.6, 22400, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 249, 0, 12, "5% Flipkart Axis", 4.5, 11800, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/madhur-pure-hygienic-refined-sugar/p/itme3f4d18778842"),
        ],
    ),
    _CatalogProduct(
        key="tata_salt_1kg",
        title="Tata Salt Vacuum Evaporated Iodised Salt (1 kg)",
        brand="Tata",
        category="Groceries",
        aliases=["salt", "namak", "iodised salt", "tata salt", "1kg salt", "grocery", "staples"],
        mrp=34,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "brand_official", "Tata Official", 28, 0, 0, "", 4.7, 42100, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/241600/tata-salt-iodized-1-kg-pouch/"),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 29, 15, 0, "", 4.7, 29400, 4.6, 11800, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 30, 15, 0, "", 4.7, 36200, 4.6, 15200, 0, 3, 0, product_url="https://blinkit.com/prn/tata-salt/prid/357828"),
            _OfferSpec("milkbasket", "Milkbasket Daily Grocery", "platform_assured", "7 AM Delivery", 28, 0, 0, "", 4.7, 9400, 4.6, 22400, 1, 3, 0),
            _OfferSpec("dmart_ready", "DMart Ready Value", "brand_official", "DMart Verified", 27, 0, 0, "", 4.7, 11200, 4.5, 19400, 1, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 27, 0, 0, "", 4.6, 19800, 4.3, 18400, 1, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 28, 0, 0, "", 4.7, 51400, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 28, 0, 0, "", 4.6, 22400, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/tata-vacuum-evaporated-iodized-salt/p/itm5d109a83aa2a2"),
        ],
    ),
    _CatalogProduct(
        key="amul_taaza_milk",
        title="Amul Taaza Toned Milk (1 L Tetra Pack)",
        brand="Amul",
        category="Groceries",
        aliases=["milk", "amul milk", "toned milk", "dairy", "grocery"],
        mrp=74,
        offers=[
            _OfferSpec("zepto", "Zepto Dairy", "platform_assured", "10-Min Delivery", 72, 0, 0, "", 4.7, 34200, 4.6, 11800, 0, 1, 0),
            _OfferSpec("blinkit", "Blinkit Dairy", "platform_assured", "15-Min Delivery", 72, 0, 0, "", 4.7, 41200, 4.6, 15200, 0, 1, 0, product_url="https://blinkit.com/prn/amul-taaza-toned-fresh-milk/prid/19512"),
            _OfferSpec("swiggy_instamart", "Instamart Dairy", "platform_assured", "20-Min Delivery", 74, 0, 0, "", 4.6, 22400, 4.5, 9600, 0, 1, 0),
            _OfferSpec("bigbasket", "BBNow Dairy", "platform_assured", "BBNow 20-Min", 71, 0, 0, "", 4.7, 38100, 4.7, 45200, 0, 1, 0, product_url="https://www.bigbasket.com/pd/306926/amul-homogenised-toned-milk-1-l-carton/"),
            _OfferSpec("milkbasket", "Milkbasket Fresh Dairy", "brand_official", "7 AM Doorstep", 70, 0, 0, "", 4.8, 28900, 4.7, 22400, 0, 1, 0),
            _OfferSpec("country_delight", "Country Delight Farm Dairy", "brand_official", "Farm Direct 7 AM", 72, 0, 0, "", 4.8, 19200, 4.8, 31000, 0, 1, 0),
            _OfferSpec("dmart_ready", "DMart Ready Dairy", "brand_official", "DMart Verified", 69, 0, 0, "", 4.6, 14100, 4.5, 19400, 1, 1, 0, product_url="https://www.dmart.in/product/amul-taaza-toned-milk"),
            _OfferSpec("jiomart", "JioMart Dairy", "verified_seller", "JioMart Verified", 70, 0, 0, "", 4.5, 8900, 4.3, 18400, 1, 1, 0),
            _OfferSpec("amazon_in", "Amazon Fresh", "platform_assured", "Amazon Fresh", 72, 0, 0, "", 4.6, 19800, 4.7, 68500, 1, 1, 0),
        ],
    ),
    _CatalogProduct(
        key="nescafe_classic_coffee",
        title="Nescafe Classic Instant Coffee (200 g Jar)",
        brand="Nescafe",
        category="Groceries",
        aliases=["coffee", "instant coffee", "nescafe", "beverage", "grocery"],
        mrp=910,
        offers=[
            _OfferSpec("amazon_in", "Etrade Fresh", "platform_assured", "Amazon Prime", 789, 0, 0, "", 4.6, 28400, 4.7, 68000, 1, 5, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 799, 0, 0, "", 4.6, 18900, 4.6, 94000, 2, 5, 0, product_url="https://www.flipkart.com/nescafe-classic-instant-coffee-powder-100-pure-200g-pouch/p/itmc32f47f463c54"),
            _OfferSpec("zepto", "Zepto Beverages", "platform_assured", "10-Min Delivery", 815, 15, 30, "₹30 Bank Offer", 4.7, 9400, 4.6, 11800, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Beverages", "platform_assured", "15-Min Delivery", 808, 19, 0, "", 4.6, 11200, 4.6, 15200, 0, 3, 0),
            _OfferSpec("bigbasket", "BBNow Beverages", "platform_assured", "BBNow 20-Min", 808, 0, 25, "₹25 Tata Neu", 4.6, 16400, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/249581/nescafe-classic-100-pure-instant-coffee-200-g-stabilo/"),
            _OfferSpec("swiggy_instamart", "Instamart Beverages", "platform_assured", "20-Min Delivery", 825, 15, 30, "₹30 Swiggy HDFC", 4.5, 6200, 4.5, 9600, 0, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="tata_tea_gold",
        title="Tata Tea Gold Assam Leaf Tea (1 kg)",
        brand="Tata Tea",
        category="Groceries",
        aliases=["tea", "chai", "leaf tea", "tata tea", "grocery"],
        mrp=680,
        offers=[
            _OfferSpec("bigbasket", "BBNow Beverages", "brand_official", "Tata Official", 435, 0, 20, "₹20 Tata Neu", 4.6, 21400, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/240065/tata-tea-gold-tea-1-kg/"),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 439, 0, 0, "", 4.5, 9400, 4.3, 18400, 1, 3, 0),
            _OfferSpec("zepto", "Zepto Beverages", "platform_assured", "10-Min Delivery", 459, 15, 0, "", 4.6, 7800, 4.6, 11800, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Beverages", "platform_assured", "15-Min Delivery", 455, 19, 0, "", 4.6, 9100, 4.6, 15200, 0, 3, 0, product_url="https://blinkit.com/prn/tata-tea-gold-tea/prid/10531"),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Prime", 449, 0, 0, "", 4.6, 31200, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 445, 0, 0, "", 4.5, 16800, 4.6, 94000, 2, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="tata_sampann_besan_1kg",
        title="Tata Sampann 100% Chana Dal Fine Besan (1 kg)",
        brand="Tata Sampann",
        category="Groceries",
        aliases=["besan", "gram flour", "chana besan", "tata besan", "chickpea flour", "1kg besan", "grocery"],
        mrp=175,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "brand_official", "Tata Official", 124, 0, 0, "", 4.6, 22400, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/20005214/tata-sampann-100-chana-dalfine-besan-1-kg-0/"),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 129, 15, 0, "", 4.6, 15200, 4.6, 15200, 0, 3, 0, product_url="https://blinkit.com/prn/tata-sampann-100-chana-dal-fine-besangram-flour/prid/309447"),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 124, 15, 0, "", 4.6, 11400, 4.6, 11800, 0, 3, 0, product_url="https://www.zepto.com/pn/tata-sampann-whole-chana-dal-fine-besan/pvid/4f369899-59a5-4be6-a03b-812952277617"),
            _OfferSpec("swiggy_instamart", "Instamart Kirana", "platform_assured", "20-Min Delivery", 132, 15, 0, "", 4.5, 7600, 4.5, 9600, 0, 3, 0),
            _OfferSpec("dmart_ready", "DMart Ready Value", "brand_official", "DMart Verified", 124, 0, 0, "", 4.6, 8400, 4.5, 19400, 1, 3, 0, product_url="https://www.dmart.in/product/tata-sampann-fine-besan"),
            _OfferSpec("milkbasket", "Milkbasket Daily Grocery", "platform_assured", "7 AM Delivery", 126, 0, 0, "", 4.6, 5400, 4.6, 22400, 1, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 124, 0, 0, "", 4.5, 9100, 4.3, 18400, 1, 3, 0, product_url="https://www.jiomart.com/p/groceries/tata-sampann-besan-gram-flour-made-from-100-chana-daal-1-kg/602454976"),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 137, 0, 0, "", 4.6, 24100, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 125, 0, 0, "", 4.5, 14200, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/tata-sampann-100-chana-dal-fine-besan-gram-flour/p/itm6a015849c26e7"),
        ],
    ),
    _CatalogProduct(
        key="amul_pure_ghee_1l",
        title="Amul Pure Cow Ghee Carton (1 L)",
        brand="Amul",
        category="Groceries",
        aliases=["ghee", "cow ghee", "amul ghee", "pure ghee", "deshi ghee", "1l ghee", "grocery"],
        mrp=700,
        offers=[
            _OfferSpec("bigbasket", "BBNow Dairy", "brand_official", "Amul Verified", 669, 0, 25, "₹25 Tata Neu", 4.7, 29400, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/191057/amul-amul-pure-ghee-1-l-1-l-carton/"),
            _OfferSpec("blinkit", "Blinkit Dairy", "platform_assured", "15-Min Delivery", 679, 0, 0, "", 4.7, 18400, 4.6, 15200, 0, 3, 0, product_url="https://blinkit.com/prn/amul-pure-ghee/prid/36"),
            _OfferSpec("zepto", "Zepto Dairy", "platform_assured", "10-Min Delivery", 681, 0, 0, "", 4.7, 12900, 4.6, 11800, 0, 3, 0),
            _OfferSpec("milkbasket", "Milkbasket Fresh Dairy", "platform_assured", "7 AM Doorstep", 665, 0, 0, "", 4.7, 6800, 4.7, 22400, 0, 3, 0),
            _OfferSpec("dmart_ready", "DMart Ready Dairy", "brand_official", "DMart Verified", 655, 0, 0, "", 4.6, 7900, 4.5, 19400, 1, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 662, 0, 0, "", 4.6, 11200, 4.3, 18400, 1, 3, 0, product_url="https://www.jiomart.com/p/groceries/amul-cow-ghee-1-l-jar/491417504"),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 675, 0, 0, "", 4.6, 31200, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 669, 0, 0, "", 4.6, 18900, 4.6, 94000, 2, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="country_delight_ghee_500ml",
        title="Country Delight Cow Ghee Jar (500 ml)",
        brand="Country Delight",
        category="Groceries",
        aliases=["ghee", "cow ghee", "pure ghee", "country delight ghee", "deshi ghee", "grocery"],
        mrp=420,
        offers=[
            _OfferSpec("country_delight", "Country Delight Farm Dairy", "brand_official", "Farm Direct 7 AM", 385, 0, 0, "", 4.8, 14600, 4.8, 31000, 0, 2, 0),
            _OfferSpec("amazon_in", "Country Delight Direct", "brand_official", "Amazon Fresh", 395, 0, 0, "", 4.7, 6400, 4.8, 31000, 1, 2, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 399, 0, 0, "", 4.6, 4100, 4.6, 94000, 2, 2, 0),
            _OfferSpec("bigbasket", "BBNow Dairy", "platform_assured", "BBNow 20-Min", 392, 0, 0, "", 4.7, 3900, 4.7, 45200, 0, 2, 0),
            _OfferSpec("blinkit", "Blinkit Dairy", "platform_assured", "15-Min Delivery", 405, 15, 0, "", 4.7, 4800, 4.6, 15200, 0, 2, 0),
            _OfferSpec("zepto", "Zepto Dairy", "platform_assured", "10-Min Delivery", 402, 15, 0, "", 4.7, 3200, 4.6, 11800, 0, 2, 0),
            _OfferSpec("milkbasket", "Milkbasket Fresh Dairy", "platform_assured", "7 AM Doorstep", 389, 0, 0, "", 4.7, 2900, 4.7, 22400, 0, 2, 0),
        ],
    ),
    _CatalogProduct(
        key="amul_butter_500g",
        title="Amul Pasteurised Butter (500 g)",
        brand="Amul",
        category="Groceries",
        aliases=["butter", "makkhan", "amul butter", "500g butter", "dairy", "grocery"],
        mrp=285,
        offers=[
            _OfferSpec("bigbasket", "BBNow Dairy", "brand_official", "Amul Verified", 230, 0, 0, "", 4.8, 38400, 4.7, 45200, 0, 1, 0, product_url="https://www.bigbasket.com/pd/104864/amul-butter-pasteurised-500-g-carton/"),
            _OfferSpec("blinkit", "Blinkit Dairy", "platform_assured", "15-Min Delivery", 275, 15, 0, "", 4.7, 42100, 4.6, 15200, 0, 1, 0, product_url="https://blinkit.com/prn/amul-butter-500-g/prid/160"),
            _OfferSpec("zepto", "Zepto Dairy", "platform_assured", "10-Min Delivery", 272, 15, 0, "", 4.7, 29100, 4.6, 11800, 0, 1, 0),
            _OfferSpec("milkbasket", "Milkbasket Fresh Dairy", "platform_assured", "7 AM Doorstep", 268, 0, 0, "", 4.8, 12400, 4.7, 22400, 0, 1, 0),
            _OfferSpec("country_delight", "Country Delight Dairy", "brand_official", "7 AM Doorstep", 279, 0, 0, "", 4.7, 5200, 4.8, 31000, 0, 1, 0),
            _OfferSpec("dmart_ready", "DMart Ready Dairy", "brand_official", "DMart Verified", 265, 0, 0, "", 4.7, 11200, 4.5, 19400, 1, 1, 0),
            _OfferSpec("jiomart", "JioMart Dairy", "verified_seller", "JioMart Verified", 269, 0, 0, "", 4.6, 8400, 4.3, 18400, 1, 1, 0, product_url="https://www.jiomart.com/product/amul-pasteurised-butter-500-g-mffmyz-7518443"),
        ],
    ),
    _CatalogProduct(
        key="amul_paneer_200g",
        title="Amul Fresh Malai Paneer (200 g)",
        brand="Amul",
        category="Groceries",
        aliases=["paneer", "malai paneer", "amul paneer", "cottage cheese", "dairy", "grocery"],
        mrp=95,
        offers=[
            _OfferSpec("bigbasket", "BBNow Dairy", "brand_official", "Amul Verified", 76, 0, 0, "", 4.7, 24100, 4.7, 45200, 0, 1, 0, product_url="https://www.bigbasket.com/pd/40096747/amul-malai-fresh-paneer-200-g/"),
            _OfferSpec("blinkit", "Blinkit Dairy", "platform_assured", "15-Min Delivery", 92, 15, 0, "", 4.6, 31200, 4.6, 15200, 0, 1, 0, product_url="https://blinkit.com/prn/amul-fresh-paneer/prid/34134"),
            _OfferSpec("zepto", "Zepto Dairy", "platform_assured", "10-Min Delivery", 90, 15, 0, "", 4.6, 18400, 4.6, 11800, 0, 1, 0),
            _OfferSpec("milkbasket", "Milkbasket Fresh Dairy", "platform_assured", "7 AM Doorstep", 86, 0, 0, "", 4.7, 9400, 4.7, 22400, 0, 1, 0),
            _OfferSpec("country_delight", "Country Delight Farm Dairy", "brand_official", "Farm Direct 7 AM", 89, 0, 0, "", 4.8, 11200, 4.8, 31000, 0, 1, 0),
            _OfferSpec("dmart_ready", "DMart Ready Dairy", "brand_official", "DMart Verified", 84, 0, 0, "", 4.6, 6200, 4.5, 19400, 1, 1, 0),
            _OfferSpec("jiomart", "JioMart Dairy", "verified_seller", "JioMart Verified", 90, 0, 0, "", 4.6, 5100, 4.3, 18400, 1, 1, 0, product_url="https://www.jiomart.com/product/amul-fresh-paneer-200-g-pack-mffn86-7538434"),
        ],
    ),
    _CatalogProduct(
        key="tata_sampann_moong_dal_1kg",
        title="Tata Sampann Yellow Moong Dal Unpolished (1 kg)",
        brand="Tata Sampann",
        category="Groceries",
        aliases=["moong dal", "yellow dal", "dal", "daal", "pulses", "lentils", "grocery"],
        mrp=215,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "brand_official", "Tata Official", 184, 0, 0, "", 4.6, 14200, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/40156311/tata-sampann-organic-moong-dal-1-kg/"),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 178, 0, 0, "", 4.5, 9400, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/tata-sampann-yellow-moong-dal-split/p/itmb94ce0b2576d9"),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 181, 0, 0, "", 4.6, 18400, 4.7, 68500, 1, 3, 0),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 189, 15, 0, "", 4.5, 8100, 4.6, 15200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 186, 15, 0, "", 4.6, 6200, 4.6, 11800, 0, 3, 0),
            _OfferSpec("dmart_ready", "DMart Ready Value", "brand_official", "DMart Verified", 174, 0, 0, "", 4.6, 5100, 4.5, 19400, 1, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="fortune_mustard_oil_1l",
        title="Fortune Premium Kachi Ghani Mustard Oil (1 L)",
        brand="Fortune",
        category="Groceries",
        aliases=["mustard oil", "sarson ka tel", "sarso tel", "kachi ghani", "cooking oil", "oil", "tel", "grocery"],
        mrp=210,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 160, 0, 0, "", 4.6, 21400, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/276756/fortune-fortune-premium-kachi-ghani-pure-mustard-oil-1l-pet-bottle/"),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 159, 0, 0, "", 4.5, 11200, 4.3, 18400, 1, 3, 0, product_url="https://www.jiomart.com/product/fortune-premium-kachi-ghani-pure-mustard-oil-1-l-pouch-mffmus-7509472"),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 162, 0, 0, "", 4.5, 16800, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/fortune-kachi-ghani-pure-mustard-oil/p/itm3581a3af930a4"),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 169, 15, 0, "", 4.6, 9400, 4.6, 15200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 165, 15, 0, "", 4.5, 7800, 4.6, 11800, 0, 3, 0),
            _OfferSpec("amazon_in", "Etrade Fresh", "platform_assured", "Amazon Fresh", 164, 0, 0, "", 4.6, 24100, 4.7, 68000, 1, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="tata_sampann_poha_1kg",
        title="Tata Sampann High in Fibre Thick Poha (1 kg)",
        brand="Tata Sampann",
        category="Groceries",
        aliases=["poha", "thick poha", "chiwda", "flattened rice", "tata poha", "grocery"],
        mrp=125,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "brand_official", "Tata Official", 89, 0, 0, "", 4.6, 14200, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/40238432/tata-sampann-popular-poha-high-in-fibre-protein-1-kg/"),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 113, 0, 0, "", 4.5, 7400, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/tata-sampann-high-fibre-thick-poha/p/itmac7f42993b418"),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 99, 15, 0, "", 4.6, 8400, 4.6, 15200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 96, 15, 0, "", 4.5, 6100, 4.6, 11800, 0, 3, 0),
            _OfferSpec("dmart_ready", "DMart Ready Value", "brand_official", "DMart Verified", 88, 0, 0, "", 4.6, 4900, 4.5, 19400, 1, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 95, 0, 0, "", 4.5, 11200, 4.7, 68500, 1, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="rajdhani_sooji_1kg",
        title="Rajdhani Sooji / Rava Pouch (1 kg)",
        brand="Rajdhani",
        category="Groceries",
        aliases=["sooji", "suji", "rava", "semolina", "rajdhani sooji", "1kg sooji", "grocery"],
        mrp=108,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 67, 0, 0, "", 4.6, 19400, 4.7, 45200, 0, 3, 0, product_url="https://www.bigbasket.com/pd/70000238/rajdhani-sooji-1-kg-pouch/"),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 70, 15, 0, "", 4.6, 14200, 4.6, 15200, 0, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 88, 0, 0, "", 4.5, 8100, 4.6, 94000, 2, 3, 0, product_url="https://www.flipkart.com/rajdhani-sooji/p/itmf6yfkzqrf9twn"),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 62, 0, 0, "", 4.5, 7600, 4.3, 18400, 1, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 69, 15, 0, "", 4.5, 5400, 4.6, 11800, 0, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 68, 0, 0, "", 4.5, 9800, 4.7, 68500, 1, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="surf_excel_detergent",
        title="Surf Excel Matic Top Load Liquid Detergent (4 L)",
        brand="Surf Excel",
        category="Home Care",
        aliases=["detergent", "washing liquid", "surf excel", "laundry", "grocery"],
        mrp=950,
        offers=[
            _OfferSpec("amazon_in", "Etrade Online", "platform_assured", "Amazon Prime", 689, 0, 0, "", 4.6, 48200, 4.7, 68000, 1, 7, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 718, 0, 35, "5% Flipkart Axis", 4.6, 29400, 4.6, 94000, 2, 7, 0, product_url="https://www.flipkart.com/product/p/itme?pid=LDGH8G23DZYKHNW9"),
            _OfferSpec("bigbasket", "BBNow Home Care", "platform_assured", "BBNow 20-Min", 680, 0, 30, "₹30 Tata Neu", 4.6, 19200, 4.7, 45200, 0, 5, 0, product_url="https://www.bigbasket.com/pd/40320189/surf-excel-matic-top-load-liquid-detergent-refill-4-l-pouch/"),
            _OfferSpec("zepto", "Zepto Home Care", "platform_assured", "10-Min Delivery", 709, 15, 0, "", 4.5, 8400, 4.6, 11800, 0, 5, 0),
            _OfferSpec("blinkit", "Blinkit Home Care", "platform_assured", "15-Min Delivery", 699, 19, 0, "", 4.6, 10200, 4.6, 15200, 0, 5, 0),
            _OfferSpec("jiomart", "JioMart Home", "verified_seller", "JioMart Verified", 679, 0, 0, "", 4.4, 7100, 4.3, 18400, 2, 5, 0),
        ],
    ),
    _CatalogProduct(
        key="loreal_shampoo",
        title="L'Oreal Paris Hyaluron Moisture Shampoo (650 ml)",
        brand="L'Oreal Paris",
        category="Beauty & Personal Care",
        aliases=["shampoo", "hair shampoo", "loreal shampoo", "hair care"],
        mrp=1099,
        offers=[
            _OfferSpec("nykaa", "Nykaa Retail Official", "brand_official", "Nykaa Authentic", 749, 0, 50, "₹50 HDFC Offer", 4.5, 19400, 4.8, 32100, 1, 10, 0, product_url="https://www.nykaa.com/l-oreal-paris-hyaluron-moisture-72h-moisture-filling-shampoo-with-hyaluronic-acid/p/6671067"),
            _OfferSpec("purplle", "Purplle Beauty Official", "brand_official", "Purplle Verified", 729, 0, 40, "₹40 Coupon", 4.5, 8400, 4.6, 18400, 2, 7, 0),
            _OfferSpec("amazon_in", "RK World Infocom", "platform_assured", "Amazon Prime", 699, 0, 0, "", 4.4, 24100, 4.6, 54000, 1, 7, 0),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 759, 0, 35, "5% Flipkart Axis", 4.4, 15200, 4.7, 94000, 2, 7, 0, product_url="https://www.flipkart.com/l-oral-paris-hyaluron-moisture-72h-filling-shampoo-650-ml/p/itm0166969718acb"),
            _OfferSpec("zepto", "Zepto Beauty", "platform_assured", "10-Min Delivery", 789, 15, 0, "", 4.5, 4200, 4.6, 11800, 0, 5, 0),
            _OfferSpec("blinkit", "Blinkit Beauty", "platform_assured", "15-Min Delivery", 795, 19, 0, "", 4.5, 5100, 4.6, 15200, 0, 5, 0),
            _OfferSpec("myntra", "L'Oreal Official", "brand_official", "Myntra M-Express", 749, 0, 0, "", 4.5, 6800, 4.7, 41200, 2, 10, 0),
        ],
    ),
    _CatalogProduct(
        key="minimalist_serum",
        title="Minimalist 10% Niacinamide Face Serum (30 ml)",
        brand="Minimalist",
        category="Beauty & Personal Care",
        aliases=["face serum", "serum", "niacinamide", "skincare", "minimalist"],
        mrp=599,
        offers=[
            _OfferSpec("nykaa", "Minimalist Official", "brand_official", "Nykaa Authentic", 569, 0, 0, "", 4.6, 38400, 4.8, 32100, 1, 10, 0, product_url="https://www.nykaa.com/minimalist-10percent-niacinamide-face-serum-with-matmarine-zinc-for-reducing-oil-blemishes/p/15022069"),
            _OfferSpec("purplle", "Minimalist Beauty", "brand_official", "Purplle Verified", 565, 0, 25, "₹25 Purplle Off", 4.6, 11200, 4.6, 18400, 2, 7, 0, product_url="https://www.purplle.com/product/minimalist-10-percentage-niacinamide-face-serum-with-zinc-hyaluronic-acid-blemishes-and-prevent-acne-for-oily-and-acne-prone-skin-30-ml-1"),
            _OfferSpec("amazon_in", "Minimalist Store", "brand_official", "Amazon Prime", 569, 0, 0, "", 4.5, 29100, 4.7, 21000, 1, 7, 0),
            _OfferSpec("zepto", "Zepto Skincare", "platform_assured", "10-Min Delivery", 599, 15, 30, "₹30 Zepto Cash", 4.6, 5400, 4.6, 11800, 0, 5, 0),
            _OfferSpec("blinkit", "Blinkit Skincare", "platform_assured", "15-Min Delivery", 599, 19, 0, "", 4.6, 6100, 4.6, 15200, 0, 5, 0),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 575, 0, 0, "", 4.5, 11400, 4.7, 94000, 2, 7, 0, product_url="https://www.flipkart.com/minimalist-10-niacinamide-face-serum-acne-marks-blemishes-prone-skin/p/itm50b8203a314d8"),
        ],
    ),
    _CatalogProduct(
        key="prestige_pressure_cooker",
        title="Prestige Svachh Tri-Ply Stainless Steel Pressure Cooker (5 L)",
        brand="Prestige",
        category="Home & Kitchen",
        aliases=["pressure cooker", "cooker", "prestige cooker", "kitchen"],
        mrp=4795,
        offers=[
            _OfferSpec("amazon_in", "Etrade Online", "platform_assured", "Amazon Prime", 4299, 0, 250, "₹250 SBI Card", 4.5, 18400, 4.7, 68000, 1, 10, 60),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 4375, 0, 200, "5% Flipkart Axis", 4.5, 12900, 4.7, 94000, 2, 7, 60, product_url="https://www.flipkart.com/prestige-svachh-triply-5-l-outer-lid-induction-bottom-pressure-cooker/p/itm90f9f19203652"),
            _OfferSpec("bigbasket", "BBNow Kitchen", "platform_assured", "BBNow 20-Min", 4270, 0, 150, "₹150 Tata Neu", 4.5, 2400, 4.7, 45200, 0, 7, 60, product_url="https://www.bigbasket.com/pd/40307627/prestige-svachh-triply-outer-lid-pressure-cooker-with-unique-deep-lid-for-spillage-control-silver-5-l/"),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Prestige Authorized", 4495, 0, 250, "₹250 ICICI Card", 4.6, 640, 4.8, 19500, 1, 7, 60),
            _OfferSpec("snapdeal", "KitchenHub India", "verified_seller", "Verified Seller", 4199, 75, 0, "", 4.2, 320, 4.0, 3200, 4, 7, 60),
        ],
    ),
    _CatalogProduct(
        key="boat_airdopes_141",
        title="boAt Airdopes 141 ANC TWS Earbuds (42 Hours Playback)",
        brand="boAt",
        category="Audio",
        aliases=["earbuds", "earphones", "boat airdopes", "tws", "wireless earbuds", "audio"],
        mrp=4490,
        offers=[
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 1399, 0, 70, "5% Flipkart Axis", 4.2, 184000, 4.7, 94000, 1, 7, 12, product_url="https://www.flipkart.com/boat-airdopes-141-gen-2-4-mics-enx-tech-48h-battery-asap-charge-low-latency-bt-v5-4-bluetooth/p/itm441116d221f76"),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 1499, 0, 0, "", 4.2, 142000, 4.8, 112000, 1, 7, 12, product_url="https://www.amazon.in/dp/B0C7QH7L36"),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "boAt Authorized", 1499, 0, 0, "", 4.3, 940, 4.5, 14200, 2, 7, 12, product_url="https://www.reliancedigital.in/product/boat-airdopes-141-anc-tws-in-ear-earbuds-with-32-db-anc-42-hrs-playback-50-ms-low-latency-beast-mode-iwp-tech-quad-mics-with-enx-asap-charge-usb-type-c-port-and-ipx5-green-lzizis-8111860"),
            _OfferSpec("zepto", "Zepto Audio Pod", "platform_assured", "10-Min Delivery", 1499, 15, 0, "", 4.3, 6200, 4.6, 11800, 0, 7, 12),
            _OfferSpec("blinkit", "Blinkit Tech Store", "platform_assured", "15-Min Delivery", 1499, 19, 0, "", 4.2, 8400, 4.6, 15200, 0, 7, 12),
            _OfferSpec("swiggy_instamart", "Instamart Digital", "platform_assured", "20-Min Delivery", 1549, 15, 100, "₹100 Swiggy HDFC", 4.2, 4100, 4.5, 9600, 0, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "boAt Authorized", 1599, 0, 0, "", 4.3, 1820, 4.8, 19500, 1, 7, 12),
            _OfferSpec("snapdeal", "AudioDeals Value", "third_party", "3P Seller", 1199, 49, 0, "", 3.7, 95, 3.6, 220, 5, 3, 12),
        ],
    ),
    _CatalogProduct(
        key="uspa_cotton_tshirt",
        title="U.S. Polo Assn. Pure Cotton Crew Neck T-Shirt",
        brand="U.S. Polo Assn.",
        category="Fashion",
        aliases=["tshirt", "t-shirt", "t shirt", "cotton tshirt", "mens tshirt", "tee"],
        mrp=1499,
        available_sizes=("XS", "S", "M", "L", "XL", "XXL"),
        fit_type="Regular Fit",
        fabric_type="100% Cotton",
        color_options=("Black", "White", "Navy"),
        offers=[
            _OfferSpec("myntra", "U.S. Polo Assn. Official", "brand_official", "Myntra M-Express", 899, 0, 90, "10% ICICI/Kotak Card", 4.5, 16400, 4.7, 41200, 2, 14, 0, product_url="https://www.myntra.com/us-polo-assn"),
            _OfferSpec("ajio", "Reliance Brands Direct", "brand_official", "Ajio Assured", 849, 0, 50, "₹50 SBI Offer", 4.4, 9200, 4.5, 24100, 2, 15, 0),
            _OfferSpec("amazon_in", "Cocoblu Retail", "platform_assured", "Amazon Prime", 879, 0, 0, "", 4.4, 14800, 4.6, 68500, 1, 10, 0),
            _OfferSpec("flipkart", "SuperComNet Fashion", "platform_assured", "Flipkart Assured", 859, 0, 43, "5% Flipkart Axis", 4.4, 11200, 4.7, 94000, 2, 10, 0),
            _OfferSpec("tata_cliq", "Tata CLiQ Fashion", "verified_seller", "Tata Verified", 929, 0, 0, "", 4.5, 1850, 4.4, 6200, 3, 14, 0),
            _OfferSpec("firstcry", "FirstCry Apparels", "verified_seller", "FirstCry Official", 899, 0, 0, "", 4.5, 1420, 4.6, 16200, 2, 10, 0),
            _OfferSpec("meesho", "Surat Apparel Mart", "verified_seller", "Meesho Mall", 699, 0, 0, "", 4.0, 2100, 4.0, 5400, 4, 7, 0, available_sizes=("S", "M", "L")),
            _OfferSpec("snapdeal", "FashionDeals Hub", "third_party", "3P Seller", 649, 49, 0, "", 3.8, 120, 3.7, 310, 5, 5, 0, available_sizes=("S", "M")),
        ],
    ),
    _CatalogProduct(
        key="levis_slim_tshirt",
        title="Levi's Graphic Slim Fit Pure Cotton T-Shirt",
        brand="Levi's",
        category="Fashion",
        aliases=["tshirt", "t-shirt", "t shirt", "levis tshirt", "tee", "casual tshirt"],
        mrp=1399,
        available_sizes=("XS", "S", "M", "L", "XL", "XXL"),
        fit_type="Slim Fit",
        fabric_type="100% Cotton",
        color_options=("White", "Navy", "Grey", "Black"),
        offers=[
            _OfferSpec("myntra", "Levi's Official Store", "brand_official", "Myntra M-Express", 839, 0, 80, "10% HDFC Card", 4.6, 12100, 4.8, 41200, 2, 14, 0),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 799, 0, 0, "", 4.5, 18900, 4.8, 112000, 1, 10, 0),
            _OfferSpec("flipkart", "SuperComNet Fashion", "platform_assured", "Flipkart Assured", 819, 0, 40, "5% Flipkart Axis", 4.5, 9400, 4.7, 94000, 2, 10, 0),
            _OfferSpec("ajio", "Levi's India Official", "brand_official", "Ajio Assured", 849, 0, 50, "₹50 Instant", 4.5, 6300, 4.6, 24100, 2, 15, 0),
            _OfferSpec("blinkit", "Blinkit Fashion Basic", "platform_assured", "20-Min Delivery", 949, 19, 0, "", 4.4, 520, 4.6, 15200, 0, 7, 0, available_sizes=("M", "L")),
        ],
    ),
    _CatalogProduct(
        key="allen_solly_polo_tshirt",
        title="Allen Solly Men's Regular Fit Cotton Polo T-Shirt",
        brand="Allen Solly",
        category="Fashion",
        aliases=["tshirt", "t-shirt", "polo tshirt", "polo shirt", "shirt", "allen solly"],
        mrp=1599,
        available_sizes=("S", "M", "L", "XL", "XXL"),
        fit_type="Regular Fit",
        fabric_type="100% Cotton",
        color_options=("Olive", "Navy", "White", "Black"),
        offers=[
            _OfferSpec("amazon_in", "Aditya Birla Fashion Official", "brand_official", "Amazon Prime", 959, 0, 50, "₹50 SBI Card", 4.5, 22400, 4.7, 54000, 1, 10, 0),
            _OfferSpec("myntra", "Allen Solly Official", "brand_official", "Myntra M-Express", 949, 0, 95, "10% Kotak Card", 4.6, 14200, 4.8, 41200, 2, 14, 0, product_url="https://www.myntra.com/allen-solly"),
            _OfferSpec("flipkart", "RetailNet Fashion", "platform_assured", "Flipkart Assured", 979, 0, 0, "", 4.4, 8900, 4.6, 51200, 2, 10, 0),
            _OfferSpec("ajio", "Aditya Birla Direct", "brand_official", "Ajio Assured", 929, 0, 0, "", 4.5, 5100, 4.5, 24100, 3, 15, 0),
            _OfferSpec("meesho", "TrendWear Verified", "verified_seller", "Meesho Mall", 799, 0, 0, "", 4.1, 1420, 4.1, 4300, 4, 7, 0, available_sizes=("M", "L")),
        ],
    ),
    _CatalogProduct(
        key="hm_oversized_tshirt",
        title="H&M Loose Fit Heavyweight Cotton T-Shirt (Black)",
        brand="H&M",
        category="Fashion",
        aliases=["tshirt", "t-shirt", "oversized tshirt", "relaxed tshirt", "black tshirt", "tee"],
        mrp=1299,
        available_sizes=("XS", "S", "M", "L", "XL"),
        fit_type="Oversized",
        fabric_type="100% Cotton",
        color_options=("Black", "White", "Olive"),
        offers=[
            _OfferSpec("myntra", "H&M India Official", "brand_official", "Myntra M-Express", 999, 0, 100, "10% ICICI Card", 4.6, 8400, 4.8, 41200, 2, 14, 0),
            _OfferSpec("ajio", "H&M Studio Direct", "brand_official", "Ajio Assured", 1049, 0, 100, "₹100 HDFC Card", 4.5, 3100, 4.6, 24100, 2, 15, 0),
            _OfferSpec("amazon_in", "Cocoblu Retail", "platform_assured", "Amazon Prime", 1099, 0, 0, "", 4.5, 4200, 4.6, 68500, 1, 10, 0),
            _OfferSpec("tata_cliq", "Tata CLiQ Fashion", "verified_seller", "Tata Verified", 1079, 0, 80, "₹80 NeuCard", 4.5, 920, 4.4, 6200, 3, 14, 0),
        ],
    ),
    _CatalogProduct(
        key="louis_philippe_shirt",
        title="Louis Philippe Slim Fit Pure Cotton Formal Shirt (White)",
        brand="Louis Philippe",
        category="Fashion",
        aliases=["shirt", "formal shirt", "white shirt", "cotton shirt", "mens shirt"],
        mrp=2599,
        available_sizes=("S", "M", "L", "XL", "XXL"),
        fit_type="Slim Fit",
        fabric_type="100% Cotton",
        color_options=("White", "Blue", "Black"),
        offers=[
            _OfferSpec("amazon_in", "Aditya Birla Fashion Official", "brand_official", "Amazon Prime", 1599, 0, 150, "₹150 SBI Card", 4.5, 11200, 4.7, 54000, 1, 10, 0),
            _OfferSpec("myntra", "Louis Philippe Official", "brand_official", "Myntra M-Express", 1559, 0, 150, "₹150 HDFC Off", 4.6, 9400, 4.8, 41200, 2, 14, 0),
            _OfferSpec("ajio", "Aditya Birla Direct", "brand_official", "Ajio Assured", 1629, 0, 100, "₹100 ICICI Off", 4.5, 4100, 4.5, 24100, 2, 15, 0),
            _OfferSpec("flipkart", "RetailNet Fashion", "platform_assured", "Flipkart Assured", 1649, 0, 80, "5% Flipkart Axis", 4.4, 6800, 4.6, 51200, 2, 10, 0),
        ],
    ),
    _CatalogProduct(
        key="levis_511_jeans",
        title="Levi's 511 Men's Slim Fit Stretch Jeans (Dark Indigo)",
        brand="Levi's",
        category="Fashion",
        aliases=["jeans", "denim", "levis jeans", "trousers", "pants", "fashion"],
        mrp=3299,
        available_sizes=("28", "30", "32", "34", "36"),
        fit_type="Slim Fit",
        fabric_type="Stretch Denim",
        color_options=("Blue", "Black", "Grey"),
        offers=[
            _OfferSpec("myntra", "Levi's Official Store", "brand_official", "Myntra M-Express", 1979, 0, 150, "₹150 HDFC Off", 4.5, 28400, 4.8, 41200, 2, 14, 0),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 1899, 0, 100, "₹100 SBI Instant", 4.4, 34200, 4.8, 112000, 1, 10, 0),
            _OfferSpec("ajio", "Levi's India Official", "brand_official", "Ajio Assured", 1949, 0, 150, "₹150 ICICI Off", 4.5, 11900, 4.6, 24100, 2, 15, 0),
            _OfferSpec("flipkart", "SuperComNet Fashion", "platform_assured", "Flipkart Assured", 1929, 0, 96, "5% Flipkart Axis", 4.4, 15600, 4.7, 94000, 2, 10, 0),
        ],
    ),
    _CatalogProduct(
        key="american_tourister_backpack",
        title="American Tourister Fizz 32L Laptop Backpack",
        brand="American Tourister",
        category="Accessories",
        aliases=["backpack", "bag", "laptop bag", "college bag", "american tourister"],
        mrp=2400,
        offers=[
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 1199, 0, 60, "5% Flipkart Axis", 4.4, 94200, 4.7, 94000, 1, 10, 12),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 1249, 0, 0, "", 4.4, 68400, 4.8, 112000, 1, 10, 12),
            _OfferSpec("myntra", "Samsonite Official", "brand_official", "Myntra M-Express", 1299, 0, 100, "₹100 ICICI Off", 4.5, 5400, 4.7, 29000, 2, 10, 12),
            _OfferSpec("zepto", "Zepto Everyday Bags", "platform_assured", "15-Min Delivery", 1349, 15, 0, "", 4.4, 920, 4.6, 11800, 0, 7, 12),
            _OfferSpec("meesho", "ValueBags Direct", "verified_seller", "Meesho Mall", 999, 0, 0, "", 4.1, 3100, 4.0, 6400, 4, 7, 6),
        ],
    ),
    _CatalogProduct(
        key="libas_cotton_kurta",
        title="Libas Women's Pure Cotton Printed Straight Kurta",
        brand="Libas",
        category="Fashion",
        aliases=["kurta", "kurti", "cotton kurta", "womens kurta", "ethnic wear"],
        mrp=1999,
        available_sizes=("S", "M", "L", "XL", "XXL"),
        fit_type="Regular Fit",
        fabric_type="100% Cotton",
        color_options=("Blue", "Black", "White"),
        offers=[
            _OfferSpec("myntra", "Libas Official Store", "brand_official", "Myntra M-Express", 949, 0, 95, "10% ICICI Card", 4.5, 19200, 4.7, 41200, 2, 14, 0),
            _OfferSpec("ajio", "Libas Brand Direct", "brand_official", "Ajio Assured", 929, 0, 50, "₹50 SBI Off", 4.4, 7400, 4.5, 24100, 2, 15, 0),
            _OfferSpec("amazon_in", "Cocoblu Retail", "platform_assured", "Amazon Prime", 969, 0, 0, "", 4.4, 11800, 4.6, 68500, 1, 10, 0),
            _OfferSpec("flipkart", "SuperComNet Fashion", "platform_assured", "Flipkart Assured", 959, 0, 48, "5% Flipkart Axis", 4.4, 8900, 4.7, 94000, 2, 10, 0),
            _OfferSpec("tata_cliq", "Tata CLiQ Fashion", "verified_seller", "Tata Verified", 999, 0, 0, "", 4.5, 2100, 4.4, 6200, 3, 14, 0),
            _OfferSpec("nykaa", "Nykaa Fashion Direct", "verified_seller", "Nykaa Fashion", 979, 0, 0, "", 4.5, 1850, 4.6, 21000, 2, 10, 0),
            _OfferSpec("meesho", "Jaipur Ethnic Looms", "verified_seller", "Meesho Mall", 699, 0, 0, "", 4.1, 4600, 4.1, 9800, 4, 7, 0, available_sizes=("S", "M", "L", "XL")),
            _OfferSpec("snapdeal", "EthnicStyle Value", "third_party", "3P Seller", 679, 49, 0, "", 3.9, 280, 3.8, 620, 5, 5, 0, available_sizes=("M", "L")),
        ],
    ),
    _CatalogProduct(
        key="pampers_diapers_m54",
        title="Pampers All-Round Protection Baby Diapers Pants (Medium, 54 pcs)",
        brand="Pampers",
        category="Baby & Personal Care",
        aliases=["diapers", "diaper", "baby diapers", "pampers", "diaper pants"],
        mrp=999,
        offers=[
            _OfferSpec("firstcry", "FirstCry Baby Store", "brand_official", "FirstCry Official", 719, 0, 50, "₹50 Club Cash", 4.7, 32400, 4.6, 16200, 1, 7, 0),
            _OfferSpec("amazon_in", "RK World Infocom", "platform_assured", "Amazon Prime", 729, 0, 0, "", 4.6, 48200, 4.7, 89000, 1, 7, 0),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 735, 0, 35, "5% Flipkart Axis", 4.6, 29100, 4.7, 94000, 2, 7, 0),
            _OfferSpec("bigbasket", "BBNow Baby Care", "platform_assured", "BBNow 20-Min", 749, 0, 0, "", 4.6, 11200, 4.7, 45200, 0, 5, 0),
            _OfferSpec("blinkit", "Blinkit Baby Care", "platform_assured", "15-Min Delivery", 769, 19, 0, "", 4.6, 9800, 4.6, 15200, 0, 5, 0),
            _OfferSpec("zepto", "Zepto Baby Care", "platform_assured", "10-Min Delivery", 765, 15, 0, "", 4.6, 7600, 4.6, 11800, 0, 5, 0),
            _OfferSpec("jiomart", "JioMart Baby", "verified_seller", "JioMart Verified", 739, 0, 0, "", 4.5, 5400, 4.3, 18400, 1, 5, 0),
            _OfferSpec("meesho", "MomCare Essentials", "verified_seller", "Meesho Mall", 709, 0, 0, "", 4.2, 2300, 4.1, 6100, 4, 7, 0),
        ],
    ),
]

SAMPLE_BASKETS = [
    {
        "id": "wfh_pro",
        "name": "WFH Pro Desk Setup",
        "description": "MacBook Air M3 + Sony WH-1000XM5 + Logitech MX Master 3S + LG 27\" 4K Monitor",
        "products": [
            {"name": "Apple MacBook Air M3", "variant": "16GB / 512GB", "quantity": 1},
            {"name": "Sony WH-1000XM5", "variant": "Black", "quantity": 1},
            {"name": "Logitech MX Master 3S", "variant": "Graphite", "quantity": 1},
            {"name": "LG 27\" 4K Monitor", "variant": "27UP850N", "quantity": 1},
        ],
    },
    {
        "id": "flagship_mobile",
        "name": "Mobile & Audio Upgrade",
        "description": "iPhone 16 + AirPods Pro 2 + Apple Watch Series 10",
        "products": [
            {"name": "Apple iPhone 16", "variant": "128GB", "quantity": 1},
            {"name": "Apple AirPods Pro 2", "variant": "USB-C", "quantity": 1},
            {"name": "Apple Watch Series 10", "variant": "46mm GPS", "quantity": 1},
        ],
    },
    {
        "id": "living_room",
        "name": "Home & Entertainment Bundle",
        "description": "Samsung 55\" QLED TV + PS5 Slim + Philips Air Fryer",
        "products": [
            {"name": "Samsung 55-inch 4K QLED TV", "variant": "55QE1D", "quantity": 1},
            {"name": "Sony PlayStation 5 Slim", "variant": "1TB Disc", "quantity": 1},
            {"name": "Philips Digital Air Fryer", "variant": "4.1L", "quantity": 1},
        ],
    },
    {
        "id": "quick_commerce",
        "name": "15-Min Quick Delivery",
        "description": "AirPods Pro 2 + Apple 20W Charger + Philips Air Fryer (Zepto/Blinkit/Instamart/BB)",
        "products": [
            {"name": "Apple AirPods Pro 2", "variant": "USB-C", "quantity": 1},
            {"name": "Apple 20W USB-C Power Adapter", "variant": "Original", "quantity": 1},
            {"name": "Philips Digital Air Fryer", "variant": "4.1L", "quantity": 1},
        ],
    },
    {
        "id": "monthly_groceries",
        "name": "Monthly Groceries & Staples",
        "description": "Basmati Rice + Aashirvaad Atta + Sunflower Oil + Toor Dal + Nescafe Coffee",
        "products": [
            {"name": "Basmati Rice", "variant": "5 kg", "quantity": 1},
            {"name": "Aashirvaad Atta", "variant": "10 kg", "quantity": 1},
            {"name": "Sunflower Oil", "variant": "5 L", "quantity": 1},
            {"name": "Toor Dal", "variant": "1 kg", "quantity": 1},
            {"name": "Nescafe Coffee", "variant": "200 g", "quantity": 1},
        ],
    },
]


def _catalog_limited_stock_label(item: _CatalogProduct) -> str:
    """Return a concise limited-stock label only when every available seller has low stock."""
    in_stock_offers = [
        spec for spec in item.offers if spec.in_stock and (spec.stock_count is None or spec.stock_count > 0)
    ]
    if not in_stock_offers:
        return "Out of stock"
    if all(spec.stock_count is not None and spec.stock_count <= 5 for spec in in_stock_offers):
        max_left = max(spec.stock_count for spec in in_stock_offers if spec.stock_count is not None)
        return f"Limited stock (up to {max_left} left)"
    return ""


def _serialize_suggestion(item: _CatalogProduct) -> dict[str, Any]:
    return {
        "key": item.key,
        "title": item.title,
        "brand": item.brand,
        "category": item.category,
        "mrp": item.mrp,
        "offer_count": len(item.offers),
        "limited_stock_label": _catalog_limited_stock_label(item),
    }


def get_catalog_suggestions(query: str = "") -> list[dict[str, Any]]:
    """Return catalog autocomplete items ordered by match score (including closest typo fallbacks)."""
    q = query.strip()
    if not q:
        return [_serialize_suggestion(item) for item in _CATALOG]
    scored = []
    for item in _CATALOG:
        sc = match_score(q, item.title, [*item.aliases, item.category, item.brand])
        if sc >= 0.25:
            scored.append((sc, False, item))
    if not scored:
        # Closest-match fallback for genuine spelling typos (>= 4 chars) without cross-item accidents
        q_norm = normalize_text(q)
        fallback = []
        for item in _CATALOG:
            sc = match_score(q, item.title, [*item.aliases, item.category, item.brand])
            if sc >= 0.25:
                fallback.append((sc, True, item))
            elif len(q_norm) >= 4:
                from difflib import SequenceMatcher
                best_alias = max(
                    [
                        SequenceMatcher(None, q_norm, normalize_text(t)).ratio()
                        for t in (item.title, *item.aliases)
                        if len(normalize_text(t)) >= 4
                    ],
                    default=0.0,
                )
                if best_alias >= 0.70:
                    fallback.append((best_alias * 0.5, True, item))
        scored = fallback
    scored.sort(key=lambda tup: -tup[0])
    out = []
    for sc, is_closest, item in scored[:10]:
        row = _serialize_suggestion(item)
        row["is_closest_match"] = is_closest or sc < 0.65
        out.append(row)
    return out


def catalog_match_confidence(query: str) -> tuple[float, str]:
    """Return (best_match_score, best_catalog_title) for a raw user product query."""
    q = (query or "").strip()
    if not q:
        return 0.0, ""
    best_sc = 0.0
    best_title = ""
    for item in _CATALOG:
        sc = match_score(q, item.title, [*item.aliases, item.category, item.brand])
        if sc > best_sc:
            best_sc = sc
            best_title = item.title
    return best_sc, best_title


def list_catalog_titles() -> list[dict[str, str]]:
    """Return concise catalog titles/categories for LLM closest-match grounding."""
    return [
        {"key": item.key, "title": item.title, "category": item.category}
        for item in _CATALOG
    ]


def _infer_pack_metadata(item: _CatalogProduct) -> tuple[str, float, str, bool]:
    if item.pack_weight_label:
        return item.pack_weight_label, item.pack_weight_grams, item.unit_measure_type, item.is_organic
    m = re.search(r"\((\d+(?:\.\d+)?)\s*(kg|g|l|ml)\b", item.title, flags=re.IGNORECASE)
    if not m:
        return "", 0.0, "", ("organic" in item.title.lower())
    val = float(m.group(1))
    unit = m.group(2).lower()
    if unit == "kg":
        return f"{val:g} kg", val * 1000.0, "weight", ("organic" in item.title.lower())
    if unit == "g":
        return f"{val:g} g", val, "weight", ("organic" in item.title.lower())
    if unit == "l":
        return f"{val:g} L", val * 1000.0, "volume", ("organic" in item.title.lower())
    return f"{val:g} ml", val, "volume", ("organic" in item.title.lower())


def _preference_sort_bonus(item: _CatalogProduct, query: ProductQuery) -> float:
    prefs = query.preferences or {}
    if not prefs:
        return 0.0
    bonus = 0.0
    pack_label, _, _, is_org = _infer_pack_metadata(item)
    pref_weight = str(prefs.get("weight") or "").strip().lower()
    if pref_weight and pref_weight != "any":
        if normalize_text(pack_label) == normalize_text(pref_weight):
            bonus += 0.25
        else:
            bonus -= 0.12
    pref_quality = str(prefs.get("quality") or "").strip().lower()
    if pref_quality == "organic":
        bonus += 0.20 if is_org else -0.05
    pref_fit = str(prefs.get("fit") or "").strip().lower()
    if pref_fit and pref_fit != "any" and item.fit_type:
        bonus += 0.15 if pref_fit == item.fit_type.lower() else -0.04
    pref_fabric = str(prefs.get("fabric") or "").strip().lower()
    if pref_fabric and pref_fabric != "any" and item.fabric_type:
        bonus += 0.12 if pref_fabric in item.fabric_type.lower() else 0.0
    pref_color = str(prefs.get("color") or "").strip().lower()
    if pref_color and pref_color != "any" and item.color_options:
        if any(pref_color == c.lower() for c in item.color_options):
            bonus += 0.08
    return bonus


def _catalog_item_matches_query_group(item: _CatalogProduct, query_group: str) -> bool:
    """Prevent groceries from ever matching Accessories/Fashion/Electronics and vice versa."""
    if not query_group or query_group == "general":
        return True
    cat = (item.category or "").lower()
    if query_group.startswith("groceries"):
        return cat in ("groceries", "home care")
    if query_group == "personal_care":
        return "beauty" in cat or "personal" in cat
    if query_group in ("apparel_top", "apparel_bottom", "footwear"):
        return cat in ("fashion", "accessories")
    if query_group.startswith("electronics"):
        return cat in (
            "smartphones",
            "laptops",
            "audio",
            "peripherals",
            "monitors",
            "television",
            "gaming",
            "wearables",
            "accessories",
            "home appliances",
        )
    return True


class DemoCatalogProvider(MarketplaceProvider):
    """Preloaded realistic multi-dealer marketplace catalog."""

    async def search(
        self,
        query: ProductQuery,
        selected_sites: list[str],
        site_map: dict[str, MarketplaceInfo],
    ) -> ProviderResult:
        from app.agent_search import classify_product_category

        query_group = (query.category_group or "").strip() or classify_product_category(query.name)["category_group"]
        scored_items: list[tuple[float, float, _CatalogProduct]] = []
        used_closest_fallback = False
        for item in _CATALOG:
            if not _catalog_item_matches_query_group(item, query_group):
                continue
            base_sc = match_score(query.name, item.title, [*item.aliases, item.category, item.brand])
            if base_sc >= 0.40:
                eff_sc = base_sc + _preference_sort_bonus(item, query)
                scored_items.append((eff_sc, base_sc, item))

        if not scored_items:
            from difflib import SequenceMatcher

            q_norm = normalize_text(query.name)
            for item in _CATALOG:
                if not _catalog_item_matches_query_group(item, query_group):
                    continue
                base_sc = match_score(query.name, item.title, [*item.aliases, item.category, item.brand])
                if base_sc >= 0.30:
                    eff_sc = base_sc + _preference_sort_bonus(item, query)
                    scored_items.append((eff_sc, base_sc, item))
                elif len(q_norm) >= 4:
                    seq_best = max(
                        [
                            SequenceMatcher(None, q_norm, normalize_text(t)).ratio()
                            for t in (item.title, *item.aliases)
                            if len(normalize_text(t)) >= 4
                        ],
                        default=0.0,
                    )
                    if seq_best >= 0.72:
                        eff_sc = seq_best * 0.55 + _preference_sort_bonus(item, query)
                        scored_items.append((eff_sc, seq_best * 0.55, item))
            if scored_items:
                used_closest_fallback = True

        # Narrow to explicitly named brand + required non-brand noun when query includes both (e.g. 'Tata Sampann Besan')
        q_norm_tokens = set(normalize_text(query.name).split())
        if q_norm_tokens and scored_items:
            brand_matched = [
                tup
                for tup in scored_items
                if tup[2].brand
                and normalize_text(tup[2].brand)
                and set(normalize_text(tup[2].brand).split()).issubset(q_norm_tokens)
            ]
            if brand_matched:
                matched_brand_words: set[str] = set()
                for tup in brand_matched:
                    matched_brand_words.update(normalize_text(tup[2].brand).split())
                non_brand_words = q_norm_tokens - matched_brand_words
                if non_brand_words:
                    noun_matched = [
                        tup
                        for tup in brand_matched
                        if non_brand_words & set(normalize_text(" ".join([tup[2].title, *tup[2].aliases])).split())
                    ]
                    scored_items = noun_matched or brand_matched
                else:
                    scored_items = brand_matched

        scored_items.sort(key=lambda tup: (-tup[0], -tup[1]))

        if not scored_items:
            return ProviderResult(
                matched_title=query.name,
                offers=[],
                warnings=[
                    f"No matching products found for '{query.name}' across your selected stores. "
                    "Try a broader keyword (e.g. 'tshirt', 'shoes', 'rice', 'phone')."
                ],
                source_name="demo",
            )

        top_base = scored_items[0][1]
        # Keep exact single-product match crisp; multi-variant keyword matches return up to 6 items
        spread = 0.05 if (top_base >= 0.94 and not query.preferences) else 0.16
        matched_items = [
            item for _, b_sc, item in scored_items if (top_base - b_sc) <= spread
        ][:6]
        if len(matched_items) == 1:
            matched_title = matched_items[0].title
        else:
            matched_title = f"{query.name.strip()} ({len(matched_items)} similar products)"

        selected_set = set(selected_sites)
        offers: list[DealerOffer] = []
        unselected_sites: list[str] = []
        for catalog_item in matched_items:
            pack_label, pack_grams, unit_type, is_org = _infer_pack_metadata(catalog_item)
            for idx, spec in enumerate(catalog_item.offers):
                if spec.site_id not in selected_set:
                    if spec.site_id not in unselected_sites:
                        unselected_sites.append(spec.site_id)
                    continue
                site_info = site_map.get(spec.site_id)
                site_name = site_info.name if site_info else spec.site_id
                product_url = spec.product_url or build_store_search_url(
                    spec.site_id, catalog_item.title, catalog_item.category
                )
                zones, regions = _default_serviceability(spec, catalog_item.category)
                sizes = list(spec.available_sizes or catalog_item.available_sizes)
                offers.append(
                    DealerOffer(
                        id=f"demo_{catalog_item.key}_{spec.site_id}_{idx}",
                        product_key=catalog_item.key,
                        product_title=catalog_item.title,
                        brand=catalog_item.brand,
                        site_id=spec.site_id,
                        site_name=site_name,
                        dealer_name=spec.dealer_name,
                        fulfillment_tier=spec.tier,
                        fulfillment_badge=spec.badge,
                        mrp=catalog_item.mrp,
                        listed_price=spec.listed_price,
                        shipping_fee=spec.shipping_fee,
                        bank_discount=spec.bank_discount,
                        bank_offer_text=spec.bank_offer_text,
                        currency="INR",
                        product_rating=spec.product_rating,
                        product_review_count=spec.product_reviews,
                        dealer_rating=spec.dealer_rating,
                        dealer_review_count=spec.dealer_reviews,
                        delivery_days=spec.delivery_days,
                        return_days=spec.return_days,
                        warranty_months=spec.warranty_months,
                        in_stock=spec.in_stock,
                        stock_count=spec.stock_count,
                        cod_available=spec.cod_available,
                        product_url=product_url,
                        is_direct_product_url=bool(spec.product_url),
                        source_mode="demo",
                        price_source_label="Catalog Estimate",
                        notes=spec.notes,
                        serviceable_zones=zones,
                        serviceable_regions=regions,
                        available_sizes=sizes,
                        fit_type=catalog_item.fit_type,
                        fabric_type=catalog_item.fabric_type,
                        color_options=list(catalog_item.color_options),
                        pack_weight_label=pack_label,
                        pack_weight_grams=pack_grams,
                        unit_measure_type=unit_type,
                        is_organic=is_org,
                        key_specs=list(catalog_item.key_specs),
                    )
                )

        warnings: list[str] = []
        if used_closest_fallback and matched_items:
            warnings.append(
                f"Showing closest match for '{query.name}' → {matched_items[0].title}."
            )
        if not offers:
            suggested_names = [
                site_map[sid].name if sid in site_map else sid for sid in unselected_sites
            ]
            warnings.append(
                f"Matched '{matched_title}', which is sold on {', '.join(suggested_names)}, "
                "but none of your currently selected websites carry it."
            )

        return ProviderResult(
            matched_title=matched_title,
            offers=offers,
            suggested_sites=unselected_sites,
            warnings=warnings,
            source_name="demo",
        )
