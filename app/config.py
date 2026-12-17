"""Application configuration, default marketplaces, and scoring constants."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("COMPARISON_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.environ.get("COMPARISON_DB_PATH", DATA_DIR / "app.db"))

APP_NAME = "DealScope — Multi-Site & Dealer Comparison"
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
        "is_custom": False,
        "supports_demo": True,
        "supports_url_metadata": True,
        "supports_live_api": True,
    },
]
