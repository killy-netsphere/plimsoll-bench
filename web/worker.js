// Plimsoll Bench — the measuring worker. The request, the stream and the clock live here, off the page's main thread:
// browsers slow a hidden tab's timers and rendering, not its dedicated workers' network reads. A heartbeat checks that
// claim on every run instead of trusting it: if this worker's own event loop stalls, the run is void.
"use strict";
const BEAT = 50;
let beatT = 0, lagMax = 0, lags = 0, reqLag = 0, beat = null;
function beatStart() { lagMax = 0; lags = 0; beatT = performance.now(); clearInterval(beat);
  beat = setInterval(() => { const now = performance.now(), l = now - beatT - BEAT; if (l > lagMax) lagMax = l; if (l > reqLag) reqLag = l; if (l > 100) lags++; beatT = now; }, BEAT); }
const r2 = x => x == null ? null : Math.round(x * 100) / 100;
function quant(v, q) { v = v.slice().sort((a, b) => a - b); if (!v.length) return null; const k = (v.length - 1) * q, f = Math.floor(k), c = Math.min(f + 1, v.length - 1); return v[f] + (v[c] - v[f]) * (k - f); }

async function chat(id, url, body) {
  const t0 = performance.now(); reqLag = 0;
  const r = await fetch(url + "/v1/chat/completions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error("HTTP " + r.status + " " + (await r.text()).slice(0, 200));
  const rd = r.body.getReader(), dec = new TextDecoder();
  let buf = "", first = null, last = null, usage = null, timings = null, events = 0, finish = null, pend = "", pendN = 0, sentT = 0;
  const gaps = [], text = [], vis = [];
  for (;;) {
    const { value, done } = await rd.read(); if (done) break;
    const now = performance.now(); buf += dec.decode(value, { stream: true }); let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
      if (!line.startsWith("data:") || line === "data: [DONE]") continue;
      const ev = JSON.parse(line.slice(5)); usage = ev.usage || usage; timings = ev.timings || timings;
      for (const ch of ev.choices || []) { const d = ch.delta || {}; finish = ch.finish_reason || finish;
        const cc = d.content || "", rc = d.reasoning_content || d.reasoning || "";
        if (cc || rc) { if (last != null) gaps.push(now - last); first = first ?? now; last = now; events++; text.push(rc + cc); vis.push(cc); pend += rc + cc; pendN++; } }
    }
    // the page draws from these; batched so a fast stream costs the page one message per ~30 ms, not one per token
    if (pendN && (now - sentT > 30 || first === now)) { postMessage({ id, tok: pendN, s: pend, el: now - first, gen: events }); pend = ""; pendN = 0; sentT = now; }
  }
  const u = usage || {}; let cached = timings ? timings.cache_n : undefined; if (cached == null) cached = (u.prompt_tokens_details || {}).cached_tokens;
  return { prompt_tokens: u.prompt_tokens ?? null, completion_tokens: u.completion_tokens ?? null, cached: cached ?? null,
    ttft_ms: first == null ? null : r2(first - t0), decode_s: first == null ? null : (last - first) / 1000, events, finish,
    gap_p50_ms: gaps.length ? r2(quant(gaps, .5)) : null, gap_p99_ms: gaps.length ? r2(quant(gaps, .99)) : null,
    server: timings ? { prompt_per_second: timings.prompt_per_second, predicted_per_second: timings.predicted_per_second } : null,
    worker_lag_ms: r2(reqLag), _text: text.join(""), _visible: vis.join("") };
}

onmessage = async e => {
  const m = e.data;
  if (m.op === "start") { beatStart(); postMessage({ id: m.id, ok: true }); return; }
  if (m.op === "stop") { clearInterval(beat); postMessage({ id: m.id, ok: true, lag_max_ms: r2(lagMax), lags_over_100ms: lags }); return; }
  if (m.op === "chat") { try { postMessage({ id: m.id, ok: true, result: await chat(m.id, m.url, m.body) }); }
    catch (err) { postMessage({ id: m.id, ok: false, error: String(err && err.message || err) }); } }
};
