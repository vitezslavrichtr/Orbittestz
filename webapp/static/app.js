/* ============================================================================
   Orbit dashboard — klientská logika.
   Napojení na FastAPI backend (REST + WebSocket), vykreslení cenové karty,
   sparkline grafu, fronty příležitostí a ovládání (Start / Power / nastavení).
   ============================================================================ */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const state = {
    data: null,
    ccy: "EUR",
    range: "1D",
    ccyCycle: ["EUR", "USD", "GBP", "CZK"],
    symbols: { EUR: "€", USD: "$", GBP: "£", CZK: " Kč" },
  };

  /* ── Formátování ──────────────────────────────────────────────────── */
  const fmt = (n, dp = 2) =>
    Number(n).toLocaleString("cs-CZ", { minimumFractionDigits: dp, maximumFractionDigits: dp });

  function toCcy(valueRef) {
    // metrika je v referenční měně (EUR); rates[cur] = referenční / 1 jednotka
    const rates = (state.data && state.data.rates) || {};
    const r = rates[state.ccy] || 1;
    return valueRef / r;
  }
  const money = (valueRef) => fmt(toCcy(valueRef)) + (state.symbols[state.ccy] || "");

  /* ── Render ───────────────────────────────────────────────────────── */
  function render() {
    const d = state.data;
    if (!d) return;

    // režim
    const pill = $("modePill");
    pill.textContent = d.mode;
    pill.classList.toggle("live", d.mode !== "DRY-RUN");

    // cenová karta
    $("ccyLabel").textContent = state.ccy;
    $("priceVal").textContent = money(d.metric.value);
    const ch = $("changeVal");
    const up = d.metric.change_pct >= 0;
    ch.textContent = (up ? "+" : "") + fmt(d.metric.change_pct, 1) + "%";
    ch.className = "change " + (up ? "up" : "down");

    // Start tlačítko / status
    const start = $("btnStart");
    start.classList.toggle("scanning", d.scanning);
    $("startLabel").textContent = d.scanning ? "Scanning" : "Start";
    $("startStatus").textContent = d.status_text || "Ready To Scan Markets";
    $("mainSub").innerHTML = d.scanning
      ? "Bot právě prochází trhy…"
      : (d.opportunities.length
          ? `Nalezeno <b>${d.opportunities.length}</b> příležitostí · sken ${d.summary.items_scanned || 0} položek`
          : "Stiskni <b>Start</b> a bot proskenuje trhy.");

    renderOpportunities(d.opportunities);
    drawSpark();
  }

  function renderOpportunities(list) {
    const el = $("opList");
    if (!list || !list.length) {
      el.innerHTML = state.data && state.data.scanning
        ? `<div class="op-skel"></div><div class="op-skel"></div><div class="op-skel"></div>`
        : `<div class="op-empty">Zatím žádné příležitosti nad prahem čistého zisku.<br>Uprav práh v ⚙️ nastavení nebo stiskni Start.</div>`;
      return;
    }
    el.innerHTML = list.map((o) => {
      const liq = o.liquidity
        ? `<span class="tag">${o.liquidity.sales_24h}× prodej/24h</span>` +
          `<span class="tag">${o.liquidity.active_listings} nabídek</span>`
        : "";
      const fl = o.float_value != null ? `<span class="tag">float ${o.float_value}</span>` : "";
      return `
        <div class="op">
          <div>
            <div class="op-name">${escapeHtml(o.market_hash_name)}</div>
            <div class="op-route">
              <span class="tag buy">koupit · ${escapeHtml(o.buy_market)}</span>
              <span>→</span>
              <span class="tag sell">prodat · ${escapeHtml(o.sell_market)}</span>
              ${liq}${fl}
            </div>
          </div>
          <div class="op-right">
            <div class="op-profit">+${fmt(o.net_profit_pct, 1)}%</div>
            <div class="op-prices">${money(o.buy_price)} → ${money(o.sell_price_median)}</div>
          </div>
        </div>`;
    }).join("");
  }

  const escapeHtml = (s) =>
    String(s).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /* ── Sparkline (canvas) ───────────────────────────────────────────── */
  function historyForRange() {
    const h = (state.data && state.data.history) || [];
    const counts = { "1D": 12, "1W": 30, "1M": 90, "3M": 180, "1Y": 365, MAX: 1e9 };
    const n = counts[state.range] || 12;
    return h.slice(-n).map((p) => p.value);
  }

  function drawSpark() {
    const cv = $("spark");
    const ctx = cv.getContext("2d");
    const ratio = window.devicePixelRatio || 1;
    const w = cv.clientWidth, hgt = cv.clientHeight;
    cv.width = w * ratio; cv.height = hgt * ratio;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, hgt);

    let vals = historyForRange();
    const flat = vals.length < 2 || Math.max(...vals) - Math.min(...vals) < 1e-9;
    if (flat) {
      // dokud nemáme rozkolísaná data, ukaž jemnou „warm-up" křivku okolo hodnoty
      const base = vals.length ? vals[vals.length - 1] || 1 : 1;
      vals = Array.from({ length: 16 }, (_, i) =>
        base * (0.9 + 0.2 * Math.abs(Math.sin(i * 0.7))));
    }

    const pad = 6;
    const min = Math.min(...vals), max = Math.max(...vals);
    const span = max - min || 1;
    const x = (i) => pad + (i * (w - 2 * pad)) / (vals.length - 1);
    const y = (v) => hgt - pad - ((v - min) / span) * (hgt - 2 * pad);

    // plocha pod křivkou
    const grad = ctx.createLinearGradient(0, 0, 0, hgt);
    grad.addColorStop(0, "rgba(53,224,106,.55)");
    grad.addColorStop(1, "rgba(53,224,106,0)");
    ctx.beginPath();
    ctx.moveTo(x(0), y(vals[0]));
    vals.forEach((v, i) => ctx.lineTo(x(i), y(v)));
    ctx.lineTo(x(vals.length - 1), hgt - pad);
    ctx.lineTo(x(0), hgt - pad);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    // linka
    ctx.beginPath();
    ctx.moveTo(x(0), y(vals[0]));
    vals.forEach((v, i) => ctx.lineTo(x(i), y(v)));
    ctx.lineWidth = 3;
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#35e06a";
    ctx.stroke();

    // zvýrazněný koncový bod
    const lx = x(vals.length - 1), ly = y(vals[vals.length - 1]);
    ctx.beginPath();
    ctx.arc(lx, ly, 4, 0, Math.PI * 2);
    ctx.fillStyle = "#35e06a";
    ctx.fill();
  }

  /* ── Síť ──────────────────────────────────────────────────────────── */
  async function fetchState() {
    try {
      const r = await fetch("/api/state");
      state.data = await r.json();
      render();
    } catch (e) { /* offline – ponech UI */ }
  }

  function connectWS() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      if (m.type === "scan_done" && m.state) { state.data = m.state; render(); }
      else if (m.type === "state" && m.state) { state.data = m.state; render(); }
      else if (m.type === "opportunity" && state.data) {
        state.data.opportunities.push(m.data);
        renderOpportunities(state.data.opportunities);
      }
      else if (m.type === "progress") {
        $("startStatus").textContent = m.text;
        $("mainSub").textContent = m.text;
      }
      else if (m.type === "status") {
        if (state.data) state.data.scanning = m.scanning;
        $("btnStart").classList.toggle("scanning", m.scanning);
        $("startLabel").textContent = m.scanning ? "Scanning" : "Start";
        $("startStatus").textContent = m.text;
      }
    };
    ws.onclose = () => setTimeout(connectWS, 2500);
  }

  /* ── Ovládání ─────────────────────────────────────────────────────── */
  async function startScan() {
    if (state.data && state.data.scanning) return;
    await fetch("/api/scan/start", { method: "POST" });
  }
  async function stopScan() {
    await fetch("/api/scan/stop", { method: "POST" });
    if (state.data) { state.data.scanning = false; state.data.opportunities = []; }
    $("opList").innerHTML = `<div class="op-empty">Zastaveno. Stiskni Start pro nový sken.</div>`;
    $("startLabel").textContent = "Start";
    $("startStatus").textContent = "Stopped";
    $("btnStart").classList.remove("scanning");
  }

  function cycleCurrency() {
    const i = state.ccyCycle.indexOf(state.ccy);
    state.ccy = state.ccyCycle[(i + 1) % state.ccyCycle.length];
    render();
  }

  function setRange(r, btn) {
    state.range = r;
    document.querySelectorAll("#ranges button").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    drawSpark();
  }

  /* ── Modaly ───────────────────────────────────────────────────────── */
  function openModal(html) {
    $("modal").innerHTML = html;
    $("modalBack").hidden = false;
  }
  const closeModal = () => { $("modalBack").hidden = true; };

  async function openSettings() {
    const c = await (await fetch("/api/config")).json();
    openModal(`
      <h2>Nastavení strategie</h2>
      <p class="sub">Změny se projeví od dalšího skenu. AUTO_BUY se z bezpečnosti mění jen v <code>.env</code>.</p>
      <div class="field"><label>Min. čistý zisk (%)</label><input id="f_profit" type="number" step="0.5" value="${c.min_net_profit_pct}"></div>
      <div class="field"><label>Max. cena za kus (${c.reference_currency})</label><input id="f_max" type="number" step="1" value="${c.max_price_per_item}"></div>
      <div class="field"><label>Min. prodejů / 24 h</label><input id="f_sales" type="number" step="1" value="${c.min_sales_24h}"></div>
      <div class="field"><label>Min. aktivních nabídek</label><input id="f_list" type="number" step="1" value="${c.min_active_listings}"></div>
      <div class="modal-actions">
        <button class="btn ghost" id="m_cancel">Zrušit</button>
        <button class="btn primary" id="m_save">Uložit</button>
      </div>`);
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
      closeModal(); toast("Nastavení uloženo");
    };
  }

  function openInfo() {
    const d = state.data || {};
    const s = d.summary || {};
    openModal(`
      <h2>Orbit — CS2 Arbitrage</h2>
      <p class="sub">Multi-market arbitrážní bot. Výchozí režim DRY-RUN — nic reálně nekupuje.</p>
      <div class="about-row"><span>Režim</span><span>${d.mode || "—"}</span></div>
      <div class="about-row"><span>Min. čistý zisk</span><span>${d.min_net_profit_pct ?? "—"} %</span></div>
      <div class="about-row"><span>Aktivní trhy</span><span>${(d.markets || []).join(", ") || "—"}</span></div>
      <div class="about-row"><span>Položek naskenováno</span><span>${s.items_scanned ?? 0}</span></div>
      <div class="about-row"><span>Vyřazeno patternem</span><span>${s.blacklisted ?? 0}</span></div>
      <div class="about-row"><span>Nelikvidních</span><span>${s.illiquid ?? 0}</span></div>
      <div class="modal-actions">
        <button class="btn ghost" id="m_export">Export CSV</button>
        <button class="btn primary" id="m_close">Zavřít</button>
      </div>`);
    $("m_close").onclick = closeModal;
    $("m_export").onclick = () => { window.location.href = "/api/export"; };
  }

  function toast(msg) {
    const t = document.createElement("div");
    t.className = "toast"; t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 2200);
  }

  /* ── Init ─────────────────────────────────────────────────────────── */
  function init() {
    $("btnStart").onclick = startScan;
    $("btnPower").onclick = stopScan;
    $("ccyBtn").onclick = cycleCurrency;
    $("btnSettings").onclick = openSettings;
    $("btnInfo").onclick = openInfo;
    $("btnArb").onclick = () => { document.querySelector(".main").scrollIntoView({ behavior: "smooth" }); };
    $("btnProfile").onclick = () => toast("Přihlášení účtu — připraveno k napojení");
    $("modalBack").onclick = (e) => { if (e.target.id === "modalBack") closeModal(); };
    document.querySelectorAll("#ranges button").forEach((b) =>
      b.addEventListener("click", () => setRange(b.dataset.r, b)));
    window.addEventListener("resize", drawSpark);

    fetchState();
    connectWS();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
