"""Base connector abstractions for marketplace search providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.models import DealerOffer, MarketplaceInfo, ProductQuery


@dataclass
class ProviderResult:
    matched_title: str = ""
    offers: list[DealerOffer] = field(default_factory=list)
    suggested_sites: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_name: str = ""


class MarketplaceProvider(ABC):
    """Abstract provider returning normalized dealer offers across selected marketplaces."""

    @abstractmethod
    async def search(
        self,
        query: ProductQuery,
        selected_sites: list[str],
        site_map: dict[str, MarketplaceInfo],
    ) -> ProviderResult:
        """Fetch matching dealer offers for a product query."""
