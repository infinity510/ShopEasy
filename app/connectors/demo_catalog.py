"""Rich multi-site, multi-dealer demo catalog for immediate comparison out of the box."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.connectors.base import MarketplaceProvider, ProviderResult
from app.engine.location import get_site_coverage
from app.engine.matcher import match_score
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


_SITE_DOMAINS = {
    "flipkart": "https://www.flipkart.com/search?q=",
    "amazon_in": "https://www.amazon.in/s?k=",
    "zepto": "https://www.zeptonow.com/search?query=",
    "blinkit": "https://blinkit.com/s/?q=",
    "swiggy_instamart": "https://www.swiggy.com/instamart/search?custom_back=true&query=",
    "bigbasket": "https://www.bigbasket.com/ps/?q=",
    "croma": "https://www.croma.com/searchB?q=",
    "reliance_digital": "https://www.reliancedigital.in/search?q=",
    "tata_cliq": "https://www.tatacliq.com/search/?searchCategory=all&text=",
    "vijay_sales": "https://www.vijaysales.com/search/",
    "jiomart": "https://www.jiomart.com/search/",
    "meesho": "https://www.meesho.com/search?q=",
    "snapdeal": "https://www.snapdeal.com/search?keyword=",
    "myntra": "https://www.myntra.com/",
    "ajio": "https://www.ajio.com/search/?text=",
    "nykaa": "https://www.nykaa.com/search/result/?q=",
}

_CATALOG: list[_CatalogProduct] = [
    _CatalogProduct(
        key="iphone_16_128",
        title="Apple iPhone 16 (128GB, Ultramarine)",
        brand="Apple",
        category="Smartphones",
        aliases=["iphone 16", "apple iphone 16", "iphone16 128gb", "smartphone"],
        mrp=79900,
        offers=[
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 74900, 0, 4000, "₹4,000 HDFC/ICICI Credit Card", 4.7, 18420, 4.7, 94000, 1, 7, 12, notes="Open-box delivery verified"),
            _OfferSpec("flipkart", "RetailNet", "platform_assured", "Flipkart Assured", 75490, 0, 4000, "₹4,000 Axis Flipkart Card", 4.7, 18420, 4.6, 51200, 2, 7, 12),
            _OfferSpec("flipkart", "MobileHub Deals", "third_party", "3P Seller", 72990, 149, 0, "", 4.3, 190, 3.8, 410, 5, 0, 12, notes="Seller replacement only, no open-box"),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 75900, 0, 4000, "₹4,000 SBI Card Instant", 4.6, 12350, 4.8, 112000, 1, 7, 12),
            _OfferSpec("amazon_in", "Cocoblu Retail", "platform_assured", "Amazon Prime", 76490, 0, 3500, "₹3,500 Amazon Pay ICICI", 4.6, 12350, 4.6, 68500, 2, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Apple Authorized", 77900, 0, 4000, "₹4,000 ICICI/Kotak Instant", 4.8, 2140, 4.8, 19500, 1, 7, 12, notes="Same-day store pickup available"),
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
            _OfferSpec("amazon_in", "Clicktech Retail Private Ltd", "platform_assured", "Amazon Prime", 24990, 0, 2000, "₹2,000 HDFC Card", 4.6, 14200, 4.7, 74000, 1, 7, 12),
            _OfferSpec("amazon_in", "AudioMart India", "third_party", "3P Seller", 22750, 150, 0, "", 4.6, 14200, 3.9, 620, 5, 7, 12, notes="Check seal on delivery"),
            _OfferSpec("flipkart", "CORSECA", "platform_assured", "Flipkart Assured", 24490, 0, 1500, "₹1,500 Axis Card", 4.5, 8930, 4.5, 29400, 2, 7, 12),
            _OfferSpec("flipkart", "RetailNet", "platform_assured", "Flipkart Assured", 25490, 0, 2000, "₹2,000 SBI Card", 4.5, 8930, 4.6, 51200, 2, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Sony Authorized", 25990, 0, 2000, "₹2,000 ICICI Card", 4.7, 1240, 4.8, 19500, 1, 7, 12),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Sony Authorized", 26490, 0, 2500, "₹2,500 HDFC Card", 4.6, 780, 4.5, 14200, 2, 7, 12),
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
            _OfferSpec("flipkart", "MPDSLERetail", "platform_assured", "Flipkart Assured", 49990, 0, 2500, "₹2,500 Flipkart Axis", 4.8, 11400, 4.7, 48000, 1, 7, 12),
            _OfferSpec("amazon_in", "Electronics Bazaar Store", "platform_assured", "Amazon Prime", 50990, 0, 3000, "₹3,000 HDFC/ICICI", 4.8, 8750, 4.7, 63000, 1, 7, 12),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Sony Authorized", 54990, 0, 4000, "₹4,000 ICICI Instant", 4.8, 1120, 4.8, 19500, 1, 7, 12),
            _OfferSpec("reliance_digital", "Reliance Retail Direct", "brand_official", "Sony Authorized", 53990, 0, 3000, "₹3,000 SBI Card", 4.7, 640, 4.5, 14200, 2, 7, 12),
            _OfferSpec("vijay_sales", "Vijay Sales Authorized", "brand_official", "Sony Authorized", 52990, 0, 2500, "₹2,500 Bank Offer", 4.7, 420, 4.6, 9800, 2, 7, 12),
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
        aliases=["nike air force 1", "nike sneakers", "nike shoes", "air force 1"],
        mrp=7495,
        offers=[
            _OfferSpec("myntra", "Nike India Official", "brand_official", "Myntra M-Express", 7195, 0, 700, "₹700 Myntra Kotak", 4.7, 8940, 4.8, 41200, 1, 14, 6),
            _OfferSpec("ajio", "Ajio Luxe / Reliance Brands", "brand_official", "Ajio Verified", 7295, 0, 750, "₹750 ICICI Instant", 4.6, 4210, 4.6, 26500, 2, 15, 6),
            _OfferSpec("flipkart", "Nike Official Store", "brand_official", "Flipkart Assured", 7495, 0, 500, "₹500 Flipkart Axis", 4.6, 3120, 4.7, 19800, 2, 10, 6),
            _OfferSpec("amazon_in", "Cocoblu Retail", "platform_assured", "Amazon Prime", 7395, 0, 500, "₹500 SBI Card", 4.5, 2840, 4.6, 68500, 2, 10, 6),
            _OfferSpec("tata_cliq", "Tata CLiQ Fashion", "verified_seller", "Tata Verified", 7495, 0, 600, "₹600 NeuCard", 4.6, 890, 4.5, 6200, 3, 14, 6),
            _OfferSpec("snapdeal", "SportZone Value", "third_party", "3P Seller", 5499, 99, 0, "", 3.6, 64, 3.5, 220, 6, 7, 0),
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
        key="india_gate_basmati_rice",
        title="India Gate Classic Basmati Rice (5 kg)",
        brand="India Gate",
        category="Groceries",
        aliases=["rice", "basmati rice", "india gate rice", "chawal", "white rice", "grocery", "staples"],
        mrp=1150,
        offers=[
            _OfferSpec("bigbasket", "BBNow Staples", "platform_assured", "BBNow 20-Min", 949, 0, 50, "₹50 Tata Neu", 4.6, 28400, 4.7, 45200, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Grocery Hub", "platform_assured", "15-Min Delivery", 965, 19, 0, "", 4.6, 19200, 4.6, 15200, 0, 3, 0),
            _OfferSpec("zepto", "Zepto Daily Mart", "platform_assured", "10-Min Delivery", 955, 15, 0, "", 4.6, 14300, 4.6, 11800, 0, 3, 0),
            _OfferSpec("swiggy_instamart", "Instamart Kirana", "platform_assured", "20-Min Delivery", 979, 15, 50, "₹50 Swiggy HDFC", 4.5, 9800, 4.5, 9600, 0, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 919, 0, 0, "", 4.5, 11200, 4.3, 18400, 1, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Fresh", 939, 0, 45, "5% Amazon Pay", 4.6, 36800, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 929, 0, 45, "5% Flipkart Axis", 4.5, 22400, 4.6, 94000, 2, 3, 0),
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
        key="aashirvaad_atta_10kg",
        title="Aashirvaad Shudh Chakki Whole Wheat Atta (10 kg)",
        brand="Aashirvaad",
        category="Groceries",
        aliases=["atta", "wheat flour", "flour", "aashirvaad atta", "chakki atta", "grocery", "staples"],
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
        key="amul_taaza_milk",
        title="Amul Taaza Toned Milk (1 L Tetra Pack)",
        brand="Amul",
        category="Groceries",
        aliases=["milk", "amul milk", "toned milk", "dairy", "grocery"],
        mrp=74,
        offers=[
            _OfferSpec("zepto", "Zepto Dairy", "platform_assured", "10-Min Delivery", 72, 0, 0, "", 4.7, 34200, 4.6, 11800, 0, 1, 0),
            _OfferSpec("blinkit", "Blinkit Dairy", "platform_assured", "15-Min Delivery", 72, 0, 0, "", 4.7, 41200, 4.6, 15200, 0, 1, 0),
            _OfferSpec("swiggy_instamart", "Instamart Dairy", "platform_assured", "20-Min Delivery", 74, 0, 0, "", 4.6, 22400, 4.5, 9600, 0, 1, 0),
            _OfferSpec("bigbasket", "BBNow Dairy", "platform_assured", "BBNow 20-Min", 71, 0, 0, "", 4.7, 38100, 4.7, 45200, 0, 1, 0),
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
        mrp=675,
        offers=[
            _OfferSpec("amazon_in", "Etrade Fresh", "platform_assured", "Amazon Prime", 569, 0, 0, "", 4.6, 28400, 4.7, 68000, 1, 5, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 565, 0, 0, "", 4.6, 18900, 4.6, 94000, 2, 5, 0),
            _OfferSpec("zepto", "Zepto Beverages", "platform_assured", "10-Min Delivery", 599, 15, 30, "₹30 Bank Offer", 4.7, 9400, 4.6, 11800, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Beverages", "platform_assured", "15-Min Delivery", 595, 19, 0, "", 4.6, 11200, 4.6, 15200, 0, 3, 0),
            _OfferSpec("bigbasket", "BBNow Beverages", "platform_assured", "BBNow 20-Min", 585, 0, 25, "₹25 Tata Neu", 4.6, 16400, 4.7, 45200, 0, 3, 0),
            _OfferSpec("swiggy_instamart", "Instamart Beverages", "platform_assured", "20-Min Delivery", 609, 15, 30, "₹30 Swiggy HDFC", 4.5, 6200, 4.5, 9600, 0, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="tata_tea_gold",
        title="Tata Tea Gold Assam Leaf Tea (1 kg)",
        brand="Tata Tea",
        category="Groceries",
        aliases=["tea", "chai", "leaf tea", "tata tea", "grocery"],
        mrp=620,
        offers=[
            _OfferSpec("bigbasket", "BBNow Beverages", "brand_official", "Tata Official", 489, 0, 25, "₹25 Tata Neu", 4.6, 21400, 4.7, 45200, 0, 3, 0),
            _OfferSpec("jiomart", "JioMart Smart Grocery", "verified_seller", "JioMart Verified", 479, 0, 0, "", 4.5, 9400, 4.3, 18400, 1, 3, 0),
            _OfferSpec("zepto", "Zepto Beverages", "platform_assured", "10-Min Delivery", 499, 15, 0, "", 4.6, 7800, 4.6, 11800, 0, 3, 0),
            _OfferSpec("blinkit", "Blinkit Beverages", "platform_assured", "15-Min Delivery", 505, 19, 0, "", 4.6, 9100, 4.6, 15200, 0, 3, 0),
            _OfferSpec("amazon_in", "More Retail Fresh", "platform_assured", "Amazon Prime", 492, 0, 0, "", 4.6, 31200, 4.7, 68500, 1, 3, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 485, 0, 0, "", 4.5, 16800, 4.6, 94000, 2, 3, 0),
        ],
    ),
    _CatalogProduct(
        key="surf_excel_detergent",
        title="Surf Excel Matic Top Load Liquid Detergent (4 L)",
        brand="Surf Excel",
        category="Home Care",
        aliases=["detergent", "washing liquid", "surf excel", "laundry", "grocery"],
        mrp=899,
        offers=[
            _OfferSpec("amazon_in", "Etrade Online", "platform_assured", "Amazon Prime", 649, 0, 0, "", 4.6, 48200, 4.7, 68000, 1, 7, 0),
            _OfferSpec("flipkart", "SuperComNet Grocery", "platform_assured", "Flipkart Assured", 639, 0, 32, "5% Flipkart Axis", 4.6, 29400, 4.6, 94000, 2, 7, 0),
            _OfferSpec("bigbasket", "BBNow Home Care", "platform_assured", "BBNow 20-Min", 659, 0, 30, "₹30 Tata Neu", 4.6, 19200, 4.7, 45200, 0, 5, 0),
            _OfferSpec("zepto", "Zepto Home Care", "platform_assured", "10-Min Delivery", 679, 15, 0, "", 4.5, 8400, 4.6, 11800, 0, 5, 0),
            _OfferSpec("blinkit", "Blinkit Home Care", "platform_assured", "15-Min Delivery", 669, 19, 0, "", 4.6, 10200, 4.6, 15200, 0, 5, 0),
            _OfferSpec("jiomart", "JioMart Home", "verified_seller", "JioMart Verified", 629, 0, 0, "", 4.4, 7100, 4.3, 18400, 2, 5, 0),
        ],
    ),
    _CatalogProduct(
        key="loreal_shampoo",
        title="L'Oreal Paris Hyaluron Moisture Shampoo (650 ml)",
        brand="L'Oreal Paris",
        category="Beauty & Personal Care",
        aliases=["shampoo", "hair shampoo", "loreal shampoo", "hair care"],
        mrp=899,
        offers=[
            _OfferSpec("nykaa", "Nykaa Retail Official", "brand_official", "Nykaa Authentic", 629, 0, 50, "₹50 HDFC Offer", 4.5, 19400, 4.8, 32100, 1, 10, 0),
            _OfferSpec("amazon_in", "RK World Infocom", "platform_assured", "Amazon Prime", 599, 0, 0, "", 4.4, 24100, 4.6, 54000, 1, 7, 0),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 609, 0, 30, "5% Flipkart Axis", 4.4, 15200, 4.7, 94000, 2, 7, 0),
            _OfferSpec("zepto", "Zepto Beauty", "platform_assured", "10-Min Delivery", 649, 15, 0, "", 4.5, 4200, 4.6, 11800, 0, 5, 0),
            _OfferSpec("blinkit", "Blinkit Beauty", "platform_assured", "15-Min Delivery", 655, 19, 0, "", 4.5, 5100, 4.6, 15200, 0, 5, 0),
            _OfferSpec("myntra", "L'Oreal Official", "brand_official", "Myntra M-Express", 639, 0, 0, "", 4.5, 6800, 4.7, 41200, 2, 10, 0),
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
            _OfferSpec("nykaa", "Minimalist Official", "brand_official", "Nykaa Authentic", 569, 0, 0, "", 4.6, 38400, 4.8, 32100, 1, 10, 0),
            _OfferSpec("amazon_in", "Minimalist Store", "brand_official", "Amazon Prime", 569, 0, 0, "", 4.5, 29100, 4.7, 21000, 1, 7, 0),
            _OfferSpec("zepto", "Zepto Skincare", "platform_assured", "10-Min Delivery", 599, 15, 30, "₹30 Zepto Cash", 4.6, 5400, 4.6, 11800, 0, 5, 0),
            _OfferSpec("blinkit", "Blinkit Skincare", "platform_assured", "15-Min Delivery", 599, 19, 0, "", 4.6, 6100, 4.6, 15200, 0, 5, 0),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 575, 0, 0, "", 4.5, 11400, 4.7, 94000, 2, 7, 0),
        ],
    ),
    _CatalogProduct(
        key="prestige_pressure_cooker",
        title="Prestige Svachh Tri-Ply Stainless Steel Pressure Cooker (5 L)",
        brand="Prestige",
        category="Home & Kitchen",
        aliases=["pressure cooker", "cooker", "prestige cooker", "kitchen"],
        mrp=4995,
        offers=[
            _OfferSpec("amazon_in", "Etrade Online", "platform_assured", "Amazon Prime", 3399, 0, 200, "₹200 SBI Card", 4.5, 18400, 4.7, 68000, 1, 10, 60),
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 3299, 0, 165, "5% Flipkart Axis", 4.5, 12900, 4.7, 94000, 2, 7, 60),
            _OfferSpec("bigbasket", "BBNow Kitchen", "platform_assured", "BBNow 20-Min", 3499, 0, 150, "₹150 Tata Neu", 4.5, 2400, 4.7, 45200, 0, 7, 60),
            _OfferSpec("croma", "Croma Official Store", "brand_official", "Prestige Authorized", 3699, 0, 250, "₹250 ICICI Card", 4.6, 640, 4.8, 19500, 1, 7, 60),
            _OfferSpec("snapdeal", "KitchenHub India", "verified_seller", "Verified Seller", 3199, 75, 0, "", 4.2, 320, 4.0, 3200, 4, 7, 60),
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
            _OfferSpec("flipkart", "SuperComNet", "platform_assured", "Flipkart Assured", 1399, 0, 70, "5% Flipkart Axis", 4.2, 184000, 4.7, 94000, 1, 7, 12),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 1499, 0, 0, "", 4.2, 142000, 4.8, 112000, 1, 7, 12),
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
        offers=[
            _OfferSpec("myntra", "U.S. Polo Assn. Official", "brand_official", "Myntra M-Express", 899, 0, 90, "10% ICICI/Kotak Card", 4.5, 16400, 4.7, 41200, 2, 14, 0),
            _OfferSpec("ajio", "Reliance Brands Direct", "brand_official", "Ajio Assured", 849, 0, 50, "₹50 SBI Offer", 4.4, 9200, 4.5, 24100, 2, 15, 0),
            _OfferSpec("amazon_in", "Cocoblu Retail", "platform_assured", "Amazon Prime", 879, 0, 0, "", 4.4, 14800, 4.6, 68500, 1, 10, 0),
            _OfferSpec("flipkart", "SuperComNet Fashion", "platform_assured", "Flipkart Assured", 859, 0, 43, "5% Flipkart Axis", 4.4, 11200, 4.7, 94000, 2, 10, 0),
            _OfferSpec("tata_cliq", "Tata CLiQ Fashion", "verified_seller", "Tata Verified", 929, 0, 0, "", 4.5, 1850, 4.4, 6200, 3, 14, 0),
            _OfferSpec("zepto", "Zepto Style Essentials", "platform_assured", "15-Min Delivery", 999, 15, 0, "", 4.4, 740, 4.6, 11800, 0, 7, 0),
            _OfferSpec("meesho", "Surat Apparel Mart", "verified_seller", "Meesho Mall", 699, 0, 0, "", 4.0, 2100, 4.0, 5400, 4, 7, 0),
            _OfferSpec("snapdeal", "FashionDeals Hub", "third_party", "3P Seller", 649, 49, 0, "", 3.8, 120, 3.7, 310, 5, 5, 0),
        ],
    ),
    _CatalogProduct(
        key="levis_slim_tshirt",
        title="Levi's Graphic Slim Fit Pure Cotton T-Shirt",
        brand="Levi's",
        category="Fashion",
        aliases=["tshirt", "t-shirt", "t shirt", "levis tshirt", "tee", "casual tshirt"],
        mrp=1399,
        offers=[
            _OfferSpec("myntra", "Levi's Official Store", "brand_official", "Myntra M-Express", 839, 0, 80, "10% HDFC Card", 4.6, 12100, 4.8, 41200, 2, 14, 0),
            _OfferSpec("amazon_in", "Appario Retail Private Ltd", "platform_assured", "Amazon Prime", 799, 0, 0, "", 4.5, 18900, 4.8, 112000, 1, 10, 0),
            _OfferSpec("flipkart", "SuperComNet Fashion", "platform_assured", "Flipkart Assured", 819, 0, 40, "5% Flipkart Axis", 4.5, 9400, 4.7, 94000, 2, 10, 0),
            _OfferSpec("ajio", "Levi's India Official", "brand_official", "Ajio Assured", 849, 0, 50, "₹50 Instant", 4.5, 6300, 4.6, 24100, 2, 15, 0),
            _OfferSpec("blinkit", "Blinkit Fashion Basic", "platform_assured", "20-Min Delivery", 949, 19, 0, "", 4.4, 520, 4.6, 15200, 0, 7, 0),
        ],
    ),
    _CatalogProduct(
        key="allen_solly_polo_tshirt",
        title="Allen Solly Men's Regular Fit Cotton Polo T-Shirt",
        brand="Allen Solly",
        category="Fashion",
        aliases=["tshirt", "t-shirt", "polo tshirt", "polo shirt", "shirt", "allen solly"],
        mrp=1599,
        offers=[
            _OfferSpec("amazon_in", "Aditya Birla Fashion Official", "brand_official", "Amazon Prime", 959, 0, 50, "₹50 SBI Card", 4.5, 22400, 4.7, 54000, 1, 10, 0),
            _OfferSpec("myntra", "Allen Solly Official", "brand_official", "Myntra M-Express", 949, 0, 95, "10% Kotak Card", 4.6, 14200, 4.8, 41200, 2, 14, 0),
            _OfferSpec("flipkart", "RetailNet Fashion", "platform_assured", "Flipkart Assured", 979, 0, 0, "", 4.4, 8900, 4.6, 51200, 2, 10, 0),
            _OfferSpec("ajio", "Aditya Birla Direct", "brand_official", "Ajio Assured", 929, 0, 0, "", 4.5, 5100, 4.5, 24100, 3, 15, 0),
            _OfferSpec("meesho", "TrendWear Verified", "verified_seller", "Meesho Mall", 799, 0, 0, "", 4.1, 1420, 4.1, 4300, 4, 7, 0),
        ],
    ),
    _CatalogProduct(
        key="levis_511_jeans",
        title="Levi's 511 Men's Slim Fit Stretch Jeans (Dark Indigo)",
        brand="Levi's",
        category="Fashion",
        aliases=["jeans", "denim", "levis jeans", "trousers", "pants", "fashion"],
        mrp=3299,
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


def get_catalog_suggestions(query: str = "") -> list[dict[str, Any]]:
    """Return catalog autocomplete items ordered by match score."""
    q = query.strip()
    if not q:
        return [
            {
                "key": item.key,
                "title": item.title,
                "brand": item.brand,
                "category": item.category,
                "mrp": item.mrp,
                "offer_count": len(item.offers),
            }
            for item in _CATALOG
        ]
    scored = []
    for item in _CATALOG:
        sc = match_score(q, item.title, [*item.aliases, item.category, item.brand])
        if sc >= 0.25:
            scored.append((sc, item))
    scored.sort(key=lambda pair: -pair[0])
    return [
        {
            "key": item.key,
            "title": item.title,
            "brand": item.brand,
            "category": item.category,
            "mrp": item.mrp,
            "offer_count": len(item.offers),
        }
        for _, item in scored[:10]
    ]


class DemoCatalogProvider(MarketplaceProvider):
    """Preloaded realistic multi-dealer marketplace catalog."""

    async def search(
        self,
        query: ProductQuery,
        selected_sites: list[str],
        site_map: dict[str, MarketplaceInfo],
    ) -> ProviderResult:
        scored_items: list[tuple[float, _CatalogProduct]] = []
        for item in _CATALOG:
            sc = match_score(query.name, item.title, [*item.aliases, item.category, item.brand])
            if sc >= 0.40:
                scored_items.append((sc, item))

        scored_items.sort(key=lambda pair: -pair[0])

        if not scored_items:
            return ProviderResult(
                matched_title=query.name,
                offers=[],
                warnings=[
                    f"No matching products found for '{query.name}' across your selected stores. "
                    "Try a broader keyword (e.g. 'tshirt', 'shoes', 'rice', 'phone') or add a store quote / product link manually."
                ],
                source_name="demo",
            )

        top_score = scored_items[0][0]
        # Exact/near-exact single product match stays focused; keyword/category matches return up to 4 similar items
        spread = 0.05 if top_score >= 0.94 else 0.14
        matched_items = [
            item for sc, item in scored_items if (top_score - sc) <= spread
        ][:4]
        if len(matched_items) == 1:
            matched_title = matched_items[0].title
        else:
            matched_title = f"{query.name.strip()} ({len(matched_items)} similar products)"

        selected_set = set(selected_sites)
        offers: list[DealerOffer] = []
        unselected_sites: list[str] = []
        for catalog_item in matched_items:
            for idx, spec in enumerate(catalog_item.offers):
                if spec.site_id not in selected_set:
                    if spec.site_id not in unselected_sites:
                        unselected_sites.append(spec.site_id)
                    continue
                site_info = site_map.get(spec.site_id)
                site_name = site_info.name if site_info else spec.site_id
                search_prefix = _SITE_DOMAINS.get(spec.site_id, "")
                product_url = (
                    f"{search_prefix}{catalog_item.title.replace(' ', '+')}" if search_prefix else ""
                )
                zones, regions = _default_serviceability(spec, catalog_item.category)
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
                        cod_available=spec.cod_available,
                        product_url=product_url,
                        source_mode="demo",
                        notes=spec.notes,
                        serviceable_zones=zones,
                        serviceable_regions=regions,
                    )
                )

        warnings: list[str] = []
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
