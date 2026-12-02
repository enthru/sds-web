"use strict";

const HDIV = 14, VDIV = 8;
const COLORS = { C1: "#f5d90a", C2: "#e64fd6" };
const NAMES = { C1: "CH1", C2: "CH2" };
const MEAS_KEYS = [
  ["FREQ", "Hz"], ["PER", "s"], ["PKPK", "V"], ["AMPL", "V"], ["MAX", "V"], ["MIN", "V"],
  ["MEAN", "V"], ["RMS", "V"], ["RISE", "s"], ["FALL", "s"], ["DUTY", "%"],
];
const PROBES = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000];

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

let info = null;      // /api/info
let st = null;        // /api/state
let wave = null;      // last /api/waveform
let view = "wave";
let cursors = [];     // times (s), max 2
let hoverX = null;    // css px inside canvas
let lastErr = null;
let lastRunMode = "AUTO"; // mode to restore on Run after Stop/Single
let trigDrag = null;      // trigger level (V) while dragging it, else null
let dragged = false;      // swallow the click that ends a drag

// ------------------------------------------------------------------ helpers
const PREFIX = [[1e9, "G"], [1e6, "M"], [1e3, "k"], [1, ""], [1e-3, "m"], [1e-6, "µ"], [1e-9, "n"], [1e-12, "p"]];
function si(v, unit = "", digits = 4) {
  if (v === null || v === undefined || !isFinite(v)) return "—";
  if (v === 0) return "0 " + unit;
  const a = Math.abs(v);
  for (const [f, p] of PREFIX) {
    if (a >= f * 0.9995) return `${+(v / f).toPrecision(digits)} ${p}${unit}`;
  }
  return `${v.toExponential(2)} ${unit}`;
}
function parseSI(s) {
  s = String(s).trim().replace(",", ".").replace(/\s+/g, "");
  const m = s.match(/^([-+]?\d*\.?\d+(?:e[-+]?\d+)?)([GMkmuµnp]?)/i);
  if (!m) return NaN;
  const mult = { G: 1e9, M: 1e6, k: 1e3, K: 1e3, m: 1e-3, u: 1e-6, "µ": 1e-6, n: 1e-9, p: 1e-12 }[m[2]] ?? 1;
  return parseFloat(m[1]) * mult;
}
async function api(path, opts) {
  const r = await fetch(path, opts);
  const isJson = (r.headers.get("content-type") || "").includes("json");
  const body = isJson ? await r.json() : await r.text();
  if (!r.ok) throw new Error((body && body.error) || body.detail || r.statusText);
  return body;
}
async function control(action, ch = null, value = null) {
  try {
    await api("/api/control", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ action, ch, value }),
    });
    showErr(null);
  } catch (e) { showErr(e.message); }
  await refreshState();
}
function showErr(msg) {
  lastErr = msg;
  const el = $("#err");
  el.hidden = !msg;
  if (msg) el.textContent = msg;
}
function nearestIdx(arr, v) {
  let best = 0;
  for (let i = 1; i < arr.length; i++) if (Math.abs(arr[i] - v) < Math.abs(arr[best] - v)) best = i;
  return best;
}

