"""Arbitrážní engine — jádro, které vše spojuje dohromady.

Cyklus skenu:
  1. sestav watchlist nejlikvidnějších položek,
  2. paralelně (asyncio + httpx, s concurrency limitem) stáhni pro každou
     položku nabídky, realizované prodeje a likviditu z každého trhu,
  3. převeď ceny na referenční měnu,
  4. vyřaď pattern-based skiny (filtr č. 1) a nelikvidní (filtr č. 2),
  5. najdi nejlepší pár (koupit trh A / prodat trh B) a spočítej ČISTÝ zisk,
  6. co překročí práh, seřaď podle zisku a zpracuj frontu (DRY-RUN / notifikace /
     paper / LIVE nákup dle configu a bezpečnostních pojistek).
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

import httpx

from .config import Config
from .currency import CurrencyConverter
from .database import Database
from .filters import LiquidityFilter, PatternFilter
from .models import (LiquidityStats, MarketSnapshot, Opportunity,
                     OpportunityStatus, TradeRecord)
from .notifications import Notifier
from .profit import compute_net_profit, median_sale_price
from .safety import SafetyGuard

# Callbacky pro UI: (fáze/text) a (nalezená příležitost).
ProgressCB = Callable[[str], Awaitable[None]]
OpportunityCB = Callable[[Opportunity], Awaitable[None]]


@dataclass
class ScanResult:
    opportunities: list[Opportunity] = field(default_factory=list)
    items_scanned: int = 0
    blacklisted: int = 0
    illiquid: int = 0
    markets: list[str] = field(default_factory=list)
    started_at: str = ""
    finished_at: str = ""

    def summary(self) -> dict:
        best = self.opportunities[0].net_profit_pct * 100 if self.opportunities else 0.0
        total = sum(o.net_profit_abs for o in self.opportunities)
        return {
            "items_scanned": self.items_scanned,
            "opportunities": len(self.opportunities),
            "blacklisted": self.blacklisted,
            "illiquid": self.illiquid,
            "best_profit_pct": round(best, 2),
            "total_potential_profit": round(total, 2),
            "markets": self.markets,
        }


class ArbitrageEngine:
    """Držte jednu instanci; `scan_once` je bezpečné volat opakovaně."""

    def __init__(self, cfg: Config, db: Database, adapters):
        self.cfg = cfg
        self.db = db
        self.adapters = adapters
        self.converter = CurrencyConverter(
            reference=cfg.strategy.reference_currency, api_key=cfg.secrets.fx_api_key
        )
        self.pattern_filter = PatternFilter.from_yaml(cfg.paths.blacklist)
        self.liquidity_filter = LiquidityFilter(
            cfg.liquidity.min_sales_24h,
            cfg.liquidity.min_active_listings,
            cfg.liquidity.min_sell_through_rate,
        )
        self.guard = SafetyGuard(cfg, db)
        self.notifier = Notifier(cfg)
        self._sem = asyncio.Semaphore(cfg.scan.concurrency)

    # ----------------------------------------------------------------- watchlist
    async def _build_watchlist(self, client: httpx.AsyncClient) -> list[str]:
        """Sesbírá kandidátní položky od všech adaptérů (unikátně)."""
        names: list[str] = []
        seen: set[str] = set()
        for ad in self.adapters:
            try:
                items = await ad.popular_items(client, self.cfg.scan.watchlist_size)
            except Exception:  # noqa: BLE001
                items = []
            for it in items:
                if it not in seen:
                    seen.add(it)
                    names.append(it)
        return names[: self.cfg.scan.watchlist_size]

    # ----------------------------------------------------------------- snapshot
    async def _snapshot(
        self, client: httpx.AsyncClient, ad, name: str
    ) -> MarketSnapshot:
        """Stáhne kompletní obraz jedné položky z jednoho trhu."""
        async with self._sem:
            try:
                listings = await ad.get_listings(client, name)
                sales = await ad.get_recent_sales(client, name)
                liq = await ad.get_liquidity(client, name)
            except Exception:  # noqa: BLE001 — jeden trh nesmí shodit celý sken
                listings, sales, liq = [], [], None
        return MarketSnapshot(
            market=ad.name, market_hash_name=name,
            listings=listings, recent_sales=sales, liquidity=liq,
        )

    def _to_ref(self, amount: float, currency: str) -> float:
        return self.converter.to_reference(amount, currency)

    # ----------------------------------------------------------------- evaluate
    def _evaluate_item(
        self, name: str, snapshots: list[MarketSnapshot]
    ) -> Optional[Opportunity]:
        """Najde nejlepší (koupit A / prodat B) pár a spočítá čistý zisk."""
        s = self.cfg.strategy

        # Per-trh připrav: nejnižší ask, medián prodejů, likviditu (vše v ref měně).
        per_market: dict[str, dict] = {}
        for snap in snapshots:
            ask = None
            if snap.lowest_ask:
                ask = self._to_ref(snap.lowest_ask.price, snap.lowest_ask.currency)
            median_native = median_sale_price(snap.recent_sales)
            median_ref = None
            if median_native is not None and snap.recent_sales:
                median_ref = self._to_ref(median_native, snap.recent_sales[0].currency)
            per_market[snap.market] = {
                "ask": ask,
                "median": median_ref,
                "liquidity": snap.liquidity,
                "float": snap.lowest_ask.float_value if snap.lowest_ask else None,
            }

        best: Optional[Opportunity] = None
        for buy_m, buy_d in per_market.items():
            if buy_d["ask"] is None:
                continue
            # Kupovat lze jen tam, kde to trh dovoluje (demo je vždy OK).
            if not (buy_m.startswith("demo") or self.cfg.can_buy_on(buy_m)):
                continue
            buy_price = buy_d["ask"]
            if buy_price > s.max_price_per_item:
                continue

            for sell_m, sell_d in per_market.items():
                if sell_d["median"] is None:
                    continue
                sell_price = sell_d["median"]

                # Likviditu vyžadujeme na PRODEJNÍM trhu (tam budeme resellovat).
                liq: Optional[LiquidityStats] = sell_d["liquidity"]
                if liq is None or not self.liquidity_filter.passes(liq):
                    continue

                fee_buy = self.cfg.fee_for(_root_market(buy_m)).buy_fee_pct
                fee_sell = self.cfg.fee_for(_root_market(sell_m)).sell_fee_pct
                breakdown = compute_net_profit(
                    buy_price=buy_price,
                    sell_price=sell_price,
                    buy_fee_pct=fee_buy,
                    sell_fee_pct=fee_sell,
                    slippage_reserve_pct=s.slippage_reserve_pct,
                )
                if breakdown.net_pct < s.min_net_profit_pct:
                    continue

                if best is None or breakdown.net_pct > best.net_profit_pct:
                    best = Opportunity(
                        market_hash_name=name,
                        buy_market=buy_m,
                        sell_market=sell_m,
                        buy_price=buy_price,
                        sell_price_median=sell_price,
                        net_profit_pct=breakdown.net_pct,
                        net_profit_abs=breakdown.net_abs,
                        currency=s.reference_currency,
                        liquidity=liq,
                        float_value=buy_d["float"],
                    )
        return best

    # ----------------------------------------------------------------- scan
    async def scan_once(
        self,
        on_progress: Optional[ProgressCB] = None,
        on_opportunity: Optional[OpportunityCB] = None,
    ) -> ScanResult:
        """Jeden kompletní skenovací cyklus."""
        from .models import _utcnow

        result = ScanResult(
            markets=[a.name for a in self.adapters],
            started_at=_utcnow().isoformat(),
        )

        async def progress(msg: str):
            if on_progress:
                await on_progress(msg)

        if not self.adapters:
            await progress("Žádné aktivní trhy (zkontroluj config.markets / API klíče).")
            result.finished_at = _utcnow().isoformat()
            return result

        async with httpx.AsyncClient(headers={"User-Agent": "Orbit/0.1"}) as client:
            await self.converter.refresh(client)
            await progress("Sestavuji watchlist…")
            watchlist = await self._build_watchlist(client)
            result.items_scanned = len(watchlist)
            await progress(f"Skenuji {len(watchlist)} položek na {len(self.adapters)} trzích…")

            for idx, name in enumerate(watchlist, 1):
                # Filtr č. 1 (pattern) — levná kontrola ještě před síťovými dotazy.
                if self.pattern_filter.is_blacklisted(name):
                    result.blacklisted += 1
                    continue

                snaps = await asyncio.gather(
                    *(self._snapshot(client, ad, name) for ad in self.adapters)
                )
                # Cache snapshotů cen do DB (šetří budoucí volání, drží historii).
                for snap in snaps:
                    if snap.lowest_ask:
                        la = snap.lowest_ask
                        await self.db.record_snapshot(
                            snap.market, name, la.price, la.currency, la.observed_at.isoformat()
                        )

                opp = self._evaluate_item(name, snaps)
                if opp is None:
                    # rozliš, zda to spadlo na likviditě (aspoň hrubě pro statistiku)
                    if any(s.liquidity and not self.liquidity_filter.passes(s.liquidity)
                           for s in snaps):
                        result.illiquid += 1
                    continue

                await self.db.record_opportunity(opp)
                result.opportunities.append(opp)
                if on_opportunity:
                    await on_opportunity(opp)
                await progress(
                    f"[{idx}/{len(watchlist)}] Nález: {name} +{opp.net_profit_pct*100:.1f} %"
                )

        # Seřaď frontu podle nejvyššího čistého zisku.
        result.opportunities.sort(key=lambda o: o.net_profit_pct, reverse=True)
        result.finished_at = _utcnow().isoformat()
        await progress(
            f"Hotovo: {len(result.opportunities)} příležitostí, "
            f"{result.blacklisted} vyřazeno patternem."
        )
        return result

    # ----------------------------------------------------------------- execute
    async def process_opportunity(self, opp: Opportunity) -> TradeRecord:
        """Zpracuje jednu příležitost dle režimu a bezpečnostních pojistek."""
        decision = await self.guard.check(opp)
        dry = self.cfg.dry_run

        # DRY-RUN: nikdy nekupuj, jen zaloguj návrh.
        if dry:
            opp.status = OpportunityStatus.FOUND
            trade = TradeRecord(
                market_hash_name=opp.market_hash_name, buy_market=opp.buy_market,
                sell_market=opp.sell_market, buy_price=opp.buy_price,
                expected_sell_price=opp.sell_price_median,
                net_profit_pct=opp.net_profit_pct, net_profit_abs=opp.net_profit_abs,
                currency=opp.currency, dry_run=True, paper=True, success=True,
                note="DRY-RUN návrh (nic nekoupeno)",
            )
            await self.db.record_trade(trade)
            return trade

        # LIVE: pojistky musí projít.
        if not decision.allowed:
            opp.status = OpportunityStatus.REJECTED
            trade = TradeRecord(
                market_hash_name=opp.market_hash_name, buy_market=opp.buy_market,
                sell_market=opp.sell_market, buy_price=opp.buy_price,
                expected_sell_price=opp.sell_price_median,
                net_profit_pct=opp.net_profit_pct, net_profit_abs=opp.net_profit_abs,
                currency=opp.currency, dry_run=False, paper=False, success=False,
                note=f"zamítnuto pojistkou: {decision.reason}",
            )
            await self.db.record_trade(trade)
            return trade

        # Manuální potvrzení (doporučený mód) → notifikuj a NEkupuj automaticky.
        if self.cfg.budget.require_manual_confirm:
            await self.notifier.notify_opportunity(opp)
            opp.status = OpportunityStatus.NOTIFIED
            trade = TradeRecord(
                market_hash_name=opp.market_hash_name, buy_market=opp.buy_market,
                sell_market=opp.sell_market, buy_price=opp.buy_price,
                expected_sell_price=opp.sell_price_median,
                net_profit_pct=opp.net_profit_pct, net_profit_abs=opp.net_profit_abs,
                currency=opp.currency, dry_run=False, paper=False, success=False,
                note="čeká na manuální potvrzení (notifikace odeslána)",
            )
            await self.db.record_trade(trade)
            return trade

        # Plně automatický LIVE nákup.
        return await self.execute_buy(opp)

    async def execute_buy(self, opp: Opportunity) -> TradeRecord:
        """Provede reálný nákup přes adaptér nákupního trhu."""
        adapter = next(
            (a for a in self.adapters if a.name == opp.buy_market), None
        )
        note, success = "adaptér nenalezen", False
        if adapter is not None:
            async with httpx.AsyncClient() as client:
                listings = await adapter.get_listings(client, opp.market_hash_name)
                target = min(listings, key=lambda l: l.price) if listings else None
                if target is None:
                    note = "nabídka zmizela před nákupem"
                else:
                    res = await adapter.place_order(
                        client, target, self.cfg.strategy.max_price_per_item
                    )
                    success, note = res.success, res.message
        opp.status = OpportunityStatus.EXECUTED if success else OpportunityStatus.FAILED
        trade = TradeRecord(
            market_hash_name=opp.market_hash_name, buy_market=opp.buy_market,
            sell_market=opp.sell_market, buy_price=opp.buy_price,
            expected_sell_price=opp.sell_price_median,
            net_profit_pct=opp.net_profit_pct, net_profit_abs=opp.net_profit_abs,
            currency=opp.currency, dry_run=False, paper=False, success=success, note=note,
        )
        await self.db.record_trade(trade)
        return trade


def _root_market(market: str) -> str:
    """'demo_low' → 'demo', 'aggregator:csfloat' → 'aggregator' pro lookup fees."""
    if market.startswith("demo"):
        return "demo"
    return market.split(":", 1)[0]
