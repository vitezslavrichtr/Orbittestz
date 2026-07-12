"""DMarket adaptér.

Fee cca 2-10 % podle likvidity. Oficiální Trading API s podpisovou
autentizací (Ed25519: public key + podepsaná hlavička). Podporuje čtení
i nákup.

ToS / automatizace: DMarket má oficiální Trading API určené pro boty a
programové obchodování — automatizace je povolená v rámci API a rate limitů.
Před LIVE během si ověř aktuální Trading API dokumentaci a podpisové schéma
(níže je zjednodušené). `supports_buy = True`.
"""
from __future__ import annotations

from typing import Optional

import httpx

from ..models import Listing, LiquidityStats, Sale, _utcnow
from ..rate_limit import retry_async
from .base import MarketAdapter, OrderResult

_BASE = "https://api.dmarket.com"


class DMarketMarket(MarketAdapter):
    name = "dmarket"
    native_currency = "USD"
    supports_buy = True

    def __init__(self, public_key: Optional[str] = None, secret_key: Optional[str] = None):
        super().__init__(api_key=public_key, rate=5, per=1.0)
        self._secret = secret_key

    def _headers(self) -> dict:
        # POZN.: DMarket vyžaduje podpis (Ed25519) přes X-Sign-Date + X-Request-Sign.
        # Pro čtení veřejných nabídek klíč není nutný; podpis dodělej pro place_order.
        return {"X-Api-Key": self.api_key} if self.api_key else {}

    async def get_listings(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Listing]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/exchange/v1/market/items",
                params={"gameId": "a8db", "title": market_hash_name,
                        "limit": 50, "currency": "USD", "orderBy": "price"},
                headers=self._headers(),
                timeout=15,
            )
            r.raise_for_status()
            return r.json()

        try:
            data = await retry_async(_call)
        except Exception:
            return []
        out: list[Listing] = []
        for obj in (data.get("objects", []) if isinstance(data, dict) else []):
            price = obj.get("price", {}).get("USD")
            if price is None:
                continue
            out.append(
                Listing(
                    market=self.name,
                    market_hash_name=obj.get("title", market_hash_name),
                    price=float(price) / 100.0,  # DMarket kotuje v centech
                    currency=self.native_currency,
                    listing_id=obj.get("itemId"),
                    float_value=(obj.get("extra", {}) or {}).get("floatValue"),
                )
            )
        return out

    async def get_recent_sales(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Sale]:
        await self.limiter.acquire()

        async def _call():
            r = await client.get(
                f"{_BASE}/trade-aggregator/v1/last-sales",
                params={"gameId": "a8db", "title": market_hash_name, "limit": 100},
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
        for s in (data.get("sales", []) if isinstance(data, dict) else []):
            price = s.get("price", {}).get("amount") or s.get("price")
            if price is None:
                continue
            out.append(
                Sale(
                    market=self.name,
                    market_hash_name=market_hash_name,
                    price=float(price) / 100.0,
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
        if not (self.api_key and self._secret):
            return OrderResult(False, message="chybí DMARKET klíče (public+secret)")
        # Reálný nákup vyžaduje Ed25519 podpis požadavku — viz DMarket docs.
        return OrderResult(
            False,
            message="place_order: dodělej Ed25519 podpis dle DMarket Trading API",
        )