// ------------------------------------------------------------ channel cards
function buildChannelCards() {
  const host = $("#chCards");
  host.innerHTML = "";
  for (const ch of info.channels) {
    const card = document.createElement("div");
    card.className = "card";
    card.style.setProperty("--c", COLORS[ch]);
    card.dataset.ch = ch;
    card.innerHTML = `
      <div class="head">
        <h3>${NAMES[ch]}</h3>
        <label class="switch" title="Вкл/выкл"><input type="checkbox" data-f="on"><span></span></label>
      </div>
      <div class="row"><span class="lbl">Вольт/дел</span>
        <div class="stepper">
          <button data-f="vdiv" data-dir="-1">−</button>
          <span class="val mono" data-v="vdiv">—</span>
          <button data-f="vdiv" data-dir="1">+</button>
        </div></div>
      <div class="row"><span class="lbl">Смещение</span>
        <input class="num mono" data-f="ofst" type="text" inputmode="decimal">
        <button class="btn small" data-f="ofst0" title="Обнулить">0</button></div>
      <div class="row"><span class="lbl">Вход</span>
        <div class="seg" data-f="cpl">
          <button data-v="D1M">DC</button><button data-v="A1M">AC</button><button data-v="GND">GND</button>
        </div></div>
      <div class="row"><span class="lbl">Щуп</span>
        <select data-f="attn">${PROBES.map(p => `<option value="${p}">${p}×</option>`).join("")}</select>
        <label class="chk small"><input type="checkbox" data-f="bwl"> 20M</label>
        <label class="chk small"><input type="checkbox" data-f="invert"> Инв.</label></div>`;
    host.appendChild(card);

    $('[data-f="on"]', card).onchange = e => control("trace", ch, e.target.checked);
    $$('button[data-f="vdiv"]', card).forEach(b => b.onclick = () => {
      const cur = st.channels[ch].vdiv / st.channels[ch].attn;
      const steps = info.vdiv_steps;
      const i = nearestIdx(steps, cur) + (+b.dataset.dir);
      if (i >= 0 && i < steps.length) control("vdiv", ch, steps[i] * st.channels[ch].attn);
    });
    const ofst = $('[data-f="ofst"]', card);
    ofst.onchange = () => { const v = parseSI(ofst.value); if (isFinite(v)) control("ofst", ch, v); };
    $('[data-f="ofst0"]', card).onclick = () => control("ofst", ch, 0);
    $$('[data-f="cpl"] button', card).forEach(b => b.onclick = () => control("cpl", ch, b.dataset.v));
    $('[data-f="attn"]', card).onchange = e => control("attn", ch, parseFloat(e.target.value));
    $('[data-f="bwl"]', card).onchange = e => control("bwl", ch, e.target.checked);
    $('[data-f="invert"]', card).onchange = e => control("invert", ch, e.target.checked);
  }
}

function renderState() {
  if (!st) return;
  for (const ch of info.channels) {
    const c = st.channels[ch];
    const card = $(`.card[data-ch="${ch}"]`);
    card.classList.toggle("off", !c.on);
    $('[data-f="on"]', card).checked = c.on;
    $('[data-v="vdiv"]', card).textContent = si(c.vdiv, c.unit || "V", 3) + "/";
    const ofst = $('[data-f="ofst"]', card);
    if (document.activeElement !== ofst) ofst.value = si(c.ofst, "V");
    $$('[data-f="cpl"] button', card).forEach(b => b.classList.toggle("on", b.dataset.v === c.cpl));
    const sel = $('[data-f="attn"]', card);
    if (document.activeElement !== sel) sel.value = String(c.attn);
    $('[data-f="bwl"]', card).checked = c.bwl;
    $('[data-f="invert"]', card).checked = c.invert;
  }
  const aq = st.acquire;
  const keep = el => document.activeElement === el;  // don't fight an open dropdown
  if (!keep($("#acqMode"))) $("#acqMode").value = aq.mode;
  $("#avgRow").hidden = aq.mode !== "AVERAGE";
  if (!keep($("#acqAvg"))) $("#acqAvg").value = String(aq.averages);
  const ms = $("#acqMsiz");
  if (!keep(ms)) {
    if (ms.dataset.opts !== aq.msiz_options.join()) {
      ms.innerHTML = aq.msiz_options.map(o => `<option>${o}</option>`).join("");
      ms.dataset.opts = aq.msiz_options.join();
    }
    ms.value = aq.msiz;
  }
  $$("#acqSinx button").forEach(b => b.classList.toggle("on", (b.dataset.v === "1") === aq.sinx));
  const tb = st.timebase;
  $("#tdiv").textContent = si(tb.tdiv, "s", 3) + "/";
  const dl = $("#delay");
  if (document.activeElement !== dl) dl.value = si(tb.delay, "s");
  $("#acq").textContent = `${si(tb.sara, "Sa/s", 3)} · mem ${tb.msiz} · ${tb.acqw.toLowerCase()}`;

  const tr = st.trigger;
  if (tr.mode === "AUTO" || tr.mode === "NORM") lastRunMode = tr.mode;
  const src = $("#trigSrc");
  if (document.activeElement !== src) src.value = tr.source;
  $$("#trigSlope button").forEach(b => b.classList.toggle("on", b.dataset.v === tr.slope));
  const lv = $("#trigLevel");
  if (document.activeElement !== lv) lv.value = tr.level != null ? si(tr.level, "V") : "";
  $$("#trigMode button").forEach(b => b.classList.toggle("on", b.dataset.v === tr.mode));

  const badge = $("#status");
  const s = tr.status || "";
  badge.textContent = s;
  badge.className = "badge " + (/stop/i.test(s) ? "stop" : /trig/i.test(s) ? "trig" : /ready|arm|auto/i.test(s) ? "wait" : "");

  const on = info.channels.filter(ch => st.channels[ch].on);
  $("#dlCsv").href = `/api/export.csv?ch=${(on.length ? on : ["C1"]).join(",")}`;
}

