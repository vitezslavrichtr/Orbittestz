"""Waxpeer adaptér.

Nízké fee, mezi vývojáři botů oblíbené díky přímočarému API (klíč v query
parametru `api`). Podporuje čtení i nákup.

ToS / automatizace: Waxpeer nabízí oficiální API vč. nákupních endpointů a
automatizaci umožňuje. Ověř aktuální limity a povinné parametry (steam_id,
tradelink) před LIVE nákupem. `supports_buy = True`.
"""
from __future__ import annotations

from typing import Optional

import httpx

from ..models import Listing, LiquidityStats, Sale, _utcnow
from ..rate_limit import retry_async
from .base import MarketAdapter, OrderResult

_BASE = "https://api.waxpeer.com/v1"


class WaxpeerMarket(MarketAdapter):
    name = "waxpeer"
    native_currency = "USD"
    supports_buy = True

    def __init__(self, api_key: Optional[str] = None):
        super().__init__(api_key=api_key, rate=2, per=1.0)

    async def get_listings(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Listing]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/search-items-by-name",
                params={"names": market_hash_name, "api": self.api_key or ""},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return []
        out: list[Listing] = []
        for item in (data.get("items", []) if isinstance(data, dict) else []):
            # Waxpeer kotuje v tisícinách dolaru (price 1000 = $1).
            out.append(
                Listing(
                    market=self.name,
                    market_hash_name=item.get("name", market_hash_name),
                    price=float(item.get("price", 0)) / 1000.0,
                    currency=self.native_currency,
                    listing_id=item.get("item_id"),
                )
            )
        return out

    async def get_recent_sales(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Sale]:
        # Waxpeer nemá čistý public „recent sales" endpoint pro jednu položku;
        # jako proxy prodejní ceny bereme aktuální nejnižší nabídky.
        listings = await self.get_listings(client, market_hash_name)
        return [
            Sale(
                market=self.name,
                market_hash_name=market_hash_name,
                price=l.price,
                currency=self.native_currency,
                sold_at=_utcnow(),
            )
            for l in listings[:20]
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
            sales_24h=len(listings),  # bez dedikovaného endpointu — hrubý odhad
            sales_window=len(listings),
            sell_through_rate=0.3,
        )

    async def place_order(
        self, client: httpx.AsyncClient, listing: Listing, max_price: float
    ) -> OrderResult:
        if not self.api_key:
            return OrderResult(False, message="chybí WAXPEER_API_KEY")
        if listing.price > max_price:
            return OrderResult(False, message="cena nad max_price_per_item")
        await self.limiter.acquire()
        try:
            r = await client.get(
                f"{_BASE}/buy-one-p2p",
                params={"item_id": listing.listing_id,
                        "price": int(listing.price * 1000),
                        "api": self.api_key},
                timeout=20,
            )
            r.raise_for_status()
            body = r.json()
            ok = bool(body.get("success"))
            return OrderResult(ok, order_id=str(listing.listing_id),
                               message=body.get("msg", "ok" if ok else "fail"))
        except Exception as exc:  # noqa: BLE001
            return OrderResult(False, message=str(exc))
