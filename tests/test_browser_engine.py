"""Tests for the inner dynamic Chromium engine, DOM extractors, and live verify API."""

from __future__ import annotations

from pathlib import Path
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.config import DEFAULT_SITES
from app.connectors.browser_engine import (
    BrowserFetchResult,
    ChromiumEngine,
    extract_amazon_search_offers,
    extract_dmart_search_offers,
    extract_flipkart_search_offers,
    extract_live_product_page,
    extract_purplle_search_offers,
    extract_snapdeal_search_offers,
    is_blocked_html,
    is_waf_gated_domain,
)
from app.connectors.serpapi_shopping import parse_delivery_fee
from app.connectors.url_metadata import parse_product_url
from app.main import create_app
from app.models import MarketplaceInfo, ProductQuery

pytestmark = pytest.mark.anyio

SITE_MAP = {s["id"]: MarketplaceInfo(**s) for s in DEFAULT_SITES}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_antibot_detection_and_waf_domain_classification() -> None:
    assert is_waf_gated_domain("https://www.bigbasket.com/pd/123/")
    assert is_waf_gated_domain("https://www.zeptonow.com/pn/item/")
    assert not is_waf_gated_domain("https://www.dmart.in/product/tata-sampann-fine-besan")
    assert not is_waf_gated_domain("https://www.amazon.in/dp/B077X87TTS")

    assert is_blocked_html("<html><title>Access Denied</title><body>Access Denied</body></html>")
    assert is_blocked_html("<html><title>Just a moment...</title></html>", 200)
    assert is_blocked_html("<html><body>Normal</body></html>", 403)
    assert not is_blocked_html(
        "<html><title>Tata Sampann Besan</title><body><div>₹124</div></body></html>", 200
    )


def test_extract_amazon_search_offers_parses_price_mrp_reviews_and_shipping() -> None:
    html = """
    <html><body>
      <div id="glow-ingress-block">Delivering to Bengaluru 560043</div>
      <div data-component-type="s-search-result">
        <h2>Tata Sampann</h2>
        <h2>Besan, 1kg</h2>
        <a class="a-link-normal" href="/Tata-Sampann-Besan-1kg/dp/B077X87TTS/ref=sr_1_1?qid=1">View</a>
        <span class="a-price"><span class="a-offscreen">₹127</span></span>
        <span data-a-strike="true"><span class="a-offscreen">₹175</span></span>
        <span class="a-icon-alt">4.4 out of 5 stars</span>
        <span class="a-size-base s-underline-text">(31.4K)</span>
        <i class="a-icon-prime"></i>
        <div data-cy="delivery-recipe">FREE delivery Tomorrow 9 am - 12 pm on orders over ₹149</div>
        <div>Only 2 left in stock.</div>
      </div>
      <div data-component-type="s-search-result">
        <h2>Haldiram</h2>
        <h2>Besan Ladoo, 400g</h2>
        <a class="a-link-normal" href="/Haldiram-Besan-Ladoo/dp/B000000001">View</a>
        <span class="a-price"><span class="a-offscreen">₹210</span></span>
      </div>
    </body></html>
    """
    q = ProductQuery(name="Tata Sampann Besan", category_group="groceries_staples")
    offers = extract_amazon_search_offers(html, q, SITE_MAP["amazon_in"])
    assert len(offers) == 1
    o = offers[0]
    assert o.product_title == "Tata Sampann Besan, 1kg"
    assert o.listed_price == 127.0
    assert o.mrp == 175.0
    assert o.product_rating == 4.4
    assert o.product_review_count == 31400
    assert o.fulfillment_tier == "platform_assured"
    assert o.delivery_days == 1
    assert o.shipping_fee == 40.0  # order ₹127 is under ₹149 free-delivery threshold
    assert o.stock_count == 2
    assert o.price_source_label == "Live Store Page"
    assert o.product_url == "https://www.amazon.in/Tata-Sampann-Besan-1kg/dp/B077X87TTS"