// -------------------------------------------------------------------- plot
const canvas = $("#plot");
const ctx = canvas.getContext("2d");

function plotGeom() {
  const r = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const w = Math.round(r.width * dpr), h = Math.round(r.height * dpr);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  return { w, h, dpr, cssW: r.width, cssH: r.height };
}
function screenT0() { return -st.timebase.delay - st.timebase.tdiv * HDIV / 2; }
function tToX(t, g) { return (t - screenT0()) / (st.timebase.tdiv * HDIV) * g.w; }
function xToT(x, g) { return screenT0() + x / g.w * st.timebase.tdiv * HDIV; }
function vToY(v, ch, g) {
  const c = st.channels[ch];
  return g.h / 2 - (v + c.ofst) / c.vdiv * (g.h / VDIV);
}
function yToV(y, ch, g) {
  const c = st.channels[ch];
  return (g.h / 2 - y) / (g.h / VDIV) * c.vdiv - c.ofst;
}

function drawGrid(g) {
  ctx.fillStyle = "#000"; ctx.fillRect(0, 0, g.w, g.h);
  ctx.lineWidth = 1;
  ctx.strokeStyle = "rgba(255,255,255,.09)";
  ctx.beginPath();
  for (let i = 1; i < HDIV; i++) { const x = Math.round(i * g.w / HDIV) + .5; ctx.moveTo(x, 0); ctx.lineTo(x, g.h); }
  for (let i = 1; i < VDIV; i++) { const y = Math.round(i * g.h / VDIV) + .5; ctx.moveTo(0, y); ctx.lineTo(g.w, y); }
  ctx.stroke();
  // center axes with minor ticks
  ctx.strokeStyle = "rgba(255,255,255,.25)";
  ctx.beginPath();
  const cx = Math.round(g.w / 2) + .5, cy = Math.round(g.h / 2) + .5;
  ctx.moveTo(cx, 0); ctx.lineTo(cx, g.h); ctx.moveTo(0, cy); ctx.lineTo(g.w, cy);
  const tk = 4 * g.dpr;
  for (let i = 0; i < HDIV * 5; i++) { const x = Math.round(i * g.w / HDIV / 5) + .5; ctx.moveTo(x, cy - tk); ctx.lineTo(x, cy + tk); }
  for (let i = 0; i < VDIV * 5; i++) { const y = Math.round(i * g.h / VDIV / 5) + .5; ctx.moveTo(cx - tk, y); ctx.lineTo(cx + tk, y); }
  ctx.stroke();
}

