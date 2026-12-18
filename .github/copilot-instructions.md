# ShopEasy repository guide

## Commands

```bash
pip install -r requirements.txt
python3 -m app.main                      # serves http://127.0.0.1:8765; APP_HOST / APP_PORT override
PYTHONPATH=. pytest tests/ -v            # full test suite
PYTHONPATH=. pytest tests/test_scorer.py::test_name -v   # one test
```

There is no configured linter or formatter. Tests use pytest and AnyIO, not pytest-asyncio.

## Architecture

- The backend is aiohttp. `app/main.py:create_app()` builds the app, defines route handlers as closures, and registers them together near the end. The same app serves `app/static/` at `/` and `/static/`. Parse request payloads with the Pydantic v2 models in `app/models.py` through `_parse_model`.
- `app/service.py:ComparisonService.compare` orchestrates the comparison pipeline: it searches enabled manual, SerpAPI, Serper, and demo providers (plus the optional browser engine), merges/deduplicates offers, scores each product, generates its AI decision, optimizes the basket, and persists the response. The browser engine runs only when enabled and available.
- Providers in `app/connectors/` implement `MarketplaceProvider.search(query, selected_sites, site_map) -> ProviderResult`; normalize returned offers to the shared models. Wire new providers into the comparison orchestration. URL metadata parsing is separate and extracts public JSON-LD/OpenGraph data; report anti-bot gates rather than bypassing them.
- `app/engine/scorer.py` applies filters and ranks offers using landed cost, Bayesian-smoothed product/dealer ratings, seller trust, and deliverability. `app/engine/location.py` resolves locations and evaluates delivery. `app/engine/optimizer.py` builds basket strategies from the scored product comparisons.
- `/api/rescore` reloads the saved comparison and reruns scoring and basket optimization with new weights, filters, or location; it does not fetch offers again and uses the rule-based AI decision.
- `app/db.py` owns SQLite schema, persistence, and safe schema migrations. User data is scoped by `user_id` (guest data uses `'guest'`); add schema changes through `Database._ensure_column` in initialization. Built-in sites and scoring priors/presets are in `app/config.py`; custom sites are merged into the per-user site map by the database layer.
- Settings stored in the database take precedence over environment variables. LLM completion tries Gemini, Groq, OpenRouter, then local Ollama; LLM-dependent features must retain their built-in fallback when no provider succeeds.
- The frontend is dependency-free vanilla ES modules. `app/static/app.js` owns application state and imports UI components from `app/static/components/`; common helpers such as `apiFetch`, `formatMoney`, and `escapeHtml` are in `app/static/utils.js`.

## Repository-specific conventions

- API tests create an app with `create_app(db_path=tmp_path / "test.db")` and exercise it using aiohttp's `TestClient`/`TestServer`. `create_app` accepts injectable `httpx.AsyncClient`s for Google, LLM, location, and shopping calls. Async test modules use `pytestmark = pytest.mark.anyio` and an `anyio_backend` fixture returning `"asyncio"`.
- `tests/conftest.py` removes API-key environment variables and disables the browser engine for deterministic tests; tests needing external integrations should inject clients or explicitly configure their test.
- Frontend modules are served directly from disk. Keep relative imports resolvable; `tests/test_static.py` checks imports from `app.js` and component modules.