def test_extract_flipkart_and_dmart_search_offers() -> None:
    fk_html = """
    <html><body>
      <div data-id="RIC123">
        <a href="/daawat-rozana-gold-basmati-rice-medium-grain/p/itm0c76b17cd186b?pid=RICG1&lid=LST1&marketplace=GROCERY">
          Daawat Rozana Gold Basmati Rice (Medium Grain)
        </a>
        <span>1 kg</span>
        <span>4.2</span><span>(1,229)</span>
        <span>₹71</span><span>₹120</span><span>40% off</span>
        <img src="//static-assets-web.flixcart.com/fa_123.png" />
      </div>
      <div data-id="NOISE1">
        <a href="/rice-water-facewash/p/itm999?pid=FW1">Rice Water Facewash</a>
        <span>₹199</span><span>₹249</span>
      </div>
    </body></html>
    """
    fk_q = ProductQuery(name="Daawat Rozana Gold Basmati Rice", category_group="groceries_staples")
    fk_offers = extract_flipkart_search_offers(fk_html, fk_q, SITE_MAP["flipkart"])
    assert len(fk_offers) == 1
    fo = fk_offers[0]
    assert fo.listed_price == 71.0
    assert fo.mrp == 120.0
    assert fo.product_rating == 4.2
    assert fo.product_review_count == 1229
    assert fo.fulfillment_badge == "F-Assured"
    assert fo.pack_weight_label == "1 kg"
    assert fo.product_url == "https://www.flipkart.com/daawat-rozana-gold-basmati-rice-medium-grain/p/itm0c76b17cd186b?pid=RICG1&marketplace=GROCERY"

    dm_html = """
    <html><body>
      <header>Mumbai Home Delivery Tomorrow</header>
      <div class="dm-card">
        <a href="/product/tata-sampann-fine-besan?selectedProd=719502">Tata Sampann Fine Besan : 1 kg</a>
        <div>MRP ₹ 175</div><div>DMart ₹ 124</div><div>ADD TO CART</div>
      </div>
      <div class="dm-card">
        <a href="/product/tata-sampann-moong-dal?selectedProd=149001">Tata Sampann Unpolished Moong Dal : 1 kg</a>
        <div>MRP ₹ 228</div><div>DMart ₹ 179</div><div>ADD TO CART</div>
      </div>
    </body></html>
    """
    dm_q = ProductQuery(name="Tata Sampann Besan", category_group="groceries_staples")
    dm_offers = extract_dmart_search_offers(dm_html, dm_q, SITE_MAP["dmart_ready"])
    assert len(dm_offers) == 1
    do = dm_offers[0]
    assert do.listed_price == 124.0
    assert do.mrp == 175.0
    assert do.in_stock is True
    assert do.pack_weight_label == "1 kg"
    assert do.pack_weight_grams == 1000.0
    assert do.product_url == "https://www.dmart.in/product/tata-sampann-fine-besan?selectedProd=719502"


def test_extract_live_product_page_detects_blinkit_out_of_stock_and_amazon_dom() -> None:
    blinkit_html = """
    <html><head>
      <script type="application/ld+json">
      {"@context":"https://schema.org","@type":"Product","name":"Tata Sampann Fine Besan (1 kg)",
       "offers":{"@type":"Offer","price":130,"availability":"https://schema.org/OutOfStock"}}
      </script>
    </head><body></body></html>
    """
    res = extract_live_product_page(blinkit_html, "https://blinkit.com/prn/tata/prid/12", SITE_MAP["blinkit"])
    assert res["status"] == "ok"
    assert res["listed_price"] == 130.0
    assert res["in_stock"] is False
    assert res["pack_weight_label"] == "1 kg"


class _FakeBrowserEngine(ChromiumEngine):
    """In-memory mock Chromium engine returning canned HTML safely offline."""

    def __init__(self, pages: dict[str, BrowserFetchResult]) -> None:
        super().__init__()
        self._pages = pages

    @property
    def available(self) -> bool:
        return True

    async def fetch_dom(
        self,
        url: str,
        wait_mode: str = "product",
        force_refresh: bool = False,
        allow_gated_domain: bool = False,
    ) -> BrowserFetchResult:
        for key, val in self._pages.items():
            if key in url:
                return val
        return BrowserFetchResult(url=url, status="error", error="Unmocked URL")


async def test_parse_url_uses_browser_engine_fallback_on_spa_shell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx
    import app.connectors.url_metadata as um
    import app.connectors.browser_engine as be

    fake_engine = _FakeBrowserEngine(
        {
            "dmart.in/product/tata-sampann-fine-besan": BrowserFetchResult(
                url="https://www.dmart.in/product/tata-sampann-fine-besan",
                status="ok",
                html="<html><body><h1>Tata Sampann Fine Besan 1 kg</h1><div>MRP ₹ 175</div><div>DMart ₹ 124</div><div>ADD TO CART</div></body></html>",
            )
        }
    )
    monkeypatch.setattr(be, "get_browser_engine", lambda: fake_engine)

    class _FakeResp:
        status_code = 200
        text = "<html><head><title></title></head><body><div id='root'></div></body></html>"

    class _FakeClient:
        def __init__(self, *_, **__):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def get(self, url, headers=None):
            return _FakeResp()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    res = await parse_product_url("https://www.dmart.in/product/tata-sampann-fine-besan", SITE_MAP)
    assert res["status"] == "ok"
    assert res["listed_price"] == 124.0
    assert res["mrp"] == 175.0
    assert res["site_id"] == "dmart_ready"


