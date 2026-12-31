// Plimsoll Bench — the measuring part. The request, the stream and the clock live in this worker, off the page's main thread:
// browsers slow a hidden tab's timers and rendering, not its dedicated workers' network reads. A heartbeat checks that
// claim on every run instead of trusting it: if the event loop that measures stalls, the run is void.
// One case has to run in the page itself: a server without https on another computer, called from a page with https. Chrome and
// Edge let the page do that once the visitor allows it, but never a worker (tried in version 159 of both). So the page loads this
// file too. The beat then comes from the worker, whose timer is not slowed, and is timed where it arrives.
"use strict";
const MEASURE = (say, own) => {   // say: where messages go. own: has a timer of its own, as a worker does
  const BEAT = 50, r2 = x => x == null ? null : Math.round(x * 100) / 100;
  let beatT = Infinity, lagMax = 0, lags = 0, reqLag = 0, timer = null;
  const beat = () => { const now = performance.now(), l = now - beatT - BEAT; if (l > lagMax) lagMax = l; if (l > reqLag) reqLag = l; if (l > 100) lags++; beatT = now; };
  const quant = (v, q) => { v = v.slice().sort((a, b) => a - b); if (!v.length) return null; const k = (v.length - 1) * q, f = Math.floor(k), c = Math.min(f + 1, v.length - 1); return v[f] + (v[c] - v[f]) * (k - f); };

  // one request. net: what fetch needs to reach a server elsewhere in the network. crowd: this one runs beside others, and what arrives is handed to it
  async function chat(id, url, body, net, crowd) {
    const t0 = performance.now(); reqLag = 0;
    if (!own && beatT < t0) beatT = t0;   // the page has just made the prompt, on this thread: a beat that waited for that says nothing about this request
    const r = await fetch(url + "/v1/chat/completions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), ...net });
    if (!r.ok) throw new Error("HTTP " + r.status + " " + (await r.text()).slice(0, 200));
    const rd = r.body.getReader(), dec = new TextDecoder();
    let buf = "", first = null, last = null, usage = null, timings = null, events = 0, burst = 0, burstT = null, most = 0, head = 0, finish = null, end = false, pend = "", pendN = 0, sentT = 0;
    const gaps = [], text = [], vis = [];
    for (;;) {
      const { value, done } = await rd.read(); if (done) break;
      const now = performance.now(); buf += dec.decode(value, { stream: true }); let i;
      while ((i = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
        if (line === "data: [DONE]") end = true;
        if (!line.startsWith("data:") || line === "data: [DONE]") continue;
        const ev = JSON.parse(line.slice(5)); usage = ev.usage || usage; timings = ev.timings || timings;
        for (const ch of ev.choices || []) { const d = ch.delta || {}; finish = ch.finish_reason || finish;
          const cc = d.content || "", rc = d.reasoning_content || d.reasoning || "";
          if (cc || rc) { if (last != null) gaps.push(now - last); first = first ?? now; last = now; events++; if (burstT == null || now - burstT > 1) { head ||= burst; burstT = now; burst = 0; } if (++burst > most) most = burst; text.push(rc + cc); vis.push(cc); pend += rc + cc; pendN++; } }
      }
      // the page draws from these; batched so a fast stream costs the page one message per ~30 ms, not one per token
      if (crowd) { if (pendN) crowd(pendN, pend, now); pend = ""; pendN = 0; }
      else if (pendN && (now - sentT > 30 || first === now)) { say({ id, tok: pendN, s: pend, el: now - first, gen: events }); pend = ""; pendN = 0; sentT = now; }
    }
    reqLag = Math.max(reqLag, performance.now() - beatT - BEAT);   // held up to the very end: the late beat would only come when this answer has left
    const u = usage || {}; let cached = timings ? timings.cache_n : undefined; if (cached == null) cached = (u.prompt_tokens_details || {}).cached_tokens;
    return { prompt_tokens: u.prompt_tokens ?? null, completion_tokens: u.completion_tokens ?? null, cached: cached ?? null,
      ttft_ms: first == null ? null : r2(first - t0), decode_s: first == null ? null : last - first < .1 ? 0 : (last - first) / 1000, events, max_burst: most, finish,
      gap_p50_ms: gaps.length ? r2(quant(gaps, .5)) : null, gap_p99_ms: gaps.length ? r2(quant(gaps, .99)) : null,
      server: timings ? { prompt_per_second: timings.prompt_per_second, predicted_per_second: timings.predicted_per_second } : null,
      worker_lag_ms: r2(reqLag), ...(crowd ? { _whole: !!(finish || end), _sent: t0, _first: first, _last: last, _ends: Math.max(head, burst) } : {}),   // _ends: the larger of the first and the last piece
       _text: text.join(""), _visible: vis.join("") };
  }

  // several requests at the same moment, each at the address the page gives it. One that fails says so in its place and stops no other.
  // The page hears of all of them together, once in ~30 ms; the words it shows are the first one's
  function crowd(id, reqs, net) {
    let n = 0, all = 0, first = null, sent = 0, words = "";
    const heard = i => (k, s, now) => { first ??= now; n += k; all += k; if (!i) words += s; if (now - sent > 30) { say({ id, tok: n, s: words, el: now - first, gen: all }); n = 0; words = ""; sent = now; } };
    return Promise.all(reqs.map((q, i) => chat(id, q.url, q.body, net, heard(i)).catch(e => ({ error: String(e && e.message || e) }))));
  }

  const hear = async m => {
    if (m.op === "start") { lagMax = 0; lags = 0; beatT = performance.now(); clearInterval(timer); if (own) timer = setInterval(beat, BEAT); say({ id: m.id, ok: true }); return; }
    if (m.op === "stop") { clearInterval(timer); beatT = Infinity; say({ id: m.id, ok: true, lag_max_ms: r2(lagMax), lags_over_100ms: lags }); return; }
    if (m.op === "beats") { clearInterval(timer); if (m.on) timer = setInterval(() => say({ beat: 1 }), BEAT); return; }   // for the page, when it measures
    if (m.op === "crowd") { say({ id: m.id, ok: true, results: await crowd(m.id, m.reqs, m.net) }); return; }
    if (m.op === "chat") { try { say({ id: m.id, ok: true, result: await chat(m.id, m.url, m.body, m.net) }); }
      catch (err) { say({ id: m.id, ok: false, error: String(err && err.message || err) }); } }
  };
  return { hear, beat };
};
if (typeof document === "undefined") { const M = MEASURE(m => postMessage(m), true); onmessage = e => M.hear(e.data); }
