# Orbit — CS2 Skin Arbitrage Bot

Modulární, asynchronní arbitrážní bot pro skiny **CS2**. Porovnává ceny stejné
položky napříč trhy, počítá **čistý zisk po všech poplatcích a rezervě na
slippage** a hledá bezpečně ziskové příležitosti. Ovládá se přes tmavý webový
dashboard **nebo** z CLI.

> ⚠️ **Výchozí režim je DRY-RUN** — bot jen loguje a navrhuje, **nic reálně
> nekupuje**, dokud vědomě nenastavíš `ORBIT_AUTO_BUY=true` v `.env`.
> Obchodování se skiny má finanční i ToS rizika. Používáš na vlastní odpovědnost.

![dashboard](docs/dashboard.png)

---

## Co bot dělá

1. V pravidelném intervalu stahuje **nabídky** i **realizované prodeje** stejné
   položky (`market_hash_name`) napříč zapojenými trhy — asynchronně a paralelně.
2. Pro každou položku počítá **čistý zisk v %**:
   `(medián_prodejů − nákup − nákupní_fee − prodejní_fee − rezerva_na_slippage) / nákup`.
   Jako prodejní cenu bere **medián posledních realizovaných prodejů**, ne
   nejnižší aktuální nabídku.
3. Vyřazuje **pattern-based skiny** (Case Hardened, Fade, Doppler…) a
   **nelikvidní** položky (málo prodejů/nabídek).
4. Příležitosti nad prahem `MIN_NET_PROFIT_PCT` (výchozí **10 %**) seřadí podle
   zisku a zpracuje frontu — v DRY-RUN jen zaloguje; v LIVE (volitelně) nakoupí
   nebo pošle notifikaci s manuálním potvrzením.

---

## Rychlý start

```bash
# 1) závislosti (Python 3.11+)
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2) konfigurace tajemství (klíče, přepínač AUTO_BUY)
cp .env.example .env        # .env je v .gitignore, klíče nikdy necommituj

# 3a) spusť webový dashboard  →  http://127.0.0.1:8000
python run.py web

# 3b) nebo z terminálu (DRY-RUN, běží i BEZ API klíčů díky demo trhu)
python run.py scan          # jeden sken
python run.py run           # nekonečná smyčka po intervalu
python run.py export        # export transakcí do CSV
python run.py config        # vypíše aktivní konfiguraci
```

**Bez jediného API klíče** je aktivní `demo` trh, který generuje realistická
syntetická data — celá pipeline (filtry, výpočet zisku, DB, UI, paper trading)
běží out-of-the-box. Reálné trhy zapneš v `config.yaml` + doplněním klíčů do `.env`.

---

## Konfigurace

| Soubor | Obsah | V gitu? |
|---|---|---|
| `config.yaml` | necitlivé parametry strategie (práh zisku, likvidita, budget, aktivní trhy, poplatky) | ✅ ano |
| `.env` | API klíče + `ORBIT_AUTO_BUY` | ❌ **nikdy** |
| `blacklist.yaml` | pattern-based skiny k vyřazení (snadno rozšiřitelný) | ✅ ano |

Klíčové parametry v `config.yaml`:

```yaml
strategy:
  min_net_profit_pct: 0.10       # min. ČISTÝ zisk (10 %)
  slippage_reserve_pct: 0.025    # rezerva na cenový posun (2,5 p.b.)
  sales_median_window_hours: 48  # okno pro medián realizovaných prodejů
  max_price_per_item: 250.0      # pojistka proti chybným datům
  reference_currency: "EUR"
liquidity:
  min_sales_24h: 5
  min_active_listings: 20
budget:
  daily_cap: 500.0
  require_manual_confirm: true    # i při AUTO_BUY vyžaduj Ano/Ne
```

Vybrané parametry (práh zisku, max cena, likvidita) jdou měnit i za běhu přes
⚙️ v dashboardu. `AUTO_BUY` se z bezpečnosti mění **jen** v `.env`.

---

## Přepnutí do LIVE režimu

1. V `config.yaml` zapni konkrétní trh (`enabled: true`, `can_buy: true`) a doplň
   jeho klíč do `.env`.
2. Nech `require_manual_confirm: true` a nastav Telegram/Discord — bot pošle nález
   a čeká na potvrzení.
3. Až botovi věříš, nastav `ORBIT_AUTO_BUY=true`. Denní/týdenní budget cap a
   `max_price_per_item` platí pořád.

---

## Podporované trhy a jejich ToS k automatizaci

| Trh | Fee (sell) | Nákup přes API | Poznámka k ToS / automatizaci |
|---|---|---|---|
| **CSFloat** | ~2 % | ✅ | Oficiální Developer API; nákup podporován. Ověř aktuální API podmínky a limity. |
| **Skinport** | ~6–12 % | ❌ | Oficiální **read** API pro ceny/objemy; nemá veřejné API pro nákup → jen reference/prodej. |
| **DMarket** | ~2–10 % | ✅ | Oficiální Trading API určené pro boty (Ed25519 podpis). Ověř podpisové schéma. |
| **Waxpeer** | ~2 % | ✅ | Oficiální API vč. nákupu; mezi botery oblíbené. Ověř limity a povinné parametry. |
| **Market.CSGO** | ~2 % | ⚠️ P2P | Oficiální API; nákup je P2P přes Steam trade → potřebuje běžícího Steam bota. |
| **Aggregator** (steamwebapi/Pricempire) | — | ❌ | Sjednocuje 20–30 trhů pod jedním klíčem; jen cenový/likviditní zdroj (předplatné). |
| **Steam Community Market** | ~15 % | 🚫 **zakázáno** | Steam Subscriber Agreement **zakazuje** automatizaci nákupu/prodeje → jen referenční ceny. `place_order` je natvrdo blokován. |
| Buff163 | ~2,5 % | ❌ | Obří objem, ale nákup vyžaduje čínský telefon/Alipay → hodí se jako referenční cena. |

> Před ostrým nasazením u každého zapnutého trhu ověř **aktuální** API/ToS
> podmínky — mění se a odpovědnost je na provozovateli bota.

---

## Bezpečnostní pojistky (povinné)

- **DRY-RUN** výchozí — nic se nekupuje.
- **Denní/týdenní budget cap**, který bot nesmí překročit.
- **Max. cena za kus** proti chybným/starým datům.
- **Manuální potvrzení** (Telegram/Discord) jako doporučený výchozí LIVE mód.
- API klíče jen v `.env` (v `.gitignore`), nikdy v kódu ani gitu.
- **Exportovatelný CSV log** všech transakcí (přehled i daňová evidence).

---

## Testování

```bash
pytest                       # unit testy: zisk, pattern filtr, likvidita, normalizace
python run.py scan           # paper trading v DRY-RUN (demo trh)
```

- **Paper trading** — demo trh simuluje nákupy bez reálných peněz, vše se loguje.
- **Backtesting** — cache cen (`price_snapshots` v SQLite) je základ pro doplnění
  historické analýzy (viz nápady na rozšíření).

---

## Struktura projektu

Viz [`ARCHITECTURE.md`](ARCHITECTURE.md) — architektura, datový model, tok skenu
a nápady na další rozšíření.

## Licence / disclaimer

Vzdělávací a osobní použití. Autor nenese odpovědnost za finanční ztráty ani za
porušení ToS jednotlivých trhů. Zkontroluj právní a daňové povinnosti ve své zemi.
