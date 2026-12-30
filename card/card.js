/* Plimsoll card — one renderer for the CLI's card.html and the web runner. A pure function of the receipt:
   every number drawn is read from receipt.cells / .concurrency / .derived, never recomputed differently.
   Type: IBM Plex where the page provides it (the site and the runner serve it themselves), so a card looks the same on
   every system; the CLI's offline card.html falls back to the system faces named after it. */
(function (root) {
"use strict";
const NS = "http://www.w3.org/2000/svg";
const C = { ground: "#0B0A08", panel: "#141210", ink: "#F5F1E6", ink2: "#A9A190", ink3: "#8B8271", rule: "#2A2419", rule2: "#3B3324",
  amber: "#E0AE3E", alarm: "#D2553A", neon: "#3FE0C8", neonDim: "#1C6A5D" };
const CSS = `
.pl-card{position:relative;width:1080px;height:1350px;overflow:hidden;background:${C.ground};color:${C.ink};font-family:"IBM Plex Sans","Segoe UI Variable Text","Segoe UI",system-ui,sans-serif}
.pl-card *{box-sizing:border-box;margin:0;padding:0}
.pl-grain{position:absolute;inset:0;pointer-events:none;mix-blend-mode:screen;opacity:.5;background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='260' height='260'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 .55  0 0 0 0 .50  0 0 0 0 .40  0 0 0 .05 0'/></filter><rect width='260' height='260' filter='url(%23n)'/></svg>")}
.pl-page{position:absolute;left:72px;right:72px;top:46px;bottom:40px}
.pl-top{display:flex;justify-content:space-between;align-items:center;padding-bottom:12px;border-bottom:1px solid ${C.rule2};font:600 14px/1 "IBM Plex Sans","Segoe UI Variable Small","Segoe UI",system-ui,sans-serif;letter-spacing:.16em;text-transform:uppercase;color:${C.ink3}}
.pl-top .l{display:flex;align-items:center;gap:12px}.pl-top b{color:${C.ink}}
.pl-h1{margin-top:22px;font:400 36px/1.12 "IBM Plex Serif","Sitka Banner",Georgia,serif;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pl-h1 em{font-style:normal;color:${C.amber}}
.pl-dek{margin-top:8px;font:400 18px/1.3 "IBM Plex Sans","Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;color:${C.ink2};white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pl-dek.void{color:${C.alarm}}
.pl-ct{position:absolute;left:0;right:0;display:flex;justify-content:space-between;align-items:baseline;font:700 20px/1 "IBM Plex Sans","Segoe UI Variable Display","Segoe UI",system-ui,sans-serif}
.pl-ct span{font-weight:400;color:${C.ink2}}
.pl-card svg.pl-chart{position:absolute;left:0;overflow:visible}
.pl-card svg text{font-family:"IBM Plex Sans","Segoe UI Variable Text","Segoe UI",system-ui,sans-serif}
.pl-num{font-family:"IBM Plex Sans",Bahnschrift,"DIN Alternate","Segoe UI",system-ui,sans-serif}
.pl-foot{position:absolute;left:0;right:0;bottom:0;display:flex;justify-content:space-between;align-items:baseline;border-top:1px solid ${C.rule2};padding-top:11px;font:400 13.5px/1 "IBM Plex Sans","Segoe UI Variable Small","Segoe UI",system-ui,sans-serif;letter-spacing:.04em;color:${C.ink3}}
.pl-foot b{color:${C.ink};font-weight:700;letter-spacing:.05em}
.pl-void{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%) rotate(-18deg);font:700 300px/1 "IBM Plex Sans",Bahnschrift,"Segoe UI",sans-serif;color:${C.alarm};opacity:.2;letter-spacing:.04em;pointer-events:none}
`;

function el(t, a, p, txt) { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (txt != null) e.textContent = txt; if (p) p.appendChild(e); return e; }
function h(t, cls, p, html) { const e = document.createElement(t); if (cls) e.className = cls; if (html != null) e.innerHTML = html; if (p) p.appendChild(e); return e; }
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = v => v == null ? "–" : v >= 100 ? Math.round(v).toLocaleString("en-US") : v >= 10 ? v.toFixed(1) : v.toFixed(2);
const kk = n => n == null ? "?" : n >= 1000 ? (n / 1000).toFixed(n >= 9950 ? 0 : 1).replace(/\.0$/, "") + "K" : String(Math.round(n));

// A one-line field must never lose its end: step the type down until the line fits. Needs the card to be in the page;
// where it is not (nothing to measure), the line keeps its size and its ellipsis.
function fit(e, from, to) {
  if (!e.clientWidth) return true; let s = from;
  while (e.scrollWidth > e.clientWidth && s > to) { s -= 0.5; e.style.fontSize = s + "px"; }
  return e.scrollWidth <= e.clientWidth;
}

function mark(p, size, color) {   // the Plimsoll mark: a ring crossed by its load line
  const s = el("svg", { width: size, height: size, viewBox: "0 0 24 24" }, p);
  el("circle", { cx: 12, cy: 12, r: 8.2, fill: "none", stroke: color, "stroke-width": 2.2 }, s);
  el("line", { x1: 1, y1: 12, x2: 23, y2: 12, stroke: color, "stroke-width": 2.2 }, s);
  return s;
}

// nice axis steps: 1, 2, 2.5, 5 x 10^n
function nice(vmax, n) { const raw = vmax / n, p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p;
  const step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p; return { step, top: Math.ceil(vmax / step) * step }; }
const tickTxt = v => v >= 1000 ? Math.round(v).toLocaleString("en-US") : String(+v.toFixed(1));
const depthTxt = n => n < 200 ? "0" : n >= 1000 ? (n / 1000).toFixed(1) + "K" : String(Math.round(n));
const nominal = t => t === 0 ? "0" : (t / 1024) + "K";

// x: log depth from D0 (depths under D0 sit at the left edge, labelled 0); y: linear from zero. Every point labelled.
function depthChart(svg, W, H, pts, opt) {
  const L = 70, R = 30, T = 34, B = 40, iw = W - L - R, ih = H - T - B, D0 = 256;
  const dmax = Math.max(opt.xmax, 4096), G = 40, x = d => L + G + (iw - G) * (Math.log(Math.max(d, D0)) - Math.log(D0)) / (Math.log(dmax) - Math.log(D0));
  const dataMax = Math.max(...pts.map(p => (p.iqr ? p.iqr[1] : p.v))), ceilOn = opt.ceil && opt.ceil < dataMax * 2.5;
  const { step, top } = nice(Math.max(dataMax, ceilOn ? opt.ceil : 0) * 1.15, 4), y = v => T + ih - ih * v / top;
  for (let v = 0; v <= top + 1e-9; v += step) { const yy = y(v);
    el("line", { x1: L, x2: W - R, y1: yy, y2: yy, stroke: C.rule, "stroke-width": 1 }, svg);
    el("text", { x: L - 12, y: yy + 5, "text-anchor": "end", "font-size": 14, fill: C.ink3, class: "pl-num" }, svg, tickTxt(v)); }
  for (const t of opt.ticks.filter(t => t <= dmax * 1.02)) {
    el("line", { x1: x(t), x2: x(t), y1: T + ih, y2: T + ih + 6, stroke: C.rule2 }, svg);
    el("text", { x: x(t), y: T + ih + 26, "text-anchor": "middle", "font-size": 15, fill: C.ink3, class: "pl-num" }, svg, nominal(t)); }
  if (opt.ceil) {                                    // the memory-bandwidth roofline: no single-step engine can sit above it
    const cy = ceilOn ? y(opt.ceil) : T - 8;
    if (ceilOn) el("line", { x1: L, x2: W - R, y1: cy, y2: cy, stroke: C.amber, "stroke-width": 2, "stroke-dasharray": "10 7" }, svg);
    el("text", { x: W - R, y: cy - 9, "text-anchor": "end", "font-size": 14, fill: C.amber, class: "pl-num" }, svg,
       `memory-bandwidth ceiling ${fmt(opt.ceil)}${ceilOn ? "" : " (off scale)"}`); }
  if (pts.length > 1) el("polyline", { points: pts.map(p => `${x(p.d)},${y(p.v)}`).join(" "), fill: "none", stroke: C.neon, "stroke-width": 3, "stroke-linejoin": "round" }, svg);
  const placed = [];
  for (const p of pts) {
    const px = x(p.d), py = y(p.v), txt = fmt(p.v), w = txt.length * 14 + 8;
    if (p.iqr && p.iqr[1] > p.iqr[0]) el("line", { x1: px, x2: px, y1: y(p.iqr[0]), y2: y(p.iqr[1]), stroke: C.neon, "stroke-opacity": .35, "stroke-width": 12, "stroke-linecap": "round" }, svg);
    el("circle", { cx: px, cy: py, r: 7, fill: p.flag ? C.alarm : C.neon, stroke: C.ground, "stroke-width": 2.5 }, svg);
    let above = !placed.some(q => q.above && Math.abs(q.x - px) < (q.w + w) / 2 && Math.abs(q.y - py) < 30);
    const ly = above ? py - 17 : py + 34, dy = above ? py + 28 : py + 54;
    const anchor = px > W - R - w / 2 ? "end" : "middle", ax = anchor === "end" ? Math.min(px + 10, W) : px;
    el("text", { x: ax, y: ly, "text-anchor": anchor, "font-size": 24, "font-weight": 700, fill: C.ink, class: "pl-num" }, svg, txt);
    el("text", { x: ax, y: dy, "text-anchor": anchor, "font-size": 13.5, fill: C.ink3, class: "pl-num" }, svg, depthTxt(p.d));
    placed.push({ x: px, y: py, w, above });
  }
}

function concChart(svg, W, H, rows) {
  const L = 70, R = 30, T = 34, B = 52, iw = W - L - R, ih = H - T - B;
  const cmax = Math.max(...rows.map(r => r.c)), G = 40, x = c => L + G + (cmax === 1 ? (iw - G) / 2 : (iw - G) * Math.log2(c) / Math.log2(cmax));
  const { step, top } = nice(Math.max(...rows.map(r => r.aggregate_tok_s || 0)) * 1.15, 3), y = v => T + ih - ih * v / top;
  for (let v = 0; v <= top + 1e-9; v += step) { const yy = y(v);
    el("line", { x1: L, x2: W - R, y1: yy, y2: yy, stroke: C.rule }, svg);
    el("text", { x: L - 12, y: yy + 5, "text-anchor": "end", "font-size": 14, fill: C.ink3, class: "pl-num" }, svg, tickTxt(v)); }
  const per = rows.filter(r => r.per_user_tok_s != null);
  el("polyline", { points: per.map(r => `${x(r.c)},${y(r.per_user_tok_s)}`).join(" "), fill: "none", stroke: C.neonDim, "stroke-width": 2.5, "stroke-dasharray": "7 6" }, svg);
  el("polyline", { points: rows.map(r => `${x(r.c)},${y(r.aggregate_tok_s)}`).join(" "), fill: "none", stroke: C.neon, "stroke-width": 3 }, svg);
  for (const r of rows) {
    const bad = r.flag || r.degenerate || r.errors, px = x(r.c), last = r.c === cmax, anchor = last ? "end" : r.c === 1 && cmax > 1 ? "start" : "middle";
    const ax = last ? px + 10 : r.c === 1 && cmax > 1 ? px - 14 : px;
    el("text", { x: ax, y: T + ih + 24, "text-anchor": anchor, "font-size": 15, fill: C.ink2, class: "pl-num" }, svg, "c=" + r.c);
    if (r.per_user_tok_s != null) el("text", { x: ax, y: T + ih + 44, "text-anchor": anchor, "font-size": 13.5, fill: C.ink3, class: "pl-num" }, svg, fmt(r.per_user_tok_s) + " /user");
    el("circle", { cx: px, cy: y(r.aggregate_tok_s), r: 7, fill: bad ? C.alarm : C.neon, stroke: C.ground, "stroke-width": 2.5 }, svg);
    el("text", { x: ax, y: y(r.aggregate_tok_s) - 16, "text-anchor": anchor, "font-size": 21, "font-weight": 700, fill: bad ? C.alarm : C.ink, class: "pl-num" }, svg, fmt(r.aggregate_tok_s));
    if (r.flag === "serialised") el("text", { x: ax, y: y(r.aggregate_tok_s) - 42, "text-anchor": anchor, "font-size": 13.5, fill: C.alarm }, svg, `only ${r.overlapping}/${r.c} ran at once`);
  }
}

function render(rec, host) {
  if (!document.getElementById("pl-card-css")) { const s = document.createElement("style"); s.id = "pl-card-css"; s.textContent = CSS; document.head.appendChild(s); }
  host.innerHTML = "";
  const card = h("div", "pl-card", host); h("div", "pl-grain", card); const page = h("div", "pl-page", card);
  const cells = rec.cells || [], get = id => cells.find(c => c.id === id);
  const hw = rec.hardware || {}, g = (hw.gpus || [])[0] || {};
  const gpu = hw.source === "read" && (hw.gpus || []).length ? ((hw.gpus.length > 1 ? hw.gpus.length + "× " : "") + (g.name || "").replace(/\((?:TM|R)\)/gi, "").replace(/NVIDIA |AMD |GeForce /g, "").replace(/\s+/g, " ").trim()) : (rec.hardware_declared || "hardware undeclared");
  const model = String(rec.model || "").split(/[\\/]/).pop().replace(/\.gguf$/i, "");
  const eng = `${(rec.server || {}).engine || "engine?"} ${(rec.server || {}).engine_build || ""}`.trim();
  const date = (rec.finished || rec.started || "").slice(0, 10);

  const top = h("div", "pl-top", page); const l = h("span", "l", top); mark(l, 22, C.amber);
  h("span", null, l, `<b>Plimsoll ${esc(rec.plimsoll)}</b>&ensp;·&ensp;${esc(rec.tier)} tier`);
  h("span", null, top, `${esc(date)}&ensp;·&ensp;#${esc((rec.receipt_sha || "").slice(0, 6))}`);
  h("div", "pl-h1", page, `${esc(gpu)} · <em>${esc(model)}</em>`);
  const x = rec.request_extra || {}, kw = x.chat_template_kwargs || {};
  const think = kw.reasoning_effort ? "effort " + kw.reasoning_effort : kw.enable_thinking != null ? "thinking " + (kw.enable_thinking ? "on" : "off") : x.reasoning_effort ? "effort " + x.reasoning_effort : "thinking default";
  const wa = hw.weights_active || {}, prec = (!wa.precision ? "" : wa.precision_share < 0.95 ? ` · mostly ${wa.precision} (${Math.round(100 * wa.precision_share)}% of bytes)` : ` · ${wa.precision} weights`) + (wa.loaded_as ? `, ${wa.loaded_as}` : "");   // read from the weights' own header, never from a file name
  const can = `canary ${rec.canary.passed}/${rec.canary.of}`, run = `${eng}${prec} · ${think} · temp ${x.temperature ?? "default"} · median of ${rec.reps}`;
  const dek = rec.void ? `VOID — ${rec.void[0]}` : `${run} · ${can}`;
  const SHORT = { "bandwidth roofline": "bandwidth ceiling", "cold prefill proven uncached": "cache count", "cached-prefill cell (agent turn)": "prefix reuse", "context limit": "context limit", "engine identity": "engine build" };
  const weak = (rec.weakened || []).map(r => SHORT[r] || r);
  const dekEl = h("div", "pl-dek" + (rec.void ? " void" : ""), page, esc(dek));
  if (!fit(dekEl, 18, 14) && !rec.void) dekEl.textContent = `${can} · ${run}`;   // still too long at the smallest size: the canary count is the part that must stay
  const rl = rec.roofline && rec.roofline.checked ? rec.roofline : null;
  const over = rl ? Math.max(0, ...(rl.cells || []).map(c => c.ratio)) : 0;
  if (!rec.void && over > 1) weak.unshift(`decode ${over.toFixed(1)}× over the memory-bandwidth ceiling (${rl.speculation_in_argv ? "drafter in the server argv" : rl.speculation_declared ? "speculation declared by the submitter, not shown by the server" : "bursts in the stream"})`);
  const showWeak = !rec.void && weak.length;
  if (showWeak) { const w = h("div", "pl-dek", page, esc((over > 1 && !rec.void ? "" : (rec.client === "web" ? "not verifiable from a browser: " : "not verifiable on this engine: ")) + weak.join(" · "))); w.style.color = C.amber; w.style.marginTop = "4px"; }

  // conditions of the run that change how a number should be read — all detected by the runner, none recomputed here
  const cond = [], short = id => id.replace(/^(decode|prefill)_/, "").replace(/_/g, " ");
  if (hw.source === "read" && (hw.gpus || []).some(q => q.display_active === "Enabled")) cond.push("this GPU also drives a display");
  const ck = hw.clocks_decode || {}, fell = a => a && a[1] > 0 ? (a[1] - a[0]) / a[1] : 0;
  if (fell(ck.sm_mhz) > 0.05) cond.push(`core clock fell ${Math.round(100 * fell(ck.sm_mhz))}% during decode`);
  if (fell(ck.mem_mhz) > 0.05) cond.push(`memory clock fell ${Math.round(100 * fell(ck.mem_mhz))}% during decode`);
  const noisy = cells.filter(c => c.noisy).map(c => short(c.id));
  if (noisy.length) cond.push(`still noisy after a re-run: ${noisy.slice(0, 3).join(", ")}${noisy.length > 3 ? ` +${noisy.length - 3}` : ""}`);
  const stalled = (rec.timing || {}).stalled_rows; if (stalled) cond.push(`${stalled} stalled request${stalled > 1 ? "s" : ""} dropped`);
  const showCond = !rec.void && cond.length;
  if (showCond) { const w = h("div", "pl-dek", page, esc("as run: " + cond.join(" · "))); w.style.color = C.amber; w.style.marginTop = "4px"; }
  const nNote = (showWeak ? 1 : 0) + (showCond ? 1 : 0);

  const dec = cells.filter(c => c.kind === "decode" && c.cls === "prose" && c.median != null).map(c => ({ d: c.depth, v: c.median, iqr: c.iqr, flag: c.flags.length }));
  const pre = cells.filter(c => c.kind === "prefill" && c.median != null).map(c => ({ d: c.depth, v: c.median, iqr: c.iqr, flag: c.flags.length }));
  const xmax = Math.max(...dec.map(p => p.d), ...pre.map(p => p.d), 1);
  const ticks = [0, 1024, 4096, 16384, 32768, 65536, 131072];
  const d0 = get("decode_prose_0");
  const hasConc = !!(rec.concurrency && rec.concurrency.length), CH = (hasConc ? 244 : 330) - 14 * nNote;
  let yTop = 150 + 28 * nNote;
  const t1 = h("div", "pl-ct", page); t1.style.top = yTop + "px";
  const side = [];   // smoothness beside the rate: the gap between stream events at depth 0, median and 99th percentile
  if (d0 && d0.gap_p99_ms != null) side.push(`stream gap ${fmt(d0.gap_p50_ms)} ms · p99 ${fmt(d0.gap_p99_ms)} ms`);
  if (d0 && d0.tok_per_joule) side.push(`${fmt(d0.tok_per_joule)} tok/J`);
  t1.innerHTML = `<b>Decode tok/s <span>· by tokens in context</span></b>` + (side.length ? `<span>${side.join(" · ")} @0</span>` : "");
  depthChart(el("svg", { class: "pl-chart", width: 936, height: CH, style: `top:${yTop + 22}px` }, page), 936, CH, dec, { xmax, ticks, ceil: rl && rl.ceiling_tok_s });
  yTop += CH + 38;
  const t2 = h("div", "pl-ct", page); t2.style.top = yTop + "px";
  const ts = get("ttft_short");
  t2.innerHTML = `<b>Prefill tok/s <span>· cold, by tokens in context</span></b>` + (ts && ts.median ? `<span>TTFT ${fmt(ts.median)} ms, short prompt</span>` : "");
  depthChart(el("svg", { class: "pl-chart", width: 936, height: CH, style: `top:${yTop + 22}px` }, page), 936, CH, pre, { xmax, ticks });
  yTop += CH + 38;

  // content classes at depth 0 — the row a speculative engine moves
  const t3 = h("div", "pl-ct", page); t3.style.top = yTop + "px"; t3.innerHTML = `<b>Decode tok/s by content <span>· depth 0</span></b>`;
  const cls = ["prose", "code", "json", "multilingual"].map(k => ({ k, c: get(k === "prose" ? "decode_prose_0" : `decode_${k}_0`) }));
  const strip = el("svg", { class: "pl-chart", width: 936, height: 96, style: `top:${yTop + 26}px` }, page);
  const rg = id => rl && (rl.cells || []).find(c => c.id === id);
  cls.forEach((o, i) => { const cx = 117 + i * 234, g = o.c && rg(o.c.id);
    if (g && g.ratio > 1) el("text", { x: cx, y: 12, "text-anchor": "middle", "font-size": 14, fill: g.status === "void" ? C.alarm : C.amber, class: "pl-num" }, strip,
      `${g.ratio.toFixed(1)}× ceiling`);
    el("text", { x: cx, y: 50, "text-anchor": "middle", "font-size": 46, "font-weight": 700, fill: o.c && o.c.flags.length ? C.alarm : C.ink, class: "pl-num" }, strip, o.c ? fmt(o.c.median) : "–");
    el("text", { x: cx, y: 80, "text-anchor": "middle", "font-size": 16, fill: C.ink2, "letter-spacing": ".08em" }, strip, o.k.toUpperCase() + (o.c && o.c.tokens_per_event > 1.05 ? ` · ${o.c.tokens_per_event.toFixed(2)} tok/event` : "")); });
  yTop += 128;

  if (rec.concurrency && rec.concurrency.length) {
    const t4 = h("div", "pl-ct", page); t4.style.top = yTop + "px";
    t4.innerHTML = `<b>Concurrency <span>· aggregate tok/s · per-user dashed</span></b>`;
    concChart(el("svg", { class: "pl-chart", width: 936, height: 196, style: `top:${yTop + 22}px` }, page), 936, 196, rec.concurrency.filter(r => !r.error));
    yTop += 226;
  }
  // derived task times — big numbers, the answer people want
  const d = rec.derived || {};
  const stats = [["chat reply", d.chat_reply_s, "1K in · 300 out"], ["agent turn", d.agent_turn_s, "2K new on 16K · 1K out"], ["document answer", d.document_answer_s, "32K in · 200 out"]];
  const row = el("svg", { class: "pl-chart", width: 936, height: 110, style: `top:${yTop}px` }, page);
  el("line", { x1: 0, x2: 936, y1: 0, y2: 0, stroke: C.rule2 }, row);
  stats.forEach(([name, v, sub], i) => { const cx = 156 + i * 312;
    el("text", { x: cx, y: 54, "text-anchor": "middle", "font-size": 46, "font-weight": 700, fill: v == null ? C.ink3 : C.amber, class: "pl-num" }, row, v == null ? "–" : v.toFixed(1) + " s");
    el("text", { x: cx, y: 82, "text-anchor": "middle", "font-size": 16, fill: C.ink2, "letter-spacing": ".08em" }, row, name.toUpperCase());
    el("text", { x: cx, y: 102, "text-anchor": "middle", "font-size": 13.5, fill: C.ink3 }, row, sub); });

  const foot = h("div", "pl-foot", page);
  h("b", null, foot, "PLIMSOLL " + esc(rec.plimsoll)); h("span", null, foot, `${esc(eng)} · receipt ${esc((rec.receipt_sha || "").slice(0, 12))} · workload ${esc(rec.workload_sha || "")}`);
  if (rec.void) h("div", "pl-void", card, "VOID");
  return card;
}
root.PlimsollCard = { render, mark, COLORS: C };
})(typeof window !== "undefined" ? window : globalThis);
