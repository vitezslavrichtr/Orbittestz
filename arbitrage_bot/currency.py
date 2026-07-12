"""Převod měn na jednu referenční měnu.

Trhy kotují v různých měnách (USD, EUR, CNY…). Engine porovnává v jedné
referenční měně (config `strategy.reference_currency`). Kurzy se stáhnou
v reálném čase z veřejného API a cachují; když síť selže, použije se
konzervativní fallback tabulka, aby bot nespadl uprostřed skenu.
"""
from __future__ import annotations

import time
from typing import Optional

import httpx

# Nouzová fallback tabulka (kurzy vůči EUR). Používá se jen když FX API selže.
_FALLBACK_EUR = {
    "EUR": 1.0,
    "USD": 0.92,
    "GBP": 1.17,
    "CNY": 0.128,
    "CZK": 0.040,
    "PLN": 0.23,
    "RUB": 0.0098,
}

_CACHE_TTL_SECONDS = 3600  # kurzy stačí obnovovat po hodině


class CurrencyConverter:
    """Cachovaný převodník. Držte jednu instanci na celý běh."""

    def __init__(self, reference: str = "EUR", api_key: Optional[str] = None):
        self.reference = reference.upper()
        self.api_key = api_key
        self._rates_to_ref: dict[str, float] = {}
        self._fetched_at: float = 0.0
        self._seed_fallback()

    def _seed_fallback(self) -> None:
        """Naplní kurzy z fallback tabulky přepočtem na referenční měnu."""
        ref_per_eur = _FALLBACK_EUR.get(self.reference, 1.0)
        # rate_to_ref[X] = kolik referenční měny je za 1 X
        for cur, eur_per_unit in _FALLBACK_EUR.items():
            self._rates_to_ref[cur.upper()] = eur_per_unit / ref_per_eur

    async def refresh(self, client: Optional[httpx.AsyncClient] = None) -> None:
        """Stáhne aktuální kurzy. Ticho spolkne chyby → zůstane fallback."""
        if time.time() - self._fetched_at < _CACHE_TTL_SECONDS and self._fetched_at:
            return
        owns_client = client is None
        client = client or httpx.AsyncClient(timeout=10)
        try:
            # Veřejný, bezklíčový endpoint. Kdo má klíč, snadno vymění za placený.
            resp = await client.get(
                f"https://api.frankfurter.app/latest?base={self.reference}"
            )
            resp.raise_for_status()
            data = resp.json()
            rates = data.get("rates", {})
            # frankfurter vrací "kolik X za 1 ref" → my chceme obráceně.
            self._rates_to_ref = {self.reference: 1.0}
            for cur, x_per_ref in rates.items():
                if x_per_ref:
                    self._rates_to_ref[cur.upper()] = 1.0 / x_per_ref
            self._fetched_at = time.time()
        except Exception:
            # Necháme fallback, ať bot běží dál.
            pass
        finally:
            if owns_client:
                await client.aclose()

    def to_reference(self, amount: float, currency: str) -> float:
        """Převede částku z `currency` na referenční měnu."""
        cur = currency.upper()
        if cur == self.reference:
            return amount
        rate = self._rates_to_ref.get(cur)
        if rate is None:
            # Neznámá měna — vrať beze změny a nech to na kontrole max_price.
            return amount
        return amount * rate
