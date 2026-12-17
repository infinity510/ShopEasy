"""Rich multi-site, multi-dealer demo catalog for immediate comparison out of the box."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.connectors.base import MarketplaceProvider, ProviderResult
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
    if spec.site_id == "vijay_sales":
        return ["metro", "tier2"], ["west", "north", "hyderabad"]
    if spec.tier == "third_party":
        return ["metro"], []
    if spec.site_id in ("croma", "reliance_digital", "tata_cliq", "jiomart"):
        return ["metro", "tier2"], []
    if category in ("Television", "Home Appliances") and spec.tier == "verified_seller":
        return ["metro", "tier2"], []
    return ["metro", "tier2", "tier3_remote"], []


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
    "croma": "https://www.croma.com/searchB?q=",
    "reliance_digital": "https://www.reliancedigital.in/search?q=",
    "tata_cliq": "https://www.tatacliq.com/search/?searchCategory=all&text=",
    "vijay_sales": "https://www.vijaysales.com/search/",
    "jiomart": "https://www.jiomart.com/search/",
    "meesho": "https://www.meesho.com/search?q=",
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
            sc = match_score(query.name, item.title, [*item.aliases, item.category])
            if sc >= 0.48:
                scored_items.append((sc, item))

        scored_items.sort(key=lambda pair: -pair[0])

        if not scored_items:
            return ProviderResult(
                matched_title=query.name,
                offers=[],
                warnings=[
                    f"No preloaded demo catalog match for '{query.name}'. "
                    "Add custom dealer quotes via '+ Add Dealer Offer', paste a product URL, "
                    "or configure a Live Shopping API key in Settings."
                ],
                source_name="demo",
            )

        top_score = scored_items[0][0]
        # Specific product query returns single best product; broad category query returns up to 3 brands
        matched_items = [
            item for sc, item in scored_items if (top_score - sc) <= 0.08
        ][:3]
        if len(matched_items) == 1:
            matched_title = matched_items[0].title
        else:
            matched_title = f"{query.name.strip()} ({len(matched_items)} matching models)"

        selected_set = set(selected_sites)
        offers: list[DealerOffer] = []
        for catalog_item in matched_items:
            for idx, spec in enumerate(catalog_item.offers):
                if spec.site_id not in selected_set:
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
            warnings.append(
                f"Matched '{matched_title}' in demo catalog, but none of your selected sites "
                "have demo listings for it. Try selecting Flipkart/Amazon.in/Croma or adding a custom dealer quote."
            )

        return ProviderResult(
            matched_title=matched_title,
            offers=offers,
            warnings=warnings,
            source_name="demo",
        )