async def test_compare_and_verify_live_endpoint_with_fake_browser_engine(tmp_path: Path) -> None:
    pages = {
        "amazon.in/s?k=": BrowserFetchResult(
            url="https://www.amazon.in/s?k=Tata+Sampann+Besan",
            status="ok",
            html="""
            <html><body>
              <div data-component-type="s-search-result">
                <h2>Tata Sampann</h2><h2>Fine Besan 1 kg</h2>
                <a class="a-link-normal" href="/Tata-Sampann-Besan-1kg/dp/B077X87TTS">link</a>
                <span class="a-price"><span class="a-offscreen">₹127</span></span>
                <span data-a-strike="true"><span class="a-offscreen">₹175</span></span>
                <span class="a-icon-alt">4.5 out of 5 stars</span>
                <span class="a-size-base s-underline-text">(12.5K)</span>
                <div data-cy="delivery-recipe">FREE delivery Tomorrow</div>
              </div>
            </body></html>
            """,
        ),
        "amazon.in/Tata-Sampann-Besan-1kg/dp/B077X87TTS": BrowserFetchResult(
            url="https://www.amazon.in/Tata-Sampann-Besan-1kg/dp/B077X87TTS",
            status="ok",
            html="""
            <html><body>
              <h1 id="productTitle">Tata Sampann Fine Besan 1 kg</h1>
              <div id="corePriceDisplay_desktop_feature_div">
                <span class="a-price"><span class="a-offscreen">₹119</span></span>
              </div>
              <span class="basisPrice"><span class="a-offscreen">₹175</span></span>
              <a id="sellerProfileTriggerId">RK World Infocom Pvt Ltd</a>
            </body></html>
            """,
        ),
    }
    fake_engine = _FakeBrowserEngine(pages)
    app = create_app(db_path=tmp_path / "browser_test.db", browser_engine=fake_engine)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "Tata Sampann Besan", "category_group": "groceries_staples"}],
                "selected_sites": ["amazon_in", "bigbasket"],
                "filters": {"use_browser_engine": True, "include_demo": True},
            },
        )
        assert cmp_resp.status == 200
        cmp_data = await cmp_resp.json()
        assert "browser_engine" in cmp_data["data_sources_used"]
        amz_offers = [o for o in cmp_data["products"][0]["offers"] if o["offer"]["site_id"] == "amazon_in"]
        assert len(amz_offers) == 1
        assert amz_offers[0]["offer"]["listed_price"] == 127.0
        assert amz_offers[0]["offer"]["price_source_label"] == "Live Store Page"

        # Now click "Verify Live Price" on the Amazon deal detail
        ver_resp = await client.post(
            "/api/offers/verify-live",
            json={
                "comparison_id": cmp_data["comparison_id"],
                "product_index": 0,
                "offer_id": amz_offers[0]["offer"]["id"],
                "force_refresh": True,
            },
        )
        assert ver_resp.status == 200
        ver_data = await ver_resp.json()
        assert ver_data["status"] == "ok"
        updated_amz = [
            o for o in ver_data["comparison"]["products"][0]["offers"] if o["offer"]["site_id"] == "amazon_in"
        ]
        assert updated_amz[0]["offer"]["listed_price"] == 119.0
        assert updated_amz[0]["offer"]["dealer_name"] == "RK World Infocom Pvt Ltd"

        # Verify BigBasket (WAF-gated) returns honest 'blocked' without evasion
        bb_offers = [o for o in cmp_data["products"][0]["offers"] if o["offer"]["site_id"] == "bigbasket"]
        if bb_offers:
            bb_ver = await client.post(
                "/api/offers/verify-live",
                json={
                    "comparison_id": cmp_data["comparison_id"],
                    "product_index": 0,
                    "offer_id": bb_offers[0]["offer"]["id"],
                },
            )
            assert bb_ver.status == 200
            bb_json = await bb_ver.json()
            assert bb_json["status"] in ("blocked", "skipped")
    finally:
        await client.close()


async def test_extract_purplle_and_snapdeal_search_offers() -> None:
    purplle_html = """
    <html><body>
      <div class="product-card">
        <span>CHOOSE A FREE GIFT</span> |
        <a href="/product/minimalist-niacinamide-10-face-serum">
          CHOOSE A FREE GIFT Minimalist 10% Niacinamide Face...
        </a> |
        <span>Minimalist 10% Niacinamide Face Serum 30 ml</span> |
        <span>₹549</span> | <span>₹599</span> | <span>8% off</span> | <span>4.5 | (1,240)</span>
      </div>
      <div class="product-card">
        <a href="/product/minimalist-niacinamide-mini" title="Minimalist Niacinamide 10% Serum Mini 10 ml">
          Minimalist Niacinamide 10% Serum Mini 10 ml
        </a>
        <span>₹237</span><span>₹249</span><span>4.4 | (320)</span>
      </div>
    </body></html>
    """
    p_query = ProductQuery(name="Minimalist Niacinamide Serum", category_group="beauty_health")
    p_offers = extract_purplle_search_offers(purplle_html, p_query, SITE_MAP["purplle"])
    assert len(p_offers) == 2
    by_price = {o.listed_price: o for o in p_offers}
    assert by_price[549.0].mrp == 599.0
    assert by_price[549.0].shipping_fee == 0.0
    assert by_price[549.0].shipping_fee_verified is True
    assert by_price[237.0].shipping_fee == 40.0
    assert by_price[237.0].shipping_fee_verified is True
    assert by_price[549.0].product_url == "https://www.purplle.com/product/minimalist-niacinamide-10-face-serum"

    snapdeal_html = """
    <html><body>
      <div class="product-tuple-listing">
        <a href="https://www.snapdeal.com/product/milton-thermosteel-bottle/654321#bcrumb" title="Milton Thermosteel Flask 1L">
          Milton Thermosteel Flask 1L
        </a>
        <span>Rs. 999</span><span>Rs. 749</span><span>25% Off</span><span>(412)</span>
      </div>
    </body></html>
    """
    s_query = ProductQuery(name="Milton Thermosteel Flask", category_group="home_kitchen")
    s_offers = extract_snapdeal_search_offers(snapdeal_html, s_query, SITE_MAP["snapdeal"])
    assert len(s_offers) == 1
    assert s_offers[0].listed_price == 749.0
    assert s_offers[0].mrp == 999.0
    assert s_offers[0].shipping_fee_verified is False
    assert s_offers[0].product_url == "https://www.snapdeal.com/product/milton-thermosteel-bottle/654321"


