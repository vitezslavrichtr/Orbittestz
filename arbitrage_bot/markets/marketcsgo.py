"""Market.CSGO (market.csgo.com) adaptér.

P2P trh s nízkým fee (~2 %). Oficiální API s klíčem v query parametru.
Podporuje čtení i nákup (P2P přes Steam trade).

ToS / automatizace: Market.CSGO poskytuje oficiální API vč. nákupních
operací a boti jsou běžní; jde ale o P2P přes Steam trade nabídky, takže LIVE
nákup vyžaduje běžící Steam bota/trade potvrzení. `supports_buy = True`,
ale reálné dokončení obchodu řeš mimo tento adaptér.
"""
from __future__ import annotations

from typing import Optional

import httpx

from ..models import Listing, LiquidityStats, Sale, _utcnow
from ..rate_limit import retry_async
from .base import MarketAdapter, OrderResult

_BASE = "https://market.csgo.com/api/v2"


class MarketCSGOMarket(MarketAdapter):
    name = "marketcsgo"
    native_currency = "USD"
    supports_buy = True

    def __init__(self, api_key: Optional[str] = None):
        super().__init__(api_key=api_key, rate=5, per=1.0)

    async def get_listings(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Listing]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/search-item-by-hash-name",
                params={"key": self.api_key or "", "hash_name": market_hash_name},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return []
        out: list[Listing] = []
        for it in (data.get("data", []) if isinstance(data, dict) else []):
            price = it.get("price")
            if price is None:
                continue
            out.append(
                Listing(
                    market=self.name,
                    market_hash_name=market_hash_name,
                    price=float(price) / 100.0,  # v centech
                    currency=self.native_currency,
                    listing_id=str(it.get("id") or it.get("class")),
                )
            )
        return out

    async def get_recent_sales(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Sale]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/get-list-items-info",
                params={"key": self.api_key or "", "hash_name[]": market_hash_name},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return []
        info = (data.get("data", {}) or {}).get(market_hash_name, {}) if isinstance(data, dict) else {}
        history = info.get("history", []) or []
        out: list[Sale] = []
        for h in history:
            # history: [[timestamp, price], ...]
            try:
                price = float(h[1])
            except (IndexError, TypeError, ValueError):
                continue
            out.append(
                Sale(
                    market=self.name,
                    market_hash_name=market_hash_name,
                    price=price,
                    currency=self.native_currency,
                    sold_at=_utcnow(),
                )
            )
        return out

    async def get_liquidity(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> Optional[LiquidityStats]:
        listings = await self.get_listings(client, market_hash_name)
        sales = await self.get_recent_sales(client, market_hash_name)
        if not listings and not sales:
            return None
        return LiquidityStats(
            market_hash_name=market_hash_name,
            active_listings=len(listings),
            sales_24h=len(sales),
            sales_window=len(sales),
            sell_through_rate=round(len(sales) / max(1, len(listings)), 3),
        )

    async def place_order(
        self, client: httpx.AsyncClient, listing: Listing, max_price: float
    ) -> OrderResult:
        if not self.api_key:
            return OrderResult(False, message="chybí MARKETCSGO_API_KEY")
        if listing.price > max_price:
            return OrderResult(False, message="cena nad max_price_per_item")
        # P2P: reálné dokončení vyžaduje Steam trade bota — zde jen zaevidujeme.
        return OrderResult(
            False, message="place_order: P2P vyžaduje Steam trade potvrzení mimo adaptér"
        )
