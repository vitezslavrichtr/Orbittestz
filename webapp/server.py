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

import yaml
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from arbitrage_bot.config import MarketToggle, get_config
from arbitrage_bot.database import Database
from arbitrage_bot.engine import ArbitrageEngine
from arbitrage_bot.exporter import export_trades_csv
from arbitrage_bot.markets import build_adapters
from arbitrage_bot.models import Opportunity

STATIC_DIR = Path(__file__).parent / "static"

# Který .env atribut(y) drží klíč(e) daného trhu (pro API Settings panel).
MARKET_KEYS: dict[str, list[str]] = {
    "demo": [],
    "csfloat": ["csfloat_api_key"],
    "skinport": ["skinport_client_id", "skinport_client_secret"],
    "dmarket": ["dmarket_public_key", "dmarket_secret_key"],
    "waxpeer": ["waxpeer_api_key"],
    "marketcsgo": ["marketcsgo_api_key"],
    "steam": [],
    "aggregator": ["steamwebapi_key", "pricempire_key"],
}


class BotService:
    """Stav bota sdílený mezi HTTP a WebSocket handlery."""

    def __init__(self):
        self.cfg = get_config()
        self.db: Optional[Database] = None
        self.engine: Optional[ArbitrageEngine] = None
        self.scanning = False
        self.killed = False                    # kill switch — nutno re-armovat Startem
        self._stop = False
        self.status_text = "Ready To Scan Markets"
        self.opportunities: list[Opportunity] = []
        self.history: list[dict] = []          # [{t, value}] hodnota metriky za sken
        self.last_summary: dict = {}
        self.clients: set[WebSocket] = set()
        self._task: Optional[asyncio.Task] = None

    def rebuild_engine(self):
        """Znovu poskládá engine (po změně configu / trhů / blacklistu za běhu)."""
        if self.db:
            self.engine = ArbitrageEngine(self.cfg, self.db, build_adapters(self.cfg))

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
        self.rebuild_engine()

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
            "killed": self.killed,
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
        if self.scanning or not self.engine or self.killed:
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
    service.killed = False  # Start re-armuje bota po kill switchi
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


# ---------------------------------------------------------------- Kill switch
@app.post("/api/kill")
async def api_kill():
    """Kill switch — okamžité zastavení bota (nutno re-armovat Startem)."""
    service.request_stop()
    service.killed = True
    service.opportunities = []
    service.status_text = "KILL SWITCH — bot zastaven"
    await service.broadcast({"type": "killed", "state": service.state()})
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------- Blacklist (⚙️ filtr)
@app.get("/api/blacklist")
async def api_blacklist_get():
    path = Path(service.cfg.paths.blacklist)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    data = data or {}
    return JSONResponse({
        "name_keywords": data.get("name_keywords", []) or [],
        "phase_markers": data.get("phase_markers", []) or [],
        "whitelist_keywords": data.get("whitelist_keywords", []) or [],
        "float_rules": data.get("float_rules", {}) or {},
    })


@app.post("/api/blacklist")
async def api_blacklist_set(payload: dict):
    """Přepíše seznamy v blacklist.yaml a znovu načte pattern filtr."""
    path = Path(service.cfg.paths.blacklist)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    data = data or {}
    for key in ("name_keywords", "phase_markers", "whitelist_keywords"):
        if key in payload and isinstance(payload[key], list):
            data[key] = [str(x).strip() for x in payload[key] if str(x).strip()]
    if "float_rules" in payload and isinstance(payload["float_rules"], dict):
        data["float_rules"] = payload["float_rules"]
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    service.rebuild_engine()  # znovu načte PatternFilter z yaml
    await service.broadcast({"type": "scan_done", "state": service.state()})
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------- API/Market settings
@app.get("/api/markets")
async def api_markets_get():
    c = service.cfg
    out = []
    for name, keys in MARKET_KEYS.items():
        toggle = c.markets.get(name)
        has_key = all(getattr(c.secrets, k, None) for k in keys) if keys else True
        out.append({
            "name": name,
            "enabled": bool(toggle and toggle.enabled),
            "can_buy": bool(toggle and toggle.can_buy),
            "needs_key": bool(keys),
            "has_key": has_key,
            "key_fields": keys,
        })
    return JSONResponse({"markets": out})


@app.post("/api/markets")
async def api_markets_set(payload: dict):
    """Zapne/vypne trhy a nastaví API klíče pro AKTUÁLNÍ běh.

    Klíče se drží jen v paměti procesu (ne do .env) — pro trvalé uložení je
    doplň do .env. Tím se citlivé údaje nedostanou do souboru omylem přes UI.
    """
    c = service.cfg
    toggles = payload.get("markets", {}) or {}
    for name, t in toggles.items():
        cur = c.markets.get(name) or MarketToggle()
        if "enabled" in t:
            cur.enabled = bool(t["enabled"])
        if "can_buy" in t:
            cur.can_buy = bool(t["can_buy"])
        c.markets[name] = cur
    keys = payload.get("keys", {}) or {}
    for field, value in keys.items():
        if hasattr(c.secrets, field) and value != "":
            setattr(c.secrets, field, value)
    service.rebuild_engine()
    await service.broadcast({"type": "scan_done", "state": service.state()})
    return JSONResponse({"ok": True})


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
