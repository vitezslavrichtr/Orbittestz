"""Agregátorový cenový adaptér (steamwebapi / Pricempire / CSMarketCap).

Místo 8-10 vlastních adaptérů lze napojit jeden agregátor, který už sjednocuje
ceny z 20-30 trhů pod jedním schématem a klíčem. Výhoda: rychlý přehled napříč
trhy z jednoho volání. Nevýhoda: závislost na třetí straně a předplatné.

Doporučená architektura: agregátor pro rychlý *přehled* (kde je spread) +
vlastní adaptér konkrétního trhu pro reálný *nákup*. Tento adaptér proto slouží
jen jako cenový/likviditní zdroj → `supports_buy = False`.

ToS / automatizace: agregátory poskytují data komerčně přes API klíč; řiď se
jejich API podmínkami a limity předplatného. Nákup přes ně neprobíhá.
"""
from __future__ import annotations

from typing import Optional

import httpx

from ..models import Listing, LiquidityStats, Sale, _utcnow
from ..rate_limit import retry_async
from .base import MarketAdapter

# steamwebapi.com jako konkrétní příklad; endpoint/pole snadno vyměníš.
_BASE = "https://www.steamwebapi.com/steam/api"


class AggregatorMarket(MarketAdapter):
    name = "aggregator"
    native_currency = "USD"
    supports_buy = False

    def __init__(self, api_key: Optional[str] = None, source: str = "steamwebapi"):
        super().__init__(api_key=api_key, rate=3, per=1.0)
        self.source = source

    async def get_listings(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Listing]:
        if not self.api_key:
            return []
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/item",
                params={"key": self.api_key, "market_hash_name": market_hash_name,
                        "app_id": 730},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return []
        out: list[Listing] = []
        # Agregátor typicky vrací mapu cen per-market.
        prices = data.get("prices", {}) if isinstance(data, dict) else {}
        for market, price in prices.items():
            if not price:
                continue
            out.append(
                Listing(
                    market=f"{self.name}:{market}",
                    market_hash_name=market_hash_name,
                    price=float(price),
                    currency=self.native_currency,
                )
            )
        return out

    async def get_recent_sales(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Sale]:
        # Mnoho agregátorů dává „safe/median price" jako proxy realizovaných prodejů.
        listings = await self.get_listings(client, market_hash_name)
        if not listings:
            return []
        median = sorted(l.price for l in listings)[len(listings) // 2]
        return [
            Sale(
                market=self.name,
                market_hash_name=market_hash_name,
                price=median,
                currency=self.native_currency,
                sold_at=_utcnow(),
            )
        ]

    async def get_liquidity(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> Optional[LiquidityStats]:
        listings = await self.get_listings(client, market_hash_name)
        if not listings:
            return None
        return LiquidityStats(
            market_hash_name=market_hash_name,
            active_listings=len(listings),
            sales_24h=len(listings),
            sales_window=len(listings) * 7,
            sell_through_rate=0.4,
        )
