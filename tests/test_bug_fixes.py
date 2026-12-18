"""Regression tests for all security, correctness, and UX fixes tracked in bugs.md."""

from __future__ import annotations

from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.config import DEFAULT_SITES
from app.connectors.serpapi_shopping import match_site
from app.connectors.url_metadata import validate_public_http_url
from app.engine.location import resolve_location
from app.main import create_app
from app.models import (
    ComparisonFilters,
    ComparisonResponse,
    CustomOfferCreate,
    CustomSiteCreate,
    DealerOffer,
    DeliveryLocation,
    MarketplaceInfo,
    ProductComparison,
    ProductQuery,
    ScoredOffer,
    ScoringWeights,
)
from app.service import comparison_to_csv

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_ssrf_validator_rejects_local_and_private_targets() -> None:
    for bad in (
        "http://127.0.0.1:8765/api/health",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/internal",
        "http://192.168.1.50/router",
        "http://[::1]:8080/",
        "javascript:alert(1)",
    ):
        ok, _ = validate_public_http_url(bad)
        assert ok is False, f"Expected SSRF validator to block {bad}"

    ok_pub, _ = validate_public_http_url("https://8.8.8.8/product")
    assert ok_pub is True


async def test_parse_url_endpoint_blocks_ssrf(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "ssrf_api.db")
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        resp = await client.post(
            "/api/offers/parse-url",
            json={"url": "http://127.0.0.1:8765/api/settings"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "invalid"
    finally:
        await client.close()


def test_custom_offer_and_site_reject_unsafe_urls() -> None:
    with pytest.raises(Exception):
        CustomOfferCreate(
            product_query="Test",
            product_title="Test Item",
            site_id="amazon_in",
            dealer_name="Seller",
            listed_price=100.0,
            product_url="javascript:alert(1)",
        )

    with pytest.raises(Exception):
        CustomSiteCreate(name="Bad Site", domain="javascript:alert(1)")

    valid_offer = CustomOfferCreate(
        product_query="Test",
        product_title="Test Item",
        site_id="amazon_in",
        dealer_name="Seller",
        listed_price=100.0,
        product_url="https://www.amazon.in/dp/B09TEST123",
    )
    assert valid_offer.product_url.startswith("https://")


def test_match_site_validates_hostname_not_substring() -> None:
    site_map = {s["id"]: MarketplaceInfo(**s) for s in DEFAULT_SITES}
    # Must NOT match amazon_in when domain only appears in path/query or spoofing subdomain suffix
    assert match_site("Random Shop", "https://evil.com/amazon.in/product", site_map) is None
    assert match_site("Random Shop", "https://amazon.in.evil.com/item", site_map) is None
    # Legitimate subdomain/root domain still matches
    matched = match_site("Online Store", "https://www.amazon.in/dp/B09TEST123", site_map)
    assert matched is not None and matched.id == "amazon_in"


def test_conflicting_city_and_pin_prefers_pin_region() -> None:
    # West Bengal PIN (700001) paired with Bengaluru city should resolve to Kolkata / West Bengal, not Karnataka
    loc = resolve_location(DeliveryLocation(city="Bengaluru", pincode="700001"))
    assert loc.pincode == "700001"
    assert loc.state == "West Bengal"
    assert loc.city == "Kolkata"


def test_csv_export_neutralizes_spreadsheet_formulas() -> None:
    offer = DealerOffer(
        id="off_1",
        product_key="rice_test",
        product_query="=CMD|'/C calc'!A0",
        product_title="+SUM(1,1) Rice",
        brand="-EvilBrand",
        site_id="amazon_in",
        site_name="Amazon.in",
        dealer_name="@AtSeller",
        listed_price=100.0,
        mrp=120.0,
    )
    scored = ScoredOffer(
        offer=offer,
        effective_unit_cost=100.0,
        effective_total_cost=100.0,
        savings_vs_mrp=20.0,
        savings_vs_max_offer=0.0,
        savings_pct_vs_mrp=16.7,
        bayesian_product_rating=4.2,
        bayesian_dealer_rating=4.2,
        dealer_trust_score=4.2,
        cost_score=100.0,
        product_review_score=84.0,
        review_trust_score=84.0,
        total_score=92.0,
        is_deliverable=True,
        delivery_status_label="Deliverable",
        filter_reason="+SUM(1,1)",
        rank=1,
    )
    comp = ComparisonResponse(
        comparison_id="cmp_1",
        created_at="2026-12-18T00:00:00Z",
        currency="INR",
        weights=ScoringWeights(),
        filters=ComparisonFilters(),
        selected_sites=["amazon_in"],
        products=[
            ProductComparison(
                query=ProductQuery(name="=CMD|'/C calc'!A0"),
                matched_catalog_name="Test",
                offers=[scored],
                best_overall=scored,
                total_offers=1,
                eligible_offers=1,
            )
        ],
    )
    csv_out = comparison_to_csv(comp)
    assert "'=CMD" in csv_out
    assert "'+SUM" in csv_out
    assert "'-EvilBrand" in csv_out
    assert "'@AtSeller" in csv_out
