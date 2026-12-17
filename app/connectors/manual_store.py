"""Connector retrieving user-entered / custom dealer offers persisted in SQLite."""

from __future__ import annotations

from app.connectors.base import MarketplaceProvider, ProviderResult
from app.db import Database
from app.engine.matcher import match_score
from app.models import DealerOffer, MarketplaceInfo, ProductQuery


class ManualOfferProvider(MarketplaceProvider):
    """Matches user-saved dealer quotes against requested products and selected sites."""

    def __init__(self, db: Database, user_id: str = "guest") -> None:
        self.db = db
        self.user_id = user_id

    async def search(
        self,
        query: ProductQuery,
        selected_sites: list[str],
        site_map: dict[str, MarketplaceInfo],
    ) -> ProviderResult:
        selected_set = set(selected_sites)
        matched_offers: list[DealerOffer] = []

        for pattern, offer in self.db.list_custom_offers(user_id=self.user_id):
            if offer.site_id not in selected_set:
                continue
            score = match_score(query.name, offer.product_title, aliases=[pattern])
            if score >= 0.55:
                site_info = site_map.get(offer.site_id)
                if site_info and offer.site_name != site_info.name:
                    offer = offer.model_copy(update={"site_name": site_info.name})
                matched_offers.append(offer)

        return ProviderResult(
            matched_title=query.name,
            offers=matched_offers,
            warnings=[],
            source_name="manual",
        )