function drawTraces(g) {
  if (!wave) return;
  for (const [ch, d] of Object.entries(wave.channels)) {
    if (!st.channels[ch]?.on) continue;
    ctx.strokeStyle = COLORS[ch];
    ctx.lineWidth = 1.25 * g.dpr;
    ctx.lineJoin = "round";
    ctx.beginPath();
    const { idx, v, t0, dt } = d;
    for (let i = 0; i < idx.length; i++) {
      const x = tToX(t0 + idx[i] * dt, g), y = vToY(v[i], ch, g);
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.stroke();
  }
}

function drawMarkers(g) {
  const s = 7 * g.dpr;
  ctx.font = `${11 * g.dpr}px ui-monospace, Menlo, monospace`;
  // channel ground markers (left edge)
  for (const ch of info.channels) {
    const c = st.channels[ch];
    if (!c.on) continue;
    const y = Math.max(s, Math.min(g.h - s, vToY(0, ch, g)));
    ctx.fillStyle = COLORS[ch];
    ctx.beginPath(); ctx.moveTo(0, y - s); ctx.lineTo(s * 1.4, y); ctx.lineTo(0, y + s); ctx.fill();
    ctx.fillStyle = "#000"; ctx.fillText(ch[1], 1 * g.dpr, y + 4 * g.dpr);
  }
  // trigger position (top)
  const tx = tToX(0, g);
  if (tx >= 0 && tx <= g.w) {
    ctx.fillStyle = "#ff8a1f";
    ctx.beginPath(); ctx.moveTo(tx - s, 0); ctx.lineTo(tx + s, 0); ctx.lineTo(tx, s * 1.4); ctx.fill();
  }
  // trigger level (right edge)
  const tr = st.trigger;
  const level = trigDrag ?? tr.level;
  if (level != null && st.channels[tr.source]?.on) {
    const y = vToY(level, tr.source, g);
    if (y >= 0 && y <= g.h) {
      ctx.fillStyle = "#ff8a1f";
      ctx.beginPath(); ctx.moveTo(g.w, y - s); ctx.lineTo(g.w - s * 1.4, y); ctx.lineTo(g.w, y + s); ctx.fill();
      ctx.setLineDash([4 * g.dpr, 4 * g.dpr]);
      ctx.strokeStyle = trigDrag != null ? "rgba(255,138,31,.9)" : "rgba(255,138,31,.35)";
      ctx.lineWidth = g.dpr;
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(g.w, y); ctx.stroke();
      ctx.setLineDash([]);
      if (trigDrag != null) {
        ctx.fillStyle = "#ff8a1f"; ctx.textAlign = "right";
        ctx.fillText(`T ${si(trigDrag, "V")}`, g.w - 16 * g.dpr, y - 6 * g.dpr);
        ctx.textAlign = "left";
      }
    }
  }
  // info labels
  ctx.fillStyle = "rgba(255,255,255,.55)";
  ctx.textAlign = "right";
  ctx.fillText(`${si(st.timebase.tdiv, "s", 3)}/div`, g.w - 8 * g.dpr, g.h - 8 * g.dpr);
  ctx.textAlign = "left";
  let lx = 14 * g.dpr;
  for (const ch of info.channels) {
    const c = st.channels[ch];
    if (!c.on) continue;
    ctx.fillStyle = COLORS[ch];
    const txt = `${NAMES[ch]} ${si(c.vdiv, "V", 3)}/div`;
    ctx.fillText(txt, lx, g.h - 8 * g.dpr);
    lx += ctx.measureText(txt).width + 16 * g.dpr;
  }
}

function sampleAt(ch, t) {
  const d = wave?.channels[ch];
  if (!d) return null;
  const k = (t - d.t0) / d.dt;
  // idx is sorted; binary search
  let lo = 0, hi = d.idx.length - 1;
  if (k <= d.idx[0]) return d.v[0];
  if (k >= d.idx[hi]) return d.v[hi];
  while (hi - lo > 1) { const m = (lo + hi) >> 1; d.idx[m] <= k ? lo = m : hi = m; }
  const f = (k - d.idx[lo]) / ((d.idx[hi] - d.idx[lo]) || 1);
  return d.v[lo] + (d.v[hi] - d.v[lo]) * f;
}

function drawCursors(g) {
  const cols = ["#5fd7ff", "#9dff6a"];
  cursors.forEach((t, i) => {
    const x = Math.round(tToX(t, g)) + .5;
    ctx.strokeStyle = cols[i]; ctx.lineWidth = g.dpr;
    ctx.setLineDash([6 * g.dpr, 4 * g.dpr]);
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, g.h); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = cols[i];
    ctx.font = `bold ${11 * g.dpr}px ui-monospace, Menlo, monospace`;
    ctx.fillText(i ? "B" : "A", x + 4 * g.dpr, 14 * g.dpr);
  });
  if (hoverX !== null) {
    const x = Math.round(hoverX * g.dpr) + .5;
    ctx.strokeStyle = "rgba(255,255,255,.3)"; ctx.lineWidth = g.dpr;
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, g.h); ctx.stroke();
  }
}

