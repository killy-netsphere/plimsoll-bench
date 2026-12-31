/* Plimsoll card — one renderer for the CLI's card.html, the web runner and the site. A pure function of the receipt:
   every number drawn is read from receipt.cells / .concurrency / .derived, never recomputed differently.
   The ring is one second of writing: one ray for each token a second (or for a stated number of them). Gold = writing, pale = reading,
   red = something went wrong. Type: Source Serif 4, Source Sans 3 and Barlow where the page provides them (the site and the runner on
   it do), so a card looks the same on every system; the CLI's offline card.html falls back to the system faces named after them. */
(function (root) {
"use strict";
const NS = "http://www.w3.org/2000/svg", TAU = Math.PI * 2;
const C = { ground: "#060504", ink: "#F7F0DF", ink2: "#B3A88F", ink3: "#8F846F", rule: "#2B2720", gold: "#F0B94A", lost: "#4B3A20", pale: "#D9CDB3", alarm: "#FF6A48" };
const SERIF = '"Source Serif 4","Sitka Banner",Georgia,serif', SANS = '"Source Sans 3","Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,Helvetica,Arial,sans-serif', NUM = 'Barlow,Bahnschrift,"DIN Alternate","Segoe UI",system-ui,sans-serif';
const CSS = `
.pl-card{position:relative;width:1080px;height:1350px;overflow:hidden;background:${C.ground};color:${C.ink};font:400 19px/1.4 ${SANS};letter-spacing:0;text-align:left;text-transform:none;font-variant-numeric:lining-nums}
.pl-card *{box-sizing:border-box;margin:0;padding:0}
.pl-card:before{content:"";position:absolute;inset:0;background:radial-gradient(620px 560px at 294px 590px,#21180d 0,#110c07 48%,rgba(6,5,4,0) 100%)}
.pl-page{position:absolute;left:64px;right:64px;top:46px;bottom:42px;display:flex;flex-direction:column}
.pl-top{display:flex;justify-content:space-between;align-items:center;font-size:17px;line-height:1;color:${C.ink2}}
.pl-top .l{display:flex;align-items:center;gap:13px;letter-spacing:.2em;color:${C.ink};font-size:16px}
.pl-gpu{margin-top:30px;font:400 68px/1.08 ${SERIF};letter-spacing:-.02em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pl-model{margin-top:4px;font:400 36px/1.22 ${SERIF};letter-spacing:-.01em;color:${C.gold};white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pl-run{margin-top:10px;color:${C.ink2};font-size:20px;line-height:1.36;text-wrap:pretty;overflow-wrap:anywhere}
.pl-note{margin-top:6px;color:${C.gold};font-size:18.5px;line-height:1.36;text-wrap:pretty}.pl-note.bad{color:${C.alarm};font-size:22px}
.pl-mid{flex:1 1 0;min-height:300px;margin-top:12px;display:flex;align-items:center;gap:52px}
.pl-ring{flex:0 0 auto;height:100%;max-height:452px;aspect-ratio:1}.pl-ring svg{display:block;width:100%;height:100%;overflow:visible}
.pl-times{flex:1 1 0;min-width:0}.pl-times>div{display:grid;grid-template-columns:172px 1fr;align-items:center;column-gap:20px;padding:13px 0;border-top:1px solid ${C.rule}}.pl-times>div:first-child{border-top:0}
.pl-times b{font:600 58px/1 ${NUM};color:${C.ink};white-space:nowrap}.pl-times b.no{color:${C.ink3}}.pl-times span{font:400 27px/1.18 ${SERIF}}.pl-times small{display:block;font:400 17px/1.35 ${SANS};color:${C.ink2};margin-top:2px}
.pl-times p{border-top:1px solid ${C.rule};padding-top:14px;color:${C.ink3};font-size:17px;line-height:1.38;text-wrap:pretty}
.pl-two{display:grid;grid-template-columns:1fr 1fr;column-gap:48px;margin-top:20px}.pl-two>div{border-top:1px solid ${C.rule};padding-top:15px;min-width:0}.pl-two .all{grid-column:1/-1}
.pl-h{font:400 28px/1.1 ${SERIF};white-space:nowrap}.pl-h span{font:400 17px/1 ${SANS};color:${C.ink2};margin-left:9px}.pl-s{margin-top:5px;color:${C.ink3};font-size:17px;line-height:1.3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pl-cut{grid-column:1/-1;border:0!important;padding:0!important;margin-top:4px;color:${C.ink3};font-size:15.5px;line-height:1.3}
.pl-two svg{display:block;width:100%;height:auto;overflow:visible}.pl-card svg text{font-family:${SANS}}.pl-card svg text.pl-num{font-family:${NUM};font-weight:600}
.pl-foot{display:flex;justify-content:space-between;align-items:baseline;margin-top:20px;border-top:1px solid ${C.rule};padding-top:14px;color:${C.ink3};font-size:16.5px;line-height:1.2}
.pl-foot b{font-weight:400;color:${C.ink2}}
.pl-void{position:absolute;left:50%;top:72%;transform:translate(-50%,-50%) rotate(-14deg);font:600 330px/1 ${NUM};color:${C.alarm};opacity:.17;letter-spacing:.03em;pointer-events:none}
`;

function el(t, a, p, txt) { const e = document.createElementNS(NS, t); for (const k in a) if (a[k] != null) e.setAttribute(k, a[k]); if (txt != null) e.textContent = txt; if (p) p.appendChild(e); return e; }
function h(t, cls, p, html) { const e = document.createElement(t); if (cls) e.className = cls; if (html != null) e.innerHTML = html; if (p) p.appendChild(e); return e; }
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = v => v == null ? "–" : v >= 100 ? Math.round(v).toLocaleString("en-US") : v >= 10 ? v.toFixed(1) : v.toFixed(2);
const depthTxt = n => n == null ? "?" : n < 200 ? "0" : n >= 1000 ? (n / 1000).toFixed(1).replace(/\.0$/, "") + "K" : String(Math.round(n));
const nominal = n => { if (n == null) return "?"; if (n < 200) return "0"; const k = n / 1024, p = Math.pow(2, Math.round(Math.log2(k))); return Math.abs(k / p - 1) < 0.08 ? p + "K" : depthTxt(n); };   // the length asked for, where the measured one is near it
const day = s => { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(s || ""); return m ? `${+m[3]} ${"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[m[2] - 1]} ${m[1]}` : ""; };

// the parts of a run in words
const KIND = { prose: "", code: " code", json: " JSON", multilingual: " in other languages" };
const inWords = id => { let m;
  if (id === "ttft_short") return "the first word"; if (/^cached_/.test(id)) return "the agent turn"; if ((m = /^prefill_(\d+)k$/.exec(id))) return `reading ${m[1]}K`;
  if ((m = /^decode_([a-z]+)_(\d+)k?$/.exec(id))) return "writing" + (KIND[m[1]] || "") + (m[2] === "0" ? KIND[m[1]] ? "" : " with nothing in front" : ` after ${m[2]}K`);
  if ((m = /^users_(\d+)$/.exec(id))) return m[1] === "1" ? "one user alone" : `${m[1]} users at once`;
  return id; };
// rules a run could not confirm, by the names they have in the receipt
const OPEN = { "bandwidth roofline": "how near it is to the card's memory limit", "cold prefill proven uncached": "that no text was known before", "cached-prefill cell (agent turn)": "that known text is kept", "context limit": "how much text fits",
  "engine identity": "which engine answers", "decode speed does not depend on the length asked for": "that long answers are no faster than short ones", "generated tokens are counted as the server counts a prompt": "the count of written tokens", "an answer arrives as it is written": "that an answer arrives as it is written",
  "a timed prompt is reading, not waiting": "that reading times hold no waiting", "the echo check has been made": "that it repeats text without errors", "deep context is read": "that all of a long text is read",
  "same next token as the reference": "the same next word as the original", "the port is the serving process": "which program is behind the port", "echo canary under concurrency": "right answers with several users at once" };
// why a run is void, in words: the receipt keeps the program's own sentences. Several of one kind become one
const NOTSO = { "decode speed does not depend on the length asked for": "long answers come much faster than short ones, or late and all at once", "an answer arrives as it is written": "the text came in large pieces, so nobody can tell how fast it was written", "generated tokens are counted as the server counts a prompt": "the server reports more tokens than its answers hold",
  "token counts match the reference tokenizer": "the server counts tokens in another way than this model does", "token counts are in a believable range": "the server's token counts cannot be right", "token counts held steady through the run": "the server's token counts changed during the run",
  "same next token as the reference": "its next words are not those of the original model" };
function reasons(list) {
  const out = [], add = (say, x) => { const o = out.find(q => q.say === say); if (!o) out.push({ say, L: x == null ? [] : [x] }); else if (x != null) o.L.push(x); };
  const known = L => `text that should have been new was known already: ${many(L)}`, loops = L => `the answer went in circles twice: ${many(L)}`, loopc = L => `answers went in circles with ${L.length > 1 ? L.slice(0, -1).join(", ") + " and " + L[L.length - 1] : L[0]} users at once`,
    fast = L => `writing came to ${Math.max(...L).toFixed(1)} times what the card's memory allows, and nothing explains it`, stall = L => `the browser held up every try: ${many(L)}`;
  for (const r of list || []) { let m;
    if ((m = /^canary (\d+)\/(\d+)(?:: (.*))?$/.exec(r))) add(() => `only ${m[1]} of ${m[2]} test questions were answered right${m[3] ? `, ${m[3].replace(/(\d+) of (\d+) echoes came back wrong/, "$1 of $2 strings came back changed")}` : ""}`);
    else if ((m = /^cold prefill served from cache in (\w+)/.exec(r))) add(known, inWords(m[1]));
    else if ((m = /^degenerate output in (\w+)/.exec(r))) add(loops, inWords(m[1]));
    else if ((m = /^degenerate output at concurrency (\d+)/.exec(r))) add(loopc, m[1]);
    else if ((m = /^\w+ at ([\d.]+)x the memory-bandwidth ceiling/.exec(r))) add(fast, +m[1]);
    else if ((m = /^every rep of (\w+) stalled/.exec(r))) add(stall, inWords(m[1]));
    else if ((m = /^measuring worker stalled in (\d+) of (\d+) requests/.exec(r))) add(() => `the browser held up ${m[1]} of ${m[2]} requests`);
    else if (/^identical outputs for different prompts/.test(r)) add(() => "different questions got the same answer");
    else if (/^more generated tokens reported than/.test(r)) add(() => "the server reports more tokens than were asked for");
    else if (/^echo canary failed under concurrency/.test(r)) add(() => "strings came back changed with several users at once");
    else if ((m = /^(.*?): NOT SO /.exec(r)) && NOTSO[m[1]]) add(() => NOTSO[m[1]]);
    else add(() => r); }
  return out.map(o => o.say(o.L));
}
const many = (L, n = 3) => L.slice(0, n).join(", ") + (L.length > n ? ` and ${L.length - n} more` : "");

// A one-line field must never lose its end: step the type down until the line fits. Needs the card to be in the page;
// where it is not (nothing to measure), the line keeps its size and its ellipsis.
function fit(e, from, to) {
  if (!e.clientWidth) return true; let s = from;
  while (e.scrollWidth > e.clientWidth && s > to) { s -= 0.5; e.style.fontSize = s + "px"; }
  return e.scrollWidth <= e.clientWidth;
}

function mark(p, size, color) {   // the Plimsoll mark: a ring crossed by its load line
  const s = el("svg", { width: size, height: size, viewBox: "0 0 24 24" }, p);
  el("circle", { cx: 12, cy: 12, r: 8.2, fill: "none", stroke: color, "stroke-width": 2 }, s);
  el("line", { x1: 1, y1: 12, x2: 23, y2: 12, stroke: color, "stroke-width": 2 }, s);
  return s;
}

// how many tokens a second one ray stands for: 1, 2, 5, 10 ... so that no ring holds more than 240 rays
const unitOf = v => { let u = 1; for (const k of [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]) { u = k; if (v / k <= 240) break; } return u; };

// v: tokens a second with no text in front (null: no reading). kept: what is left of it at the longest text measured
function ring(host, v, kept, unit, isVoid) {
  const S = 460, c = S / 2, r = 126, a = r * 1.13, b = 222, svg = el("svg", { viewBox: `0 0 ${S} ${S}` }, host), n = v ? Math.max(1, Math.round(v / unit)) : 0;
  const id = "pl-g" + (ring.k = (ring.k || 0) + 1), tint = isVoid ? C.alarm : C.gold, gr = el("radialGradient", { id }, el("defs", {}, svg));   // the glow is a gradient: no filter, so every browser can turn the card into a picture
  for (const [o, q] of [[0, 0], [0.42, 0], [0.56, isVoid ? .05 : .3], [0.72, isVoid ? .03 : .17], [0.86, .05], [1, 0]]) el("stop", { offset: o, "stop-color": tint, "stop-opacity": q }, gr);
  const hot = el("radialGradient", { id: id + "r", gradientUnits: "userSpaceOnUse", cx: c, cy: c, r: b }, svg.firstChild); for (const [o, q] of [[a / b, "#FFEDC6"], [.8, "#F6CC73"], [1, C.gold]]) el("stop", { offset: o, "stop-color": q }, hot);
  el("circle", { cx: c, cy: c, r: c * 1.16, fill: `url(#${id})` }, svg);
  const left = kept == null ? n : Math.min(n, Math.round(kept / unit)), w = Math.min(7, TAU * a / Math.max(n, 1) * .56), P = (f, th) => (c + f * Math.cos(th)).toFixed(2) + " " + (c + f * Math.sin(th)).toFixed(2);
  const rays = (from, to, len, at) => { let d = ""; for (let i = from; i < to; i++) { const th = -TAU / 4 + TAU * (i + .5) / n; d += `M${P(a, th)}L${P(a + (b - a) * len, th)}`; } if (d) el("path", { d, fill: "none", "stroke-linecap": "round", ...at }, svg); };
  if (isVoid || !n) { let d = ""; for (let i = 0; i < 96; i++) { const th = TAU * i / 96; d += `M${P(a, th)}L${P(a + (b - a) * .3, th)}`; } el("path", { d, fill: "none", stroke: isVoid ? C.alarm : C.lost, "stroke-opacity": isVoid ? .55 : 1, "stroke-width": 3, "stroke-linecap": "round" }, svg); }
  else { rays(left, n, .96, { stroke: C.lost, "stroke-width": w });
    rays(0, left, 1, { stroke: C.gold, "stroke-width": w * 1.9, "stroke-opacity": .16 }); rays(0, left, 1, { stroke: `url(#${id}r)`, "stroke-width": w }); }
  el("circle", { cx: c, cy: c, r, fill: "#080604", stroke: isVoid ? C.alarm : "#C9A866", "stroke-width": 1.6 }, svg);
  const t = isVoid ? "VOID" : fmt(v), size = t.length > 5 ? 66 : t.length > 4 ? 80 : t.length > 3 ? 92 : 116;
  el("text", { x: c, y: c + size * (isVoid ? .36 : .2), "text-anchor": "middle", "font-size": size, fill: isVoid ? C.alarm : C.ink, class: "pl-num" }, svg, t);
  if (!isVoid) el("text", { x: c, y: c + size * .2 + 38, "text-anchor": "middle", "font-size": 22, fill: C.ink2 }, svg, "tokens a second");
}

// one bar for each reading: its number above it, what it belongs to below, the middle half of its repetitions as a thin line.
// under = up to two short lines below the name, [text, color]
function bars(host, W, H, L, opt) {
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}` }, host), rows = Math.max(0, ...L.map(p => (p.under || []).length)), T = 42, B = 32 + rows * 19, ih = H - T - B, n = Math.max(L.length, opt.min || 4), cw = W / n, top = Math.max(1, ...L.map(p => p.iqr ? Math.max(p.iqr[1], p.v) : p.v));
  const on = opt.ceil && opt.ceil < top * 1.9, max = Math.max(top, on ? opt.ceil * 1.02 : 0), y = v => T + ih - ih * v / max, big = Math.min(27, cw / (Math.max(3, ...L.map(p => fmt(p.v).length)) * .56 + .25));
  el("line", { x1: 0, x2: W, y1: T + ih + .5, y2: T + ih + .5, stroke: C.rule }, svg);
  if (on) el("line", { x1: 0, x2: W, y1: y(opt.ceil), y2: y(opt.ceil), stroke: C.ink2, "stroke-width": 1.8, "stroke-dasharray": "8 7" }, svg);   // the memory-bandwidth roofline: no single-step engine can sit above it
  L.forEach((p, i) => { const x = cw * (i + .5), yy = Math.min(y(p.v), T + ih - 2), w = 11, col = p.bad ? C.alarm : opt.col, ink = p.bad ? C.alarm : opt.ink || C.ink;
    el("path", { d: `M${x - w / 2} ${T + ih}V${yy + w / 2}a${w / 2} ${w / 2} 0 0 1 ${w} 0V${T + ih}z`, fill: col }, svg);
    if (p.iqr && p.iqr[1] > p.iqr[0]) el("line", { x1: x, x2: x, y1: y(p.iqr[0]), y2: y(p.iqr[1]), stroke: opt.ink || C.ink, "stroke-width": 2.5, "stroke-opacity": .8, "stroke-linecap": "round" }, svg);
    const at = { x, y: Math.min(yy, p.iqr ? y(p.iqr[1]) : yy) - 10, "text-anchor": "middle", "font-size": big, class: "pl-num" };
    if (on) el("text", { ...at, fill: C.ground, stroke: C.ground, "stroke-width": 9, "stroke-linejoin": "round" }, svg, fmt(p.v));   // the dashes stop beside a number
    el("text", { ...at, fill: ink }, svg, fmt(p.v));
    el("text", { x, y: T + ih + 24, "text-anchor": "middle", "font-size": 18, fill: C.ink2 }, svg, p.x);
    (p.under || []).forEach(([t, c], k) => t && el("text", { x, y: T + ih + 44 + 19 * k, "text-anchor": "middle", "font-size": 15.5, fill: c }, svg, t)); });
  return on;
}

function render(rec, host) {
  if (!document.getElementById("pl-card-css")) { const s = document.createElement("style"); s.id = "pl-card-css"; s.textContent = CSS; document.head.appendChild(s); }
  host.innerHTML = "";
  const card = h("div", "pl-card", host), page = h("div", "pl-page", card), bad = !!rec.void;
  const cells = rec.cells || [], get = id => cells.find(c => c.id === id);
  const hw = rec.hardware || {}, g = (hw.gpus || [])[0] || {};
  const gpu = hw.source === "read" && (hw.gpus || []).length ? ((hw.gpus.length > 1 ? hw.gpus.length + "× " : "") + (g.name || "").replace(/\((?:TM|R)\)/gi, "").replace(/NVIDIA |AMD |GeForce /g, "").replace(/\s+/g, " ").trim()) : (rec.hardware_declared || "Hardware not declared");
  const model = String(rec.model || "").split(/[\\/]/).pop().replace(/\.gguf$/i, "");
  const eng = `${(rec.server || {}).engine || "engine?"} ${(rec.server || {}).engine_build || ""}`.trim();

  const top = h("div", "pl-top", page), l = h("span", "l", top); mark(l, 24, C.gold); h("span", null, l, "PLIMSOLL");
  h("span", null, top, [`${rec.tier === "full" ? "full" : esc(rec.tier)} test, version ${esc(rec.plimsoll)}`, esc(day(rec.finished || rec.started)), "#" + esc((rec.receipt_sha || "").slice(0, 6))].filter(Boolean).join("&ensp;·&ensp;"));
  const t1 = h("div", "pl-gpu", page, esc(gpu)), t2 = h("div", "pl-model", page, esc(model)); fit(t1, 68, 34); fit(t2, 36, 22);

  const x = rec.request_extra || {}, kw = x.chat_template_kwargs || {};
  const think = kw.reasoning_effort ? "effort " + kw.reasoning_effort : kw.enable_thinking != null ? "thinking " + (kw.enable_thinking ? "on" : "off") : x.reasoning_effort ? "effort " + x.reasoning_effort : "thinking as the server sets it";
  const wa = hw.weights_active || {}, prec = !wa.precision ? "" : (wa.precision_share < 0.95 ? `mostly ${wa.precision} (${Math.round(100 * wa.precision_share)}% of the bytes)` : `${wa.precision} weights`) + (wa.loaded_as ? `, ${wa.loaded_as}` : "");   // read from the weights' own header, never from a file name
  h("div", "pl-run", page, [eng, prec, think, x.temperature == null ? "temperature as the server sets it" : `temperature ${x.temperature}`, `median of ${rec.reps}`, `${rec.canary.passed} of ${rec.canary.of} test questions right`].filter(Boolean).map(esc).join(" · "));

  // what could not be checked, and the conditions that change how a number should be read: all detected by the runner, none recomputed here
  const rl = rec.roofline && rec.roofline.checked ? rec.roofline : null, over = rl ? Math.max(0, ...(rl.cells || []).map(c => c.ratio)) : 0, top1 = rl && (rl.cells || []).find(c => c.ratio === over), weak = (rec.weakened || []).map(r => OPEN[r] || r);
  if (bad) h("div", "pl-note bad", page, esc((R => `Void: ${R.slice(0, 3).join("; ")}${R.length > 3 ? `; and ${R.length - 3} more` : ""}. No number on this card counts.`)(reasons(rec.void))));
  else {
    if (over > 1) h("div", "pl-note", page, esc(`Writing reached ${over.toFixed(2)} times what the card's memory allows one token at a time: ${rl.speculation_in_argv ? "a drafter is in the server's start command" : rl.speculation_declared ? "whoever ran it says a drafter was on, the server does not show it" : top1.status === "speculative" ? "the text came in bursts, as it does with a drafter" : "no reason for it was found"}.`));
    // runs before 0.2.3 left no list: there the number of rounds and the length of the answers say it
    const odd = rec.not_standard !== undefined ? rec.not_standard || [] : [rec.reps && rec.reps !== 5 && `${rec.reps} round${rec.reps === 1 ? "" : "s"} instead of 5`, rec.generated_tokens && rec.generated_tokens !== 512 && `answers of ${rec.generated_tokens} tokens instead of 512`].filter(Boolean);
    if (odd.length) h("div", "pl-note", page, esc(`Not a standard run: ${odd.join(", ")}.`));
    if (weak.length) h("div", "pl-note", page, esc("Not confirmed in this run: " + weak.join(", ") + "."));
    const cond = [], ck = hw.clocks_decode || {}, fell = a => a && a[1] > 0 ? (a[1] - a[0]) / a[1] : 0;
    if (hw.source === "read" && (hw.gpus || []).some(q => q.display_active === "Enabled")) cond.push("the card also drives a screen");
    if (fell(ck.sm_mhz) > 0.05) cond.push(`its core clock fell ${Math.round(100 * fell(ck.sm_mhz))}% while writing`);
    if (fell(ck.mem_mhz) > 0.05) cond.push(`its memory clock fell ${Math.round(100 * fell(ck.mem_mhz))}% while writing`);
    const noisy = cells.filter(c => c.noisy).map(c => inWords(c.id));
    if (noisy.length) cond.push(`uneven even when timed twice: ${many(noisy)}`);
    const none = [...cells.filter(c => c.median == null && c.of).map(c => c.id), ...(rec.concurrency || []).filter(r => r.error).map(r => "users_" + r.c)].map(inWords); if (none.length) cond.push(`no reading for ${many(none)}`);
    const sv = rec.server || {}, way = sv.rtt_ms_median >= 5 ? fmt(sv.rtt_ms_median) : "";   // the way to the server and back is part of every wait for a first word
    if (sv.loopback === false) cond.push("the server was called over the network" + (way && `, where a request that needs no model took ${way} ms`)); else if (way) cond.push(`a request that needs no model took ${way} ms`);
    const stalled = (rec.timing || {}).stalled_rows; if (stalled) cond.push(`${stalled} request${stalled > 1 ? "s" : ""} dropped because the browser stalled`);
    if (cond.length) h("div", "pl-note", page, esc(cond.join(" · ").replace(/^./, c => c.toUpperCase()) + "."));
  }

  // the ring and what it means for three tasks
  const byDepth = (a, b) => a.depth - b.depth;
  const dec = cells.filter(c => c.kind === "decode" && c.cls === "prose" && c.median != null).sort(byDepth), pre = cells.filter(c => c.kind === "prefill" && c.median != null).sort(byDepth);
  const d0 = get("decode_prose_0"), v0 = d0 && d0.median, deep = dec.length ? dec[dec.length - 1] : null, unit = unitOf(v0 || 1), less = v0 && deep && deep !== d0 && Math.round(deep.median / unit) < Math.round(v0 / unit);
  const mid = h("div", "pl-mid", page); ring(h("div", "pl-ring", mid), v0, less ? deep.median : null, unit, bad);
  const d = rec.derived || {}, times = h("div", "pl-times", mid);
  const at = get("cached_2k_on_16k"), far = "longer than this run went", no = { a: !at ? far : !(at.notes || []).includes("no-prefix-cache") ? "no reading" : at.prefix_cached == null ? "the server does not say what it kept" : "the server kept no known text", d: get("prefill_32k") ? "no reading" : far };
  for (const [name, v, sub, why] of [["Chat reply", d.chat_reply_s, "1K tokens in, 300 out", "no reading"], ["Agent turn", d.agent_turn_s, "2K new after 16K known, 1K out", no.a], ["Document answer", d.document_answer_s, "32K tokens in, 200 out", no.d]])
    h("div", null, times, `<b${v == null || bad ? ' class="no"' : ""}>${v == null ? "–" : v.toFixed(1) + " s"}</b><span>${name}<small>${v == null ? why : sub}</small></span>`);
  if (!bad && v0) h("p", null, times, `One ray is ${unit === 1 ? "one token" : unit + " tokens"} a second, with no text in front of the answer.` + (less ? ` The dark ones are lost with ${depthTxt(deep.depth)} tokens in front.` : ""));

  // writing and reading by the length of the text. Where repetitions were left out (missed length, stalled, too short), the number that count stands below
  const quiet = bad ? C.ink3 : null, two = h("div", "pl-two", page), a = h("div", null, two), b = h("div", null, two), ceil = rl && rl.ceiling_tok_s, all = dec.concat(pre), cut = all.some(c => c.n < c.of);
  const point = c => ({ x: nominal(c.depth), v: c.median, iqr: c.iqr, under: cut ? [c.n < c.of ? [`${c.n} of ${c.of}`, bad ? C.ink3 : C.alarm] : [""]] : null }), say = (p, L) => h("div", "pl-s", p, L.filter(Boolean).join(" · ") || "&nbsp;"), tall = cut ? 198 : 186;
  h("div", "pl-h", a, "Writing<span>tokens a second, by tokens in front</span>"); const ws = say(a, [""]);
  const on = bars(a, 452, tall, dec.map(point), { col: quiet || C.gold, ink: quiet, ceil });
  if (ceil) ws.textContent = on ? `dashed: what the card's memory allows, ${fmt(ceil)}` : `the card's memory would allow ${fmt(ceil)}`;
  const ts = get("ttft_short"); h("div", "pl-h", b, "Reading<span>tokens a second, by the length of new text</span>");
  say(b, [ts && ts.median && `first word after ${fmt(ts.median)} ms on a short question`]);
  bars(b, 452, tall, pre.map(point), { col: quiet || C.pale, ink: quiet });
  if (cut && !bad) h("div", "pl-cut", two, "In red: how many of the repetitions count. The others missed the length, stalled or were cut short.");

  // kinds of text with nothing in front: the row a speculative engine moves. Then several users at once
  const conc = (rec.concurrency || []).filter(r => !r.error && r.aggregate_tok_s != null), rg = id => rl && (rl.cells || []).find(c => c.id === id), two2 = h("div", "pl-two", page), k = h("div", conc.length ? null : "all", two2), W = conc.length ? 452 : 952;
  h("div", "pl-h", k, "By kind of text<span>tokens a second, nothing in front</span>");
  // a card reports its power as an average of about a second, so the energy of a shorter answer comes out too low: shown from 2.25 s of writing on
  const secs = (rec.rows || []).filter(r => r.cell === "decode_prose_0" && !r.flag && r.completion_tokens && r.tok_s).map(r => r.completion_tokens / r.tok_s).sort((a, b) => a - b), wh = d0 && d0.tok_per_joule && secs[secs.length >> 1] >= 2.25 ? 1000 / 3600 / d0.tok_per_joule : 0;
  say(k, [d0 && d0.gap_p99_ms != null && `new text every ${fmt(d0.gap_p50_ms)} ms` + (conc.length ? "" : `, 1 in 100 takes over ${fmt(d0.gap_p99_ms)} ms`), wh && `${wh.toFixed(2)} Wh for 1,000 tokens`]);
  const kinds = [["prose", "decode_prose_0"], ["code", "decode_code_0"], ["JSON", "decode_json_0"], ["multilingual", "decode_multilingual_0"]].map(([n, id]) => [n, get(id), rg(id)]), ks = el("svg", { viewBox: `0 0 ${W} 124` }, k), cw = W / 4;
  kinds.forEach(([n, c, q], i) => { const cx = cw * (i + .5), t = c ? fmt(c.median) : "–";
    el("text", { x: cx, y: 56, "text-anchor": "middle", "font-size": Math.min(42, cw / (t.length * .56)), fill: bad ? C.ink3 : C.ink, class: "pl-num" }, ks, t);
    el("text", { x: cx, y: 82, "text-anchor": "middle", "font-size": 18, fill: C.ink2 }, ks, n);
    const more = []; if (c && c.n < c.of) more.push([`${c.n} of ${c.of}`, bad ? C.ink3 : C.alarm]); if (c && c.tokens_per_event > 1.05) more.push([`${c.tokens_per_event.toFixed(2)} ${conc.length ? "" : "tokens "}at a time`, C.ink3]); if (q && q.ratio > 1) more.push([`${q.ratio.toFixed(2)}× the ${conc.length ? "" : "memory "}limit`, bad ? C.ink3 : q.status === "void" ? C.alarm : C.gold]);
    more.forEach(([s, col], j) => el("text", { x: cx, y: 103 + j * 19, "text-anchor": "middle", "font-size": 15.5, fill: col }, ks, s)); });
  if (conc.length) { const u = h("div", null, two2), cutc = conc.some(r => r.flag);   // fewer ran at once than were asked for
     h("div", "pl-h", u, "Users at once<span>tokens a second, all together</span>"); const lim = (rec.concurrency_client || {}).ended === "browser limit"; say(u, cutc ? [lim ? "last line: how many ran at once" : "last line: how many really ran at once", lim && `browser limit: ${conc[conc.length - 1].c}`] : [lim && "the browser gets no more through to this address"]);
    bars(u, 452, cutc ? 152 : 138, conc.map(r => ({ x: String(r.c), v: r.aggregate_tok_s, bad: !bad && !!r.errors, under: [[r.per_user_tok_s != null ? `${fmt(r.per_user_tok_s)} each` : "", C.ink3], ...(cutc ? [[r.flag ? `${r.overlapping} at once` : "", bad ? C.ink3 : C.alarm]] : [])] })), { col: quiet || C.gold, ink: quiet, min: 3 }); }

  const foot = h("div", "pl-foot", page); h("b", null, foot, "Check the receipt: plimsollbench.com/verify"); h("span", null, foot, `receipt ${esc((rec.receipt_sha || "").slice(0, 12))}&ensp;·&ensp;tasks ${esc(rec.workload_sha || "")}`);
  if (bad) h("div", "pl-void", card, "VOID");
  return card;
}
root.PlimsollCard = { render, reasons, inWords, mark, unitOf, COLORS: C };
})(typeof window !== "undefined" ? window : globalThis);
