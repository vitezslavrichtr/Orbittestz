"""Export logu transakcí do CSV — pro přehled i daňovou evidenci."""
from __future__ import annotations

import csv
from pathlib import Path

from .database import Database

_COLUMNS = [
    "executed_at", "market_hash_name", "buy_market", "sell_market",
    "buy_price", "expected_sell_price", "net_profit_pct", "net_profit_abs",
    "currency", "dry_run", "paper", "success", "note",
]


async def export_trades_csv(db: Database, path: str | Path) -> Path:
    """Vypíše všechny transakce do CSV a vrátí cestu k souboru."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = await db.all_trades()
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in _COLUMNS})
    return out
