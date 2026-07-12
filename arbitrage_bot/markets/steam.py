"""Steam Community Market adaptér — POUZE referenční datový zdroj.

⚠️ Steam Subscriber Agreement zakazuje automatizaci nákupu/prodeje na
Marketplace. Proto `supports_buy = False` a `place_order` je natvrdo zakázán —
AUTO_BUY přes Steam se NEIMPLEMENTUJE. Navíc ~15% fee by stejně smazalo marži.
Steam držíme jen jako referenční cenu (veřejné read endpointy).

ToS / automatizace: čtení veřejných cen (`priceoverview`) je běžné a tolerované
při rozumném rate limitu; automatický obchod je proti ToS → záměrně chybí.
"""
from __future__ import annotations

import re
from typing import Optional

import httpx

from ..models import Listing, LiquidityStats, Sale, _utcnow
from ..rate_limit import retry_async
from .base import MarketAdapter, OrderResult

_BASE = "https://steamcommunity.com/market"
_NUM_RE = re.compile(r"[\d.,]+")


def _parse_price(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = _NUM_RE.search(text.replace("\xa0", " "))
    if not m:
        return None
    raw = m.group(0)
    # Sjednoť evropský i US formát na float.
    if "," in raw and "." in raw:
        raw = raw.replace(",", "") if raw.rfind(".") > raw.rfind(",") else raw.replace(".", "").replace(",", ".")
    elif "," in raw:
        raw = raw.replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return None


class SteamMarket(MarketAdapter):
    name = "steam"
    native_currency = "USD"
    supports_buy = False  # ToS zakazuje automatizaci nákupu

    def __init__(self, api_key: Optional[str] = None):
        # Steam je citlivý na rate limit → drž nízko.
        super().__init__(api_key=api_key, rate=1, per=3.0)

    async def get_listings(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Listing]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/priceoverview/",
                params={"appid": 730, "currency": 1, "market_hash_name": market_hash_name},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return []
        price = _parse_price(data.get("lowest_price") or data.get("median_price"))
        if price is None:
            return []
        return [
            Listing(
                market=self.name,
                market_hash_name=market_hash_name,
                price=price,
                currency=self.native_currency,
            )
        ]

    async def get_recent_sales(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Sale]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/priceoverview/",
                params={"appid": 730, "currency": 1, "market_hash_name": market_hash_name},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return []
        median = _parse_price(data.get("median_price"))
        if median is None:
            return []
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
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/priceoverview/",
                params={"appid": 730, "currency": 1, "market_hash_name": market_hash_name},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return None
        volume = data.get("volume")
        try:
            vol = int(str(volume).replace(",", "")) if volume else 0
        except ValueError:
            vol = 0
        if vol == 0:
            return None
        return LiquidityStats(
            market_hash_name=market_hash_name,
            active_listings=vol,   # Steam volume ~ denní obrat
            sales_24h=vol,
            sales_window=vol * 7,
            sell_through_rate=0.5,
        )

    async def place_order(
        self, client: httpx.AsyncClient, listing: Listing, max_price: float
    ) -> OrderResult:
        # Tvrdá pojistka: nákup přes Steam je proti Subscriber Agreement.
        raise NotImplementedError(
            "Steam: automatický nákup je zakázán Steam Subscriber Agreement"
        )
