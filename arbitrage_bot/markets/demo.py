"""Demo adaptér — deterministicky generuje realistická syntetická data.

Účel: aplikace i UI běží plnohodnotně BEZ jediného API klíče (paper trading).
Data jsou pseudonáhodná, ale seedovaná názvem položky a trhem, takže jsou mezi
běhy stabilní a mezi trhy vzniká reálný cenový rozptyl → engine najde
skutečné (simulované) příležitosti a projede jimi celou pipeline.
"""
from __future__ import annotations

import hashlib
import random
from datetime import timedelta
from typing import Optional

import httpx

from ..models import Listing, LiquidityStats, Sale, _utcnow
from .base import MarketAdapter, OrderResult

# Malý, ale reprezentativní katalog likvidních položek (mix likvidních
# a záměrně několika pattern-based, ať je vidět, že je blacklist odfiltruje).
_CATALOG = [
    ("AK-47 | Redline (Field-Tested)", 32.0),
    ("AWP | Asiimov (Field-Tested)", 78.0),
    ("M4A4 | The Emperor (Field-Tested)", 41.0),
    ("USP-S | Kill Confirmed (Minimal Wear)", 96.0),
    ("Glock-18 | Water Elemental (Factory New)", 18.0),
    ("Desert Eagle | Blaze (Factory New)", 205.0),      # 'Blaze' → blacklist
    ("AK-47 | Case Hardened (Field-Tested)", 88.0),     # 'Case Hardened' → blacklist
    ("Karambit | Doppler (Factory New)", 980.0),        # 'Doppler' → blacklist
    ("M4A1-S | Hyper Beast (Minimal Wear)", 44.0),      # 'Hyper Beast' → blacklist
    ("AWP | Fade (Factory New)", 1450.0),               # 'Fade' → blacklist
    ("MP9 | Starlight Protector (Factory New)", 22.0),
    ("AK-47 | Slate (Factory New)", 14.0),
    ("SSG 08 | Dragonfire (Factory New)", 63.0),
    ("Five-SeveN | Case Hardened (Minimal Wear)", 26.0),  # blacklist
    ("AWP | Neo-Noir (Field-Tested)", 55.0),
    ("Desert Eagle | Printstream (Field-Tested)", 71.0),  # 'Printstream' → blacklist
    ("USP-S | Printstream (Field-Tested)", 68.0),          # blacklist
    ("M4A4 | Asiimov (Field-Tested)", 47.0),
    ("Glock-18 | Fade (Factory New)", 640.0),              # blacklist
    ("AK-47 | Asiimov (Field-Tested)", 39.0),
]


def _seed(*parts: str) -> random.Random:
    h = hashlib.sha256("|".join(parts).encode()).hexdigest()
    return random.Random(int(h[:12], 16))


# Charakteristika trhu: multiplikátor ceny a likvidity → mezi trhy vznikne spread.
_MARKET_PROFILE = {
    "demo": (1.00, 1.0),
    "demo_low": (0.86, 0.8),   # „levný" trh — sem se dá nakupovat
    "demo_high": (1.14, 1.2),  # „drahý" trh — sem se dá prodávat
}


class DemoMarket(MarketAdapter):
    """Syntetický trh. `variant` posouvá cenovou hladinu."""

    native_currency = "EUR"
    supports_buy = True

    def __init__(self, variant: str = "demo", api_key: Optional[str] = None):
        super().__init__(api_key=api_key, rate=100, per=1.0)
        self.name = variant
        self._price_mult, self._liq_mult = _MARKET_PROFILE.get(variant, (1.0, 1.0))

    def _base_price(self, market_hash_name: str) -> float:
        for cat_name, price in _CATALOG:
            if cat_name == market_hash_name:
                return price
        # Neznámá položka → odvoď stabilní cenu z hashe.
        return 10 + _seed(market_hash_name).random() * 90

    async def popular_items(self, client: httpx.AsyncClient, limit: int) -> list[str]:
        return [name for name, _ in _CATALOG][:limit]

    async def get_listings(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Listing]:
        await self.limiter.acquire()
        rng = _seed(self.name, market_hash_name, "listings")
        base = self._base_price(market_hash_name) * self._price_mult
        n = rng.randint(8, 60)
        out: list[Listing] = []
        for i in range(n):
            spread = rng.uniform(1.0, 1.18)  # nabídky nad nejnižší
            out.append(
                Listing(
                    market=self.name,
                    market_hash_name=market_hash_name,
                    price=round(base * spread, 2),
                    currency=self.native_currency,
                    listing_id=f"{self.name}-{i}-{rng.randint(1000,9999)}",
                    float_value=round(rng.uniform(0.01, 0.75), 4),
                )
            )
        return sorted(out, key=lambda l: l.price)

    async def get_recent_sales(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Sale]:
        await self.limiter.acquire()
        rng = _seed(self.name, market_hash_name, "sales")
        base = self._base_price(market_hash_name) * self._price_mult
        n = rng.randint(4, 40)
        now = _utcnow()
        return [
            Sale(
                market=self.name,
                market_hash_name=market_hash_name,
                price=round(base * rng.uniform(0.97, 1.12), 2),
                currency=self.native_currency,
                sold_at=now - timedelta(hours=rng.uniform(0, 72)),
            )
            for _ in range(n)
        ]

    async def get_liquidity(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> Optional[LiquidityStats]:
        await self.limiter.acquire()
        rng = _seed(self.name, market_hash_name, "liq")
        listings = int(rng.randint(5, 80) * self._liq_mult)
        sales_24h = int(rng.randint(1, 30) * self._liq_mult)
        sales_window = sales_24h * rng.randint(4, 8)
        str_rate = min(0.95, sales_window / max(1, listings * 2))
        return LiquidityStats(
            market_hash_name=market_hash_name,
            active_listings=listings,
            sales_24h=sales_24h,
            sales_window=sales_window,
            sell_through_rate=round(str_rate, 3),
        )

    async def place_order(
        self, client: httpx.AsyncClient, listing: Listing, max_price: float
    ) -> OrderResult:
        # Paper mód: nákup vždy „uspěje", ale nikdy neutratí reálné peníze.
        if listing.price > max_price:
            return OrderResult(False, message="cena nad max_price_per_item")
        return OrderResult(True, order_id=f"paper-{listing.listing_id}", message="paper fill")
