#!/usr/bin/env python3
"""Orbit — jednotné spouštěcí rozhraní.

    python run.py web            # spustí dashboard (http://127.0.0.1:8000)
    python run.py scan           # jeden sken v terminálu
    python run.py buy            # sken + zpracování fronty (dle režimu)
    python run.py run            # nekonečná smyčka po intervalu
    python run.py export         # export transakcí do CSV
    python run.py config         # vypíše aktivní konfiguraci

Vše běží ve výchozím DRY-RUN, dokud v .env nenastavíš ORBIT_AUTO_BUY=true.
"""
from __future__ import annotations

import sys


def _web(host: str = "127.0.0.1", port: int = 8000) -> None:
    import uvicorn
    print(f"Orbit dashboard běží na http://{host}:{port}")
    uvicorn.run("webapp.server:app", host=host, port=port, reload=False)


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "web"
    if cmd == "web":
        host = sys.argv[2] if len(sys.argv) > 2 else "127.0.0.1"
        port = int(sys.argv[3]) if len(sys.argv) > 3 else 8000
        _web(host, port)
    else:
        # deleguj na CLI (scan / buy / run / export / config)
        from arbitrage_bot.cli import main as cli_main
        sys.argv = [sys.argv[0]] + sys.argv[1:]
        cli_main()


if __name__ == "__main__":
    main()
