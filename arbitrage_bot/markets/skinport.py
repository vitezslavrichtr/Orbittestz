"""Skinport adaptér (čtení).

EU regulovaný trh, fee cca 6-12 %. Skinport má oficiální veřejné API pro
čtení cen a objemů (`/v1/items`, `/v1/sales/history`), autentizace přes
Client ID/Secret (Basic Auth) pro vyšší limity.

ToS / automatizace: Skinport poskytuje oficiální *read* API a doporučuje ho
pro cenové srovnávače; NEMÁ ale veřejné API pro programový NÁKUP. Proto
`supports_buy = False` a v config.yaml `can_buy: false` — Skinport slouží jako
cenový/prodejní referenční trh, ne jako místo automatického nákupu.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import httpx

from ..models import Listing, LiquidityStats, Sale
from ..rate_limit import retry_async
from .base import MarketAdapter

_BASE = "https://api.skinport.com/v1"


class SkinportMarket(MarketAdapter):
    name = "skinport"
    native_currency = "EUR"
    supports_buy = False

    def __init__(self, client_id: Optional[str] = None, client_secret: Optional[str] = None):
        super().__init__(api_key=client_id, rate=4, per=60.0)  # Skinport ~ pár req/min
        self._auth = (client_id, client_secret) if client_id and client_secret else None
        self._items_cache: Optional[dict] = None

    async def _all_items(self, client: httpx.AsyncClient) -> dict:
        """`/items` vrací celý trh najednou — cachujeme na celý sken."""
        if self._items_cache is not None:
            return self._items_cache
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/items",
                params={"app_id": 730, "currency": "EUR", "tradable": 0},
                auth=self._auth,
                timeout=30,
            )
            r.raise_for_status()
            return r.json()

        rows = await retry_async(_call)
        self._items_cache = {row["market_hash_name"]: row for row in rows}
        return self._items_cache

    async def get_listings(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Listing]:
        items = await self._all_items(client)
        row = items.get(market_hash_name)
        if not row or not row.get("min_price"):
            return []
        # `/items` dává agregát, ne jednotlivé nabídky → reprezentujeme min_price.
        return [
            Listing(
                market=self.name,
                market_hash_name=market_hash_name,
                price=float(row["min_price"]),
                currency=self.native_currency,
            )
        ]

    async def get_recent_sales(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Sale]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/sales/history",
                params={"market_hash_name": market_hash_name, "app_id": 730, "currency": "EUR"},
                auth=self._auth,
                timeout=30,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return []
        out: list[Sale] = []
        for entry in data or []:
            last = entry.get("last_90_days", {}) or {}
            median = last.get("median")
            if median:
                out.append(
                    Sale(
                        market=self.name,
                        market_hash_name=market_hash_name,
                        price=float(median),
                        currency=self.native_currency,
                        sold_at=datetime.now(timezone.utc),
                    )
                )
        return out

    async def get_liquidity(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> Optional[LiquidityStats]:
        items = await self._all_items(client)
        row = items.get(market_hash_name)
        if not row:
            return None
        qty = int(row.get("quantity", 0) or 0)
        # Skinport `/items` nedává přímo sales/24h → odhad ze `sales/history`.
        sales = await self.get_recent_sales(client, market_hash_name)
        return LiquidityStats(
            market_hash_name=market_hash_name,
            active_listings=qty,
            sales_24h=len(sales),
            sales_window=len(sales),
            sell_through_rate=round(len(sales) / max(1, qty), 3),
        )