function draw() {
  if (!st || view !== "wave") return;
  const g = plotGeom();
  drawGrid(g);
  drawTraces(g);
  drawMarkers(g);
  drawCursors(g);
  updateReadouts(g);
}

function updateReadouts(g) {
  const ro = $("#readout");
  const on = info.channels.filter(ch => st.channels[ch].on && wave?.channels[ch]);
  if (hoverX !== null && on.length) {
    const t = xToT(hoverX * g.dpr, g);
    ro.hidden = false;
    ro.textContent = [`t  ${si(t, "s")}`, ...on.map(ch => `${NAMES[ch]} ${si(sampleAt(ch, t), "V")}`)].join("\n");
  } else ro.hidden = true;

  const ci = $("#cursorInfo");
  if (!cursors.length) {
    ci.innerHTML = "Клик по графику ставит курсор A, второй клик курсор B, Esc сбрасывает";
    return;
  }
  const parts = cursors.map((t, i) => `${"AB"[i]}: <b>${si(t, "s")}</b>`);
  if (cursors.length === 2) {
    const dt = cursors[1] - cursors[0];
    parts.push(`Δt <b>${si(Math.abs(dt), "s")}</b>`, `1/Δt <b>${si(1 / Math.abs(dt), "Hz")}</b>`);
    for (const ch of on) {
      const dv = sampleAt(ch, cursors[1]) - sampleAt(ch, cursors[0]);
      parts.push(`<span style="color:${COLORS[ch]}">ΔV${ch[1]}</span> <b>${si(dv, "V")}</b>`);
    }
  }
  ci.innerHTML = parts.join(" &nbsp; ");
}

// ------------------------------------------------- drag the trigger level
// Grab the dashed level line (or its marker on the right) and drag. One write
// on release: this firmware's SCPI dies after ~100 rapid writes.
function nearTrigLevel(e) {
  const tr = st?.trigger;
  if (!tr || tr.level == null || !st.channels[tr.source]?.on) return false;
  const g = plotGeom();
  const y = vToY(tr.level, tr.source, g) / g.dpr;
  return Math.abs(e.offsetY - y) <= 6 || (e.offsetX > g.cssW - 16 && Math.abs(e.offsetY - y) <= 10);
}
function levelAt(e) {
  const g = plotGeom(), c = st.channels[st.trigger.source];
  const y = Math.max(0, Math.min(g.h, e.offsetY * g.dpr));
  const step = c.vdiv / 25;  // 1/25 div, the scope's own knob step
  return +(Math.round(yToV(y, st.trigger.source, g) / step) * step).toPrecision(4);
}
canvas.addEventListener("pointerdown", e => {
  if (e.button !== 0 || view !== "wave" || !nearTrigLevel(e)) return;
  canvas.setPointerCapture(e.pointerId);
  trigDrag = levelAt(e);
  dragged = false;
  e.preventDefault();
  draw();
});
canvas.addEventListener("pointermove", e => {
  if (trigDrag == null) {
    canvas.style.cursor = nearTrigLevel(e) ? "ns-resize" : "";
    return;
  }
  trigDrag = levelAt(e);
  dragged = true;
  draw();
});
async function endTrigDrag(e, commit) {
  if (trigDrag == null) return;
  const v = trigDrag, src = st.trigger.source;
  if (canvas.hasPointerCapture(e.pointerId)) canvas.releasePointerCapture(e.pointerId);
  if (commit && dragged && v !== st.trigger.level) {
    await control("trig_level", src, v);  // refreshes state
  }
  trigDrag = null;
  draw();
}
canvas.addEventListener("pointerup", e => endTrigDrag(e, true));
canvas.addEventListener("pointercancel", e => endTrigDrag(e, false));