async def test_extract_live_product_delivery_fees_and_blinkit_mrp() -> None:
    blinkit_html = """
    <html><head>
      <script type="application/ld+json">
        {"@type": "Product", "name": "Fortune Chakki Fresh Atta 5 kg", "brand": {"name": "Fortune"},
         "offers": {"@type": "Offer", "price": "227", "availability": "https://schema.org/InStock"}}
      </script>
    </head><body>
      <h1>Fortune Chakki Fresh Atta 5 kg</h1>
      <div>₹227 MRP ₹253</div>
    </body></html>
    """
    bk = extract_live_product_page(blinkit_html, "https://blinkit.com/prn/fortune-chakki-fresh-atta/prid/1234", SITE_MAP["blinkit"])
    assert bk["status"] == "ok"
    assert bk["listed_price"] == 227.0
    assert bk["mrp"] == 253.0
    assert bk["shipping_fee"] == 0.0
    assert bk["shipping_fee_verified"] is False
    assert "PIN" in bk["shipping_fee_note"]

    flipkart_html = """
    <html><head>
      <script type="application/ld+json">
        {"@type": "Product", "name": "Fortune Chakki Fresh Atta 5 kg",
         "offers": {"@type": "Offer", "price": "240",
                    "shippingDetails": {"@type": "OfferShippingDetails", "shippingRate": {"value": "45", "currency": "INR"}}}}
      </script>
    </head><body>
      <div class="Nx9bqj">₹240</div>
      <div class="yRaY8j">₹277</div>
    </body></html>
    """
    fk = extract_live_product_page(flipkart_html, "https://www.flipkart.com/fortune-atta/p/itm123", SITE_MAP["flipkart"])
    assert fk["status"] == "ok"
    assert fk["listed_price"] == 240.0
    assert fk["mrp"] == 277.0
    assert fk["shipping_fee"] == 45.0
    assert fk["shipping_fee_verified"] is True

    amazon_html = """
    <html><body>
      <h1 id="productTitle">Tata Sampann Fine Besan 1 kg</h1>
      <div id="corePriceDisplay_desktop_feature_div">
        <span class="a-price"><span class="a-offscreen">₹119</span></span>
      </div>
      <div id="mir-layout-DELIVERY_BLOCK">FREE delivery on orders over ₹499.</div>
    </body></html>
    """
    amz = extract_live_product_page(amazon_html, "https://www.amazon.in/dp/B07TESTBESAN", SITE_MAP["amazon_in"])
    assert amz["status"] == "ok"
    assert amz["listed_price"] == 119.0
    assert amz["shipping_fee"] == 40.0
    assert amz["shipping_fee_verified"] is True
    assert "₹499" in amz["shipping_fee_note"]

    dm_fee, dm_ver, dm_note = parse_delivery_fee("", "dmart_ready", listed_price=199.0)
    assert (dm_fee, dm_ver) == (49.0, False)
    assert "DMart" in dm_note

    bk_small_fee, bk_small_ver, _ = parse_delivery_fee("", "blinkit", listed_price=120.0)
    assert (bk_small_fee, bk_small_ver) == (25.0, False)


