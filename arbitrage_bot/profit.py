"""Výpočet čistého zisku — jádro celé strategie.

Vzorec (viz zadání):

    net_pct = (sell − buy − buy_fee − sell_fee − slippage_reserve) / buy

kde
    sell            = MEDIÁN realizovaných prodejů (ne nejnižší nabídka!)
    buy             = nákupní cena za kus
    buy_fee         = buy  * buy_fee_pct(nákupní trh)
    sell_fee        = sell * sell_fee_pct(prodejní trh)
    slippage_reserve= buy  * slippage_reserve_pct   (rezerva na cenový posun)

Vše v jedné referenční měně. Funkce jsou čisté (bez side-efektů) a plně
pokryté unit testy — je to nejcitlivější místo aplikace.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Sequence

from .models import Sale


@dataclass(slots=True)
class ProfitBreakdown:
    """Rozpad zisku pro transparentní logování a UI."""
    buy_price: float
    sell_price: float
    buy_fee: float
    sell_fee: float
    slippage_reserve: float
    net_abs: float
    net_pct: float

    def as_dict(self) -> dict:
        return {
            "buy_price": round(self.buy_price, 4),
            "sell_price": round(self.sell_price, 4),
            "buy_fee": round(self.buy_fee, 4),
            "sell_fee": round(self.sell_fee, 4),
            "slippage_reserve": round(self.slippage_reserve, 4),
            "net_abs": round(self.net_abs, 4),
            "net_pct": round(self.net_pct, 6),
        }


def median_sale_price(sales: Sequence[Sale]) -> float | None:
    """Medián cen realizovaných prodejů. None, pokud nejsou data.

    Medián (ne průměr) je odolnější vůči odlehlým hodnotám — jeden extrémně
    drahý pattern-prodej nesmí nafouknout očekávanou prodejní cenu.
    """
    prices = [s.price for s in sales if s.price > 0]
    return float(median(prices)) if prices else None


def compute_net_profit(
    *,
    buy_price: float,
    sell_price: float,
    buy_fee_pct: float,
    sell_fee_pct: float,
    slippage_reserve_pct: float,
) -> ProfitBreakdown:
    """Vrátí kompletní rozpad čistého zisku.

    `slippage_reserve_pct` se počítá z NÁKUPNÍ ceny — jde o rezervu na pohyb
    ceny mezi nákupem a opětovným prodejem, ne o další prodejní poplatek.
    """
    if buy_price <= 0:
        raise ValueError("buy_price musí být kladná")

    buy_fee = buy_price * buy_fee_pct
    sell_fee = sell_price * sell_fee_pct
    slippage_reserve = buy_price * slippage_reserve_pct

    net_abs = sell_price - buy_price - buy_fee - sell_fee - slippage_reserve
    net_pct = net_abs / buy_price

    return ProfitBreakdown(
        buy_price=buy_price,
        sell_price=sell_price,
        buy_fee=buy_fee,
        sell_fee=sell_fee,
        slippage_reserve=slippage_reserve,
        net_abs=net_abs,
        net_pct=net_pct,
    )


def is_profitable(breakdown: ProfitBreakdown, min_net_profit_pct: float) -> bool:
    """True, pokud čistý zisk dosáhne prahu (např. 0.10 = 10 %)."""
    return breakdown.net_pct >= min_net_profit_pct
