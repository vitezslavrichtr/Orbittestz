"""Normalizace názvů položek napříč trhy.

Každý trh pojmenovává skiny trochu jinak (uvozovky, "StatTrak" vs
"StatTrak™", různé pomlčky, extra mezery). Aby engine porovnával *stejnou*
položku, převedeme vše na kanonický `market_hash_name` ve Steam formátu:

    StatTrak™ AK-47 | Redline (Field-Tested)

Klíč pro porovnání je pak agresivně očištěná verze (bez diakritiky značek,
lowercase, sjednotné oddělovače).
"""
from __future__ import annotations

import re
import unicodedata

# Sjednocení variant "StatTrak" → "StatTrak™".
# Pozn.: ™ je v nezachytávající skupině, aby regex NEspolkl mezeru za slovem
# (jinak by "Stattrak AK-47" splynulo na "StatTrak™AK-47").
_STATTRAK_RE = re.compile(r"stat\s*trak(?:\s*™)?", re.IGNORECASE)
_SOUVENIR_RE = re.compile(r"\bsouvenir\b", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")


# Kanonické názvy wearů + jejich časté aliasy/zkratky.
_WEAR_ALIASES = {
    "factory new": "Factory New",
    "fn": "Factory New",
    "minimal wear": "Minimal Wear",
    "mw": "Minimal Wear",
    "field-tested": "Field-Tested",
    "field tested": "Field-Tested",
    "ft": "Field-Tested",
    "well-worn": "Well-Worn",
    "well worn": "Well-Worn",
    "ww": "Well-Worn",
    "battle-scarred": "Battle-Scarred",
    "battle scarred": "Battle-Scarred",
    "bs": "Battle-Scarred",
}


def canonical_name(raw: str) -> str:
    """Sjednotí zápis do Steam `market_hash_name` formátu (pro zobrazení)."""
    name = raw.strip()
    name = _STATTRAK_RE.sub("StatTrak™", name)
    name = _SOUVENIR_RE.sub("Souvenir", name)
    name = name.replace("★", "★")  # ponech hvězdu nožů/rukavic
    name = _WS_RE.sub(" ", name)

    # Sjednoť wear v závorce na konci.
    m = re.search(r"\(([^)]+)\)\s*$", name)
    if m:
        inside = m.group(1).strip().lower()
        if inside in _WEAR_ALIASES:
            name = name[: m.start()] + f"({_WEAR_ALIASES[inside]})"
    return name.strip()


def normalization_key(raw: str) -> str:
    """Agresivní klíč pro porovnání identity položky napříč trhy.

    Odstraní diakritiku (™), sjednotí case, mezery i oddělovače — takže
    'StatTrak™ AK-47 | Redline (FT)' a 'Stattrak AK 47 | Redline (Field-Tested)'
    dají stejný klíč.
    """
    name = canonical_name(raw)
    # Rozbal wear alias i uvnitř klíče.
    name = unicodedata.normalize("NFKD", name)
    name = "".join(c for c in name if not unicodedata.combining(c))
    name = name.replace("™", "").replace("★", "star")
    name = name.lower()
    name = name.replace("|", " ").replace("-", " ")
    name = _WS_RE.sub(" ", name)
    return name.strip()


def same_item(a: str, b: str) -> bool:
    """True, pokud dva názvy odkazují na tutéž obchodovatelnou položku."""
    return normalization_key(a) == normalization_key(b)
