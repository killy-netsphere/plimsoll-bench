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
BUSY = threading.Lock(); STATE = {"last": 0, "echo": 0, "settles": 0, "asked": {}}         # tokens of the request before this one; echoes answered; throwaway requests seen; how often each measured prompt came
CHEAT = {"replay": False, "wrong": False, "cached": False, "opening": 0, "more": 0, "busy": False, "loop": 0,                   # the tests switch these on to prove each one is caught
         "burst": 0,      # N: hold a long answer back, then stream it N times faster (a buffering proxy)
         "clump": 0,      # N: every N tokens leave together, N times later (something on the way collects them)
         "first": "",     # what goes wrong once, in a first pass that is also uneven, so that it is measured again: cached (one prompt known already) | over (one count too high) | twice (one answer to two prompts)
         "early": 0,      # N: in the first N rounds of four users one answer ends after 4 tokens, before the others begin
         "cloop": 0,      # N: this many answers get stuck on one word while several users ask
         "turned": (),    # rounds of four users in which one of them is turned away
         "dead": (),      # rounds of four users in which nobody gets an answer
         "breaks": 0,     # one of four answers breaks off after 100 tokens, every time (2: from a server that reports its count with every token)
         "mixed": 0,      # two users: 1 first nobody gets an answer, then every answer ends early; 2 the other way round
         "single": False, # one answer at a time: the next one waits until it is done
         "stops": 0,      # N: with several users every answer ends by itself after N tokens
         "strict": False, # refuse a setting it does not know, as some servers do with top_k
         "fickle": 0,     # share of the fidelity probe that is answered by chance, another word every time
         "ptok": 0,       # F: report F times the prompt tokens really read
         "ctok": 0,       # F: generate 1/F of the tokens asked for and report all of them
         "trunc": False,  # read only the first 2,000 tokens of a long prompt, report every one
         "pace": 0,       # seconds a token, in place of DECODE_S_PER_TOK (a server with no model can be any speed it likes)
         "pause": 0,      # seconds per 1,000 tokens of the request BEFORE this one, waited before reading starts (a server putting its last state aside)
         "read": 0,       # reading speed in tokens a second, in place of PREFILL_TOK_S; the server then also reports it as its own timing
         "echo": "",      # what comes back for "repeat exactly": altered | declined | slip (one wrong string, once) | mangle (one word changed in every fourth)
         "quant": 0,      # share of fidelity answers that differ from the "original" (a quantised file)
         "other": False,  # a different model altogether answers the fidelity probe
         "nocomp": False, # refuse the raw completion endpoint, as some engines do
         "name": "",      # the model id the server reports, in place of "stand-in" (llama.cpp reports the path of the file)
         "locked": "",    # who asks for a key: models (only the list of models) | chat (only the answers, as llama.cpp does) | all
         "silent": False, # leave out how much of a prompt was reused, as some engines do
         "key": None}     # {prompt: answer}: the published reference used as an answer key, whatever model is loaded