canvas.addEventListener("mousemove", e => {
  hoverX = e.offsetX; draw();
});
canvas.addEventListener("mouseleave", () => { hoverX = null; draw(); });
canvas.addEventListener("click", e => {
  if (!st) return;
  if (dragged) { dragged = false; return; }  // that was a trigger drag
  if (trigDrag != null || nearTrigLevel(e)) return;
  const t = xToT(e.offsetX * (window.devicePixelRatio || 1), plotGeom());
  if (cursors.length >= 2) cursors = [];
  cursors.push(t);
  draw();
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") { cursors = []; draw(); }
});
new ResizeObserver(() => draw()).observe(canvas);

// ------------------------------------------------------------- measurements
async function refreshMeasure() {
  if (!st) return;
  const on = info.channels.filter(ch => st.channels[ch].on);
  const res = await Promise.all(on.map(ch => api(`/api/measure/${ch}`).catch(() => null)));
  const host = $("#meas");
  host.innerHTML = "";
  on.forEach((ch, i) => {
    const m = res[i];
    if (!m || !Object.keys(m).length) return;  // channel was off on the scope
    for (const [k, u] of MEAS_KEYS) {
      const div = document.createElement("div");
      div.className = "m";
      div.style.setProperty("--c", COLORS[ch]);
      const val = m[k];
      const txt = u === "%" ? (val == null ? "—" : `${val.toFixed(2)} %`) : si(val, u);
      div.innerHTML = `<div class="k">${NAMES[ch]} ${k}</div><div class="v mono">${txt}</div>`;
      host.appendChild(div);
    }
  });
}

// ------------------------------------------------------------------- loops
let offline = false;
function setOffline(v) {
  if (v === offline) return;
  offline = v;
  document.body.classList.toggle("offline", v);
  if (v) {
    wave = null;
    $("#meas").innerHTML = "";
    const b = $("#status"); b.textContent = "Оффлайн"; b.className = "badge stop";
    showErr("Осциллограф недоступен (выключен?). Подключусь сам, как только он появится.");
    draw();
  } else {
    showErr(null);
    refreshIdn();
  }
}
async function refreshIdn() {
  try {
    const i = await api("/api/info");
    if (i.idn) {
      info.idn = i.idn;
      $("#idn").textContent = `${i.idn} @ ${i.host}`;
      document.title = `SDS Web · ${i.idn.split(",")[1] || ""}`;
    }
  } catch (_) { /* next state poll will tell */ }
}
async function refreshState() {
  try { st = await api("/api/state"); setOffline(false); renderState(); }
  catch (e) {
    // any failure to reach the scope (or our server) = offline mode
    setOffline(true);
  }
}

let frames = 0, fpsT = performance.now();
function tickFps() {
  frames++;
  const now = performance.now();
  if (now - fpsT > 1000) {
    $("#fps").textContent = `${(frames * 1000 / (now - fpsT)).toFixed(1)} fps`;
    frames = 0; fpsT = now;
  }
}

