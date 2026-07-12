"""Načítání a validace konfigurace.

Dvouúrovňový model:
  * `config.yaml`  — necitlivé parametry strategie (verzované v gitu).
  * `.env`         — API klíče a přepínač AUTO_BUY (NIKDY v gitu).

Pydantic zajistí, že špatně napsaný parametr spadne hned při startu, ne až
uprostřed nákupu.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# --------------------------------------------------------------------------- #
#  Sekce config.yaml (validované)
# --------------------------------------------------------------------------- #
class StrategyConfig(BaseModel):
    min_net_profit_pct: float = 0.10
    slippage_reserve_pct: float = 0.025
    sales_median_window_hours: int = 48
    max_price_per_item: float = 250.0
    reference_currency: str = "EUR"

    @field_validator("min_net_profit_pct", "slippage_reserve_pct")
    @classmethod
    def _non_negative_fraction(cls, v: float) -> float:
        if not 0 <= v < 1:
            raise ValueError("hodnota musí být zlomek v <0, 1)")
        return v


class LiquidityConfig(BaseModel):
    min_sales_24h: int = 5
    min_active_listings: int = 20
    min_sell_through_rate: float = 0.15
    volume_window_days: int = 7


class BudgetConfig(BaseModel):
    daily_cap: float = 500.0
    weekly_cap: float = 2000.0
    require_manual_confirm: bool = True


class ScanConfig(BaseModel):
    interval_minutes: int = 20
    watchlist_size: int = 60
    concurrency: int = 8


class MarketToggle(BaseModel):
    enabled: bool = False
    can_buy: bool = False


class FeeConfig(BaseModel):
    buy_fee_pct: float = 0.0
    sell_fee_pct: float = 0.0


class PathsConfig(BaseModel):
    database: str = "data/orbit.sqlite"
    blacklist: str = "blacklist.yaml"
    csv_export: str = "exports/trades.csv"


# --------------------------------------------------------------------------- #
#  Tajemství z .env  (prefix ORBIT_)
# --------------------------------------------------------------------------- #
class Secrets(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ORBIT_", env_file=".env", extra="ignore", case_sensitive=False
    )

    auto_buy: bool = False

    csfloat_api_key: Optional[str] = None
    skinport_client_id: Optional[str] = None
    skinport_client_secret: Optional[str] = None
    dmarket_public_key: Optional[str] = None
    dmarket_secret_key: Optional[str] = None
    waxpeer_api_key: Optional[str] = None
    marketcsgo_api_key: Optional[str] = None

    steamwebapi_key: Optional[str] = None
    pricempire_key: Optional[str] = None

    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    discord_webhook_url: Optional[str] = None

    fx_api_key: Optional[str] = None


# --------------------------------------------------------------------------- #
#  Kořenový config
# --------------------------------------------------------------------------- #
class Config(BaseModel):
    strategy: StrategyConfig = Field(default_factory=StrategyConfig)
    liquidity: LiquidityConfig = Field(default_factory=LiquidityConfig)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    scan: ScanConfig = Field(default_factory=ScanConfig)
    markets: dict[str, MarketToggle] = Field(default_factory=dict)
    fees: dict[str, FeeConfig] = Field(default_factory=dict)
    paths: PathsConfig = Field(default_factory=PathsConfig)

    # Naplněno z .env (ne z yaml).
    secrets: Secrets = Field(default_factory=Secrets)

    # ---- odvozené pomocné vlastnosti ----
    @property
    def auto_buy(self) -> bool:
        """LIVE nákup jen když je AUTO_BUY explicitně true v .env."""
        return bool(self.secrets.auto_buy)

    @property
    def dry_run(self) -> bool:
        """Inverze AUTO_BUY — výchozí a bezpečný režim."""
        return not self.auto_buy

    def enabled_markets(self) -> list[str]:
        return [name for name, m in self.markets.items() if m.enabled]

    def fee_for(self, market: str) -> FeeConfig:
        return self.fees.get(market, FeeConfig())

    def can_buy_on(self, market: str) -> bool:
        m = self.markets.get(market)
        return bool(m and m.enabled and m.can_buy)


def load_config(config_path: str | Path = "config.yaml") -> Config:
    """Načte config.yaml + .env a vrátí zvalidovaný `Config`.

    Když config.yaml chybí, použijí se rozumné defaulty ze schémat výše —
    aplikace tak nastartuje i „na sucho".
    """
    path = Path(config_path)
    raw: dict = {}
    if path.exists():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    cfg = Config(**raw)
    cfg.secrets = Secrets()  # znovunačtení z aktuálního prostředí / .env
    return cfg


# Jednoduchý proces-wide singleton pro pohodlný import.
_CONFIG: Optional[Config] = None


def get_config(reload: bool = False) -> Config:
    global _CONFIG
    if _CONFIG is None or reload:
        _CONFIG = load_config(os.environ.get("ORBIT_CONFIG", "config.yaml"))
    return _CONFIG