async def test_extract_live_product_specs_discounts_and_policies() -> None:
    fk_pdp_html = """
    <html><body><main>
      <h1>boAt Airdopes 141 Bluetooth Headset</h1>
      <div class="Nx9bqj">₹1,299</div>
      <div class="yRaY8j">₹4,490</div>
      <div>Bank offers | Best value for you | ₹80 off | Apply | Flipkart Axis | Credit Card • Cashback</div>
      <div>Delivery details | Free Delivery | Delivery in 2 days | Seller: ExcelsiorRetail | See other sellers | 4.5 | 1 year with Flipkart | 7 Days Replacement | Cash on Delivery</div>
      <div>Specifications | General | Brand | boAt | Headphone Type | True Wireless | Connectivity | Bluetooth | Play Time | 42 Hours | Ratings &amp; Reviews</div>
    </main></body></html>
    """
    fk_res = extract_live_product_page(fk_pdp_html, "https://www.flipkart.com/boat-airdopes-141/p/itm123", SITE_MAP["flipkart"])
    assert fk_res["status"] == "ok"
    assert fk_res["listed_price"] == 1299.0
    assert fk_res["bank_discount"] == 80.0
    assert "Flipkart Axis" in fk_res["bank_offer_text"]
    assert fk_res["dealer_name"] == "ExcelsiorRetail"
    assert fk_res["warranty_months"] == 12
    assert fk_res["return_days"] == 7
    assert fk_res["cod_available"] is True
    assert fk_res["delivery_days"] == 2
    assert "Brand: boAt" in fk_res["key_specs"]
    assert "Headphone Type: True Wireless" in fk_res["key_specs"]

    sd_pdp_html = """
    <html><body>
      <h1>Milton Thermosteel Flask 1000 ml</h1>
      <div>Rs. 749 | Rs. 999</div>
      <div>Highlights | Capacity (In ml): 1000 ml | Material: Stainless Steel | Key Features: Double Wall Vacuum | Warranty: 1 Year | Delivery in 6-10 days</div>
    </body></html>
    """
    sd_res = extract_live_product_page(sd_pdp_html, "https://www.snapdeal.com/product/milton-flask/123", SITE_MAP["snapdeal"])
    assert sd_res["status"] == "ok"
    assert sd_res["delivery_days"] == 8
    assert sd_res["warranty_months"] == 12
    assert any("Capacity (In ml): 1000 ml" in sp for sp in sd_res["key_specs"])

    vs_pdp_html = """
    <html><head>
      <script type="application/ld+json">
        {"@type": "Product", "name": "LG 32-inch Smart LED TV",
         "offers": {"@type": "Offer", "price": "24990", "highPrice": "31990"}}
      </script>
    </head><body>
      <h1>LG 32-inch Smart LED TV</h1>
      <div>Offers | Coupons | Flat Rs.1500 Instant Discount on ICICI Bank Credit Card</div>
      <div>Key Features | 32-inch HD Ready LED | : Crisp picture clarity | WebOS Smart Platform | Warranty | 1 Year Product Warranty</div>
      <div>Free Delivery</div>
    </body></html>
    """
    vs_res = extract_live_product_page(vs_pdp_html, "https://www.vijaysales.com/p/998877", SITE_MAP["vijay_sales"])
    assert vs_res["status"] == "ok"
    assert vs_res["bank_discount"] == 1500.0
    assert vs_res["shipping_fee"] == 0.0
    assert vs_res["shipping_fee_verified"] is True
    assert vs_res["warranty_months"] == 12
    assert any("32-inch HD Ready LED" in sp for sp in vs_res["key_specs"])

    amz_pdp_html = """
    <html><body>
      <h1 id="productTitle">Sony WH-CH520 Headphones</h1>
      <div id="corePriceDisplay_desktop_feature_div"><span class="a-price"><span class="a-offscreen">₹4,490</span></span></div>
      <div id="couponBadgeRegularVpc">Save ₹50 with coupon</div>
      <div id="mir-layout-DELIVERY_BLOCK">FREE delivery Tomorrow</div>
      <table id="productOverview_feature_div">
        <tr><td>Brand</td><td>Sony</td></tr>
        <tr><td>Form Factor</td><td>On Ear</td></tr>
      </table>
      <div>10 days replacement | 1 year manufacturer warranty | Pay on Delivery</div>
    </body></html>
    """
    amz_res = extract_live_product_page(amz_pdp_html, "https://www.amazon.in/dp/B09TESTSONY", SITE_MAP["amazon_in"])
    assert amz_res["status"] == "ok"
    assert amz_res["bank_discount"] == 50.0
    assert amz_res["delivery_days"] == 1
    assert amz_res["return_days"] == 10
    assert "Brand: Sony" in amz_res["key_specs"]


