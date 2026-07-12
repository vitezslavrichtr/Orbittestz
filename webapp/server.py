"""FastAPI backend pro Orbit dashboard.

Servíruje statický dashboard (webapp/static) a REST + WebSocket API, které
pohání tlačítko Start, seznam příležitostí, cenovou kartu se sparkline grafem
a přepínač měny. Skenování běží na pozadí a průběh se streamuje přes WebSocket.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from arbitrage_bot.config import get_config
from arbitrage_bot.database import Database
from arbitrage_bot.engine import ArbitrageEngine
from arbitrage_bot.exporter import export_trades_csv
from arbitrage_bot.markets import build_adapters
from arbitrage_bot.models import Opportunity

STATIC_DIR = Path(__file__).parent / "static"


class BotService:
    """Stav bota sdílený mezi HTTP a WebSocket handlery."""

    def __init__(self):
        self.cfg = get_config()
        self.db: Optional[Database] = None
        self.engine: Optional[ArbitrageEngine] = None
        self.scanning = False
        self._stop = False
        self.status_text = "Ready To Scan Markets"
        self.opportunities: list[Opportunity] = []
        self.history: list[dict] = []          # [{t, value}] hodnota metriky za sken
        self.last_summary: dict = {}
        self.clients: set[WebSocket] = set()
        self._task: Optional[asyncio.Task] = None

    async def start_db(self):
        self.db = Database(self.cfg.paths.database)
        await self.db.connect()
        self.engine = ArbitrageEngine(self.cfg, self.db, build_adapters(self.cfg))

    async def stop_db(self):
        if self.db:
            await self.db.close()

    # --- WebSocket broadcast --------------------------------------------------
    async def broadcast(self, message: dict):
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(json.dumps(message))
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    # --- odvozené metriky -----------------------------------------------------
    def reload_config(self):
        self.cfg = get_config(reload=True)
        if self.db:
            self.engine = ArbitrageEngine(self.cfg, self.db, build_adapters(self.cfg))

    def state(self) -> dict:
        values = [h["value"] for h in self.history]
        current = values[-1] if values else 0.0
        change = 0.0
        if len(values) >= 2 and values[0] > 0:
            change = (values[-1] - values[0]) / values[0] * 100
        rates = {}
        # kurzy pro klientský přepínač měny (referenční -> jiná)
        conv = self.engine.converter if self.engine else None
        for cur in ("EUR", "USD", "GBP", "CZK"):
            if conv:
                rates[cur] = round(conv.to_reference(1.0, cur), 4)
        return {
            "mode": "DRY-RUN" if self.cfg.dry_run else "LIVE",
            "dry_run": self.cfg.dry_run,
            "scanning": self.scanning,
            "status_text": self.status_text,
            "reference_currency": self.cfg.strategy.reference_currency,
            "min_net_profit_pct": round(self.cfg.strategy.min_net_profit_pct * 100, 1),
            "max_price_per_item": self.cfg.strategy.max_price_per_item,
            "markets": self.cfg.enabled_markets(),
            "metric": {"value": round(current, 2), "change_pct": round(change, 1)},
            "history": self.history,
            "opportunities": [o.to_dict() for o in self.opportunities],
            "summary": self.last_summary,
            "rates": rates,
        }

    # --- scan smyčka ----------------------------------------------------------
    async def run_scan(self):
        if self.scanning or not self.engine:
            return
        self.scanning = True
        self._stop = False
        self.opportunities = []
        self.status_text = "Scanning Markets…"
        await self.broadcast({"type": "status", "scanning": True, "text": self.status_text})

        async def on_progress(msg: str):
            self.status_text = msg
            await self.broadcast({"type": "progress", "text": msg})

        async def on_opportunity(opp: Opportunity):
            if self._stop:
                return
            self.opportunities.append(opp)
            await self.broadcast({"type": "opportunity", "data": opp.to_dict()})

        try:
            result = await self.engine.scan_once(on_progress, on_opportunity)
            self.opportunities = result.opportunities
            self.last_summary = result.summary()
            # metrika grafu = celkový potenciální čistý zisk tohoto skenu
            from arbitrage_bot.models import _utcnow
            self.history.append({
                "t": _utcnow().isoformat(),
                "value": result.summary()["total_potential_profit"],
            })
            self.history = self.history[-500:]
            self.status_text = (
                f"Found {len(self.opportunities)} opportunities"
                if self.opportunities else "No opportunities above threshold"
            )
            # zpracuj frontu dle režimu (DRY-RUN nic nekoupí)
            for opp in self.opportunities:
                if self._stop:
                    break
                await self.engine.process_opportunity(opp)
        except Exception as exc:  # noqa: BLE001
            self.status_text = f"Chyba skenu: {exc}"
        finally:
            self.scanning = False
            await self.broadcast({
                "type": "scan_done",
                "state": self.state(),
            })

    def request_stop(self):
        self._stop = True
        self.scanning = False
        self.status_text = "Stopped"


service = BotService()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await service.start_db()
    yield
    await service.stop_db()


app = FastAPI(title="Orbit — CS2 Arbitrage", lifespan=lifespan)


# ---------------------------------------------------------------- REST API
@app.get("/api/state")
async def api_state():
    return JSONResponse(service.state())


@app.post("/api/scan/start")
async def api_scan_start():
    if service.scanning:
        return JSONResponse({"ok": False, "reason": "již skenuje"})
    service._task = asyncio.create_task(service.run_scan())
    return JSONResponse({"ok": True})


@app.post("/api/scan/stop")
async def api_scan_stop():
    service.request_stop()
    await service.broadcast({"type": "status", "scanning": False, "text": "Stopped"})
    return JSONResponse({"ok": True})


@app.get("/api/config")
async def api_config_get():
    c = service.cfg
    return JSONResponse({
        "min_net_profit_pct": round(c.strategy.min_net_profit_pct * 100, 1),
        "slippage_reserve_pct": round(c.strategy.slippage_reserve_pct * 100, 1),
        "max_price_per_item": c.strategy.max_price_per_item,
        "reference_currency": c.strategy.reference_currency,
        "min_sales_24h": c.liquidity.min_sales_24h,
        "min_active_listings": c.liquidity.min_active_listings,
        "daily_cap": c.budget.daily_cap,
        "require_manual_confirm": c.budget.require_manual_confirm,
        "auto_buy": c.auto_buy,
        "dry_run": c.dry_run,
        "markets": c.enabled_markets(),
    })


@app.post("/api/config")
async def api_config_set(payload: dict):
    """Umožní upravit vybrané necitlivé parametry strategie za běhu.

    AUTO_BUY se schválně přes UI nezapíná — to je vědomé rozhodnutí přes .env.
    """
    c = service.cfg
    s = c.strategy
    if "min_net_profit_pct" in payload:
        s.min_net_profit_pct = max(0.0, float(payload["min_net_profit_pct"]) / 100.0)
    if "max_price_per_item" in payload:
        s.max_price_per_item = max(0.0, float(payload["max_price_per_item"]))
    if "min_sales_24h" in payload:
        c.liquidity.min_sales_24h = int(payload["min_sales_24h"])
    if "min_active_listings" in payload:
        c.liquidity.min_active_listings = int(payload["min_active_listings"])
    # znovu poskládej engine s novými prahy
    if service.db:
        service.engine = ArbitrageEngine(c, service.db, build_adapters(c))
    await service.broadcast({"type": "scan_done", "state": service.state()})
    return JSONResponse({"ok": True})


@app.get("/api/export")
async def api_export():
    if not service.db:
        return PlainTextResponse("DB not ready", status_code=503)
    path = await export_trades_csv(service.db, service.cfg.paths.csv_export)
    return FileResponse(path, media_type="text/csv", filename="orbit-trades.csv")


# ---------------------------------------------------------------- WebSocket
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    service.clients.add(ws)
    try:
        await ws.send_text(json.dumps({"type": "scan_done", "state": service.state()}))
        while True:
            # klient nic neposílá; držíme spojení otevřené
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        service.clients.discard(ws)


# ---------------------------------------------------------------- statika
@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
