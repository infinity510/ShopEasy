"""Application configuration, default marketplaces, and scoring constants."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv_if_present() -> None:
    """Load simple KEY=VALUE pairs from .env without overriding real environment vars."""
    env_path = BASE_DIR / ".env"
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


_load_dotenv_if_present()

DATA_DIR = Path(os.environ.get("COMPARISON_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.environ.get("COMPARISON_DB_PATH", DATA_DIR / "app.db"))

APP_NAME = "ShopEasy — Multi-Site & Dealer Comparison"
HOST = os.environ.get("APP_HOST", "127.0.0.1")
PORT = int(os.environ.get("APP_PORT", "8765"))

DEFAULT_CURRENCY = "INR"
CURRENCY_SYMBOL = "₹"

# Bayesian smoothing priors so tiny sample sizes do not unfairly outrank proven listings
BAYESIAN_PRODUCT_PRIOR = 3.8
BAYESIAN_PRODUCT_MIN_REVIEWS = 50
BAYESIAN_DEALER_PRIOR = 4.0
BAYESIAN_DEALER_MIN_REVIEWS = 40

SCORING_PRESETS = {
    "balanced": {"label": "Balanced (50/50)", "cost_weight": 0.50, "review_weight": 0.50},
    "budget": {"label": "Lowest Cost (80/20)", "cost_weight": 0.80, "review_weight": 0.20},
    "trust": {"label": "Best Reviews & Trust (20/80)", "cost_weight": 0.20, "review_weight": 0.80},
}

DEFAULT_SITES = [
    {
        "id": "flipkart",
        "name": "Flipkart",
        "domain": "flipkart.com",
        "color": "#2874f0",
        "category": "Marketplace",
        "supported_categories": [
            "apparel_top",
            "apparel_bottom",
            "footwear",
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
            "personal_care",
            "electronics_storage",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "amazon_in",
        "name": "Amazon.in",
        "domain": "amazon.in",
        "color": "#ff9900",
        "category": "Marketplace",
        "supported_categories": [
            "apparel_top",
            "apparel_bottom",
            "footwear",
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
            "personal_care",
            "electronics_storage",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "milkbasket",
        "name": "Milkbasket",
        "domain": "milkbasket.com",
        "color": "#00a651",
        "category": "Quick Commerce",
        "supported_categories": [
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
            "personal_care",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "dmart_ready",
        "name": "DMart Ready",
        "domain": "dmart.in",
        "color": "#1b7f3a",
        "category": "Quick Commerce",
        "supported_categories": [
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
            "personal_care",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "country_delight",
        "name": "Country Delight",
        "domain": "countrydelight.in",
        "color": "#15803d",
        "category": "Quick Commerce",
        "supported_categories": [
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "zepto",
        "name": "Zepto",
        "domain": "zeptonow.com",
        "color": "#6b21a8",
        "category": "Quick Commerce",
        "supported_categories": [
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
            "personal_care",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "blinkit",
        "name": "Blinkit",
        "domain": "blinkit.com",
        "color": "#eab308",
        "category": "Quick Commerce",
        "supported_categories": [
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
            "personal_care",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "swiggy_instamart",
        "name": "Swiggy Instamart",
        "domain": "swiggy.com",
        "color": "#f97316",
        "category": "Quick Commerce",
        "supported_categories": [
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
            "personal_care",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "bigbasket",
        "name": "BigBasket",
        "domain": "bigbasket.com",
        "color": "#65a30d",
        "category": "Quick Commerce",
        "supported_categories": [
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
            "personal_care",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "croma",
        "name": "Croma",
        "domain": "croma.com",
        "color": "#00b5a4",
        "category": "Electronics",
        "supported_categories": [
            "electronics_storage",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "reliance_digital",
        "name": "Reliance Digital",
        "domain": "reliancedigital.in",
        "color": "#e42529",
        "category": "Electronics",
        "supported_categories": [
            "electronics_storage",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "vijay_sales",
        "name": "Vijay Sales",
        "domain": "vijaysales.com",
        "color": "#c62828",
        "category": "Electronics",
        "supported_categories": [
            "electronics_storage",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "tata_cliq",
        "name": "Tata CLiQ",
        "domain": "tatacliq.com",
        "color": "#da1c5c",
        "category": "Electronics",
        "supported_categories": [
            "electronics_storage",
            "electronics_audio",
            "apparel_top",
            "apparel_bottom",
            "footwear",
            "personal_care",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "jiomart",
        "name": "JioMart",
        "domain": "jiomart.com",
        "color": "#0078ad",
        "category": "Marketplace",
        "supported_categories": [
            "apparel_top",
            "apparel_bottom",
            "footwear",
            "groceries_staples",
            "groceries_liquid",
            "groceries_beverage",
            "personal_care",
            "electronics_storage",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "meesho",
        "name": "Meesho",
        "domain": "meesho.com",
        "color": "#9f2089",
        "category": "Marketplace",
        "supported_categories": [
            "apparel_top",
            "apparel_bottom",
            "footwear",
            "personal_care",
            "groceries_staples",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "snapdeal",
        "name": "Snapdeal",
        "domain": "snapdeal.com",
        "color": "#e40046",
        "category": "Marketplace",
        "supported_categories": [
            "apparel_top",
            "apparel_bottom",
            "footwear",
            "electronics_audio",
            "general",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "myntra",
        "name": "Myntra",
        "domain": "myntra.com",
        "color": "#ff3f6c",
        "category": "Fashion & Beauty",
        "supported_categories": [
            "apparel_top",
            "apparel_bottom",
            "footwear",
            "personal_care",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "ajio",
        "name": "Ajio",
        "domain": "ajio.com",
        "color": "#334155",
        "category": "Fashion & Beauty",
        "supported_categories": [
            "apparel_top",
            "apparel_bottom",
            "footwear",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "nykaa",
        "name": "Nykaa",
        "domain": "nykaa.com",
        "color": "#fc2779",
        "category": "Fashion & Beauty",
        "supported_categories": [
            "personal_care",
            "apparel_top",
            "apparel_bottom",
            "footwear",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "purplle",
        "name": "Purplle",
        "domain": "purplle.com",
        "color": "#7c3aed",
        "category": "Fashion & Beauty",
        "supported_categories": [
            "personal_care",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
    {
        "id": "firstcry",
        "name": "FirstCry",
        "domain": "firstcry.com",
        "color": "#ff6b00",
        "category": "Fashion & Beauty",
        "supported_categories": [
            "apparel_top",
            "apparel_bottom",
            "footwear",
            "personal_care",
        ],
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
]