async function waveLoop() {
  while (true) {
    const live = $("#live").checked && !document.hidden && !offline;
    if (live && st && view === "wave") {
      const on = info.channels.filter(ch => st.channels[ch].on);
      if (on.length) {
        try {
          const pts = Math.min(4000, Math.max(500, Math.round(canvas.getBoundingClientRect().width)));
          wave = await api(`/api/waveform?ch=${on.join(",")}&points=${pts}`);
          if (lastErr) showErr(null);
          tickFps();
        } catch (e) { await refreshState(); await sleep(1000); }
      } else wave = null;
      draw();
    } else if (live && view === "screen") {
      await loadScreen();
      tickFps();
    }
    // screen mirror is cached server-side for 300 ms; polling faster is pointless
    await sleep(!live ? 300 : view === "screen" ? 300 : 30);
  }
}
function loadScreen() {
  return new Promise(res => {
    const img = $("#screenImg");
    const n = new Image();
    n.onload = () => { img.src = n.src; if (lastErr) showErr(null); res(); };
    n.onerror = () => { refreshState().then(() => setTimeout(res, 1000)); };
    n.src = `/api/screen.png?t=${Date.now()}`;
  });
}
async function slowLoop() {
  while (true) {
    if (!document.hidden) {
      await refreshState();
      if (view === "wave" && !offline) await refreshMeasure();
    }
    await sleep(offline ? 2000 : 1000);
  }
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

// ------------------------------------------------------------------- wiring
function wire() {
  $$("[data-act]").forEach(b => b.onclick = () => {
    const a = b.dataset.act;
    if (a === "run") return control("run", null, lastRunMode);
    control(a);
  });
  $$('[data-step="tdiv"]').forEach(b => b.onclick = () => {
    const steps = info.tdiv_steps;
    const i = nearestIdx(steps, st.timebase.tdiv) + (+b.dataset.dir);
    if (i >= 0 && i < steps.length) control("tdiv", null, steps[i]);
  });
  $("#delay").onchange = e => { const v = parseSI(e.target.value); if (isFinite(v)) control("delay", null, v); };
  $("#trigSrc").onchange = e => control("trig_source", null, e.target.value);
  $("#acqMode").onchange = e => control("acq_mode", null, e.target.value);
  $("#acqAvg").onchange = e => control("averages", null, parseInt(e.target.value, 10));
  $("#acqMsiz").onchange = e => control("msiz", null, e.target.value);
  $$("#acqSinx button").forEach(b => b.onclick = () => control("sinx", null, b.dataset.v === "1"));
  $$("#trigSlope button").forEach(b => b.onclick = () => control("trig_slope", st.trigger.source, b.dataset.v));
  $("#trigLevel").onchange = e => { const v = parseSI(e.target.value); if (isFinite(v)) control("trig_level", st.trigger.source, v); };
  $$("#trigMode button").forEach(b => b.onclick = () => control("run", null, b.dataset.v));

  $$(".tab[data-view]").forEach(t => t.onclick = () => {
    view = t.dataset.view;
    $$(".tab[data-view]").forEach(x => x.classList.toggle("active", x === t));
    canvas.hidden = view !== "wave";
    $("#screenImg").hidden = view !== "screen";
    $("#meas").hidden = view !== "wave";
    $("#cursorInfo").style.visibility = view === "wave" ? "" : "hidden";
    if (view === "screen") loadScreen(); else draw();
  });

  if (!info.console) $("#consoleCard").hidden = true;
  $("#consoleForm").onsubmit = async e => {
    e.preventDefault();
    const inp = $("#consoleIn"), out = $("#consoleOut");
    const cmd = inp.value.trim();
    if (!cmd) return;
    const line = document.createElement("div");
    try {
      const r = await api("/api/scpi", {
        method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ cmd }),
      });
      line.innerHTML = `<span class="q"></span>\n<span></span>`;
      line.children[0].textContent = "> " + cmd;
      line.children[1].textContent = r.reply || "(ok)";
    } catch (err) {
      line.innerHTML = `<span class="q"></span>\n<span class="e"></span>`;
      line.children[0].textContent = "> " + cmd;
      line.children[1].textContent = err.message;
    }
    out.appendChild(line);
    out.scrollTop = out.scrollHeight;
    inp.select();
    refreshState();
  };
}

async function main() {
  // /api/info answers even with the scope off (idn: null)
  while (!info) {
    try { info = await api("/api/info"); }
    catch (e) { showErr("Сервер недоступен: " + e.message); await sleep(2000); }
  }
  showErr(null);
  $("#idn").textContent = info.idn ? `${info.idn} @ ${info.host}` : `${info.host}`;
  if (info.idn) document.title = `SDS Web · ${info.idn.split(",")[1] || ""}`;
  buildChannelCards();
  wire();
  await refreshState();
  slowLoop();
  waveLoop();
}
main();
