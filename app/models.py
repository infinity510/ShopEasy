"""Pydantic data models for product queries, dealer offers, scoring, and optimization."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator
from urllib.parse import urlparse

SourceMode = Literal["demo", "live_api", "url_metadata", "manual"]
FulfillmentTier = Literal["brand_official", "platform_assured", "verified_seller", "third_party"]


class MarketplaceInfo(BaseModel):
    id: str
    name: str
    domain: str
    color: str = "#64748b"
    category: str = "Marketplace"
    supported_categories: list[str] = Field(default_factory=list)
    is_custom: bool = False
    supports_demo: bool = True
    supports_url_metadata: bool = True
    supports_live_api: bool = False
    is_deliverable: bool = True
    delivery_note: str = ""
    is_category_compatible: bool = True
    category_note: str = ""


class DeliveryLocation(BaseModel):
    city: str = ""
    pincode: str = ""


class ProductQuery(BaseModel):
    id: Optional[str] = None
    name: str = Field(..., min_length=1, max_length=200)
    variant: str = ""
    quantity: int = Field(default=1, ge=1, le=50)
    max_budget: Optional[float] = Field(default=None, ge=0)
    url: str = ""
    category_group: Optional[str] = None
    resolved_intent: str = ""
    preferences: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Product name cannot be empty")
        return cleaned


class DealerOffer(BaseModel):
    id: str
    product_key: str
    product_title: str
    brand: str = ""
    site_id: str
    site_name: str
    dealer_name: str
    fulfillment_tier: FulfillmentTier = "verified_seller"
    fulfillment_badge: str = "Verified Seller"
    mrp: float = Field(..., gt=0)
    listed_price: float = Field(..., gt=0)
    shipping_fee: float = Field(default=0.0, ge=0)
    shipping_fee_verified: bool = True
    shipping_fee_note: str = ""
    bank_discount: float = Field(default=0.0, ge=0)
    bank_offer_text: str = ""
    currency: str = "INR"
    product_rating: float = Field(default=0.0, ge=0, le=5)
    product_review_count: int = Field(default=0, ge=0)
    dealer_rating: float = Field(default=0.0, ge=0, le=5)
    dealer_review_count: int = Field(default=0, ge=0)
    delivery_days: int = Field(default=4, ge=0, le=60)
    return_days: int = Field(default=7, ge=0, le=90)
    warranty_months: int = Field(default=12, ge=0, le=120)
    in_stock: bool = True
    stock_count: Optional[int] = Field(default=None, ge=0)
    cod_available: bool = True
    product_url: str = ""
    is_direct_product_url: bool = False
    image_url: str = ""
    design_style: str = ""
    source_mode: SourceMode = "demo"
    price_source_label: str = ""
    notes: str = ""
    serviceable_zones: list[str] = Field(default_factory=lambda: ["metro", "tier2", "tier3_remote"])
    serviceable_regions: list[str] = Field(default_factory=list)
    serviceable_pincodes: list[str] = Field(default_factory=list)
    excluded_pincodes: list[str] = Field(default_factory=list)
    available_sizes: list[str] = Field(default_factory=list)
    fit_type: str = ""
    fabric_type: str = ""
    color_options: list[str] = Field(default_factory=list)
    pack_weight_label: str = ""
    pack_weight_grams: float = 0.0
    unit_measure_type: str = ""
    is_organic: bool = False
    key_specs: list[str] = Field(default_factory=list)


class ScoringWeights(BaseModel):
    cost_weight: float = Field(default=0.50, ge=0.0, le=1.0)
    review_weight: float = Field(default=0.50, ge=0.0, le=1.0)
    product_vs_dealer_split: float = Field(default=0.60, ge=0.0, le=1.0)
    apply_bank_discount: bool = True
    waive_small_order_fee: bool = False

    def normalized_pair(self) -> tuple[float, float]:
        total = self.cost_weight + self.review_weight
        if total <= 0:
            return 0.5, 0.5
        return self.cost_weight / total, self.review_weight / total


class ComparisonFilters(BaseModel):
    in_stock_only: bool = True
    deliverable_only: bool = True
    cod_only: bool = False
    min_product_rating: float = Field(default=0.0, ge=0.0, le=5.0)
    max_product_rating: float = Field(default=5.0, ge=0.0, le=5.0)
    min_dealer_rating: float = Field(default=0.0, ge=0.0, le=5.0)
    min_product_reviews: int = Field(default=0, ge=0)
    min_price: Optional[float] = Field(default=None, ge=0.0)
    max_price: Optional[float] = Field(default=None, ge=0.0)
    selected_brands: list[str] = Field(default_factory=list)
    fulfillment_tiers: list[FulfillmentTier] = Field(default_factory=list)
    assured_only: bool = False
    max_delivery_days: Optional[int] = Field(default=None, ge=0, le=60)
    include_demo: bool = True
    include_live_api: bool = True
    include_manual: bool = True
    use_browser_engine: bool = True


class ScoredOffer(BaseModel):
    offer: DealerOffer
    effective_unit_cost: float
    effective_total_cost: float
    savings_vs_mrp: float
    savings_pct_vs_mrp: float
    savings_vs_max_offer: float
    bayesian_product_rating: float
    bayesian_dealer_rating: float
    cost_score: float
    product_review_score: float
    dealer_trust_score: float
    review_trust_score: float
    total_score: float
    rank: int
    badges: list[str] = Field(default_factory=list)
    why_reasons: list[str] = Field(default_factory=list)
    filtered_out: bool = False
    filter_reason: str = ""
    is_deliverable: bool = True
    delivery_status_label: str = ""
    location_adjusted_delivery_days: int = 0
    location_shipping_surcharge: float = 0.0
    cod_available_at_location: bool = True
    preference_matches: list[str] = Field(default_factory=list)
    unit_price_label: str = ""
    stock_alert: str = ""


class SiteSummary(BaseModel):
    site_id: str
    site_name: str
    offer_count: int
    in_stock_count: int
    deliverable_count: int = 0
    min_effective_cost: Optional[float] = None
    max_effective_cost: Optional[float] = None
    best_offer_id: Optional[str] = None
    best_dealer_name: Optional[str] = None
    best_total_score: Optional[float] = None
    avg_product_rating: Optional[float] = None
    avg_dealer_rating: Optional[float] = None
    fastest_delivery_days: Optional[int] = None
    is_best_site: bool = False


class DirectStoreLink(BaseModel):
    site_id: str
    site_name: str
    url: str


class BrowserStoreStatus(BaseModel):
    site_id: str
    site_name: str
    status: Literal[
        "live_pdp_verified",
        "live_search",
        "live_feed",
        "blocked",
        "fallback",
        "skipped",
    ]
    offers_found: int = 0
    specs_count: int = 0
    has_discount_info: bool = False
    has_verified_shipping: bool = False
    note: str = ""
    url: str = ""


class IntentChoice(BaseModel):
    label: str
    query: str
    category_group: str = "general"


class ProductComparison(BaseModel):
    query: ProductQuery
    matched_catalog_name: str
    total_offers: int
    eligible_offers: int
    best_overall: Optional[ScoredOffer] = None
    lowest_cost: Optional[ScoredOffer] = None
    highest_trusted: Optional[ScoredOffer] = None
    site_summaries: list[SiteSummary] = Field(default_factory=list)
    offers: list[ScoredOffer] = Field(default_factory=list)
    available_brands: list[str] = Field(default_factory=list)
    price_range: dict[str, float] = Field(default_factory=dict)
    suggested_sites: list[str] = Field(default_factory=list)
    direct_store_links: list[DirectStoreLink] = Field(default_factory=list)
    browser_store_statuses: list[BrowserStoreStatus] = Field(default_factory=list)
    intent_choices: list[IntentChoice] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    ai_decision: Optional["AIDecision"] = None


class AIDecision(BaseModel):
    headline: str
    reasoning: str
    backup_tip: str = ""
    chosen_offer_id: str = ""
    provider: str = "agent_rules"


class BasketPlanItem(BaseModel):
    product_name: str
    quantity: int
    scored_offer: ScoredOffer


class BasketStrategy(BaseModel):
    strategy_name: str
    strategy_type: Literal["split_optimal", "single_site", "lowest_cost", "highest_trust"]
    total_cost: float
    total_mrp: float
    total_savings_vs_mrp: float
    avg_score: float
    avg_product_rating: float
    avg_dealer_rating: float
    site_breakdown: dict[str, int] = Field(default_factory=dict)
    items: list[BasketPlanItem] = Field(default_factory=list)
    missing_products: list[str] = Field(default_factory=list)
    summary_note: str = ""


class ComparisonResponse(BaseModel):
    comparison_id: str
    created_at: str
    currency: str = "INR"
    location: DeliveryLocation = Field(default_factory=DeliveryLocation)
    resolved_location_label: str = ""
    weights: ScoringWeights
    filters: ComparisonFilters
    selected_sites: list[str]
    products: list[ProductComparison]
    basket_strategies: list[BasketStrategy] = Field(default_factory=list)
    data_sources_used: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SearchAnalyzeRequest(BaseModel):
    products: list[ProductQuery] = Field(..., min_length=1, max_length=25)
    location: DeliveryLocation = Field(default_factory=DeliveryLocation)


class CompareRequest(BaseModel):
    products: list[ProductQuery] = Field(..., min_length=1, max_length=25)
    selected_sites: list[str] = Field(..., min_length=1)
    location: DeliveryLocation = Field(default_factory=DeliveryLocation)
    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    filters: ComparisonFilters = Field(default_factory=ComparisonFilters)


class RescoreRequest(BaseModel):
    comparison_id: str
    location: Optional[DeliveryLocation] = None
    weights: ScoringWeights
    filters: ComparisonFilters


class CustomOfferCreate(BaseModel):
    product_query: str = Field(..., min_length=1, max_length=200)
    product_title: str = Field(..., min_length=1, max_length=250)
    brand: str = ""
    site_id: str = Field(..., min_length=1)
    dealer_name: str = Field(..., min_length=1, max_length=120)
    fulfillment_tier: FulfillmentTier = "verified_seller"
    fulfillment_badge: str = "Custom Verified"
    mrp: Optional[float] = Field(default=None, gt=0)
    listed_price: float = Field(..., gt=0)
    shipping_fee: float = Field(default=0.0, ge=0)
    shipping_fee_verified: bool = True
    shipping_fee_note: str = ""
    bank_discount: float = Field(default=0.0, ge=0)
    bank_offer_text: str = ""
    product_rating: float = Field(default=4.2, ge=0, le=5)
    product_review_count: int = Field(default=10, ge=0)
    dealer_rating: float = Field(default=4.3, ge=0, le=5)
    dealer_review_count: int = Field(default=25, ge=0)
    delivery_days: int = Field(default=3, ge=0, le=60)
    return_days: int = Field(default=7, ge=0, le=90)
    warranty_months: int = Field(default=12, ge=0, le=120)
    in_stock: bool = True
    stock_count: Optional[int] = Field(default=None, ge=0)
    cod_available: bool = True
    product_url: str = ""
    notes: str = ""
    serviceable_zones: list[str] = Field(default_factory=lambda: ["metro", "tier2", "tier3_remote"])
    serviceable_pincodes: list[str] = Field(default_factory=list)

    @field_validator("product_url")
    @classmethod
    def validate_product_url(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not cleaned:
            return ""
        parsed = urlparse(cleaned)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            raise ValueError("product_url must be a valid http or https URL")
        return cleaned


class CustomSiteCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    domain: str = Field(..., min_length=3, max_length=120)
    color: str = "#6366f1"

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, v: str) -> str:
        cleaned = (v or "").strip().lower()
        if "://" in cleaned:
            cleaned = (urlparse(cleaned).hostname or "").strip().lower()
        cleaned = cleaned.removeprefix("www.")
        if not cleaned or any(ch.isspace() for ch in cleaned) or "@" in cleaned or ":" in cleaned or "." not in cleaned:
            raise ValueError("domain must be a valid hostname (e.g. store.in)")
        return cleaned


class SavedListCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    products: list[ProductQuery] = Field(..., min_length=1)
    selected_sites: list[str] = Field(..., min_length=1)
    location: DeliveryLocation = Field(default_factory=DeliveryLocation)
    weights: ScoringWeights = Field(default_factory=ScoringWeights)


class SettingsUpdate(BaseModel):
    currency: Optional[str] = None
    serpapi_key: Optional[str] = None
    clear_serpapi_key: bool = False
    serper_key: Optional[str] = None
    clear_serper_key: bool = False
    google_client_id: Optional[str] = None
    google_client_secret: Optional[str] = None
    clear_google_oauth: bool = False
    gemini_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    openrouter_api_key: Optional[str] = None
    ollama_model: Optional[str] = None
    clear_llm_keys: bool = False


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1500)
    comparison_id: Optional[str] = None
    history: list[ChatMessage] = Field(default_factory=list)


class UserProfile(BaseModel):
    id: str
    email: str = ""
    name: str = "Guest"
    picture_url: str = ""
    is_authenticated: bool = False


class GoogleIdTokenRequest(BaseModel):
    credential: str = Field(..., min_length=20)


class UserPreferencesUpdate(BaseModel):
    location: Optional[DeliveryLocation] = None
    default_sites: Optional[list[str]] = None
    priority_preset: Optional[Literal["balanced", "budget", "trust"]] = None
    apply_bank_discount: Optional[bool] = None
    currency: Optional[str] = None


class ParseUrlRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2000)


class VerifyLiveOfferRequest(BaseModel):
    comparison_id: str = Field(..., min_length=1)
    product_index: int = Field(default=0, ge=0)
    offer_id: str = Field(..., min_length=1)
    force_refresh: bool = True


class VisualDesignOption(BaseModel):
    id: str
    title: str
    clean_query: str = ""
    brand: str = ""
    site_id: str
    site_name: str
    price: float
    mrp: float
    image_url: str = ""
    product_url: str = ""
    design_tags: list[str] = Field(default_factory=list)
    fit_type: str = ""
    fabric_type: str = ""
    color: str = ""
    rating: float = 0.0
    reviews: int = 0
    source_label: str = ""


class VisualDesignSearchRequest(BaseModel):
    query: ProductQuery
    selected_sites: list[str] = Field(default_factory=list)
    location: DeliveryLocation = Field(default_factory=DeliveryLocation)
    limit: int = Field(default=60, ge=3, le=120)
