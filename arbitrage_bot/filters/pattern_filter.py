"""Filtr č. 1 — vynech pattern-based skiny.

Skiny, jejichž reálná cena zásadně závisí na konkrétním pattern/float indexu
(Case Hardened blue gem, Fade %, Doppler fáze…), nelze spolehlivě ocenit
z průměrných tržních dat → hrozí špatný nákup. Blacklist je v samostatném
`blacklist.yaml`, ať jde snadno rozšiřovat.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml


class PatternFilter:
    """Rozhoduje, zda položku vyřadit kvůli pattern/float citlivosti."""

    def __init__(
        self,
        name_keywords: list[str],
        phase_markers: list[str],
        reject_below: float,
        reject_above: float,
        whitelist_keywords: Optional[list[str]] = None,
    ):
        self._names = [k.lower() for k in name_keywords]
        self._phases = [k.lower() for k in phase_markers]
        self._reject_below = reject_below
        self._reject_above = reject_above
        self._whitelist = [k.lower() for k in (whitelist_keywords or [])]

    # ---- konstrukce z yaml ----
    @classmethod
    def from_yaml(cls, path: str | Path) -> "PatternFilter":
        p = Path(path)
        data = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
        data = data or {}
        floats = data.get("float_rules", {}) or {}
        return cls(
            name_keywords=data.get("name_keywords", []) or [],
            phase_markers=data.get("phase_markers", []) or [],
            reject_below=float(floats.get("reject_below", 0.0)),
            reject_above=float(floats.get("reject_above", 1.0)),
            whitelist_keywords=data.get("whitelist_keywords", []) or [],
        )

    # ---- rozhodovací logika ----
    def is_blacklisted(
        self, market_hash_name: str, float_value: Optional[float] = None
    ) -> bool:
        """True = položku vyřadit (nedá se spolehlivě ocenit)."""
        name = market_hash_name.lower()

        # Whitelist má přednost (např. levné Fade nože, kde je coverage jedno).
        if any(w in name for w in self._whitelist):
            return False

        if any(k in name for k in self._names):
            return True
        if any(p in name for p in self._phases):
            return True

        # Extrémní floaty mění vzhled/cenu i u jinak „obyčejných" skinů.
        if float_value is not None:
            if float_value < self._reject_below or float_value > self._reject_above:
                return True

        return False

    def reason(self, market_hash_name: str, float_value: Optional[float] = None) -> str:
        """Lidsky čitelný důvod vyřazení (pro log/UI)."""
        name = market_hash_name.lower()
        for k in self._names:
            if k in name:
                return f"pattern-senzitivní finish: '{k}'"
        for p in self._phases:
            if p in name:
                return f"fázový marker: '{p}'"
        if float_value is not None:
            if float_value < self._reject_below:
                return f"extrémně nízký float {float_value}"
            if float_value > self._reject_above:
                return f"extrémně vysoký float {float_value}"
        return "nevyřazeno"
