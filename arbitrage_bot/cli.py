"""CLI rozhraní — přehledný běh v terminálu (rich).

Použití:
    python -m arbitrage_bot scan            # jeden sken
    python -m arbitrage_bot run             # nekonečná smyčka po intervalu
    python -m arbitrage_bot export          # export transakcí do CSV
    python -m arbitrage_bot config          # vypíše aktivní konfiguraci
"""
from __future__ import annotations

import argparse
import asyncio

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .config import get_config
from .database import Database
from .engine import ArbitrageEngine, ScanResult
from .exporter import export_trades_csv
from .markets import build_adapters

console = Console()


def _banner(cfg) -> Panel:
    mode = "DRY-RUN (nic se nekupuje)" if cfg.dry_run else "LIVE"
    markets = ", ".join(cfg.enabled_markets()) or "žádné"
    return Panel.fit(
        f"[bold cyan]Orbit[/] — CS2 arbitrážní bot\n"
        f"Režim: [bold]{mode}[/]   |   Min. čistý zisk: "
        f"[bold]{cfg.strategy.min_net_profit_pct*100:.0f} %[/]\n"
        f"Aktivní trhy: {markets}   |   Měna: {cfg.strategy.reference_currency}",
        border_style="cyan",
    )


def _results_table(res: ScanResult, currency: str) -> Table:
    t = Table(title="Nalezené příležitosti (seřazeno dle čistého zisku)")
    t.add_column("#", justify="right", style="dim")
    t.add_column("Položka", style="white")
    t.add_column("Koupit", style="green")
    t.add_column("Prodat", style="magenta")
    t.add_column(f"Nákup ({currency})", justify="right")
    t.add_column(f"Prodej ({currency})", justify="right")
    t.add_column("Čistý zisk", justify="right", style="bold green")
    for i, o in enumerate(res.opportunities, 1):
        t.add_row(
            str(i), o.market_hash_name, o.buy_market, o.sell_market,
            f"{o.buy_price:.2f}", f"{o.sell_price_median:.2f}",
            f"+{o.net_profit_pct*100:.1f} %",
        )
    if not res.opportunities:
        t.add_row("—", "žádné příležitosti nad prahem", "", "", "", "", "")
    return t


async def _progress(msg: str) -> None:
    console.log(msg)


async def _run_scan(process: bool) -> ScanResult:
    cfg = get_config()
    console.print(_banner(cfg))
    async with Database(cfg.paths.database) as db:
        engine = ArbitrageEngine(cfg, db, build_adapters(cfg))
        res = await engine.scan_once(on_progress=_progress)
        console.print(_results_table(res, cfg.strategy.reference_currency))
        console.print(res.summary())
        if process:
            for opp in res.opportunities:
                trade = await engine.process_opportunity(opp)
                console.log(f"→ {opp.market_hash_name}: {trade.note}")
        return res


async def _run_forever() -> None:
    cfg = get_config()
    interval = cfg.scan.interval_minutes * 60
    console.print(_banner(cfg))
    console.print(f"[dim]Smyčka každých {cfg.scan.interval_minutes} min. Ctrl+C ukončí.[/]")
    while True:
        await _run_scan(process=True)
        await asyncio.sleep(interval)


async def _export() -> None:
    cfg = get_config()
    async with Database(cfg.paths.database) as db:
        path = await export_trades_csv(db, cfg.paths.csv_export)
    console.print(f"[green]Export hotov:[/] {path}")


def _print_config() -> None:
    cfg = get_config()
    console.print(_banner(cfg))
    console.print(
        {
            "strategy": cfg.strategy.model_dump(),
            "liquidity": cfg.liquidity.model_dump(),
            "budget": cfg.budget.model_dump(),
            "scan": cfg.scan.model_dump(),
            "enabled_markets": cfg.enabled_markets(),
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="orbit", description="Orbit CS2 arbitrážní bot")
    sub = parser.add_subparsers(dest="cmd", required=False)
    sub.add_parser("scan", help="jeden skenovací cyklus")
    p_scan = sub.add_parser("buy", help="sken + zpracování fronty (dle režimu)")
    p_scan.set_defaults(process=True)
    sub.add_parser("run", help="nekonečná smyčka po intervalu")
    sub.add_parser("export", help="export transakcí do CSV")
    sub.add_parser("config", help="vypíše aktivní konfiguraci")

    args = parser.parse_args()
    cmd = args.cmd or "scan"

    if cmd == "scan":
        asyncio.run(_run_scan(process=False))
    elif cmd == "buy":
        asyncio.run(_run_scan(process=True))
    elif cmd == "run":
        try:
            asyncio.run(_run_forever())
        except KeyboardInterrupt:
            console.print("\n[dim]Ukončeno.[/]")
    elif cmd == "export":
        asyncio.run(_export())
    elif cmd == "config":
        _print_config()


if __name__ == "__main__":
    main()