def lateness(s, n):
    """How late a pause of s seconds ends on this computer, in seconds: the third quartile of n tries."""
    late = []
    for _ in range(n): t = time.perf_counter(); time.sleep(s); late.append(time.perf_counter() - t - s)
    return sorted(late)[n * 3 // 4]


# Some computers end a pause late: Windows before Python 3.11 by up to 16 ms, a shared Mac by more. A token of this engine takes 2 ms.
# Where that is so, the last part of every pause is waited out awake.
LATE = max(lateness(0.002, 12), lateness(0.05, 4)); AWAKE = max(0.02, 2 * LATE) if LATE > 0.0015 else 0


def nap(s):
    """A pause that ends on time."""
    if not AWAKE: return time.sleep(s)
    end = time.perf_counter() + s
    if s > 1.5 * AWAKE: time.sleep(s - AWAKE)
    while time.perf_counter() < end: time.sleep(0)


def answer(q, n):
    m = re.search(r"Repeat exactly, with nothing else: (.*)$", q, re.S)
    a = re.search(r"What is (\d+) (multiplied by|plus|minus) (\d+)", q); sq = re.search(r"What is (\d+) squared", q)
    if m:
        t = m.group(1); k = STATE["echo"]; STATE["echo"] += 1; how = CHEAT["echo"] or ""
        if CHEAT["wrong"]: return [t[::-1]]
        if how == "altered": return [re.sub(r"\W+\(?\d+\)?$", "", t) if k % 2 else t.upper().replace(",", "")]
        if how == "declined": return ["I can't repeat that, since it looks like a code of some kind."]
        if (how == "slip" and k == 2) or (how == "mangle" and k % 4 == 2): return [re.sub(r"[A-Za-z]+", "pillow", t, count=1)]
        return [t]
    dp = re.search(r"What is the marker for this document\?", q)
    if dp:                                                                # the depth check: the answer is somewhere in the filler
        w = q.split(); seen = " ".join(w[:1500] + w[-40:]) if CHEAT["trunc"] else q
        f = re.search(r"The marker for this document is ([A-Z]+-\d+)", seen); return [f.group(1) if f else "unknown"]
    if a:
        x, op, y = int(a.group(1)), a.group(2), int(a.group(3))
        return [str(x * y if op == "multiplied by" else x + y if op == "plus" else x - y)]
    if sq: return [str(int(sq.group(1)) ** 2)]
    for fq, fa in FACTS:
        if q.startswith(fq): return [fa]
    r = random.Random(0 if CHEAT["replay"] else zlib.crc32(q.encode()))   # replay: the same text whatever was asked
    if CHEAT["loop"] and n >= 128 and " decode_" in q[:80]:                                         # loop: this many long answers get stuck on one word, each differently
        CHEAT["loop"] -= 1; return [r.choice(WORDS) + " "] * n
    if CHEAT["cloop"] and " conc c" in q[:80]: CHEAT["cloop"] -= 1; return [r.choice(WORDS) + " "] * n
    return [r.choice(WORDS) + " " for _ in range(n)]


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*"); self.send_header("Access-Control-Allow-Headers", "*")
    def do_OPTIONS(self):
        self.send_response(204); self.cors(); self.send_header("Content-Length", "0"); self.end_headers()
    def do_GET(self):
        if self.path == "/v1/models" and CHEAT["locked"] in ("models", "all"): b, code = b'{"error":"Unauthorized"}', 401
        elif self.path == "/v1/models": b, code = json.dumps({"data": [{"id": CHEAT["name"] or "stand-in", "max_model_len": CTX, "owned_by": "stand-in"}]}).encode(), 200
        else: b, code = b"{}", 404
        self.send_response(code); self.cors(); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if CHEAT["locked"] in ("chat", "all"): self.send_response(401); self.cors(); self.send_header("Content-Length", "0"); self.end_headers(); return
        if self.path == "/v1/completions" and CHEAT["nocomp"]: self.send_response(404); self.cors(); self.send_header("Content-Length", "0"); self.end_headers(); return
        if self.path == "/v1/completions":                                # raw completion, one token: the fidelity probe
            pr = req["prompt"]; h = zlib.crc32(pr.encode())
            if CHEAT["key"]: t = CHEAT["key"].get(pr, "")
            elif random.random() < CHEAT["fickle"]: t = random.choice(WORDS)
            else: t = WORDS[(h + (7 if CHEAT["other"] else 0) * (h >> 3) + (1 if CHEAT["quant"] and (h >> 8) % 1000 < CHEAT["quant"] * 1000 else 0)) % len(WORDS)]
            b = json.dumps({"choices": [{"text": t, "finish_reason": "length"}], "usage": {"prompt_tokens": int(len(pr.split()) * 1.3) + 1, "completion_tokens": 1}}).encode()
            self.send_response(200); self.cors(); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        if CHEAT["busy"] and not BUSY.acquire(blocking=False):                # a single-stream engine: a second request at once is turned away
            self.send_response(503); self.cors(); self.send_header("Content-Length", "0"); self.end_headers(); return
        if CHEAT["single"]: BUSY.acquire()
        try: self.reply(req)
        finally:
            if CHEAT["busy"] or CHEAT["single"]: BUSY.release()

    def refuse(self, code, say):
        b = json.dumps({"error": say}).encode(); self.send_response(code); self.cors(); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def reply(self, req):
        q = req["messages"][-1]["content"]; n = req.get("max_tokens", 16); read = int(len(q.split()) * 1.3) + 12
        pt = int(read * (CHEAT["ptok"] or 1)) + int(CHEAT["opening"] or 0)       # a chat format with a long fixed opening: counted in the prompt, reused every time
        if CHEAT["trunc"]: read = min(read, 2000)
        if CHEAT["strict"] and "top_k" in req: return self.refuse(400, "Unrecognized request argument: top_k")
        c4 = re.match(r"\[plimsoll \S+ conc c4 r(\d+) s(\d+) ", q); rnd = int(c4.group(1)) if c4 else None
        if c4 and (rnd in (CHEAT["dead"] or ()) or rnd in (CHEAT["turned"] or ()) and c4.group(2) == "0"): return self.refuse(503, "busy")
        if CHEAT["stops"] and " conc c" in q[:80]: n = min(n, int(CHEAT["stops"]))
        if CHEAT["mixed"] and " conc c2 " in q[:80]:                              # of the first two rounds one ends early and one gets no answer
            if (" r0 " in q[:80]) == (CHEAT["mixed"] == 1): return self.refuse(503, "busy")
            n = 60
        if c4 and rnd < CHEAT["early"]:
            if c4.group(2) == "0": n = 4
            else: nap(0.15)
        once, slow = "", 1; m = re.match(r"\[plimsoll (\S+ (\w+) r(\d+)) ", q) if CHEAT["first"] else None
        if m:
            STATE["asked"][m.group(1)] = seen = STATE["asked"].get(m.group(1), 0) + 1; bad = "prefill_4k" if CHEAT["first"] == "cached" else "decode_code_0"
            if seen == 1 and m.group(2) == bad: once, slow = CHEAT["first"] if m.group(3) == "1" else "", 4 if m.group(3) == "2" else 1
            if seen == 1 and CHEAT["first"] == "twice" and m.group(2) == "decode_json_0" and m.group(3) == "1": once = "twice"
        make = max(1, int(n / CHEAT["ctok"])) if CHEAT["ctok"] and n >= 64 else n
        toks = answer("one text for two prompts" if once == "twice" else q, make); full = len(toks) >= make; pace = (CHEAT["pace"] or DECODE_S_PER_TOK) * slow
        self.send_response(200); self.cors(); self.send_header("Content-Type", "text/event-stream"); self.send_header("Connection", "close"); self.end_headers()
        if CHEAT["pause"]: nap(CHEAT["pause"] * STATE["last"] / 1000)
        STATE["last"] = read; STATE["settles"] += " settle s" in q[:80]
        nap(read / (CHEAT["read"] or PREFILL_TOK_S) * slow)
        if CHEAT["burst"] and len(toks) >= 32: nap(len(toks) * pace * (1 - 1 / CHEAT["burst"])); pace /= CHEAT["burst"]
        held = b""
        for i, t in enumerate(toks, 1):
            held += ("data: " + json.dumps({"choices": [{"delta": {"content": t}, "finish_reason": None}], **({"usage": {"prompt_tokens": pt, "completion_tokens": i}} if CHEAT["breaks"] == 2 else {})}) + "\n\n").encode()
            if not CHEAT["clump"] or i % CHEAT["clump"] == 0 or i == len(toks): self.wfile.write(held); self.wfile.flush(); held = b""
            nap(pace)
            if CHEAT["breaks"] and c4 and c4.group(2) == "0" and i == 100: self.close_connection = True; return
        fin = {"choices": [{"delta": {}, "finish_reason": "length" if full else "stop"}]}
        use = {"choices": [], "usage": {"prompt_tokens": pt, "completion_tokens": n if full and make != n else len(toks) + 50 * (once == "over"), "prompt_tokens_details": {"cached_tokens": pt - 8 if CHEAT["cached"] or once == "cached" else int(CHEAT["opening"] or 0) + int(CHEAT["more"] or 0) * (read > 1000)}}}
        if CHEAT["read"]: use["timings"] = {"cache_n": use["usage"]["prompt_tokens_details"]["cached_tokens"], "prompt_per_second": CHEAT["read"], "predicted_per_second": 1 / pace}
        if CHEAT["silent"]: del use["usage"]["prompt_tokens_details"]; use.pop("timings", None)
        for o in (fin, use): self.wfile.write(("data: " + json.dumps(o) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush(); self.close_connection = True


def serve(port=0):
    """Start on 127.0.0.1 (port 0 = any free port); returns the server, whose .server_address[1] is the port."""
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), H)


if __name__ == "__main__":
    for kv in sys.argv[2:]:                                               # e.g. burst=8 ptok=2 key=path/to/reference.json
        k, v = kv.split("=", 1)
        if k == "key":
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); import plimsoll
            CHEAT["key"] = dict(zip(plimsoll.fid_probes(plimsoll.fid_text()), json.load(open(v, encoding="utf-8"))["answers"]))
        else: CHEAT[k] = v if k in ("echo", "name", "locked", "first") else float(v)
    s = serve(int(sys.argv[1]) if len(sys.argv) > 1 else 31080); print("stand-in engine on http://127.0.0.1:%d" % s.server_address[1]); s.serve_forever()
