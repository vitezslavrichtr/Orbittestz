"""Bezpečnostní pojistky — povinné, ne volitelné.

Sdružuje kontroly, které musí projít PŘED jakýmkoli nákupem:
  * DRY RUN (výchozí) — nic se reálně nekupuje,
  * denní/týdenní budget cap,
  * max. cena za kus (ochrana proti chybným/starým datům).

Guard je čistá logika nad configem + DB součty útraty.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .config import Config
from .database import Database
from .models import Opportunity


@dataclass(slots=True)
class GuardDecision:
    allowed: bool
    reason: str


class SafetyGuard:
    """Rozhoduje, zda smí dojít k nákupu konkrétní příležitosti."""

    def __init__(self, cfg: Config, db: Database):
        self.cfg = cfg
        self.db = db

    async def check(self, opp: Opportunity) -> GuardDecision:
        b = self.cfg.budget
        s = self.cfg.strategy

        # 1) Max cena za kus — pojistka proti chybným/starým datům.
        if opp.buy_price > s.max_price_per_item:
            return GuardDecision(
                False,
                f"nad max_price_per_item ({opp.buy_price:.2f} > {s.max_price_per_item:.2f})",
            )

        # 2) Nekupovat na trhu, kde to není povolené (Steam ap.).
        if not self.cfg.can_buy_on(opp.buy_market) and not opp.buy_market.startswith("demo"):
            return GuardDecision(False, f"nákup na trhu '{opp.buy_market}' není povolen")

        # 3) Denní budget cap (reálná útrata, ne dry/paper).
        now = datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        spent_today = await self.db.spend_since(day_start.isoformat())
        if spent_today + opp.buy_price > b.daily_cap:
            return GuardDecision(
                False, f"překročil by denní cap ({spent_today:.2f}+{opp.buy_price:.2f} > {b.daily_cap})"
            )

        # 4) Týdenní budget cap.
        week_start = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        spent_week = await self.db.spend_since(week_start.isoformat())
        if spent_week + opp.buy_price > b.weekly_cap:
            return GuardDecision(
                False, f"překročil by týdenní cap ({spent_week:.2f}+{opp.buy_price:.2f} > {b.weekly_cap})"
            )

        return GuardDecision(True, "všechny pojistky OK")

    def mode(self) -> str:
        """Textový režim pro UI/log."""
        if self.cfg.dry_run:
            return "DRY-RUN"
        if self.cfg.budget.require_manual_confirm:
            return "LIVE (manuální potvrzení)"
        return "LIVE (auto)"
