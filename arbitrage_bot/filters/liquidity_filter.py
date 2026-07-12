"""Filtr č. 2 — pouze likvidní skiny.

Zahrň jen položky, které se reálně často obchodují, aby šly rychle zpět prodat.
Likviditu skládáme z:
  * počtu aktivních nabídek (listings),
  * objemu realizovaných prodejů (24 h / okno),
  * sell-through rate (prodáno / nabízeno).

Prahy jsou konfigurovatelné (config `liquidity`), ne natvrdo v kódu.
"""
from __future__ import annotations

from ..models import LiquidityStats


class LiquidityFilter:
    """Rozhoduje, zda je položka dost likvidní na bezpečnou arbitráž."""

    def __init__(
        self,
        min_sales_24h: int,
        min_active_listings: int,
        min_sell_through_rate: float,
    ):
        self.min_sales_24h = min_sales_24h
        self.min_active_listings = min_active_listings
        self.min_sell_through_rate = min_sell_through_rate

    def passes(self, stats: LiquidityStats) -> bool:
        """True = položka je dost likvidní."""
        return (
            stats.sales_24h >= self.min_sales_24h
            and stats.active_listings >= self.min_active_listings
            and stats.sell_through_rate >= self.min_sell_through_rate
        )

    def reason(self, stats: LiquidityStats) -> str:
        """Lidsky čitelný důvod nevyhovění (pro log/UI)."""
        problems = []
        if stats.sales_24h < self.min_sales_24h:
            problems.append(
                f"prodejů/24h {stats.sales_24h} < {self.min_sales_24h}"
            )
        if stats.active_listings < self.min_active_listings:
            problems.append(
                f"nabídek {stats.active_listings} < {self.min_active_listings}"
            )
        if stats.sell_through_rate < self.min_sell_through_rate:
            problems.append(
                f"sell-through {stats.sell_through_rate:.2f} < {self.min_sell_through_rate:.2f}"
            )
        return "; ".join(problems) if problems else "OK"

    @staticmethod
    def score(stats: LiquidityStats) -> float:
        """Skalární skóre likvidity 0-1 pro řazení watchlistu (víc = lepší)."""
        # Jednoduchá vážená kombinace, saturovaná, ať nedominuje jeden faktor.
        sales = min(1.0, stats.sales_24h / 50.0)
        listings = min(1.0, stats.active_listings / 200.0)
        return round(0.5 * sales + 0.3 * listings + 0.2 * stats.sell_through_rate, 4)
