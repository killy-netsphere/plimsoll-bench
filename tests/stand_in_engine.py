#!/usr/bin/env python3
"""A stand-in for an OpenAI-compatible engine that needs no GPU and no model. It is NOT a measurement of anything: it
exists so the tests (and anyone reading the code) can drive a whole Plimsoll run in a few seconds. It answers the canary
honestly (echo, sums, the public fact pool), reports usage with a cached-token count, and streams made-up words at a
fixed pace.

    python tests/stand_in_engine.py 31080          # then: python plimsoll.py run --url http://127.0.0.1:31080 --no-hw
"""
import http.server, json, os, random, re, sys, threading, time, zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from plimsoll import FACTS

WORDS = ("harbour lantern copper meadow signal orbit thread canyon velvet ember quartz willow anchor prism falcon "
         "marble tundra cobalt saffron ripple granite hollow summit drift kernel beacon fathom gossamer lattice").split()
PREFILL_TOK_S, DECODE_S_PER_TOK, CTX = 400000, 0.002, 40000
BUSY = threading.Lock()
CHEAT = {"replay": False, "wrong": False, "cached": False, "busy": False, "loop": 0}                   # the tests switch these on to prove each one is caught


def answer(q, n):
    m = re.search(r"Repeat exactly, with nothing else: (.*)$", q, re.S)
    a = re.search(r"What is (\d+) (multiplied by|plus|minus) (\d+)", q); sq = re.search(r"What is (\d+) squared", q)
    if m: return [m.group(1)[::-1] if CHEAT["wrong"] else m.group(1)]
    if a:
        x, op, y = int(a.group(1)), a.group(2), int(a.group(3))
        return [str(x * y if op == "multiplied by" else x + y if op == "plus" else x - y)]
    if sq: return [str(int(sq.group(1)) ** 2)]
    for fq, fa in FACTS:
        if q.startswith(fq): return [fa]
    r = random.Random(0 if CHEAT["replay"] else zlib.crc32(q.encode()))   # replay: the same text whatever was asked
    if CHEAT["loop"] and n >= 128 and " decode_" in q[:80]:                                         # loop: this many long answers get stuck on one word, each differently
        CHEAT["loop"] -= 1; return [r.choice(WORDS) + " "] * n
    return [r.choice(WORDS) + " " for _ in range(n)]


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*"); self.send_header("Access-Control-Allow-Headers", "*")
    def do_OPTIONS(self):
        self.send_response(204); self.cors(); self.send_header("Content-Length", "0"); self.end_headers()
    def do_GET(self):
        if self.path == "/v1/models": b, code = json.dumps({"data": [{"id": "stand-in", "max_model_len": CTX, "owned_by": "stand-in"}]}).encode(), 200
        else: b, code = b"{}", 404
        self.send_response(code); self.cors(); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if CHEAT["busy"] and not BUSY.acquire(blocking=False):                # a single-stream engine: a second request at once is turned away
            self.send_response(503); self.cors(); self.send_header("Content-Length", "0"); self.end_headers(); return
        try: self.reply(req)
        finally:
            if CHEAT["busy"]: BUSY.release()

    def reply(self, req):
        q = req["messages"][-1]["content"]; n = req.get("max_tokens", 16); pt = int(len(q.split()) * 1.3) + 12
        toks = answer(q, n)
        self.send_response(200); self.cors(); self.send_header("Content-Type", "text/event-stream"); self.send_header("Connection", "close"); self.end_headers()
        time.sleep(pt / PREFILL_TOK_S)
        for t in toks:
            self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": t}, "finish_reason": None}]}) + "\n\n").encode())
            self.wfile.flush(); time.sleep(DECODE_S_PER_TOK)
        fin = {"choices": [{"delta": {}, "finish_reason": "length" if len(toks) >= n else "stop"}]}
        use = {"choices": [], "usage": {"prompt_tokens": pt, "completion_tokens": len(toks), "prompt_tokens_details": {"cached_tokens": pt - 8 if CHEAT["cached"] else 0}}}
        for o in (fin, use): self.wfile.write(("data: " + json.dumps(o) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush(); self.close_connection = True


def serve(port=0):
    """Start on 127.0.0.1 (port 0 = any free port); returns the server, whose .server_address[1] is the port."""
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), H)


if __name__ == "__main__":
    s = serve(int(sys.argv[1]) if len(sys.argv) > 1 else 31080); print("stand-in engine on http://127.0.0.1:%d" % s.server_address[1]); s.serve_forever()