async def test_multi_store_compare_enriches_pdp_specs_and_browser_statuses(tmp_path: Path) -> None:
    pages = {
        "https://www.flipkart.com/search?q=boAt+Airdopes+141": BrowserFetchResult(
            url="https://www.flipkart.com/search?q=boAt+Airdopes+141",
            status="ok",
            html="""
            <html><body>
              <div data-id="AUD141">
                <a href="/boat-airdopes-141/p/itm141?pid=AUD141" title="boAt Airdopes 141 TWS Earbuds">boAt Airdopes 141 TWS Earbuds</a>
                <div class="Nx9bqj">₹1,399</div>
                <div class="yRaY8j">₹4,490</div>
                <div class="XQDdHH">4.2</div>
                <span class="Wphh3N">42,000 Ratings</span>
                <div>Free delivery</div>
              </div>
            </body></html>
            """,
        ),
        "https://www.flipkart.com/boat-airdopes-141/p/itm141": BrowserFetchResult(
            url="https://www.flipkart.com/boat-airdopes-141/p/itm141",
            status="ok",
            html="""
            <html><body><main>
              <h1>boAt Airdopes 141 TWS Earbuds</h1>
              <div class="Nx9bqj">₹1,249</div>
              <div class="yRaY8j">₹4,490</div>
              <div>Bank offers | ₹80 off | Apply | Flipkart Axis | Credit Card • Cashback</div>
              <div>Delivery details | Free Delivery | Delivery in 2 days | Seller: SuperComNet | 1 year with Flipkart | 7 Days Replacement | Cash on Delivery</div>
              <div>Specifications | General | Brand | boAt | Headphone Type | True Wireless | Battery Life | 42 Hours | Ratings &amp; Reviews</div>
            </main></body></html>
            """,
        ),
        "https://www.amazon.in/s?k=boAt+Airdopes+141": BrowserFetchResult(
            url="https://www.amazon.in/s?k=boAt+Airdopes+141",
            status="ok",
            html="""
            <html><body>
              <div data-component-type="s-search-result">
                <h2>boAt</h2>
                <h2>Airdopes 141 TWS Earbuds</h2>
                <a class="a-link-normal" href="/boAt-Airdopes-141/dp/B09TEST141">View</a>
                <span class="a-price"><span class="a-offscreen">₹1,299</span></span>
                <span data-a-strike="true"><span class="a-offscreen">₹4,490</span></span>
                <span class="a-icon-alt">4.1 out of 5 stars</span>
                <span class="a-size-base s-underline-text">(18.5K)</span>
                <i class="a-icon-prime"></i>
                <div data-cy="delivery-recipe">FREE delivery Tomorrow</div>
              </div>
            </body></html>
            """,
        ),
    }
    fake_engine = _FakeBrowserEngine(pages)
    app = create_app(db_path=tmp_path / "pdp_enrich.db", browser_engine=fake_engine)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "boAt Airdopes 141", "category_group": "electronics_audio"}],
                "selected_sites": ["flipkart", "amazon_in", "croma"],
                "filters": {"use_browser_engine": True, "include_demo": False},
            },
        )
        assert resp.status == 200
        data = await resp.json()
        prod = data["products"][0]
        fk_offer = next(s["offer"] for s in prod["offers"] if s["offer"]["site_id"] == "flipkart")
        assert fk_offer["listed_price"] == 1249.0
        assert fk_offer["bank_discount"] == 80.0
        assert fk_offer["dealer_name"] == "SuperComNet"
        assert fk_offer["warranty_months"] == 12
        assert "Brand: boAt" in fk_offer["key_specs"]
        assert "Battery Life: 42 Hours" in fk_offer["key_specs"]

        st_map = {st["site_id"]: st for st in prod["browser_store_statuses"]}
        assert st_map["flipkart"]["status"] == "live_pdp_verified"
        assert st_map["flipkart"]["specs_count"] >= 3
        assert st_map["amazon_in"]["status"] == "live_search"
        assert st_map["croma"]["status"] == "blocked"
    finally:
        await client.close()


