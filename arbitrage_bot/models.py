"""Datové modely sdílené napříč celou aplikací.

Používáme dataclasses (rychlé, bez runtime overheadu pydantic pro horké cesty)
pro tržní data a pydantic jen tam, kde potřebujeme validaci (config).
Všechny ceny jsou v ceně jednotlivého kusu a v *nativní* měně daného trhu —
na referenční měnu je převádí engine přes `currency.py`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OpportunityStatus(str, Enum):
    """Životní cyklus nálezu."""
    FOUND = "found"            # nalezeno, čeká ve frontě
    NOTIFIED = "notified"      # posláno k manuálnímu schválení
    APPROVED = "approved"      # uživatel/AUTO_BUY schválil
    REJECTED = "rejected"      # zamítnuto (uživatel nebo pojistka)
    EXECUTED = "executed"      # nákup proveden (nebo simulován v paper módu)
    FAILED = "failed"          # nákup selhal


@dataclass(slots=True)
class Listing:
    """Jedna aktivní nabídka k prodeji na konkrétním trhu."""
    market: str
    market_hash_name: str
    price: float                      # cena za kus, nativní měna trhu
    currency: str                     # ISO 4217, např. "USD"
    listing_id: Optional[str] = None  # ID pro place_order, pokud trh podporuje
    float_value: Optional[float] = None
    inspect_link: Optional[str] = None
    observed_at: datetime = field(default_factory=_utcnow)


@dataclass(slots=True)
class Sale:
    """Jeden realizovaný (dokončený) prodej — vstup pro medián prodejní ceny."""
    market: str
    market_hash_name: str
    price: float
    currency: str
    sold_at: datetime = field(default_factory=_utcnow)


@dataclass(slots=True)
class LiquidityStats:
    """Souhrn likvidity položky na jednom trhu za sledované okno."""
    market_hash_name: str
    active_listings: int
    sales_24h: int
    sales_window: int          # prodejů za volume_window_days
    sell_through_rate: float   # prodáno / nabízeno


@dataclass(slots=True)
class MarketSnapshot:
    """Kompletní obraz jedné položky na jednom trhu v jednom skenu."""
    market: str
    market_hash_name: str
    listings: list[Listing] = field(default_factory=list)
    recent_sales: list[Sale] = field(default_factory=list)
    liquidity: Optional[LiquidityStats] = None

    @property
    def lowest_ask(self) -> Optional[Listing]:
        return min(self.listings, key=lambda l: l.price) if self.listings else None


@dataclass(slots=True)
class Opportunity:
    """Vyhodnocená arbitrážní příležitost (nákup na jednom trhu, prodej na jiném)."""
    market_hash_name: str
    buy_market: str
    sell_market: str
    buy_price: float               # referenční měna, za kus
    sell_price_median: float       # medián realizovaných prodejů, referenční měna
    net_profit_pct: float          # čistý zisk po fees + slippage (fraction)
    net_profit_abs: float          # absolutní čistý zisk, referenční měna
    currency: str                  # referenční měna
    buy_listing_id: Optional[str] = None
    liquidity: Optional[LiquidityStats] = None
    float_value: Optional[float] = None
    status: OpportunityStatus = OpportunityStatus.FOUND
    found_at: datetime = field(default_factory=_utcnow)

    def to_dict(self) -> dict:
        """Serializace pro API / UI / DB."""
        return {
            "market_hash_name": self.market_hash_name,
            "buy_market": self.buy_market,
            "sell_market": self.sell_market,
            "buy_price": round(self.buy_price, 2),
            "sell_price_median": round(self.sell_price_median, 2),
            "net_profit_pct": round(self.net_profit_pct * 100, 2),
            "net_profit_abs": round(self.net_profit_abs, 2),
            "currency": self.currency,
            "float_value": self.float_value,
            "liquidity": {
                "active_listings": self.liquidity.active_listings,
                "sales_24h": self.liquidity.sales_24h,
                "sell_through_rate": round(self.liquidity.sell_through_rate, 3),
            } if self.liquidity else None,
            "status": self.status.value,
            "found_at": self.found_at.isoformat(),
        }


@dataclass(slots=True)
class TradeRecord:
    """Záznam (simulovaného nebo reálného) nákupu pro log a CSV export."""
    market_hash_name: str
    buy_market: str
    sell_market: str
    buy_price: float
    expected_sell_price: float
    net_profit_pct: float
    net_profit_abs: float
    currency: str
    dry_run: bool
    paper: bool
    success: bool
    note: str = ""
    executed_at: datetime = field(default_factory=_utcnow)
