"""CSFloat adaptér.

Nejnižší seller fee (~2 %) a výborná float/pattern data. Oficiální REST API
s klíčem v hlavičce `Authorization`.

ToS / automatizace: CSFloat oficiální API pro programový přístup nabízí a
market-listing endpointy jsou pro něj určené. Přesto si před LIVE nákupem
ověř aktuální Developer/API podmínky (rate limity, povolený objem) — API se
vyvíjí. Nákup přes API je podporovaný, proto `supports_buy = True`.
"""
from __future__ import annotations

from typing import Optional

import httpx

from ..models import Listing, LiquidityStats, Sale, _utcnow
from ..rate_limit import retry_async
from .base import MarketAdapter, OrderResult

_BASE = "https://csfloat.com/api/v1"


class CSFloatMarket(MarketAdapter):
    name = "csfloat"
    native_currency = "USD"
    supports_buy = True

    def __init__(self, api_key: Optional[str] = None):
        # CSFloat: konzervativně ~1 req/s.
        super().__init__(api_key=api_key, rate=1, per=1.0)

    def _headers(self) -> dict:
        return {"Authorization": self.api_key} if self.api_key else {}

    async def get_listings(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Listing]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/listings",
                params={"market_hash_name": market_hash_name, "sort_by": "lowest_price",
                        "limit": 50, "type": "buy_now"},
                headers=self._headers(),
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        data = await retry_async(_call)
        rows = data.get("data", data) if isinstance(data, dict) else data
        out: list[Listing] = []
        for row in rows or []:
            item = row.get("item", {})
            # CSFloat kotuje v centech.
            price = row.get("price", 0) / 100.0
            out.append(
                Listing(
                    market=self.name,
                    market_hash_name=item.get("market_hash_name", market_hash_name),
                    price=price,
                    currency=self.native_currency,
                    listing_id=str(row.get("id")),
                    float_value=item.get("float_value"),
                    inspect_link=item.get("inspect_link"),
                )
            )
        return out

    async def get_recent_sales(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Sale]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/history/{httpx.URL(market_hash_name)}/sales",
                headers=self._headers(),
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return []
        out: list[Sale] = []
        for row in (data or []):
            out.append(
                Sale(
                    market=self.name,
                    market_hash_name=market_hash_name,
                    price=row.get("price", 0) / 100.0,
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
            return OrderResult(False, message="chybí CSFLOAT_API_KEY")
        if listing.price > max_price:
            return OrderResult(False, message="cena nad max_price_per_item")
        await self.limiter.acquire()
        try:
            r = await client.post(
                f"{_BASE}/listings/{listing.listing_id}/buy",
                headers=self._headers(),
                timeout=20,
            )
            r.raise_for_status()
            return OrderResult(True, order_id=str(listing.listing_id), message="ok")
        except Exception as exc:  # noqa: BLE001
            return OrderResult(False, message=str(exc))
