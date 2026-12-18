# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

ShopEasy compares products across Indian e-commerce and quick-commerce sites (Flipkart, Amazon.in, Zepto, Blinkit, Croma, etc.) and across individual dealers/sellers on each site, then ranks offers by landed cost vs. review/trust, with location-based deliverability and multi-product basket optimization.

## Commands

```bash
pip install -r requirements.txt
python3 -m app.main                      # serves http://127.0.0.1:8765 (APP_HOST / APP_PORT override)
PYTHONPATH=. pytest tests/ -v            # full suite
PYTHONPATH=. pytest tests/test_scorer.py::test_name -v   # single test
```

Async tests use the `anyio` pytest plugin (`pytestmark = pytest.mark.anyio` + an `anyio_backend` fixture returning `"asyncio"`), not pytest-asyncio. API tests build the app with `create_app(db_path=tmp_path / "x.db")` and drive it with aiohttp's `TestClient`; `create_app` also accepts injectable `httpx.AsyncClient`s (`google_http_client`, `llm_http_client`, `location_http_client`) for mocking outbound calls.

No linter/formatter is configured.

## Architecture

**Backend is aiohttp, not FastAPI/Flask.** `app/main.py:create_app()` defines every route as a closure and registers them at the bottom of the function; the frontend is served from `app/static/` at `/` and `/static/`. Request bodies are validated with Pydantic v2 models from `app/models.py` via `_parse_model`.

**Comparison pipeline** (`app/service.py:ComparisonService.compare`):
1. For each product query, run enabled providers concurrently — `ManualOfferProvider` (user-saved quotes in SQLite), `SerpApiShoppingProvider` (only if a SerpAPI key is set), `DemoCatalogProvider` (built-in synthetic catalog). Toggled by `filters.include_manual / include_live_api / include_demo`.
2. Merge offers, dedupe by `offer.id`. If nothing matched and demo-catalog confidence < 0.45, ask the LLM agent for a typo correction and retry the demo provider.
3. `engine/scorer.py:score_product_offers` filters, scores and ranks offers (landed cost, Bayesian-smoothed product/dealer ratings, dealer trust, location-adjusted deliverability from `engine/location.py`).
4. `generate_product_ai_decision` adds an LLM verdict (rule-based `_fallback_ai_decision` when no LLM is available).
5. `engine/optimizer.py:optimize_basket` builds whole-basket strategies (split cart, single site, cheapest, most trusted).
6. The full `ComparisonResponse` JSON is saved to comparison history.

`rescore` reloads a saved comparison and re-runs scoring/optimization with new weights/filters/location **without re-fetching offers** and always uses the rule-based AI decision — this is what the live weight sliders hit (`/api/rescore`).

**Connectors** (`app/connectors/`) implement `MarketplaceProvider.search(query, selected_sites, site_map) -> ProviderResult`. Add a new data source by implementing this interface and wiring it into `ComparisonService.compare`. `url_metadata.py` is separate: it parses JSON-LD/OpenGraph from a pasted product URL and reports anti-bot pages rather than bypassing them.

**Sites**: built-in marketplaces are `DEFAULT_SITES` in `app/config.py`; users can add custom sites, stored per user. `db.get_site_map(user_id)` merges both. Per-site delivery coverage lives in `engine/location.py`.

**Scoring constants** (Bayesian priors, `SCORING_PRESETS`) are in `app/config.py`.

**Persistence & auth** (`app/db.py`, `app/auth.py`): one SQLite file (`data/app.db`, overridable via `COMPARISON_DB_PATH` / `COMPARISON_DATA_DIR`). User-owned tables carry a `user_id` column defaulting to `'guest'`; schema changes go through `_ensure_column` migrations in `Database.__init__`. Google OAuth signs users in; sessions are HMAC-signed cookies (`AUTH_SECRET` or a generated secret stored in the DB). Guest data can be imported into an account via `/api/auth/import-guest`.

**Settings precedence**: secrets/config (`SERPAPI_KEY`, `GOOGLE_CLIENT_ID/SECRET`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `OLLAMA_URL`, `OLLAMA_MODEL`) are read from the DB settings table first (set via the in-app Settings modal / `/api/settings`), falling back to environment variables.

**LLM usage** (`app/assistant.py`, `app/agent_search.py`): `run_free_llm_completion` tries Gemini → Groq → local Ollama and returns `None` if all fail; every LLM feature (chat assistant, search query analysis, typo correction, AI decision) must keep working via its built-in rule-based fallback when it returns `None`.

**Frontend** is dependency-free vanilla ES modules: `app/static/app.js` holds app state and imports render functions from `app/static/components/*.js`; shared helpers (`apiFetch`, `formatMoney`, `escapeHtml`) are in `utils.js`. `tests/test_static.py` asserts every relative import in `app.js` resolves, so new modules must use `from "./..."` paths that exist under `static/`.
