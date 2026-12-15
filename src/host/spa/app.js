/* xiao-mag-lora SPA — vanilla JS + WebSocket, no build step.
 *
 * Events from /ws:  {"kind":"status"|"frame"|"hb", ...}
 * REST (initial state + fallback): /api/status /api/health /api/frames
 */
"use strict";

const $ = (id) => document.getElementById(id);
const MAX_LOG = 60;
const SPARK_WINDOW_S = 30;

const state = {
  status: null,
  lastFrameAt: null,   // Date.now() of last frame event (local receipt)
  lastHbAt: null,      // Date.now() of last heartbeat event
  sparkTimes: [],      // Date.now() of each frame event, within window
  initDone: false,
};

const dash = (v) => (v === null || v === undefined) ? "—" : v;

function fmtAge(ms) {
  if (ms === null || ms === undefined) return "—";
  const s = Math.max(0, (Date.now() - ms) / 1000);
  if (s < 90) return Math.round(s) + " s ago";
  const m = s / 60;
  if (m < 90) return m.toFixed(1) + " min ago";
  return (m / 60).toFixed(1) + " h ago";
}

/* ------------------------------------------------------------- rendering */

function renderStatus(s) {
  state.status = s;
  const el = $("online");
  el.textContent = s.online ? "ONLINE" : "OFFLINE";
  el.className = "big " + (s.online ? "ok" : "bad");
  $("s-clock").textContent = dash(s.clock);
  $("s-batt").textContent = s.vbat_pct != null ? s.vbat_pct + "%" : "—";
  $("source").textContent = s.source || "";
}

function logFrame(f) {
  const li = document.createElement("li");
  li.textContent =
    `${f.ts_iso || "?"}  seq=${f.seq}  ${f.type}  rt=${f.rt}  x=${f.x}  y=${f.y}  z=${f.z}`;
  const log = $("frame-log");
  log.prepend(li);
  while (log.children.length > MAX_LOG) log.lastChild.remove();
}

function onFrame(f) {
  state.lastFrameAt = Date.now();
  const now = Date.now();
  state.sparkTimes.push(now);
  const cutoff = now - SPARK_WINDOW_S * 1000;
  while (state.sparkTimes.length && state.sparkTimes[0] < cutoff) state.sparkTimes.shift();

  $("latest").innerHTML =
    "<tr><th>rt</th><th>x</th><th>y</th><th>z</th><th>ts</th></tr>" +
    `<tr><td>${f.rt}</td><td>${f.x}</td><td>${f.y}</td><td>${f.z}</td>` +
    `<td>${f.ts_iso || f.ts}</td></tr>`;
  logFrame(f);
}

function renderHb(hb) {
  state.lastHbAt = Date.now();
  $("h-rx").textContent = `${dash(hb.rx)} / ${dash(hb.lost)}`;
  const tot = (hb.rx || 0) + (hb.lost || 0);
  $("h-lost").textContent = tot ? (100 * hb.lost / tot).toFixed(2) + "%" : "—";
  $("h-crc").textContent = dash(hb.crc_err);
  $("h-backlog").textContent = dash(hb.backlog);
  $("h-snr").textContent =
    (hb.snr != null || hb.rssi != null) ? `${dash(hb.snr)} / ${dash(hb.rssi)}` : "—";
}

function renderHealth(h) {
  if (h.hb_series && h.hb_series.length) renderHb(h.hb_series[h.hb_series.length - 1]);
  else {
    $("h-rx").textContent = dash(h.rx);
    $("h-lost").textContent = h.lost_pct ? h.lost_pct + "%" : "—";
    $("h-crc").textContent = dash(h.crc_err);
    $("h-backlog").textContent = dash(h.backlog);
    $("h-snr").textContent = "—";
  }
}

function drawSpark() {
  const c = $("spark");
  const g = c.getContext("2d");
  const W = c.width, H = c.height;
  g.clearRect(0, 0, W, H);
  const now = Date.now();
  const NB = SPARK_WINDOW_S;
  const buckets = new Array(NB).fill(0);
  for (const t of state.sparkTimes) {
    const i = NB - 1 - Math.floor((now - t) / 1000);
    if (i >= 0 && i < NB) buckets[i]++;
  }
  const max = Math.max(2, ...buckets);
  g.fillStyle = "#4da3ff";
  buckets.forEach((v, i) => {
    const h = (v / max) * (H - 6);
    g.fillRect(i * (W / NB), H - h, (W / NB) - 1, h);
  });
}

/* 1 Hz clock: re-render ages + sparkline */
setInterval(() => {
  const last = state.lastFrameAt || state.lastHbAt;
  $("s-contact").textContent = last ? fmtAge(last) : "—";
  $("h-lastrx").textContent = state.lastFrameAt ? fmtAge(state.lastFrameAt) : "—";
  drawSpark();
}, 1000);

/* ------------------------------------------------------------ data fetch */

async function fetchAll() {
  try {
    const [st, h, frames] = await Promise.all([
      fetch("/api/status").then((r) => r.json()),
      fetch("/api/health").then((r) => r.json()),
      fetch("/api/frames?last=20").then((r) => r.json()),
    ]);
    renderStatus(st);
    renderHealth(h);
    for (const f of frames) logFrame(f);
    state.initDone = true;
  } catch (e) {
    /* service restarting; WS will reconnect */
  }
}

/* Fallback poll in case WS drops (also refreshes stored counters). */
setInterval(() => {
  if (!state.initDone) return;
  fetch("/api/status").then((r) => r.json()).then(renderStatus).catch(() => {});
  fetch("/api/health").then((r) => r.json()).then(renderHealth).catch(() => {});
}, 5000);

/* ------------------------------------------------------------------- ws */

let wsTries = 0;

function connectWs() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => {
    wsTries = 0;
    $("conn").textContent = "connected";
    $("conn").className = "pill ok";
    fetchAll();
  };
  ws.onmessage = (m) => {
    let ev;
    try { ev = JSON.parse(m.data); } catch { return; }
    if (ev.kind === "frame") onFrame(ev);
    else if (ev.kind === "hb") renderHb(ev);
    else if (ev.kind === "status") renderStatus(ev);
  };
  ws.onclose = () => {
    $("conn").textContent = "reconnecting…";
    $("conn").className = "pill bad";
    setTimeout(connectWs, Math.min(15000, 500 * 2 ** wsTries++));
  };
  ws.onerror = () => ws.close();
}

/* ---------------------------------------------------------------- control */

async function ctrl(action) {
  const el = $("ctrl-result");
  el.textContent = "sending…";
  try {
    const r = await fetch("/api/control", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ action }),
    });
    const j = await r.json();
    el.textContent = r.ok ? (j.note || "ok") : (j.detail || r.statusText);
    el.className = "sub " + (r.ok ? "" : "err");
  } catch (e) {
    el.textContent = "error: " + e;
    el.className = "sub err";
  }
}

$("btn-test").onclick = () => ctrl("test");
$("btn-sleep").onclick = () => ctrl("sleep");
$("btn-config").onclick = () => ctrl("config");

connectWs();
