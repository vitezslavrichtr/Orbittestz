"""Lokální DB (SQLite přes aiosqlite) — cache cen, historie nálezů, log nákupů.

Šetří API volání a respektuje rate limity. Schéma je záměrně jednoduché a
snadno migrovatelné na PostgreSQL (žádné SQLite-specifické finty).
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import aiosqlite

from .models import Opportunity, TradeRecord

_SCHEMA = """
CREATE TABLE IF NOT EXISTS price_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market TEXT NOT NULL,
    market_hash_name TEXT NOT NULL,
    price REAL NOT NULL,
    currency TEXT NOT NULL,
    observed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snap_item ON price_snapshots(market_hash_name);

CREATE TABLE IF NOT EXISTS opportunities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_hash_name TEXT NOT NULL,
    buy_market TEXT NOT NULL,
    sell_market TEXT NOT NULL,
    buy_price REAL NOT NULL,
    sell_price_median REAL NOT NULL,
    net_profit_pct REAL NOT NULL,
    net_profit_abs REAL NOT NULL,
    currency TEXT NOT NULL,
    status TEXT NOT NULL,
    found_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_opp_found ON opportunities(found_at);

CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_hash_name TEXT NOT NULL,
    buy_market TEXT NOT NULL,
    sell_market TEXT NOT NULL,
    buy_price REAL NOT NULL,
    expected_sell_price REAL NOT NULL,
    net_profit_pct REAL NOT NULL,
    net_profit_abs REAL NOT NULL,
    currency TEXT NOT NULL,
    dry_run INTEGER NOT NULL,
    paper INTEGER NOT NULL,
    success INTEGER NOT NULL,
    note TEXT,
    executed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trade_time ON trades(executed_at);
"""


class Database:
    """Tenká async obálka nad SQLite."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        self._db: Optional[aiosqlite.Connection] = None

    async def connect(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(_SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db:
            await self._db.close()
            self._db = None

    async def __aenter__(self) -> "Database":
        await self.connect()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    # --- zápisy --------------------------------------------------------------
    async def record_snapshot(
        self, market: str, name: str, price: float, currency: str, observed_at: str
    ) -> None:
        assert self._db
        await self._db.execute(
            "INSERT INTO price_snapshots(market, market_hash_name, price, currency, observed_at)"
            " VALUES (?,?,?,?,?)",
            (market, name, price, currency, observed_at),
        )
        await self._db.commit()

    async def record_opportunity(self, opp: Opportunity) -> int:
        assert self._db
        cur = await self._db.execute(
            "INSERT INTO opportunities(market_hash_name, buy_market, sell_market, buy_price,"
            " sell_price_median, net_profit_pct, net_profit_abs, currency, status, found_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (opp.market_hash_name, opp.buy_market, opp.sell_market, opp.buy_price,
             opp.sell_price_median, opp.net_profit_pct, opp.net_profit_abs,
             opp.currency, opp.status.value, opp.found_at.isoformat()),
        )
        await self._db.commit()
        return cur.lastrowid or 0

    async def record_trade(self, trade: TradeRecord) -> int:
        assert self._db
        cur = await self._db.execute(
            "INSERT INTO trades(market_hash_name, buy_market, sell_market, buy_price,"
            " expected_sell_price, net_profit_pct, net_profit_abs, currency, dry_run, paper,"
            " success, note, executed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (trade.market_hash_name, trade.buy_market, trade.sell_market, trade.buy_price,
             trade.expected_sell_price, trade.net_profit_pct, trade.net_profit_abs,
             trade.currency, int(trade.dry_run), int(trade.paper), int(trade.success),
             trade.note, trade.executed_at.isoformat()),
        )
        await self._db.commit()
        return cur.lastrowid or 0

    # --- čtení ---------------------------------------------------------------
    async def spend_since(self, iso_since: str) -> float:
        """Součet reálně utracených (success, ne dry/paper) nákupů od data."""
        assert self._db
        cur = await self._db.execute(
            "SELECT COALESCE(SUM(buy_price),0) AS s FROM trades"
            " WHERE success=1 AND dry_run=0 AND paper=0 AND executed_at >= ?",
            (iso_since,),
        )
        row = await cur.fetchone()
        return float(row["s"]) if row else 0.0

    async def all_trades(self) -> list[dict]:
        assert self._db
        cur = await self._db.execute("SELECT * FROM trades ORDER BY executed_at")
        rows = await cur.fetchall()
        return [dict(r) for r in rows]