async def test_out_of_stock_and_unavailability_signals_exclude_listings(tmp_path: Path) -> None:
    discontinued_html = """
    <html><head>
      <script type="application/ld+json">
        {"@type": "Product", "name": "LG Old TV",
         "offers": {"@type": "Offer", "price": "24990", "availability": "https://schema.org/Discontinued"}}
      </script>
    </head><body><h1>LG Old TV</h1></body></html>
    """
    vs = extract_live_product_page(discontinued_html, "https://www.vijaysales.com/p/1010", SITE_MAP["vijay_sales"])
    assert vs["status"] == "ok"
    assert vs["in_stock"] is False

    fk_notify_html = """
    <html><body><main>
      <h1>Minimalist 10% Niacinamide Face Serum</h1>
      <div class="Nx9bqj">₹569</div>
      <div>Temporarily Unavailable</div>
      <button type="button">Notify Me</button>
    </main></body></html>
    """
    fk = extract_live_product_page(fk_notify_html, "https://www.flipkart.com/minimalist-serum/p/itm99", SITE_MAP["flipkart"])
    assert fk["status"] == "ok"
    assert fk["in_stock"] is False

    # Compare must exclude both the verified OOS Flipkart offer and stale demo estimate for Flipkart
    pages = {
        "https://www.flipkart.com/search?q=boAt+Airdopes+141": BrowserFetchResult(
            url="https://www.flipkart.com/search?q=boAt+Airdopes+141",
            status="ok",
            html="""
            <html><body>
              <div data-id="AUD99">
                <a href="/boat-airdopes-141/p/itm99" title="boAt Airdopes 141">boAt Airdopes 141</a>
                <div class="Nx9bqj">₹1,299</div>
              </div>
            </body></html>
            """,
        ),
        "https://www.flipkart.com/boat-airdopes-141/p/itm99": BrowserFetchResult(
            url="https://www.flipkart.com/boat-airdopes-141/p/itm99",
            status="ok",
            html="""
            <html><body><main>
              <h1>boAt Airdopes 141</h1>
              <div class="Nx9bqj">₹1,299</div>
              <div>Currently out of stock</div>
              <button type="button">Notify Me</button>
            </main></body></html>
            """,
        ),
        "https://www.amazon.in/s?k=boAt+Airdopes+141": BrowserFetchResult(
            url="https://www.amazon.in/s?k=boAt+Airdopes+141",
            status="ok",
            html="""
            <html><body>
              <div data-component-type="s-search-result">
                <h2>boAt</h2>
                <h2>Airdopes 141 Earbuds</h2>
                <a class="a-link-normal" href="/boAt-Airdopes-141/dp/B09GOOD141">View</a>
                <span class="a-price"><span class="a-offscreen">₹1,349</span></span>
              </div>
            </body></html>
            """,
        ),
    }
    fake_engine = _FakeBrowserEngine(pages)
    app = create_app(db_path=tmp_path / "oos_exclude.db", browser_engine=fake_engine)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "boAt Airdopes 141", "category_group": "electronics_audio"}],
                "selected_sites": ["flipkart", "amazon_in"],
                "filters": {"in_stock_only": True, "use_browser_engine": True, "include_demo": True},
            },
        )
        assert resp.status == 200
        data = await resp.json()
        offers = data["products"][0]["offers"]
        assert all(s["offer"]["site_id"] != "flipkart" for s in offers)
        assert all(s["offer"]["in_stock"] is True for s in offers)
    finally:
        await client.close()


async def test_visual_designs_extracts_apparel_images_skipping_store_badges(tmp_path: Path) -> None:
    pages = {
        "https://www.amazon.in/s?k=Men+Cotton+Polo+T+Shirt": BrowserFetchResult(
            url="https://www.amazon.in/s?k=Men+Cotton+Polo+T+Shirt",
            status="ok",
            html="""
            <html><body>
              <div data-component-type="s-search-result">
                <h2>Louis Philippe</h2>
                <h2>Men Slim Fit Solid Cotton Polo T-Shirt || Blue</h2>
                <a class="a-link-normal" href="/Louis-Philippe-Polo/dp/B09POLO1">View</a>
                <img class="s-image" src="https://m.media-amazon.com/images/I/510YvuTPohL._AC_UL320_.jpg" />
                <span class="a-price"><span class="a-offscreen">₹1,199</span></span>
                <span data-a-strike="true"><span class="a-offscreen">₹1,999</span></span>
                <span class="a-icon-alt">4.3 out of 5 stars</span>
              </div>
            </body></html>
            """,
        ),
        "https://www.flipkart.com/search?q=Men+Cotton+Polo+T+Shirt": BrowserFetchResult(
            url="https://www.flipkart.com/search?q=Men+Cotton+Polo+T+Shirt",
            status="ok",
            html="""
            <html><body>
              <div data-id="TSH123">
                <img src="//static-assets-web.flixcart.com/fk-p-linchpin-web/fk-cp-zion/img/fa_9e47c1.png" />
                <img src="https://rukminim2.flixcart.com/image/612/612/xif0q/t-shirt/a/b/c/polo.jpg" />
                <a href="/mens-striped-cotton-polo/p/itmpolo1" title="U.S. Polo Assn. Men Striped Cotton Polo T-Shirt">U.S. Polo Assn. Men Striped Cotton Polo T-Shirt</a>
                <div class="Nx9bqj">₹999</div>
                <div class="yRaY8j">₹2,199</div>
                <div class="XQDdHH">4.4</div>
                <span class="Wphh3N">2,400 Ratings</span>
              </div>
            </body></html>
            """,
        ),
    }
    fake_engine = _FakeBrowserEngine(pages)
    app = create_app(db_path=tmp_path / "visual_designs.db", browser_engine=fake_engine)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        resp = await client.post(
            "/api/search/visual-designs",
            json={
                "query": {"name": "Men Cotton Polo T Shirt", "category_group": "apparel_top"},
                "selected_sites": ["amazon_in", "flipkart"],
            },
        )
        assert resp.status == 200
        data = await resp.json()
        by_site = {d["site_id"]: d for d in data["designs"]}
        assert by_site["amazon_in"]["image_url"] == "https://m.media-amazon.com/images/I/510YvuTPohL._AC_UL320_.jpg"
        assert "||" not in by_site["amazon_in"]["clean_query"]
        assert "Solid" in by_site["amazon_in"]["design_tags"]
        assert by_site["flipkart"]["image_url"] == "https://rukminim2.flixcart.com/image/612/612/xif0q/t-shirt/a/b/c/polo.jpg"
        assert "fa_" not in by_site["flipkart"]["image_url"]
        assert "Striped" in by_site["flipkart"]["design_tags"]
    finally:
        await client.close()


