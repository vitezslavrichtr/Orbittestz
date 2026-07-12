# Architektura a datový model

## Přehled (2 odstavce)

Orbit je postavený kolem jednoho jednoduchého kontraktu — **`MarketAdapter`**.
Každý trh (CSFloat, Skinport, DMarket, Waxpeer, Market.CSGO, Steam, agregátor,
demo) implementuje stejné metody `get_listings`, `get_recent_sales`,
`get_liquidity` a volitelně `place_order`. Jádro (**`ArbitrageEngine`**) o
konkrétních trzích nic neví — dostane seznam adaptérů z **`registry`**, který je
poskládá podle `config.yaml` a klíčů z `.env`. Díky tomu je přidání dalšího trhu
otázkou jednoho nového souboru a jednoho řádku v registru, bez zásahu do logiky.

Tok jednoho skenu: engine sestaví watchlist nejlikvidnějších položek → pro každou
paralelně (asyncio + httpx, s concurrency limitem a per-API rate limitingem)
stáhne obraz z každého trhu → převede ceny na jednu **referenční měnu**
(`currency.py`) → aplikuje **pattern blacklist** (`filters/pattern_filter.py`) a
**likviditní filtr** (`filters/liquidity_filter.py`) → v `profit.py` spočítá
**čistý zisk** pro nejlepší pár *koupit trh A / prodat trh B* → co překročí práh,
uloží do SQLite a zpracuje frontou přes **`SafetyGuard`** (DRY-RUN / budget cap /
max cena / manuální potvrzení / LIVE nákup). Web (`webapp/`) i CLI
(`arbitrage_bot/cli.py`) jsou jen dvě tenké slupky nad stejným enginem.

## Datový model (SQLite → snadno na PostgreSQL)

| Tabulka | Účel | Klíčová pole |
|---|---|---|
| `price_snapshots` | cache cen, základ pro backtest | market, market_hash_name, price, currency, observed_at |
| `opportunities` | historie nálezů | buy/sell_market, buy_price, sell_price_median, net_profit_pct, status, found_at |
| `trades` | log (simulovaných i reálných) nákupů → CSV export | buy_price, expected_sell_price, dry_run, paper, success, note, executed_at |

Běhové modely (`models.py`, dataclasses): `Listing`, `Sale`, `LiquidityStats`,
`MarketSnapshot`, `Opportunity`, `TradeRecord`.

## Strom souborů

```
Orbit/
├── run.py                     # jednotný launcher (web / scan / run / export / config)
├── config.yaml                # necitlivé parametry strategie
├── blacklist.yaml             # pattern-based skiny k vyřazení (filtr č. 1)
├── .env.example               # šablona tajemství (klíče, AUTO_BUY)
├── requirements.txt · pyproject.toml
├── README.md · ARCHITECTURE.md
│
├── arbitrage_bot/             # ── jádro (bez UI) ─────────────────────────
│   ├── config.py              # pydantic: config.yaml + .env, validace
│   ├── models.py              # dataclasses/enum sdílené napříč aplikací
│   ├── profit.py              # výpočet ČISTÉHO zisku (plně otestováno)
│   ├── normalization.py       # sjednocení názvů položek napříč trhy
│   ├── currency.py            # převod měn na referenční (cache + fallback)
│   ├── rate_limit.py          # token-bucket + exponenciální backoff
│   ├── database.py            # async SQLite (cache cen, nálezy, log nákupů)
│   ├── safety.py              # pojistky: DRY-RUN, budget cap, max cena
│   ├── notifications.py       # Telegram/Discord (manuální potvrzení)
│   ├── exporter.py            # export transakcí do CSV
│   ├── engine.py              # ArbitrageEngine — sken, vyhodnocení, exekuce
│   ├── cli.py · __main__.py   # rich CLI
│   ├── filters/
│   │   ├── pattern_filter.py  # filtr č. 1 — pattern-based skiny
│   │   └── liquidity_filter.py# filtr č. 2 — likvidita
│   └── markets/               # ── adaptéry (společné rozhraní) ───────────
│       ├── base.py            # MarketAdapter ABC + OrderResult
│       ├── registry.py        # poskládá aktivní adaptéry z configu
│       ├── demo.py            # syntetická data (běh bez klíčů, paper trading)
│       ├── csfloat.py · skinport.py · dmarket.py
│       ├── waxpeer.py · marketcsgo.py · steam.py · aggregator.py
│
├── webapp/                    # ── webový dashboard ───────────────────────
│   ├── server.py              # FastAPI: REST + WebSocket, běh skenu na pozadí
│   └── static/                # index.html · styles.css · app.js
│
└── tests/                     # unit testy: zisk, pattern, likvidita, normalizace
```

## Nápady na další rozšíření

1. **ML predikce ceny** — z `price_snapshots` trénovat model (gradient boosting /
   LSTM), který odhadne prodejní cenu za N dní místo prostého mediánu; zpřesní
   rezervu na slippage podle historické volatility konkrétní položky.
2. **Chytřejší detekce likvidity** — místo prahů použít time-to-sell model
   (jak dlouho reálně trvá položku prodat) a započítat cenu kapitálu (peníze
   vázané v neprodané zásobě).
3. **Backtesting engine** — přehrát historii `price_snapshots` a simulovat, jak by
   strategie vydělávala, s optimalizací prahů (walk-forward validace).
4. **Rozšíření pattern-analýzy** — u Case Hardened/Fade/Doppler místo vyřazení
   napojit specializovaná pattern data (blue gem tier, fade %, Doppler fáze) a
   oceňovat i tyto skiny → přístup k nejziskovějšímu segmentu trhu.
5. **Auto-relisting a správa zásoby** — po nákupu automaticky vystavit na
   nejvýhodnějším trhu, sledovat stáří zásoby a dynamicky slevovat (inventory bot).
6. **Multi-měnová treasury** — držet zůstatky ve více měnách a routovat nákup přes
   nejvýhodnější měnový pár (FX arbitráž navrch ke skinové).
