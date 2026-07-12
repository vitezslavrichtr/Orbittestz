/* ============================================================================
   Orbit dashboard — klientská logika.
   Každý ovládací prvek dělá přesně to, co má dle návrhu UI:
     logo = domů · avatar = účet/měna · ⚙️ = filtr/blacklist/cena/%
     API ikona = klíče trhů · info = credits/changelog
     karta = profit/marže (2 měny) · Start = sken · power = kill switch
   ============================================================================ */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);

  const SYM = { EUR: "€", USD: "$", GBP: "£", CZK: "Kč" };
  const CCYS = ["EUR", "USD", "GBP", "CZK"];
  const WEAR_ABBR = {
    "Factory New": "FN", "Minimal Wear": "MW", "Field-Tested": "FT",
    "Well-Worn": "WW", "Battle-Scarred": "BS",
  };

  const state = {
    data: null,
    range: "1W",
    primary: localStorage.getItem("orbit.primary") || "EUR",
    secondary: localStorage.getItem("orbit.secondary") || "USD",
  };

  /* ── Formátování ──────────────────────────────────────────────────── */
  const fmt = (n, dp = 2) =>
    Number(n).toLocaleString("cs-CZ", { minimumFractionDigits: dp, maximumFractionDigits: dp });

  function conv(valueRef, ccy) {
    const rates = (state.data && state.data.rates) || {};
    return valueRef / (rates[ccy] || 1);
  }
  function money(valueRef, ccy = state.primary) {
    const s = SYM[ccy] || "";
    const v = fmt(conv(valueRef, ccy));
    return ccy === "EUR" ? v + s : v + " " + s;
  }

  const escapeHtml = (s) =>
    String(s).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function parseName(name) {
    const st = /stattrak/i.test(name);
    const souvenir = /souvenir/i.test(name);
    let clean = name.replace(/stattrak™?/i, "").replace(/souvenir/i, "").replace(/★/g, "").trim();
    const wm = clean.match(/\(([^)]+)\)\s*$/);
    const wear = wm ? wm[1].trim() : "";
    const base = wm ? clean.slice(0, wm.index).trim() : clean;
    const parts = base.split("|");
    const weapon = (parts[0] || "").trim();
    const skin = (parts[1] || "").trim() || weapon;
    return { weapon, skin, wear, st, souvenir };
  }

  function initials(weapon) {
    const a = weapon.replace(/[^A-Za-z0-9 ]/g, " ").trim().split(/\s+/);
    return ((a[0] || "?").slice(0, 2)).toUpperCase();
  }
  function hue(str) {
    let h = 0;
    for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) % 360;
    return h;
  }
  function fmtTime(iso) {
    const d = new Date(iso);
    if (isNaN(d)) return "";
    const mon = d.toLocaleString("en-US", { month: "short" }).toUpperCase();
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    return `${mon} ${d.getDate()}, ${hh}:${mm}`;
  }

  /* ── Render ───────────────────────────────────────────────────────── */
  function render() {
    const d = state.data;
    if (!d) return;

    const pill = $("modePill");
    pill.textContent = d.killed ? "KILL" : d.mode;
    pill.classList.toggle("live", d.killed || d.mode !== "DRY-RUN");

    $("ccyLabel").textContent = state.primary;
    $("priceVal").textContent = money(d.metric.value, state.primary);
    const ch = $("changeVal");
    const up = d.metric.change_pct >= 0;
    ch.textContent = (up ? "+" : "") + fmt(d.metric.change_pct, 1) + "%";
    ch.className = "change " + (up ? "up" : "down");
    $("priceSecondary").textContent = "≈ " + money(d.metric.value, state.secondary);

    const start = $("btnStart");
    start.classList.toggle("scanning", d.scanning);
    $("startLabel").textContent = d.scanning ? "Scanning" : "Start";
    $("startStatus").textContent = d.status_text || "Ready To Scan Markets";
    $("mainSub").innerHTML = d.scanning
      ? "Bot právě prochází trhy…"
      : (d.opportunities.length
          ? `Nalezeno <b>${d.opportunities.length}</b> položek · sken ${d.summary.items_scanned || 0} skinů`
          : "Stiskni <b>Start</b> a bot proskenuje trhy.");

    renderFeed(d.opportunities);
    drawSpark();
  }

  function renderFeed(list) {
    const el = $("opList");
    if (!list || !list.length) {
      el.innerHTML = (state.data && state.data.scanning)
        ? `<div class="op-skel"></div><div class="op-skel"></div><div class="op-skel"></div>`
        : `<div class="op-empty">Zatím žádné položky nad prahem čistého zisku.<br>Uprav práh v ⚙️ nebo stiskni <b>Start</b>.</div>`;
      return;
    }
    el.innerHTML = list.map((o) => {
      const p = parseName(o.market_hash_name);
      const wear = WEAR_ABBR[p.wear] || p.wear || "—";
      const h = hue(o.market_hash_name);
      const up = o.net_profit_pct >= 0;
      return `
        <div class="op">
          <div class="op-thumb" style="background:linear-gradient(135deg,hsl(${h},70%,52%),hsl(${(h + 40) % 360},65%,38%))">${initials(p.weapon)}</div>
          <div class="op-body">
            <div class="op-tags">
              <span class="t weapon">${escapeHtml(p.weapon.toUpperCase())}</span>
              <span class="t sep">|</span><span class="t wear">${escapeHtml(wear)}</span>
              ${p.st ? '<span class="t sep">|</span><span class="t st">ST</span>' : ""}
            </div>
            <div class="op-name">${escapeHtml(p.skin)}</div>
            <div class="op-meta">
              <span class="op-route">koupit <span class="buy">${escapeHtml(o.buy_market)}</span> → prodat <span class="sell">${escapeHtml(o.sell_market)}</span></span>
              <span>·</span><span>${fmtTime(o.found_at)}</span>
            </div>
          </div>
          <div class="op-right">
            <div class="op-price">${money(o.buy_price)}</div>
            <div class="op-change ${up ? "up" : "down"}">${up ? "+" : ""}${fmt(o.net_profit_pct, 1)}%</div>
          </div>
        </div>`;
    }).join("");
  }

  /* ── Sparkline ────────────────────────────────────────────────────── */
  function historyForRange() {
    const h = (state.data && state.data.history) || [];
    const counts = { "1D": 12, "1W": 30, "1M": 90, "3M": 180, "1Y": 365, MAX: 1e9 };
    return h.slice(-(counts[state.range] || 30)).map((p) => p.value);
  }
  function drawSpark() {
    const cv = $("spark"), ctx = cv.getContext("2d");
    const ratio = window.devicePixelRatio || 1;
    const w = cv.clientWidth, hgt = cv.clientHeight;
    cv.width = w * ratio; cv.height = hgt * ratio;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, hgt);

    let vals = historyForRange();
    const flat = vals.length < 2 || Math.max(...vals) - Math.min(...vals) < 1e-9;
    if (flat) {
      const base = vals.length ? vals[vals.length - 1] || 1 : 1;
      vals = Array.from({ length: 16 }, (_, i) => base * (0.9 + 0.2 * Math.abs(Math.sin(i * 0.7))));
    }
    const pad = 6, min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1;
    const x = (i) => pad + (i * (w - 2 * pad)) / (vals.length - 1);
    const y = (v) => hgt - pad - ((v - min) / span) * (hgt - 2 * pad);

    const grad = ctx.createLinearGradient(0, 0, 0, hgt);
    grad.addColorStop(0, "rgba(53,224,106,.55)");
    grad.addColorStop(1, "rgba(53,224,106,0)");
    ctx.beginPath(); ctx.moveTo(x(0), y(vals[0]));
    vals.forEach((v, i) => ctx.lineTo(x(i), y(v)));
    ctx.lineTo(x(vals.length - 1), hgt - pad); ctx.lineTo(x(0), hgt - pad); ctx.closePath();
    ctx.fillStyle = grad; ctx.fill();

    ctx.beginPath(); ctx.moveTo(x(0), y(vals[0]));
    vals.forEach((v, i) => ctx.lineTo(x(i), y(v)));
    ctx.lineWidth = 3; ctx.lineJoin = "round"; ctx.strokeStyle = "#35e06a"; ctx.stroke();

    const lx = x(vals.length - 1), ly = y(vals[vals.length - 1]);
    ctx.beginPath(); ctx.arc(lx, ly, 4, 0, Math.PI * 2); ctx.fillStyle = "#35e06a"; ctx.fill();
  }

  /* ── Síť ──────────────────────────────────────────────────────────── */
  async function fetchState() {
    try { state.data = await (await fetch("/api/state")).json(); render(); } catch (e) {}
  }
  function connectWS() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      if ((m.type === "scan_done" || m.type === "killed") && m.state) { state.data = m.state; render(); }
      else if (m.type === "opportunity" && state.data) {
        state.data.opportunities.push(m.data); renderFeed(state.data.opportunities);
      } else if (m.type === "progress") {
        $("startStatus").textContent = m.text; $("mainSub").textContent = m.text;
      } else if (m.type === "status") {
        if (state.data) state.data.scanning = m.scanning;
        $("btnStart").classList.toggle("scanning", m.scanning);
        $("startLabel").textContent = m.scanning ? "Scanning" : "Start";
        $("startStatus").textContent = m.text;
      }
    };
    ws.onclose = () => setTimeout(connectWS, 2500);
  }

  /* ── Ovládání: Start / Kill / Home ────────────────────────────────── */
  async function startScan() {
    if (state.data && state.data.scanning) return;
    await fetch("/api/scan/start", { method: "POST" });
  }
  function killSwitch() {
    openModal(`
      <h2>Kill switch</h2>
      <p class="sub">Okamžitě zastaví bota a vyprázdní frontu. Znovu ho spustíš tlačítkem Start.</p>
      <div class="modal-actions">
        <button class="btn ghost" id="k_cancel">Zrušit</button>
        <button class="btn danger" id="k_go">Vypnout bota</button>
      </div>`);
    $("k_cancel").onclick = closeModal;
    $("k_go").onclick = async () => {
      await fetch("/api/kill", { method: "POST" });
      closeModal(); toast("Bot zastaven (kill switch)");
    };
  }
  function goHome() {
    closeModal(); $("ccyMenu").hidden = true;
    window.scrollTo({ top: 0, behavior: "smooth" });
    toast("Hlavní stránka");
  }

  /* ── Měna: dropdown (primární) + sekundární ───────────────────────── */
  function toggleCcyMenu() {
    const menu = $("ccyMenu");
    if (!menu.hidden) { menu.hidden = true; return; }
    const val = state.data ? state.data.metric.value : 0;
    menu.innerHTML = CCYS.map((c) =>
      `<button data-c="${c}" class="${c === state.primary ? "sel" : ""}">${c}<span>${money(val, c)}</span></button>`).join("");
    menu.querySelectorAll("button").forEach((b) => b.onclick = () => {
      state.primary = b.dataset.c;
      if (state.secondary === state.primary)
        state.secondary = CCYS.find((c) => c !== state.primary);
      localStorage.setItem("orbit.primary", state.primary);
      localStorage.setItem("orbit.secondary", state.secondary);
      menu.hidden = true; render();
    });
    menu.hidden = false;
  }
  function cycleSecondary() {
    const others = CCYS.filter((c) => c !== state.primary);
    const i = others.indexOf(state.secondary);
    state.secondary = others[(i + 1) % others.length];
    localStorage.setItem("orbit.secondary", state.secondary);
    render();
  }

  function setRange(r, btn) {
    state.range = r;
    document.querySelectorAll("#ranges button").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active"); drawSpark();
  }

  /* ── Modaly ───────────────────────────────────────────────────────── */
  function openModal(html) { $("modal").innerHTML = html; $("modalBack").hidden = false; }
  const closeModal = () => { $("modalBack").hidden = true; };

  /* Nastavení: Cena & % + Blacklist (filtr) */
  async function openSettings() {
    const c = await (await fetch("/api/config")).json();
    const bl = await (await fetch("/api/blacklist")).json();
    let keywords = bl.name_keywords.slice();

    openModal(`
      <h2>Nastavení</h2>
      <div class="tabs">
        <button class="active" data-t="price">Cena & %</button>
        <button data-t="filter">Blacklist (filtr)</button>
      </div>
      <div class="tab-pane" data-p="price">
        <div class="field"><label>Min. čistý zisk (%)</label><input id="f_profit" type="number" step="0.5" value="${c.min_net_profit_pct}"></div>
        <div class="field"><label>Max. cena za kus (${c.reference_currency})</label><input id="f_max" type="number" step="1" value="${c.max_price_per_item}"></div>
        <div class="field"><label>Min. prodejů / 24 h</label><input id="f_sales" type="number" step="1" value="${c.min_sales_24h}"></div>
        <div class="field"><label>Min. aktivních nabídek</label><input id="f_list" type="number" step="1" value="${c.min_active_listings}"></div>
      </div>
      <div class="tab-pane" data-p="filter" hidden>
        <p class="hint">Pattern-based skiny (Case Hardened, Fade, Doppler…), které nelze spolehlivě ocenit. Uloží se do <code>blacklist.yaml</code>.</p>
        <div class="chips" id="bl_chips"></div>
        <div class="row-add"><input id="bl_new" placeholder="např. Marble Fade" /><button class="btn ghost" id="bl_add" style="flex:0 0 auto;padding:11px 16px">Přidat</button></div>
      </div>
      <div class="modal-actions">
        <button class="btn ghost" id="m_cancel">Zrušit</button>
        <button class="btn primary" id="m_save">Uložit</button>
      </div>`);

    const drawChips = () => {
      $("bl_chips").innerHTML = keywords.map((k, i) =>
        `<span class="chip">${escapeHtml(k)}<button data-i="${i}">×</button></span>`).join("") || `<span class="hint">Zatím prázdné.</span>`;
      $("bl_chips").querySelectorAll("button").forEach((b) =>
        b.onclick = () => { keywords.splice(+b.dataset.i, 1); drawChips(); });
    };
    drawChips();

    $("modal").querySelectorAll(".tabs button").forEach((b) => b.onclick = () => {
      $("modal").querySelectorAll(".tabs button").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      $("modal").querySelectorAll(".tab-pane").forEach((p) => p.hidden = p.dataset.p !== b.dataset.t);
    });
    $("bl_add").onclick = () => {
      const v = $("bl_new").value.trim();
      if (v && !keywords.includes(v)) { keywords.push(v); $("bl_new").value = ""; drawChips(); }
    };
    $("m_cancel").onclick = closeModal;
    $("m_save").onclick = async () => {
      await fetch("/api/config", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          min_net_profit_pct: parseFloat($("f_profit").value),
          max_price_per_item: parseFloat($("f_max").value),
          min_sales_24h: parseInt($("f_sales").value, 10),
          min_active_listings: parseInt($("f_list").value, 10),
        }),
      });
      await fetch("/api/blacklist", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name_keywords: keywords }),
      });
      closeModal(); toast("Nastavení uloženo");
    };
  }

  /* API nastavení: trhy + klíče */
  async function openApi() {
    const { markets } = await (await fetch("/api/markets")).json();
    openModal(`
      <h2>API nastavení</h2>
      <p class="hint">Zapni trhy a vlož klíče. Klíče se použijí pro tento běh; pro trvalé uložení je dej do <code>.env</code>. Steam nákup je zakázán jeho ToS.</p>
      <div id="mkt_list">${markets.map((m) => `
        <div class="mkt">
          <span class="dot ${m.has_key ? "on" : "off"}"></span>
          <div class="mkt-name">${m.name}
            <small>${m.needs_key ? (m.has_key ? "klíč nastaven" : "klíč chybí") : "bez klíče"}${m.can_buy ? " · nákup" : " · jen ceny"}</small>
          </div>
          <label class="sw"><input type="checkbox" data-m="${m.name}" ${m.enabled ? "checked" : ""}><span></span></label>
        </div>
        ${m.key_fields.map((f) => `<div class="field" style="margin:8px 0 4px"><input type="password" data-k="${f}" placeholder="${f}"></div>`).join("")}
      `).join("")}</div>
      <div class="modal-actions">
        <button class="btn ghost" id="m_cancel">Zrušit</button>
        <button class="btn primary" id="m_save">Uložit</button>
      </div>`);
    $("m_cancel").onclick = closeModal;
    $("m_save").onclick = async () => {
      const mk = {}, keys = {};
      $("mkt_list").querySelectorAll("input[data-m]").forEach((i) => mk[i.dataset.m] = { enabled: i.checked });
      $("mkt_list").querySelectorAll("input[data-k]").forEach((i) => { if (i.value.trim()) keys[i.dataset.k] = i.value.trim(); });
      await fetch("/api/markets", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ markets: mk, keys }),
      });
      closeModal(); toast("Trhy aktualizovány");
    };
  }

  /* Info: credits + changelog */
  function openInfo() {
    openModal(`
      <h2>Orbit — CS2 Arbitrage</h2>
      <p class="sub">Multi-market arbitrážní bot. Výchozí režim DRY-RUN — nic reálně nekupuje.</p>
      <div class="about-row"><span>Verze</span><span>v0.1.0</span></div>
      <div class="about-row"><span>Autor</span><span>Orbit / vitezslavrichtr</span></div>
      <div class="about-row"><span>Stack</span><span>Python · FastAPI · async</span></div>
      <p class="hint" style="margin-top:16px"><b>Changelog</b><br>
        v0.1.0 — engine, 8 tržních adaptérů, pattern + likviditní filtr,<br>
        čistý zisk po fees + slippage, DRY-RUN pojistky, web dashboard.</p>
      <div class="modal-actions"><button class="btn primary" id="m_close">Zavřít</button></div>`);
    $("m_close").onclick = closeModal;
  }

  /* Účet: měna + uložení + export */
  function openAccount() {
    const btns = (sel, cur) => CCYS.map((c) =>
      `<button class="btn ghost ${c === cur ? "primary" : ""}" data-${sel}="${c}" style="flex:1">${c}</button>`).join("");
    openModal(`
      <h2>Váš účet</h2>
      <p class="sub">Personalizace, měny a uložení nastavení.</p>
      <div class="field"><label>Hlavní měna</label><div class="modal-actions" style="margin-top:0" id="pri">${btns("p", state.primary)}</div></div>
      <div class="field"><label>Druhá měna</label><div class="modal-actions" style="margin-top:0" id="sec">${btns("s", state.secondary)}</div></div>
      <div class="modal-actions">
        <button class="btn ghost" id="a_export">Export CSV</button>
        <button class="btn primary" id="a_save">Uložit nastavení</button>
      </div>`);
    $("pri").querySelectorAll("button").forEach((b) => b.onclick = () => {
      state.primary = b.dataset.p;
      if (state.secondary === state.primary) state.secondary = CCYS.find((c) => c !== state.primary);
      openAccount();
    });
    $("sec").querySelectorAll("button").forEach((b) => b.onclick = () => {
      if (b.dataset.s !== state.primary) { state.secondary = b.dataset.s; openAccount(); }
    });
    $("a_export").onclick = () => { window.location.href = "/api/export"; };
    $("a_save").onclick = () => {
      localStorage.setItem("orbit.primary", state.primary);
      localStorage.setItem("orbit.secondary", state.secondary);
      closeModal(); render(); toast("Nastavení uloženo");
    };
  }

  function toast(msg) {
    const t = document.createElement("div");
    t.className = "toast"; t.textContent = msg;
    document.body.appendChild(t); setTimeout(() => t.remove(), 2200);
  }

  /* ── Init ─────────────────────────────────────────────────────────── */
  function init() {
    $("btnHome").onclick = goHome;
    $("btnStart").onclick = startScan;
    $("btnPower").onclick = killSwitch;
    $("btnProfile").onclick = openAccount;
    $("btnSettings").onclick = openSettings;
    $("btnApi").onclick = openApi;
    $("btnInfo").onclick = openInfo;
    $("ccyBtn").onclick = (e) => { e.stopPropagation(); toggleCcyMenu(); };
    $("priceSecondary").onclick = cycleSecondary;
    $("modalBack").onclick = (e) => { if (e.target.id === "modalBack") closeModal(); };
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".ccy-wrap")) $("ccyMenu").hidden = true;
    });
    document.querySelectorAll("#ranges button").forEach((b) =>
      b.addEventListener("click", () => setRange(b.dataset.r, b)));
    window.addEventListener("resize", drawSpark);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });

    fetchState(); connectWS();
  }
  document.addEventListener("DOMContentLoaded", init);
})();
