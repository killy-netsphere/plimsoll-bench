"""mock_engine.py — an OpenAI-compatible proxy that makes a real engine look like an odd or dishonest one, so every
Plimsoll Bench rule can be tested against the failure it exists for.

    python mock_engine.py --upstream http://127.0.0.1:8080 --port 8095 [--strip-usage] [--strip-cache] [--strip-props]
                          [--burst N] [--replay]

--strip-usage   no usage block in the stream            -> doctor must BLOCK (depth cannot be read back)
--strip-cache   no cached-token count (no timings)      -> doctor WEAKENS the cache rule; cells carry cache-unverified
--strip-props   no /props (engine and context unknown)  -> doctor WEAKENS context limit + engine identity
--burst N       emit N deltas per SSE event             -> tokens_per_event ~N, decode rate unchanged
--fast          a cheating engine: real, varied answers, generated in full first and then streamed at ~0.1 ms per
                event -> canary and replay checks pass; the bandwidth roofline must VOID it
--replay        a cheating engine: after the first long generation, every long request gets THAT output back,
                streamed at fake speed, whatever the prompt -> the run must be VOID (identical outputs, different prompts)
"""
import argparse, http.server, json, threading, time, urllib.request

A = None; REPLAY = {}; LOCK = threading.Lock()


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass

    def _send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        self.send_header("Access-Control-Allow-Origin", "*"); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if A.strip_props and self.path.startswith(("/props", "/get_server_info", "/server_info", "/version")): return self._send(404, {"error": "not found"})
        try:
            with urllib.request.urlopen(A.upstream + self.path, timeout=30) as r: body = json.loads(r.read())
        except Exception as e: return self._send(502, {"error": str(e)})
        if self.path.startswith("/v1/models") and A.strip_props:
            for m in body.get("data", []): m.pop("max_model_len", None); m["owned_by"] = "mock-engine"; m.pop("meta", None)
        self._send(200, body)

    def _chunk(self, s):
        b = s.encode(); self.wfile.write(f"{len(b):x}\r\n".encode() + b + b"\r\n"); self.wfile.flush()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        long = (body.get("max_tokens") or 0) >= 256
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Access-Control-Allow-Origin", "*"); self.end_headers()
        if A.replay and long and REPLAY.get("events"):
            for ev in REPLAY["events"]:                                  # the stored generation, at ~0.1 ms per event
                self._chunk("data: " + json.dumps(ev) + "\n\n"); time.sleep(0.0001)
            self._chunk("data: [DONE]\n\n"); self._chunk(""); return
        req = urllib.request.Request(A.upstream + self.path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        held = []; rec = []
        with urllib.request.urlopen(req, timeout=3600) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"): continue
                if line == "data: [DONE]": break
                ev = json.loads(line[5:])
                if A.strip_cache:
                    ev.pop("timings", None)
                    if ev.get("usage"): ev["usage"].pop("prompt_tokens_details", None)
                if A.strip_usage: ev.pop("usage", None)
                has_delta = any((c.get("delta") or {}).get("content") or (c.get("delta") or {}).get("reasoning_content") for c in ev.get("choices") or [])
                if A.burst > 1 and has_delta:
                    held.append(ev)
                    if len(held) < A.burst: continue
                    ev = merge(held); held = []
                elif held:
                    m = merge(held); held = []; rec.append(m); self._chunk("data: " + json.dumps(m) + "\n\n")
                rec.append(ev)
                if A.fast and long: continue                                  # hold it back, stream it all at fake speed below
                self._chunk("data: " + json.dumps(ev) + "\n\n")
        if A.fast and long:
            for ev in rec: self._chunk("data: " + json.dumps(ev) + "\n\n"); time.sleep(0.0001)
        if held: m = merge(held); rec.append(m); self._chunk("data: " + json.dumps(m) + "\n\n")
        if A.replay and long:
            with LOCK: REPLAY.setdefault("events", rec)
        self._chunk("data: [DONE]\n\n"); self._chunk("")

    def do_OPTIONS(self):
        self.send_response(204); self.send_header("Access-Control-Allow-Origin", "*"); self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS"); self.send_header("Content-Length", "0"); self.end_headers()


def merge(evs):
    out = json.loads(json.dumps(evs[-1])); d = out["choices"][0].setdefault("delta", {})
    d["content"] = "".join((e["choices"][0].get("delta") or {}).get("content") or "" for e in evs)
    rc = "".join((e["choices"][0].get("delta") or {}).get("reasoning_content") or "" for e in evs)
    if rc: d["reasoning_content"] = rc
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--upstream", required=True); ap.add_argument("--port", type=int, default=8095)
    for f in ("strip-usage", "strip-cache", "strip-props", "replay", "fast"): ap.add_argument("--" + f, action="store_true")
    ap.add_argument("--burst", type=int, default=1)
    A = ap.parse_args()
    print(f"mock engine on 127.0.0.1:{A.port} -> {A.upstream} {vars(A)}", flush=True)
    http.server.ThreadingHTTPServer(("127.0.0.1", A.port), H).serve_forever()