async def test_visual_designs_deduplicates_clones_and_interleaves_unique_styles(
    tmp_path: Path,
) -> None:
    pages = {
        "https://www.amazon.in/s?k=Women+Skirt": BrowserFetchResult(
            url="https://www.amazon.in/s?k=Women+Skirt",
            status="ok",
            html="""
            <html><body>
              <div data-component-type="s-search-result">
                <h2>OTABU</h2>
                <h2>Women Pleated Black Midi Skirt</h2>
                <a class="a-link-normal" href="/OTABU-Pleated-Skirt/dp/B09SKIRT01">View</a>
                <img class="s-image" src="https://m.media-amazon.com/images/I/61DUPSAME1._AC_UL320_.jpg" />
                <span class="a-price"><span class="a-offscreen">₹284</span></span>
                <span data-a-strike="true"><span class="a-offscreen">₹799</span></span>
                <span class="a-icon-alt">4.3 out of 5 stars</span>
              </div>
              <div data-component-type="s-search-result">
                <h2>Harpa</h2>
                <h2>Women Pleated Black Skirt Style Copy</h2>
                <a class="a-link-normal" href="/Harpa-Clone-Skirt/dp/B09SKIRT02">View</a>
                <img class="s-image" src="https://m.media-amazon.com/images/I/61DUPSAME1._SX679_.jpg" />
                <span class="a-price"><span class="a-offscreen">₹399</span></span>
                <span class="a-icon-alt">3.8 out of 5 stars</span>
              </div>
              <div data-component-type="s-search-result">
                <h2>StyleStone</h2>
                <h2>Women Floral Tiered Pink Skirt</h2>
                <a class="a-link-normal" href="/StyleStone-Floral-Skirt/dp/B09SKIRT03">View</a>
                <img class="s-image" src="https://m.media-amazon.com/images/I/71FLORAL99._AC_UL320_.jpg" />
                <span class="a-price"><span class="a-offscreen">₹649</span></span>
                <span class="a-icon-alt">4.4 out of 5 stars</span>
              </div>
            </body></html>
            """,
        ),
        "https://www.flipkart.com/search?q=Women+Skirt": BrowserFetchResult(
            url="https://www.flipkart.com/search?q=Women+Skirt",
            status="ok",
            html="""
            <html><body>
              <div data-id="SKT1">
                <img src="https://rukminim2.flixcart.com/image/612/612/xif0q/skirt/a/1/black-pleat.jpg" />
                <a href="/pleated-black-midi-skirt-women/p/itmsk1" title="Pleated Black Midi Skirt for Women">Pleated Black Midi Skirt for Women</a>
                <div class="Nx9bqj">₹211</div>
                <div class="XQDdHH">3.9</div>
              </div>
              <div data-id="SKT2">
                <img src="https://rukminim2.flixcart.com/image/612/612/xif0q/skirt/b/2/beige-aline.jpg" />
                <a href="/beige-a-line-skirt/p/itmsk2" title="SASSAFRAS Women A-Line Beige Skirt">SASSAFRAS Women A-Line Beige Skirt</a>
                <div class="Nx9bqj">₹899</div>
                <div class="XQDdHH">4.5</div>
              </div>
              <div data-id="SKT3">
                <img src="https://rukminim2.flixcart.com/image/612/612/xif0q/skirt/c/3/blue-denim.jpg" />
                <a href="/blue-denim-skirt/p/itmsk3" title="Tokyo Talkies Denim Blue Mini Skirt">Tokyo Talkies Denim Blue Mini Skirt</a>
                <div class="Nx9bqj">₹599</div>
                <div class="XQDdHH">4.2</div>
              </div>
            </body></html>
            """,
        ),
    }
    fake_engine = _FakeBrowserEngine(pages)
    app = create_app(db_path=tmp_path / "visual_unique.db", browser_engine=fake_engine)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        resp = await client.post(
            "/api/search/visual-designs",
            json={
                "query": {"name": "Women Skirt", "category_group": "apparel_bottom"},
                "selected_sites": ["amazon_in", "flipkart"],
            },
        )
        assert resp.status == 200
        data = await resp.json()
        titles = [d["title"] for d in data["designs"]]
        # Identical CDN image (_AC_UL320 vs _SX679) clone MUST be removed
        assert not any("Style Copy" in t for t in titles)
        # Swapped generic reordered black pleated clone MUST be removed
        pleated_black_hits = [t for t in titles if "pleated" in t.lower() and "black" in t.lower()]
        assert len(pleated_black_hits) == 1
        # All distinct unique styles/cuts remain present
        assert any("A-Line" in t for t in titles)
        assert any("Floral" in t for t in titles)
        assert any("Denim" in t for t in titles)
        assert data["total_unique"] == len(data["designs"]) == 4
    finally:
        await client.close()
