"""Notifikace s možností manuálního potvrzení (Telegram / Discord).

Doporučený výchozí mód, dokud bot neprokáže spolehlivost: bot pošle nález a
čeká na Ano/Ne. Integrace jsou záměrně bezzávislé (jen httpx) — nevyžadují
python-telegram-bot ani discord.py, aby šel projekt spustit i bez nich.
Callback tlačítka (skutečné Ano/Ne) doplní webhook server; zde je odesílání.
"""
from __future__ import annotations

from typing import Optional

import httpx

from .config import Config
from .models import Opportunity


class Notifier:
    """Odesílá notifikace na nakonfigurované kanály (best-effort)."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.s = cfg.secrets

    @property
    def enabled(self) -> bool:
        return bool(
            (self.s.telegram_bot_token and self.s.telegram_chat_id)
            or self.s.discord_webhook_url
        )

    def _format(self, opp: Opportunity) -> str:
        return (
            f"💎 Arbitráž: {opp.market_hash_name}\n"
            f"Koupit na {opp.buy_market} za {opp.buy_price:.2f} {opp.currency}\n"
            f"Prodat na {opp.sell_market} (medián {opp.sell_price_median:.2f})\n"
            f"Čistý zisk: {opp.net_profit_pct*100:.1f} % "
            f"(+{opp.net_profit_abs:.2f} {opp.currency})\n"
            f"Potvrdit nákup? Odpověz ANO / NE."
        )

    async def notify_opportunity(
        self, opp: Opportunity, client: Optional[httpx.AsyncClient] = None
    ) -> bool:
        if not self.enabled:
            return False
        text = self._format(opp)
        owns = client is None
        client = client or httpx.AsyncClient(timeout=10)
        ok = False
        try:
            if self.s.telegram_bot_token and self.s.telegram_chat_id:
                ok |= await self._telegram(client, text)
            if self.s.discord_webhook_url:
                ok |= await self._discord(client, text)
        finally:
            if owns:
                await client.aclose()
        return ok

    async def _telegram(self, client: httpx.AsyncClient, text: str) -> bool:
        try:
            r = await client.post(
                f"https://api.telegram.org/bot{self.s.telegram_bot_token}/sendMessage",
                json={"chat_id": self.s.telegram_chat_id, "text": text},
            )
            return r.status_code == 200
        except Exception:  # noqa: BLE001
            return False

    async def _discord(self, client: httpx.AsyncClient, text: str) -> bool:
        try:
            r = await client.post(self.s.discord_webhook_url, json={"content": text})
            return r.status_code in (200, 204)
        except Exception:  # noqa: BLE001
            return False
