"""Společné rozhraní pro všechny tržní adaptéry.

Každý trh implementuje `MarketAdapter`. Engine pracuje jen s tímto rozhraním,
takže přidání dalšího trhu = nový soubor + zápis do registru, bez zásahu do
jádra. Metody vrací normalizovaná data v NATIVNÍ měně trhu (přepočet řeší
engine přes CurrencyConverter).
"""
from __future__ import annotations

import abc
from typing import Optional

import httpx

from ..models import Listing, LiquidityStats, Sale
from ..rate_limit import RateLimiter


class OrderResult:
    """Výsledek pokusu o nákup."""

    def __init__(self, success: bool, order_id: Optional[str] = None, message: str = ""):
        self.success = success
        self.order_id = order_id
        self.message = message


class MarketAdapter(abc.ABC):
    """Abstraktní adaptér jednoho trhu.

    Podtřídy musí implementovat čtecí metody; `place_order` je volitelná
    (trhy jen pro referenci, jako Steam, ji nechají vyhazovat NotImplemented).
    """

    #: krátký identifikátor trhu, musí odpovídat klíči v config.markets
    name: str = "base"
    #: nativní měna, ve které trh kotuje
    native_currency: str = "USD"
    #: zda API vůbec umožňuje programový nákup
    supports_buy: bool = False

    def __init__(self, api_key: Optional[str] = None, rate: int = 5, per: float = 1.0):
        self.api_key = api_key
        self.limiter = RateLimiter(rate=rate, per=per)

    # --- povinné čtecí rozhraní ---------------------------------------------
    @abc.abstractmethod
    async def get_listings(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Listing]:
        """Aktivní nabídky k prodeji dané položky."""

    @abc.abstractmethod
    async def get_recent_sales(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> list[Sale]:
        """Nedávno realizované prodeje (pro medián prodejní ceny)."""

    @abc.abstractmethod
    async def get_liquidity(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> Optional[LiquidityStats]:
        """Souhrn likvidity položky (nabídky, prodeje, sell-through)."""

    async def get_price(
        self, client: httpx.AsyncClient, market_hash_name: str
    ) -> Optional[float]:
        """Pohodlný helper: nejnižší aktuální nabídka (nativní měna)."""
        listings = await self.get_listings(client, market_hash_name)
        if not listings:
            return None
        return min(l.price for l in listings)

    async def popular_items(self, client: httpx.AsyncClient, limit: int) -> list[str]:
        """Nejlikvidnější položky pro sestavení watchlistu.

        Default: prázdný seznam. Trhy, které to umí levně, ať přepíší.
        """
        return []

    # --- volitelný nákup -----------------------------------------------------
    async def place_order(
        self, client: httpx.AsyncClient, listing: Listing, max_price: float
    ) -> OrderResult:
        """Koupí konkrétní nabídku (pokud trh podporuje). Jinak NotImplemented."""
        raise NotImplementedError(f"{self.name}: programový nákup není podporován")
