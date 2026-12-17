# DealScope — Multi-Site & Multi-Dealer Product Comparison

Web application for comparing one or multiple products across e-commerce websites (`Flipkart`, `Amazon.in`, `Croma`, `Reliance Digital`, `Tata CLiQ`, `Vijay Sales`, `JioMart`, `Meesho`, plus custom stores) and across individual dealers/sellers within each website—incorporating **location-based deliverability**, **Bayesian-adjusted product & dealer ratings**, **landed cost**, and **multi-product basket optimization**.

## Features

- **Location & Deliverability Check**: Enter a PIN code or city (e.g., `560001`, `400001`, `700001`, `302001`, `793001`) to verify whether each website and dealer delivers to your area, adjust estimated delivery times, factor in remote shipping surcharges, and exclude non-serviceable dealers.
- **Multi-Product Shopping Queue**: Add single or multiple products with variants, quantities, and optional max budgets, or load sample baskets.
- **Site & Dealer-Level Granularity**: Compare both website-level summaries and every individual seller/dealer listed on each site (official brand stores, platform-assured sellers, and third-party sellers).
- **Transparent Scoring Engine**:
  - **Landed Cost**: Listed price + shipping/remote surcharge − optional instant bank/card discounts.
  - **Bayesian Review Smoothing**: Prevents 1–2 review 5.0★ listings from beating proven thousands-of-reviews ratings.
  - **Dealer Trust & Policy Score**: Combines seller rating, fulfillment tier (`Brand Official`, `Platform Assured`, `Verified Seller`, `3P Seller`), return window, warranty, and delivery speed.
  - **Live Weight Controls**: Switch between `Balanced (50/50)`, `Lowest Cost (80/20)`, `Best Reviews (20/80)`, or slide custom weights with instant rescoring.
- **Multi-Product Basket Optimizer**: Compares **Optimal Split-Cart**, **Best Single-Site Consolidated**, **Lowest Total Cost**, and **Highest Reviews & Trust** strategies.
- **Side-by-Side Pin & Compare**: Pin 2–4 dealers (even on the same site) to inspect every metric column-by-column.
- **Custom Dealer Quotes & URL Metadata**: Paste a product URL to extract public `JSON-LD` / OpenGraph metadata (reporting anti-bot/CAPTCHA gates honestly without bypassing them) or add/save custom dealer offers in SQLite.
- **Export & Persistence**: Save shopping lists, review recent comparison history, and export reports to CSV or JSON.

## Setup & Running Locally

```bash
# Optional: install dependencies if not already present
pip install -r requirements.txt

# Start the web server (default: http://127.0.0.1:8765)
python3 -m app.main
```

Then open [http://127.0.0.1:8765](http://127.0.0.1:8765) in your browser.

### Optional Live Shopping API Configuration
To augment the preloaded demo catalog and manual quotes with live Google Shopping results, configure a `SERPAPI_KEY` either in the **Settings** modal inside the app or via environment variable:

```bash
export SERPAPI_KEY="your_key_here"
python3 -m app.main
```

## Running Tests

```bash
PYTHONPATH=. pytest tests/ -v
```
