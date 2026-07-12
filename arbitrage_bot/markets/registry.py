"""Registr trhů — z configu poskládá aktivní adaptéry.

Jediné místo, které zná konkrétní třídy adaptérů. Engine si od registru vezme
už hotové instance. Přidání trhu = import + jeden řádek v `build_adapters`.
"""
from __future__ import annotations

from ..config import Config
from .aggregator import AggregatorMarket
from .base import MarketAdapter
from .csfloat import CSFloatMarket
from .demo import DemoMarket
from .dmarket import DMarketMarket
from .marketcsgo import MarketCSGOMarket
from .skinport import SkinportMarket
from .steam import SteamMarket
from .waxpeer import WaxpeerMarket


def build_adapters(cfg: Config) -> list[MarketAdapter]:
    """Vrátí instance adaptérů pro trhy zapnuté v config.markets.

    Trhy vyžadující klíč se přeskočí (s tichým vynecháním), pokud klíč chybí —
    kromě `demo`, který klíč nepotřebuje.
    """
    s = cfg.secrets
    out: list[MarketAdapter] = []

    for name in cfg.enabled_markets():
        if name == "demo":
            # Tři cenové varianty → mezi nimi reálný spread pro arbitráž.
            out.append(DemoMarket(variant="demo_low"))
            out.append(DemoMarket(variant="demo_high"))
        elif name == "csfloat" and s.csfloat_api_key:
            out.append(CSFloatMarket(api_key=s.csfloat_api_key))
        elif name == "skinport":
            out.append(SkinportMarket(s.skinport_client_id, s.skinport_client_secret))
        elif name == "dmarket":
            out.append(DMarketMarket(s.dmarket_public_key, s.dmarket_secret_key))
        elif name == "waxpeer" and s.waxpeer_api_key:
            out.append(WaxpeerMarket(api_key=s.waxpeer_api_key))
        elif name == "marketcsgo" and s.marketcsgo_api_key:
            out.append(MarketCSGOMarket(api_key=s.marketcsgo_api_key))
        elif name == "steam":
            out.append(SteamMarket())
        elif name == "aggregator" and (s.steamwebapi_key or s.pricempire_key):
            out.append(AggregatorMarket(api_key=s.steamwebapi_key or s.pricempire_key))
        # jinak: trh je zapnutý, ale chybí klíč → tiše vynecháme

    return out
