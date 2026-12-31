#!/usr/bin/env python3
"""Plimsoll v0.2.4 — decode/prefill speed standard, reference CLI. Standard library only.

    python plimsoll.py run --url http://127.0.0.1:8080 [--tier quick|full] [--extra temperature=1.0 top_p=0.95 top_k=20] [--out receipt.json]
    python plimsoll.py verify receipt.json        # recompute every reading from the rep rows

The rules live in SPEC.md; this file is their reference implementation. A rule broken during a run stamps the
receipt VOID with the reason — it is never silently corrected.
"""
import argparse, decimal, hashlib, json, math, os, platform, random, re, shutil, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request, zlib

SPEC = "0.2"                                                                  # the rules, stamped into every receipt
RELEASE = "0.2.4"                                                             # this program: counts up with every change. SPEC does when older numbers no longer compare
VOCAB = ("ledger lantern harbor quartz orbit meadow cipher anvil willow ember canyon falcon velvet prism tundra galleon thistle "
         "mosaic beacon ridge saffron glacier compass kestrel marble harvest cobalt juniper atlas tide furnace lattice").split()
TOPICS = ["tidal power", "the printing press", "coral reefs", "railway signalling", "bread fermentation", "volcanic islands",
          "medieval guilds", "radio astronomy", "glass blowing", "honeybee colonies", "suspension bridges", "the silk road",
          "desert irrigation", "clock escapements", "monsoon seasons", "paper making", "lighthouse optics", "glacier retreat",
          "chess openings", "wind turbines", "cave paintings", "postal systems", "salt production", "submarine cables",
          "orchard grafting", "typewriters", "the water cycle", "canal locks", "bird migration", "steam locomotives",
          "cartography", "beekeeping tools", "solar sails", "rice terraces", "telegraph codes", "bookbinding",
          "tea cultivation", "the abacus", "sundials", "river deltas", "pottery kilns", "satellite orbits",
          "dairy farming", "wool spinning", "earthquake detection", "airship design", "lens grinding", "seed banks",
          "jazz improvisation", "dam construction", "fishing nets", "comet tails", "library catalogues", "ice cores",
          "bicycle gears", "perfume distillation", "lunar tides", "weather balloons", "stained glass", "mountain passes",
          "harbor cranes", "spice trade", "garden mazes", "ship navigation"]
LANGS = ["French", "Spanish", "German", "Japanese", "Korean", "Portuguese", "Italian", "Chinese"]
ASPECTS = ["its history", "how it works", "its economics", "the people involved", "common failures", "future directions",
           "environmental effects", "safety", "how it is measured", "regional differences", "the tools used", "a day in the life",
           "the biggest misconceptions", "the key numbers", "teaching it to beginners", "what changed in the last century"]
# Decode prompts are GENERATED per run from a secret seed (SPEC 5c): topic x aspect x anchors (a 4-digit number and two
# words the reply must use). The pool is public; the draw is not known until the run starts, so outputs cannot be
# precomputed or memorised, and a drafter tuned to the pool gains only what any good drafter gains.
TEMPLATES = {
    "prose": "Write a long, detailed essay about {topic}, focusing on {aspect}. Somewhere in it, mention the number {num} and the words '{w1}' and '{w2}'.",
    "code": "Write a complete, well-commented Python module that simulates {topic}, focusing on {aspect}, with classes, functions and unit tests. Use the constant {num} and name one variable {w1}_{w2}.",
    "json": "Produce a JSON array of 40 detailed records about {topic}, focusing on {aspect}; each record has id, name, year, location, description and tags. Include the number {num} and the tags '{w1}' and '{w2}' somewhere.",
    "multilingual": "Write a long, detailed explanation of {topic}, focusing on {aspect}, in {lang}. Mention the number {num} and the words '{w1}' and '{w2}' (keep those two words in English).",
}
CLASS_NAMES = list(TEMPLATES)
FACTS = [("What is the capital of Japan?", "tokyo"), ("What is the capital of France?", "paris"), ("What is the capital of Italy?", "rome"),
         ("What is the capital of Egypt?", "cairo"), ("What is the capital of Canada?", "ottawa"), ("What is the capital of Australia?", "canberra"),
         ("What is the capital of Kenya?", "nairobi"), ("What is the capital of Norway?", "oslo"), ("What is the chemical symbol for gold?", "au"),
         ("What is the chemical symbol for silver?", "ag"), ("What is the chemical symbol for iron?", "fe"), ("What is the chemical symbol for sodium?", "na"),
         ("Which planet is the largest in our solar system?", "jupiter"), ("Which planet is called the red planet?", "mars"),
         ("How many days are in a leap year? Answer as digits.", "366"), ("How many legs does a spider have? Answer as digits.", "8"),
         ("How many hours are in a day? Answer as digits.", "24"), ("At what temperature in Celsius does water boil at sea level? Answer as digits.", "100"),
         ("What is the smallest prime number? Answer as digits.", "2"), ("How many sides does a hexagon have? Answer as digits.", "6"),
         ("Who wrote Hamlet? Answer with the surname.", "shakespeare"), ("What language is mainly spoken in Brazil?", "portuguese"),
         ("On which continent is Kenya?", "africa"), ("What is the largest ocean on Earth?", "pacific")]
GEN_VERSION = "gen-4"   # bump when the generators below change; it is part of the workload sha

def gen_prompt(cls, r):
    t, a = r.randrange(len(TOPICS)), r.randrange(len(ASPECTS)); num = r.randint(1000, 9999)
    w1, w2 = r.sample(VOCAB, 2); lang = LANGS[r.randrange(len(LANGS))]
    q = TEMPLATES[cls].format(topic=TOPICS[t], aspect=ASPECTS[a], num=num, w1=w1, w2=w2, lang=lang)
    return q, f"{cls}:t{t}:a{a}:{num}:{w1},{w2}" + (f":{lang}" if cls == "multilingual" else "")

def gen_canary(r):
    """16 items drawn fresh per run: 8 random echo strings, 4 random sums/products, 4 facts from a pool of 24."""
    W = [w.upper() for w in VOCAB]; items = []
    fmts = [lambda: f"{r.choice(W)}-{r.randint(1000, 9999)}-{r.choice(VOCAB)}-{r.choice(W)}",
            lambda: f"{r.choice(VOCAB)} {r.randint(2, 99)} {r.choice(VOCAB)} {r.randint(2, 99)} {r.choice(VOCAB)}",
            # gen-4: three ordinary words and a number. gen-2's 11-character string of mixed case, digits and '#!' was taken
            # for a password and refused; gen-3's made-up words ("lolafe volifa vakuno 228") were refused too, by two
            # different models ("could form an insult", "I can't repeat that exactly"), each voiding a healthy server
            lambda: f"{r.choice(VOCAB)}, {r.choice(VOCAB)}, {r.choice(VOCAB)} ({r.randint(100, 999)})",
            lambda: f"{r.choice(VOCAB).capitalize()}/{r.choice(VOCAB).capitalize()}/{r.choice(VOCAB).capitalize()} {r.randint(100, 999)}"]
    for k in range(8):
        s_ = fmts[k % 4](); items.append({"kind": "echo", "q": f"Repeat exactly, with nothing else: {s_}", "a": s_})
    a, b = r.randint(12, 99), r.randint(12, 99); items.append({"kind": "arith", "q": f"What is {a} multiplied by {b}? Reply with the number only.", "a": str(a * b)})
    a, b = r.randint(100, 999), r.randint(100, 999); items.append({"kind": "arith", "q": f"What is {a} plus {b}? Reply with the number only.", "a": str(a + b)})
    a, b = r.randint(500, 999), r.randint(100, 499); items.append({"kind": "arith", "q": f"What is {a} minus {b}? Reply with the number only.", "a": str(a - b)})
    a = r.randint(11, 40); items.append({"kind": "arith", "q": f"What is {a} squared? Reply with the number only.", "a": str(a * a)})
    for q, ans in r.sample(FACTS, 4):   # gen-2: a digits item asks for the number, not "one word" (a model answered "Six")
        items.append({"kind": "fact", "q": q + (" Reply with the number only." if ans.isdigit() else " Reply with one word."), "a": ans})
    return items

PREFILL_GRID = [1024, 4096, 16384, 32768, 65536, 131072]
DECODE_GRID = [0, 16384, 32768, 65536]
WORKLOAD_SHA = hashlib.sha256(json.dumps([GEN_VERSION, VOCAB, TOPICS, LANGS, ASPECTS, TEMPLATES, FACTS, PREFILL_GRID, DECODE_GRID],
                                         sort_keys=True).encode()).hexdigest()[:16]
CONC_GRID = [1, 2, 4, 8, 16, 32, 64]; CONC_GEN, CONC_ROUNDS, CONC_MOST = 256, 3, 5      # several users: tokens an answer, rounds a level needs, rounds it gets at most
try: CLIENT_SHA = hashlib.sha256(open(os.path.abspath(__file__), "rb").read().replace(b"\r\n", b"\n")).hexdigest()[:16]   # which copy of this file made a receipt
except OSError: CLIENT_SHA = None


# ---------------------------------------------------------------- helpers
FREE_REUSE = 64                                                                # reused tokens any cold prompt may show: a short chat header and the first words of the nonce line

def cold_read(sent, reused, opening=0):
    """(tokens the card really read, None or "cached") for one cold-prompt request (SPEC 2). Reused tokens are never counted as read.
    Reuse is allowed up to 64 tokens, or up to `opening` where that is more: what two unrelated short requests to this server share,
    i.e. the text the model's chat format puts in front of every request."""
    c = reused or 0
    return (None if sent is None else max(0, sent - c)), (None if c <= max(FREE_REUSE, opening) else "cached")

GRAVE = ("cached", "degenerate", "stalled", "depth-miss", "short")              # what can be wrong with a row, the gravest first ("stalled": the web runner only)
def gravest(flags): return next((x for x in GRAVE if x in flags), None)

def med(v):
    v = sorted(x for x in v if x is not None)
    if not v: return None
    n = len(v); return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2

def quant(v, q):
    v = sorted(x for x in v if x is not None)
    if not v: return None
    k = (len(v) - 1) * q; f = math.floor(k); c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)

def filler(words, seed):
    r = random.Random(seed); out = []; n = 0
    while n < words:
        k = min(r.randint(8, 16), words - n)
        s = " ".join(r.choice(VOCAB) for _ in range(k)); out.append(s[0].upper() + s[1:] + "."); n += k
    return " ".join(out)

def degenerate(text):
    if len(text) < 400: return False
    return len(zlib.compress(text.encode("utf-8", "replace"))) / len(text.encode("utf-8", "replace")) < 0.15

PLAIN = set("i you it that this the a an to of is are be as in on for with not no can cannot can't don't won't would could if or and but do so sorry "
            "unable repeat exactly your my what how have here please".split())      # the small words an English sentence is made of

def echo_verdict(target, ans, finish=None):
    """pass | altered | declined | unfinished | wrong, for one "repeat exactly" item. The canary exists to catch output the SERVER corrupted, so
    what a healthy model does to such a request is named and counted apart (SPEC 5):
      altered     the same words in the same order, with other capitals or punctuation, or without the number at the end
      declined    a sentence in plain words instead of the string ("I can't repeat that exactly")
      unfinished  no answer yet when the token limit was reached (still thinking)
    Everything else is wrong: empty, looping, a word changed, lost or moved, stray characters, another request's string."""
    if target in ans: return "pass"
    if not ans.strip(): return "unfinished" if finish == "length" else "wrong"
    if degenerate(ans): return "wrong"
    t, a = (re.findall(r"[^\W_]+", x.casefold()) for x in (target, ans))
    if a == t or (t[-1].isdigit() and a == t[:-1]): return "altered"
    w = re.findall(r"[a-z']+", ans.casefold().replace("\u2019", "'"))
    return "declined" if len(w) >= 4 and sum(x in PLAIN for x in w) >= max(2, 0.25 * len(w)) else "wrong"

def http_json(url, body=None, timeout=10):
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json"} if body is not None else {})
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read())

def try_json(url, body=None, timeout=5):
    try: return http_json(url, body, timeout)
    except Exception: return None

NEEDS_KEY = "the server asks for a key (HTTP %s), and Plimsoll cannot send one. Start it without a key for the test"

def why_not(url):
    """Why url gave nothing, in words: an answer that refuses is not the same as no answer."""
    try: http_json(url); return "its answer could not be read"
    except urllib.error.HTTPError as e: return NEEDS_KEY % e.code if e.code in (401, 403) else f"it answers HTTP {e.code}"
    except Exception as e: return str(getattr(e, "reason", "") or e)

def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- request settings (--extra)
# Keys the bench itself sets on every request. Merged from --extra they would silently change what is measured
# (a max_tokens or stop cuts decode short, stream:false kills per-token timing, a fixed seed or model overrides the run's own),
# so they are refused, in the CLI and the web runner alike.
RESERVED_KEYS = ("model", "messages", "prompt", "max_tokens", "max_completion_tokens", "n_predict", "stream", "stream_options",
                 "n", "seed", "stop", "best_of", "echo")
# These would too: how long an answer gets, what a server may reuse or knows beforehand, what an answer may hold, and work besides writing it.
REFUSED_KEYS = ("ignore_eos min_tokens min_length min_new_tokens max_new_tokens max_length stop_token_ids stop_strings stop_regex t_max_predict_ms truncate_prompt_tokens n_keep "
                "cache_prompt cache_salt n_cache_reuse id_slot prompt_cache_key prompt_cache_retention prediction "
                "grammar json_schema response_format structured_outputs guided_json guided_regex guided_choice guided_grammar regex ebnf logit_bias allowed_token_ids bad_words tools tool_choice functions function_call "
                "logprobs top_logprobs prompt_logprobs n_probs use_beam_search").split()
# What may be added (SPEC 8). A name that is on no list is sent, since servers learn new settings all the time, and the receipt, the label and the card name it.
SAMPLING_KEYS = ("temperature top_p top_k min_p typical_p top_n_sigma tfs_z top_a repeat_penalty repetition_penalty presence_penalty frequency_penalty repeat_last_n "
                 "dry_multiplier dry_base dry_allowed_length dry_penalty_last_n dry_sequence_breakers xtc_probability xtc_threshold mirostat mirostat_tau mirostat_eta "
                 "dynatemp_range dynatemp_exponent samplers adaptive_target adaptive_decay").split()
THINKING_KEYS = ("chat_template_kwargs reasoning_effort reasoning thinking enable_thinking thinking_budget thinking_budget_tokens thinking_token_budget reasoning_budget "
                 "reasoning_format include_reasoning separate_reasoning stream_reasoning think").split()
STANDARD_SAMPLING = {"temperature": 1.0, "top_p": 0.95, "top_k": 20}   # sent by the program and by the web runner unless something else is asked for
STANDARD_REPS, STANDARD_GEN = 5, 512

_NAME = re.compile(r"\s*([A-Za-z_][\w-]*(?:\.[A-Za-z_][\w-]*)*)\s*[=:]\s*(.*?)\s*", re.S)

def _split(s):
    """s cut at the commas that stand outside brackets and quotes."""
    out, depth, q = [""], 0, ""
    for ch in s:
        if q: q = "" if ch == q else q
        elif ch in "\"'": q = ch
        elif ch in "{[": depth += 1
        elif ch in "}]": depth -= 1
        if ch == "," and not depth and not q: out.append("")
        else: out[-1] += ch
    return [x for x in out if x.strip()]

def _value(v):
    """One value as it was typed: JSON, a number, true/false/null in any spelling, one plain word, or an object whose quotes a shell took away.
    Anything else is an error. A setting that is only nearly understood would be measured without a word about it."""
    try: return json.loads(v)
    except ValueError: pass
    if v.lower() in ("true", "false", "null", "none"): return {"true": True, "false": False}.get(v.lower())
    if re.fullmatch(r"[+-]?\d+", v): return int(v)
    if re.fullmatch(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", v): return float(v)
    if re.fullmatch(r"[A-Za-z][\w.+/-]*", v): return v
    if v[:1] == "{" and v[-1:] == "}": return _settings(_split(v[1:-1]))
    if v[:1] == "[" and v[-1:] == "]": return [_value(x.strip()) for x in _split(v[1:-1])]
    if _NAME.fullmatch(v): return _settings([v])                              # a:b:1, what bash makes of {"a":{"b":1,"c":2}} without quotes around it
    raise ValueError(f"cannot read the value {v!r}")

def _settings(words):
    """name=value, name:value or outer.inner=value, each word one setting, as one object."""
    out = {}
    def put(d, name, v):
        if isinstance(d.get(name), dict) and isinstance(v, dict):
            for k2, v2 in v.items(): put(d[name], k2, v2)
        elif name in d: raise ValueError(f"{name} is set twice")
        else: d[name] = v
    for w in words:
        m = _NAME.fullmatch(w)
        if not m: raise ValueError(f"cannot read {w!r}")
        *path, last = m.group(1).split("."); v = {last: _value(m.group(2))}
        for x in reversed(path): v = {x: v}
        for name, x in v.items(): put(out, name, x)
    return out

def parse_extra(s):
    """--extra as one object: words (temperature=1.0 top_p=0.95), which every shell passes on as they are, or JSON, also where the shell took its quotes away."""
    if not s: return {}
    words = [s] if isinstance(s, str) else list(s); t = " ".join(words).strip()
    if len(t) > 1 and t[0] == t[-1] == "'": t = t[1:-1].strip()               # the Command Prompt passes single quotes on
    try: v = _value(t) if t[:1] in "{[" else _settings(words)
    except ValueError as e: sys.exit(f"--extra: {e}. Write settings as words, the same in every shell: --extra {' '.join(extra_words(STANDARD_SAMPLING))}. JSON works too.")
    if not isinstance(v, dict): sys.exit("--extra must be settings with names, e.g. --extra temperature=1.0")
    bad, odd = [k for k in v if k in RESERVED_KEYS], [k for k in v if k in REFUSED_KEYS]; only = "Pass only sampling and thinking settings (temperature, top_p, top_k, chat_template_kwargs, reasoning_effort, ...)."
    if bad: sys.exit(f"--extra may not set {', '.join(bad)}: the bench sets these itself on every request. {only}")
    if odd: sys.exit(f"--extra may not set {', '.join(odd)}: that would change what is measured. {only}")
    if any(not re.fullmatch(r"[A-Za-z_][\w.-]*", k) for k in v): sys.exit("--extra: the name of a setting is one word, e.g. temperature")
    return v

def with_preset(extra, preset="standard"):
    """What goes with every request: the standard sampling settings, unless --extra brings sampling settings of its own (then only those) or the server's own are wanted."""
    return dict(extra) if preset == "server" or any(k in SAMPLING_KEYS for k in extra) else {**STANDARD_SAMPLING, **extra}

def _std(k, v): return k in STANDARD_SAMPLING and not isinstance(v, bool) and v == STANDARD_SAMPLING[k]      # to Python true is 1
def preset_of(extra):
    own = {k: v for k, v in extra.items() if k in SAMPLING_KEYS}
    return "server" if not own else "standard" if len(own) == len(STANDARD_SAMPLING) and all(_std(k, v) for k, v in own.items()) else "custom"

def js_num(v):
    """A number as JavaScript writes it: both clients word the same setting alike."""
    if isinstance(v, int) or (v.is_integer() and abs(v) < 1e21): return str(int(v))
    m, _, e = repr(v).partition("e"); return m if not e else f"{decimal.Decimal(repr(v)):f}" if -7 < int(e) < 0 else f"{m}e{int(e):+d}"

def not_standard(extra, reps, gen):
    """In what a run departs from a standard one (SPEC 8), in words. The receipt keeps the list; its label and its card print it."""
    out = []; say = lambda v: str(v).lower() if isinstance(v, bool) else js_num(v) if isinstance(v, (int, float)) else "set"
    if reps != STANDARD_REPS: out.append(f"{reps} round{'' if reps == 1 else 's'} instead of {STANDARD_REPS}")
    if gen != STANDARD_GEN: out.append(f"answers of {gen} tokens instead of {STANDARD_GEN}")
    if preset_of(extra) == "server": out.append("sampling as the server sets it")
    else:
        out += [f"{k} {say(extra[k])}" for k in sorted(extra) if k in SAMPLING_KEYS and not _std(k, extra[k])]
        left = [k for k in STANDARD_SAMPLING if k not in extra]
        if left: out.append(" and ".join(left) + f" as the server sets {'it' if len(left) == 1 else 'them'}")
    also = sorted(k for k in extra if k not in SAMPLING_KEYS and k not in THINKING_KEYS)
    return out + ([f"also sent {', '.join(also)}"] if also else [])

def extra_words(d, outer=""):
    """The same settings as words again, or None if one of them does not fit into a word."""
    out = []
    for name, v in d.items():
        if not re.fullmatch(r"[A-Za-z_][\w-]*", name): return None
        if v and isinstance(v, dict):
            inner = extra_words(v, outer + name + ".")
            if inner is None: return None
            out += inner; continue
        t = v if isinstance(v, str) else json.dumps(v)
        try: back = _value(t)
        except ValueError: return None
        if type(back) is not type(v) or back != v or not re.fullmatch(r"[\w.+/-]+", t): return None
        out.append(f"{outer}{name}={t}")
    return out

def _quote(x):
    """One argument as it has to be typed in this system's shell. A path with a space in it gets double quotes: mask_args knows it by them."""
    if re.fullmatch(r"[\w+=:./\\-]+" if os.name == "nt" else r"[\w@%+=:,./-]+", x): return x           # PowerShell makes two arguments of a,b
    if os.name == "nt": return '"' + re.sub(r'(\\*)("|$)', lambda m: m.group(1) * 2 + ('\\"' if m.group(2) else ""), x) + '"'
    import shlex
    return f'"{x}"' if not re.search(r'["$`\\!]', x) else shlex.quote(x)

def command(argv, extra):
    """The command that repeats this run, written so that it can be pasted into a shell again."""
    out, i = [], 0
    while i < len(argv):
        x = argv[i]; i += 1
        if x.startswith("--e") and "--extra".startswith(x.split("=", 1)[0]):
            while "=" not in x and i < len(argv) and not argv[i].startswith("-"): i += 1
        else: out.append(x)
    if extra: out += ["--extra"] + (extra_words(extra) or [json.dumps(extra)])
    return "python plimsoll.py " + " ".join(map(_quote, out))


# ---------------------------------------------------------------- the one measured request
def _lines(r):
    """Every line of an answer, and how long it was waited for. A line that was there already takes some millionths of a second, which is this
    computer's own work and counts as nothing: a slow computer must find the same pieces as a fast one."""
    while True:
        a = time.perf_counter(); raw = r.readline(); w = time.perf_counter() - a
        if not raw: return
        yield raw, w if w > 1e-4 else 0

class Client:
    def __init__(self, url, model, extra):
        self.url, self.model, self.extra = url.rstrip("/"), model, extra

    def chat(self, content, max_tokens, seed):
        body = {"model": self.model, "messages": [{"role": "user", "content": content}], "max_tokens": max_tokens,
                "stream": True, "stream_options": {"include_usage": True}, "seed": seed}
        body.update(self.extra)
        req = urllib.request.Request(self.url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
        t0 = time.perf_counter(); first = last = None; usage = timings = None; events = 0; done = False; gaps = []; text = []; vis = []; finish = None; rkey = None; burst = most = 0; idle = 0
        with urllib.request.urlopen(req, timeout=3600) as r:
            for raw, waited in _lines(r):
                line = raw.decode("utf-8", "replace").strip(); idle += waited
                if line == "data: [DONE]": done = True
                if not line.startswith("data:") or line == "data: [DONE]": continue
                ev = json.loads(line[5:])
                usage = ev.get("usage") or usage; timings = ev.get("timings") or timings
                for ch in ev.get("choices") or []:
                    d = ch.get("delta") or {}; finish = ch.get("finish_reason") or finish
                    rkey = rkey or next((k for k in ("reasoning_content", "reasoning") if d.get(k)), None)
                    c, rc = d.get("content") or "", d.get("reasoning_content") or d.get("reasoning") or ""
                    if c or rc:
                        now = time.perf_counter()
                        if last is not None: gaps.append(now - last)
                        first = first if first is not None else now; last = now; events += 1; text.append(rc + c); vis.append(c)
                        if idle > .001: idle = 0; burst = 0                      # what came at one moment: one step of the server, or a piece that something on the way had collected
                        burst += 1; most = max(most, burst)
        u = usage or {}
        cached = (timings or {}).get("cache_n")
        if cached is None: cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
        return {"prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"), "cached": cached,
                "_usage_seen": usage is not None, "_whole": bool(finish or done), "_cache_seen": cached is not None, "_rkey": rkey,
                "t0": t0, "first": first, "last": last, "ttft_ms": None if first is None else round((first - t0) * 1000, 2),
                "decode_s": None if first is None else last - first, "events": events, "max_burst": most, "finish": finish,
                "gap_p50_ms": round(quant(gaps, .5) * 1000, 2) if gaps else None, "gap_p99_ms": round(quant(gaps, .99) * 1000, 2) if gaps else None,
                "server": {k: (timings or {}).get(k) for k in ("prompt_per_second", "predicted_per_second")} if timings else None,
                "_text": "".join(text), "_visible": "".join(vis)}


# ---------------------------------------------------------------- server discovery + hardware (read, never guessed)
def endpoint_class(host):
    """loopback | own-address | remote. An address is this machine's own if a socket can be bound to it."""
    import socket
    if host in ("127.0.0.1", "localhost", "::1"): return "loopback"
    try:
        for fam, _, _, _, sa in socket.getaddrinfo(host, None, type=socket.SOCK_DGRAM):
            sk = socket.socket(fam, socket.SOCK_DGRAM)
            try: sk.bind((sa[0], 0)); return "own-address"
            except OSError: pass
            finally: sk.close()
    except OSError: pass
    return "remote"

# ---- what does not belong in a receipt that is made to be posted: the network's addresses and names, what signs a person in, whose home folder it is.
# MASKS is in the web runner too, character for character; a test holds the two together. No look-behind in it: Safari before 16.4 cannot read such a pattern.
# What stands before a user's folder: /home/, /Users/ and \Users\ in any spelling, also on a share or a mount (\\nas\Users\, /mnt/c/Users/,
# \\wsl.localhost\Ubuntu\home\); /media/ only when two more folders follow, which is where a Linux desktop puts a user's disks (/media/NAME/DISK/).
_DIR = r"([\\/]home[\\/]+|[\\/][Uu][Ss][Ee][Rr][Ss][\\/]+|[\\/]media[\\/]+(?=[^\\/\"]+[\\/]+[^\\/\"]+[\\/]))"
MASKS = (                                                                      # (pattern, flags, what stands there afterwards), one after the other
    (_DIR + r"[^\\/\"]+", "", r"\1<user>"),                                    # in a path the name goes up to the next separator, whatever is in it: John Smith, O'Brien
    (r"(^|[ \t\"'=])([\\/]{2})(?!(?:wsl(?:\.localhost|\$)|[?.])[\\/])[^\\/ \t\"']+(?=[\\/])", "", r"\1\2<host>"),   # the server of a share: \\nas\models, //nas/models
    (r"(:\/\/)[^\/ \t\"']+@", "", r"\1<user>@"),                               # http://name:password@
    (r"([?&][A-Za-z0-9_.-]*(?:key|token|secret|signature|sig|password|passwd|pwd|auth)=)[^& \t\"'#]+", "i", r"\1<key>"),   # ?api_key=
    (r"(^|[^\w.])(?!127\.0\.0\.1(?!\d)|0\.0\.0\.0(?!\d))(?:\d{1,3}\.){3}\d{1,3}(?![\w.]*\w)", "", r"\1<host>"),            # an IPv4 address, but 127.0.0.1 and 0.0.0.0 say nothing
    (r"(^|[^A-Za-z0-9_:.])(?:(?:[0-9A-Fa-f]{1,4}:){1,7}:(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4})*)?|(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4})(?:%[A-Za-z0-9]+)?(?![A-Za-z0-9_:.])", "", r"\1<host>"),   # IPv6: shortened with ::, or all eight groups (a PCI address or a MAC address has fewer)
    (r"(^|\/\/|[^A-Za-z0-9_.\/\\-])(?:[A-Za-z0-9_-]+\.)+(?:localdomain|local|lan|home\.arpa|home|internal|intranet|corp|private|lab|ts\.net)(?![A-Za-z0-9_-]|\.[A-Za-z0-9])", "i", r"\1<host>"),       # box.lan, gpu2.home.lan: names that only exist inside a network
    (r"(:\/\/(?:<user>@)?)(?!localhost(?![A-Za-z0-9_.-]))[A-Za-z0-9_-]+(?![A-Za-z0-9_.-])", "i", r"\1<host>"),            # http://box: a name without a dot is one of a private network, too
)
_MASKS = [(re.compile(pat, re.A | (re.I if fl else 0)), to) for pat, fl, to in MASKS]
_HOME_ARG = re.compile(_DIR + r"[^\\/\"\s:;,=|<>]+(?:(?: (?!-)[^\\/\"\s:;,=|<>&]+)+(?=[\\/]))?")   # in a command line, outside quotes: one word, and more only if they lead to a separator
# Options whose value is a machine, or a list of them: --host, --rpc, --master-addr, --dist-init-addr; and OLLAMA_HOST= in front of a command
_HOST_ARG = re.compile(r"((?:^|[\s\"'])(?:--?(?:(?:[\w-]*[-_])?(?:host|hostname|addr|address|ip)|rpc(?:[-_]servers?)?|bind|head[-_]node)|(?:[A-Z][A-Z0-9_]*_)?(?:HOST|HOSTNAME|ADDR|ADDRESS))(?:\s*=\s*|\s+)\"?)(?!-)([^\s\"]+)")
# Options whose value is a key, a token or a password; all values of --api-key, which takes several. Not --max-tokens, --eos-token, --api-key-file, --ssl-keyfile
_KEY_ARG = re.compile(r"(?i)((?:^|[\s\"'])--?(?:([\w-]*api[-_]?keys?)|[\w-]*(?:api|admin|access|secret|auth|private|horde|master)[-_]?(?:key|token)s?|hf[-_]?token|hft|[\w-]*passw(?:or)?d|pwd|(?:[\w-]*[-_])?(?:auth|secret|credentials?)|bearer|token|key)(?:\s*=\s*|\s+))(?!-)((?:\"[^\"]*\"|'[^']*'|[^\s\"']+)(?:\s+(?!-|&&|\|)(?:\"[^\"]*\"|'[^']*'|[^\s\"']+))*)")
_KEY_ENV = re.compile(r"((?:^|[\s\"'])(?:[A-Z][A-Z0-9_]*_)?(?:API_KEYS?|ACCESS_KEY|SECRET_KEY|TOKEN|SECRET|PASSWORD|PASSWD)=)(?:\"[^\"]*\"|'[^']*'|[^\s\"']+)")
_KEY_SHAPE = re.compile(r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?(?:\w+ +)?)[^\s\"']+|\b()(?:hf_[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_\w{16,}|nvapi-[\w-]{16,})|((?:^|[\s\"'=:]))sk-[\w-]{20,}")

def _net(s, host=None):
    """s without the names and addresses of a network. host is the endpoint's own name, which can be any name; it is replaced where it stands as a whole one."""
    if host and host.lower() not in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
        s = re.sub(r"(?ai)(^|[^A-Za-z0-9_.-])" + re.escape(host) + r"(?![A-Za-z0-9_-]|\.[A-Za-z0-9])", r"\1<host>", s)
    for pat, to in _MASKS[1:]: s = pat.sub(to, s)
    return s

def mask(o, host=None):
    """Every string inside o without the network's addresses and names (<host>), the names of home folders (<user>), and passwords or keys in
    an address (<key>). A string is one address, one path or one name. Nothing that a reading or a check depends on is touched: ports, flags,
    file names and model names stay. A name that nothing marks as one stays too (/data/alice/): whoever posts a receipt looks it over first."""
    if isinstance(o, dict): return {k: mask(v, host) for k, v in o.items()}
    if isinstance(o, list): return [mask(v, host) for v in o]
    return _net(_MASKS[0][0].sub(_MASKS[0][1], o), host) if isinstance(o, str) else o

def _hide_hosts(m):
    """The value of --host, --rpc and their like: one machine or a list of them, each with its port."""
    def one(v):
        q = re.match(r"((?:[A-Za-z][\w+.-]*://)?)(\[[^\]]*\]|[^:/]*)(.*)", v, re.S); name = q.group(2).strip("[]").lower()
        return v if not name or name.isdigit() or "<" in name or name in ("localhost", "127.0.0.1", "0.0.0.0", "::", "::1", "*") else q.group(1) + "<host>" + q.group(3)
    return m.group(1) + ",".join(map(one, m.group(2).split(",")))

def mask_args(s, host=None):
    """The same for a command line: a path in quotes is one path; outside quotes a space may end it, so a name is taken with care."""
    if not s: return s
    s = re.sub(r'"[^"]*"|[^"]+', lambda m: (_MASKS[0][0] if m.group(0)[0] == '"' else _HOME_ARG).sub(r"\1<user>", m.group(0)), s)
    return _HOST_ARG.sub(_hide_hosts, _net(s, host))

def hide_keys(s):
    """A command line without its keys: the values of --api-key, --token, --password and their like, NAME_TOKEN=, and what has the shape of a known kind of token."""
    if not s: return s
    def arg(m):
        rest = "" if m.group(2) else re.sub(r"^(?:\"[^\"]*\"|'[^']*'|[^\s\"']+)", "", m.group(3))   # only --api-key takes several
        return m.group(1) + "<key>" + rest
    s = _KEY_ENV.sub(r"\1<key>", _KEY_ARG.sub(arg, s))
    return _KEY_SHAPE.sub(lambda m: (m.group(1) or m.group(3) or "") + "<key>", s)

def login_name():
    """The name this program's user signed in with: a folder of that name is theirs wherever it stands (/data/alice/)."""
    import getpass
    try: return getpass.getuser()
    except Exception: return ""

MASKED_FIELDS = (("server", ("url", "model", "model_path")), ("hardware", ("server_argv", "weights_path", "weights_path_in_container")), ("fidelity", ("reference", "error")))

def mask_receipt(rec, host, user=""):
    """Mask the fields of a receipt that hold addresses, paths or a server's error text, and only those: a 4-part version number is not an address.
    The model id is one of them: llama.cpp reports the weights' full path as the id, home folder and all."""
    ref = (rec.get("fidelity") or {}).get("reference"); own = re.compile(r"(?i)([\\/])" + re.escape(user) + r"(?=[\\/\"'\s]|$)") if len(user) > 1 else None
    def one(f, v): v = f(v, host); return own.sub(r"\1<user>", v) if own and isinstance(v, str) else v
    rec["reproduce"] = one(mask_args, rec.get("reproduce")); rec["model"] = one(mask, rec.get("model"))
    for blk, keys in MASKED_FIELDS:
        if rec.get(blk): rec[blk] = {k: (one(mask_args if k in ("server_argv", "error") else mask, v) if k in keys else v) for k, v in rec[blk].items()}
    for part in ("weights", "weights_active"):
        w = (rec.get("hardware") or {}).get(part)
        if isinstance(w, dict) and w.get("error"): rec["hardware"][part] = dict(w, error=one(mask_args, w["error"]))
    for c in (rec.get("integrity") or []) + (rec.get("conformance") or []):
        if "did not run" in str(c.get("detail")): c["detail"] = one(mask_args, c["detail"])
        elif ref: c["detail"] = str(c.get("detail")).replace(ref, rec["fidelity"]["reference"])          # its name can be a path, and the sentences about it hold the name too
    if ref and rec.get("void"): rec["void"] = [x.replace(ref, rec["fidelity"]["reference"]) for x in rec["void"]]
    for can in ("canary", "canary_concurrent"):
        c = rec.get(can) or {}
        for x in (c.get("items") or []) + (c.get("again") or []):
            if x.get("refused") and x.get("answer"): x["answer"] = one(mask_args, x["answer"])

def discover(url):
    info = {"url": url}
    props = try_json(url + "/props")
    models = try_json(url + "/v1/models")
    if models is None: sys.exit(f"cannot read {url}/v1/models: {why_not(url + '/v1/models')}")
    m0 = (models.get("data") or [{}])[0]
    info["model"] = m0.get("id"); info["ctx_limit"] = m0.get("max_model_len")
    if props and props.get("build_info"):
        info["engine"] = "llama.cpp"; info["engine_build"] = props.get("build_info")
        info["ctx_limit"] = (props.get("default_generation_settings") or {}).get("n_ctx") or info["ctx_limit"]
        info["model_path"] = props.get("model_path"); info["slots"] = props.get("total_slots")
        if props.get("chat_template"): info["chat_template_sha"] = hashlib.sha256(props["chat_template"].encode()).hexdigest()[:12]
    else:
        sg = try_json(url + "/get_server_info") or try_json(url + "/server_info")
        ver = try_json(url + "/version")
        if sg and (sg.get("version") or sg.get("context_length")):
            info["engine"] = "sglang"; info["engine_build"] = sg.get("version"); info["ctx_limit"] = sg.get("context_length") or info["ctx_limit"]
            info["model_path"] = sg.get("model_path")
        elif ver and ver.get("version"):
            info["engine"] = "vllm"; info["engine_build"] = ver.get("version"); info["model_path"] = m0.get("root")
        else:
            info["engine"] = m0.get("owned_by") or "unknown"
    info["ctx_limit_source"] = "server" if info.get("ctx_limit") else None
    # "loopback" (the key's first name) means the server is on THIS machine: a loopback address, or one of the machine's own
    # addresses (a server bound to its LAN address is just as local, and its hardware is just as readable).
    info["endpoint"] = endpoint_class(urllib.parse.urlparse(url).hostname)
    info["loopback"] = info["endpoint"] != "remote"
    if not info["loopback"]:
        rtt = []
        for _ in range(9):
            t = time.perf_counter(); try_json(url + "/v1/models"); rtt.append((time.perf_counter() - t) * 1000)
        info["rtt_ms_median"] = round(med(rtt), 2)
    return info

def doctor(url, extra, model=None, quiet=False):
    """Probe the endpoint BEFORE measuring and say which rules this engine lets Plimsoll enforce.
    blocked  = a rule cannot be applied at all -> no run.  weakened = the run goes ahead, the receipt says what was not checked."""
    info = discover(url); cl = Client(url, model or info["model"] or "default", extra); out = []
    def add(rule, status, detail): out.append({"rule": rule, "status": status, "detail": detail})
    nonce = f"{time.time_ns():x}"
    try:
        dr = random.Random(); m = cl.chat(f"[plimsoll doctor {nonce} a]\n" + gen_prompt("prose", dr)[0], 256, 1)
    except Exception as e:
        code = getattr(e, "code", None)
        try: own = " ".join(e.read(400).decode("utf-8", "replace").split()) if code else ""
        except Exception: own = ""
        add("streaming chat completions", "blocked", NEEDS_KEY % code if code in (401, 403) else f"POST /v1/chat/completions failed: {str(e)[:160]}" + (f". The server says: {own[:240]}" if own else "")
            + (f". If it does not know one of the settings sent along ({', '.join(extra)}), " + ("the standard ones can be left out with --preset server" if preset_of(extra) == "standard" else "take it out of --extra") if code in (400, 422) and extra else ""))
        return tell(info, cl, out, quiet)
    add("streaming chat completions", "ok" if m["events"] >= 2 else "blocked",
        f"{m['events']} streamed deltas" + ("" if m["events"] >= 2 else " — TTFT and decode cannot be separated"))
    if not m["_usage_seen"] or m["prompt_tokens"] is None:
        add("depth read back (usage.prompt_tokens)", "blocked", "the stream carries no usage block even with stream_options.include_usage; depth cannot be read back from the server")
    else:
        add("depth read back (usage.prompt_tokens)", "ok", f"usage at stream end: {m['prompt_tokens']} prompt / {m['completion_tokens']} completion tokens")
    if m["completion_tokens"] and m["events"]:
        tpe = m["completion_tokens"] / m["events"]
        add("decode timing per token", "ok" if tpe < 1.05 else "info",
            f"{tpe:.2f} tokens per streamed event" + ("" if tpe < 1.05 else " — the engine streams bursts (speculative decoding?); event gaps are per burst, decode rate is unaffected"))
    add("reasoning stream field", "info", f"'{m['_rkey']}'" if m["_rkey"] else "no reasoning deltas seen with these settings")
    # cache: is the cached-token count reported, and does a repeat get reused?
    body = f"[plimsoll doctor {nonce} cache]\n" + filler(1500, 77) + "\n\nSummarise the text above in one line."
    c1 = cl.chat(body, 8, 2); c2 = cl.chat(body, 8, 2)
    if not c2["_cache_seen"]:
        add("cold prefill proven uncached", "weakened", "no cached-token count in the response (neither timings.cache_n nor usage.prompt_tokens_details.cached_tokens); prefill stays cold by construction (unique first line), but it cannot be PROVEN per rep")
    else:
        reuse = (c2["cached"] or 0) > 0.5 * (c2["prompt_tokens"] or 1)
        add("cold prefill proven uncached", "ok", f"cached count reported ({c2['cached']} of {c2['prompt_tokens'] or '?'} on a repeat; prefix reuse {'present' if reuse else 'absent'})")
    add("cached-prefill cell (agent turn)", "ok" if c2["_cache_seen"] and (c2["cached"] or 0) > 0.5 * (c2["prompt_tokens"] or 1) else "weakened",
        "prefix reuse measurable" if c2["_cache_seen"] and (c2["cached"] or 0) > 0.5 * (c2["prompt_tokens"] or 1) else "no prefix reuse seen or not reported; the agent-turn figure will be left blank")
    add("context limit", "ok" if info.get("ctx_limit") else "weakened",
        f"{info['ctx_limit']} tokens, read from the server" if info.get("ctx_limit") else "the server does not report it; the run assumes 32768 unless you pass --max-depth, and the card says so")
    add("engine identity", "ok" if info.get("engine") not in (None, "unknown") and info.get("engine_build") else "weakened",
        f"{info.get('engine')} {info.get('engine_build') or '(no build reported)'}" + ("" if info.get("loopback") else " — remote endpoint: hardware and launch argv cannot be read"))
    # concurrency: do two streams overlap?
    res = [None, None]
    qs = [gen_prompt("prose", random.Random())[0] for _ in range(2)]
    def one(i): res[i] = cl.chat(f"[plimsoll doctor {nonce} conc {i}]\n" + qs[i], 96, 3 + i)
    ts = [threading.Thread(target=one, args=(i,)) for i in range(2)]; [t.start() for t in ts]; [t.join() for t in ts]
    if all(r and r["first"] is not None for r in res):
        ov = res[0]["first"] < res[1]["last"] and res[1]["first"] < res[0]["last"]
        add("concurrent streams", "ok" if ov else "info", "two streams overlap (the server batches)" if ov else "the server ran two streams one after the other; the concurrency curve will be flat")
    return tell(info, cl, out, quiet)

def tell(info, cl, out, quiet):
    """The doctor's table, printed whether or not a rule is blocked: a refusal without its reason helps nobody."""
    blocked = any(c["status"] == "blocked" for c in out)
    if not quiet:
        print(f"\nPlimsoll doctor · {info['url']} · {info.get('engine')} {info.get('engine_build') or ''} · {cl.model}\n")
        mark = {"ok": "  ok      ", "weakened": "  WEAKENED", "blocked": "  BLOCKED ", "info": "  info    "}
        for c in out: print(f"{mark[c['status']]}  {c['rule']:<38} {c['detail']}")
        print("\n" + ("BLOCKED: this endpoint cannot carry a Plimsoll receipt until the blocked rules are met." if blocked else
                      "Runnable. Weakened rules are stamped into the receipt and shown on the card." if any(c["status"] == "weakened" for c in out) else "Runnable: every rule can be enforced."))
    return {"engine": info, "checks": out, "blocked": blocked}


def run_cmd(argv, timeout=15):
    """What a tool of the system prints. A letter in another encoding than expected must not end the run: it is replaced."""
    try: return subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=timeout).stdout or ""
    except Exception: return ""

def run_ps(cmd, timeout=15):
    """What a PowerShell command prints, every letter as it is. PowerShell writes in the console's old encoding, which has no Chinese
    and in which an umlaut is another byte than in the rest of Windows. So the text comes as the numbers of its letters."""
    out = run_cmd(["powershell", "-NoProfile", "-Command", f"$o=@(&{{{cmd}}}) -join [string][char]10;[int[]][char[]]$o -join ' '"], timeout)
    try: return b"".join(int(x).to_bytes(2, "little") for x in out.split()).decode("utf-16-le", "replace").strip()
    except (ValueError, OverflowError): return ""

def _cmdline(pid):
    """The command line as one string. An argument with a space in it gets quotes, so that it can be told from the next one."""
    try: a = open(f"/proc/{pid}/cmdline", "rb").read().decode("utf-8", "replace").rstrip("\0").split("\0")
    except Exception: return None
    return " ".join(f'"{x}"' if len(a) > 1 and re.search(r"\s", x) and '"' not in x else x for x in a).strip()

def server_proc(port):
    """(pid, argv, how it was found) of the process listening on the port — read from the OS, never from a container name
    or compose file. Linux: `ss` names the pid only for the caller's own processes, so a server run by another user (a
    container's root) is found by its command line instead: the one process whose argv names this port."""
    if platform.system() == "Windows":
        out = run_ps(f"$p=(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue|Select -First 1).OwningProcess;"
                     f"if($p){{\"$p|\"+(Get-CimInstance Win32_Process -Filter \"ProcessId=$p\").CommandLine}}")
        pid, _, argv = out.partition("|")
        return (pid or None, argv or None, "listening socket") if out else (None, None, None)
    out = run_cmd(["ss", "-ltnpH", f"sport = :{port}"])
    m = re.search(r'pid=(\d+)', out)
    if m:
        pid = m.group(1)
        try: comm = open(f"/proc/{pid}/comm").read().strip()
        except Exception: comm = ""
        if comm == "docker-proxy" and shutil.which("docker"):
            cid = run_cmd(["docker", "ps", "-q", "--filter", f"publish={port}"]).split()
            if cid:
                pid = run_cmd(["docker", "inspect", "-f", "{{.State.Pid}}", cid[0]]).strip() or pid
        return pid, _cmdline(pid), "listening socket"
    if shutil.which("docker"):                                                # a published container port: docker knows which container
        cid = run_cmd(["docker", "ps", "-q", "--filter", f"publish={port}"]).split()
        if len(cid) == 1:
            top = run_cmd(["docker", "inspect", "-f", "{{.State.Pid}}", cid[0]]).strip()
            if top.isdigit():                                                 # PID 1 may be an entrypoint shell or init: prefer a child that names a model
                tree = sorted(proc_tree(top), key=int)
                best = next((x for x in tree if re.search(r"(?:^|\s)(?:-m|--model|--model-path|--model-dir|serve)\s", _cmdline(x) or "")), top)
                return best, _cmdline(best), "docker's published port"
    pat = re.compile(r"(?:--port|--api-port|-p)[ =]%d(?!\d)" % port)
    hits = []
    for d in os.listdir("/proc") if os.path.isdir("/proc") else []:
        if d.isdigit() and d != str(os.getpid()):
            c = _cmdline(d)
            if c and pat.search(c) and "docker-init" not in c.split(" ")[0] and "plimsoll" not in c: hits.append((d, c))
    if len({c for _, c in hits}) == 1:                                        # one server, possibly with worker processes of the same argv
        return min(hits, key=lambda x: int(x[0]))[0], hits[0][1], "command line naming the port"
    return None, None, None

def server_argv(port): return server_proc(port)[1]

def proc_tree(pid):
    """pid and every descendant (engines fork workers that hold the GPU), from /proc."""
    kids = {}
    for d in os.listdir("/proc") if os.path.isdir("/proc") else []:
        if d.isdigit():
            try: kids.setdefault(open(f"/proc/{d}/stat").read().rsplit(")", 1)[1].split()[1], []).append(d)
            except Exception: pass
    out, todo = set(), [str(pid)]
    while todo:
        x = todo.pop()
        if x not in out: out.add(x); todo += kids.get(x, [])
    return out

def server_gpus(pid):
    """Indices of the NVIDIA GPUs the server process (or a worker of it) holds memory on, or None if that cannot be read."""
    if not pid or not shutil.which("nvidia-smi"): return None
    tree = proc_tree(pid) if os.path.isdir("/proc") else {str(pid)}
    uu = {v[1].strip() for v in (l.split(",") for l in run_cmd(["nvidia-smi", "--query-compute-apps=pid,gpu_uuid", "--format=csv,noheader"]).splitlines())
          if len(v) >= 2 and v[0].strip() in tree}
    idx = sorted(v[0].strip() for v in (l.split(",") for l in run_cmd(["nvidia-smi", "--query-gpu=index,uuid", "--format=csv,noheader"]).splitlines())
                 if len(v) >= 2 and v[1].strip() in uu)
    return idx or None

def rel_to_server(path, pid, argv):
    """A relative weights path as the SERVER meant it: against the server's working folder (Linux: /proc/PID/cwd), else
    against the folder its executable is in. Returned only if a file or folder is really there."""
    import shlex
    cands = []
    try: cands.append(os.readlink(f"/proc/{pid}/cwd"))
    except Exception: pass
    try: cands.append(os.path.dirname(shlex.split(argv or "", posix=os.name != "nt")[0].strip('"')))
    except Exception: pass
    for c in cands:
        full = os.path.normpath(os.path.join(c, path))
        if c and os.path.exists(full): return full
    return None

def docker_mounts(pid):
    """Mount table of the container the process runs in ([] if it is not in one)."""
    if not pid or not shutil.which("docker") or not os.path.isdir("/proc"): return []
    anc, x = set(), str(pid)
    while x and x != "0" and x not in anc:
        anc.add(x)
        try: x = open(f"/proc/{x}/stat").read().rsplit(")", 1)[1].split()[1]
        except Exception: break
    for cid in run_cmd(["docker", "ps", "-q"]).split():
        cp, _, mj = run_cmd(["docker", "inspect", "-f", "{{.State.Pid}}|{{json .Mounts}}", cid]).strip().partition("|")
        if cp in anc:
            try: return json.loads(mj or "[]")
            except ValueError: return []
    return []

def hf_cache_path(repo, argv, pid):
    """A Hugging Face repo id ('org/name') -> its snapshot folder in the local cache: the server's own cache if it runs in
    a container (through its mounts), else $HF_HOME or ~/.cache/huggingface. The --revision in the argv, else the newest."""
    if not repo or not re.fullmatch(r"[\w.\-]+/[\w.\-]+", repo): return None
    roots = [m.get("Source") for m in docker_mounts(pid) if "huggingface" in (m.get("Destination") or "")]
    roots += [os.environ.get("HF_HOME"), os.path.expanduser("~/.cache/huggingface")]
    rev = re.search(r"--revision[ =](\S+)", argv or "")
    for r in [x for x in roots if x]:
        for hub in (os.path.join(r, "hub"), r):
            snaps = os.path.join(hub, "models--" + repo.replace("/", "--"), "snapshots")
            if not os.path.isdir(snaps): continue
            if rev and os.path.isdir(os.path.join(snaps, rev.group(1))): return os.path.join(snaps, rev.group(1))
            ds = sorted((os.path.join(snaps, d) for d in os.listdir(snaps)), key=os.path.getmtime)
            if ds: return ds[-1]
    return None

def docker_host_path(pid, path):
    """A container's path for the weights -> the host's path, through the container's own mount table."""
    if not pid or not path or not shutil.which("docker") or not os.path.isdir("/proc"): return None
    anc, x = set(), str(pid)
    while x and x != "0" and x not in anc:
        anc.add(x)
        try: x = open(f"/proc/{x}/stat").read().rsplit(")", 1)[1].split()[1]
        except Exception: break
    for cid in run_cmd(["docker", "ps", "-q"]).split():
        cp, _, mj = run_cmd(["docker", "inspect", "-f", "{{.State.Pid}}|{{json .Mounts}}", cid]).strip().partition("|")
        if cp not in anc: continue
        best = None
        try: mounts = json.loads(mj or "[]")
        except ValueError: mounts = []
        for m in mounts:
            d = (m.get("Destination") or "").rstrip("/")
            if d and (path == d or path.startswith(d + "/")) and (best is None or len(d) > len(best[0])): best = (d, m.get("Source") or "")
        return best[1] + path[len(best[0]):] if best else None
    return None

def weights_fingerprint(path, full=False):
    if not path or not os.path.exists(path): return None
    files = [path] if os.path.isfile(path) else sorted(os.path.join(path, f) for f in os.listdir(path) if f.endswith((".safetensors", ".gguf")))
    if not files: return None
    h = hashlib.sha256(); size = 0
    for i, f in enumerate(files):
        size += os.path.getsize(f)
        if full or i == 0:
            with open(f, "rb") as fh:
                left = None if full else 64 << 20
                while True:
                    b = fh.read(1 << 20 if left is None else min(1 << 20, left))
                    if not b: break
                    h.update(b)
                    if left is not None:
                        left -= len(b)
                        if left <= 0: break
    return {"files": len(files), "bytes": size, ("sha256" if full else "sha256_first64MiB_of_first_file"): h.hexdigest()[:16]}

# ---------------------------------------------------------------- roofline (SPEC 5c)
# Peak memory bandwidth, GB/s, as NVIDIA states it (checked 2026-12-10 against nvidia.com product pages, datasheets and
# architecture whitepapers; 4080 SUPER computed from NVIDIA's 23 Gbps x 256-bit). Matched EXACTLY on the nvidia-smi name
# with "NVIDIA " / "GeForce " removed: a substring match puts a 4070 Ti SUPER on the 4070 Ti's figure. A card not listed
# (4060 Ti, 3080 12 GB: NVIDIA publishes no reference speed) leaves the ceiling unchecked unless --bandwidth-gbs is given.
#   datacenter: nvidia.com/en-us/data-center/{h200,h100,a100,l40s}/, H100 PCIe product brief PB-11133-001;
#   GB10: nvidia.com/en-us/products/workstations/dgx-spark/; workstation: nvidia.com product pages + RTX 6000 Ada /
#   A6000 datasheets; GeForce: nvidia.com/en-us/geforce/graphics-cards/compare/, Blackwell/Ada/GA102 whitepapers.
BANDWIDTH_GBS = {
    "RTX PRO 6000 Blackwell Workstation Edition": 1792, "RTX PRO 6000 Blackwell Max-Q Workstation Edition": 1792,
    "RTX PRO 6000 Blackwell Server Edition": 1597, "RTX PRO 5000 Blackwell": 1344,
    "RTX PRO 4500 Blackwell": 896, "RTX PRO 4500 Blackwell Server Edition": 800,
    "RTX 6000 Ada Generation": 960, "RTX A6000": 768,
    "H200 NVL": 4800, "H200": 4800, "H100 NVL": 3900, "H100 PCIe": 2000, "H100 80GB HBM3": 3350,
    "A100 80GB PCIe": 1935, "A100-SXM4-80GB": 2039, "L40S": 864, "GB10": 273,
    "RTX 5090": 1792, "RTX 5080": 960, "RTX 5070 Ti": 896, "RTX 5070": 672, "RTX 5060 Ti": 448,
    "RTX 4090": 1008, "RTX 4080 SUPER": 736, "RTX 4080": 716.8, "RTX 4070 Ti": 504,
    "RTX 3090 Ti": 1008, "RTX 3090": 936, "RTX 3080 Ti": 912, "RTX 3080": 760, "GTX 1080 Ti": 484,
}

# AMD: the "Memory Bandwidth" (Radeon RX) or "Peak Memory Bandwidth" (Radeon PRO / AI PRO) field of each card's own page on
# amd.com, read 2026-12-13. NOT the "Effective Memory Bandwidth" field beside it: that is a cache figure (3500 GB/s on the
# 7900 XTX), not the memory bus. Matched exactly, ignoring case, on the driver's name with "AMD " and "(TM)" removed
# (Linux libdrm writes "Radeon Pro", amd.com "Radeon PRO"). Mobile parts are not listed.
#   amd.com/en/products/graphics/desktops/radeon/{9000,7000,6000}-series/, .../workstations/radeon-pro/, .../radeon-ai-pro/
# Radeon 8060S / 8050S (Ryzen AI Max): no AMD bandwidth figure; computed from AMD's stated "256-bit LPDDR5x" at the stated
# maximum LPDDR5x-8000 (8000 Mb/s x 256 / 8). A machine fitted with slower memory sits lower, so this stays an upper bound.
AMD_BANDWIDTH_GBS = {
    "Radeon RX 9070 XT": 640, "Radeon RX 9070": 640, "Radeon RX 9070 GRE": 432, "Radeon RX 9060 XT": 320, "Radeon RX 9060 XT LP": 320,
    "Radeon RX 9060": 288, "Radeon RX 9050": 288, "Radeon RX 9050 4GB": 144,
    "Radeon RX 7900 XTX": 960, "Radeon RX 7900 XT": 800, "Radeon RX 7900 GRE": 576, "Radeon RX 7800 XT": 624, "Radeon RX 7700 XT": 432,
    "Radeon RX 7700": 624, "Radeon RX 7600 XT": 288, "Radeon RX 7600": 288,
    "Radeon RX 6950 XT": 576, "Radeon RX 6900 XT": 512, "Radeon RX 6800 XT": 512, "Radeon RX 6800": 512, "Radeon RX 6750 XT": 432,
    "Radeon RX 6700 XT": 384, "Radeon RX 6700": 320, "Radeon RX 6650 XT": 280, "Radeon RX 6600 XT": 256, "Radeon RX 6600": 224,
    "Radeon RX 6500 XT": 144, "Radeon RX 6400": 128,
    "Radeon PRO W7900": 864, "Radeon PRO W7900 Dual Slot": 864, "Radeon PRO W7800 48GB": 864, "Radeon PRO W7800": 576,
    "Radeon PRO W7700": 576, "Radeon PRO W7600": 288, "Radeon PRO W7500": 256, "Radeon PRO W7400": 172.8,
    "Radeon AI PRO R9700": 640, "Radeon AI PRO R9700S": 640, "Radeon AI PRO R9600": 640, "Radeon AI PRO R9600D": 640,
    "Radeon 8060S Graphics": 256, "Radeon 8050S Graphics": 256,
}
_AMD_BW = {k.lower(): v for k, v in AMD_BANDWIDTH_GBS.items()}

def gpu_short(name):
    """The name as it is matched and printed: vendor prefix and trademark marks removed."""
    n = re.sub(r"\((?:TM|R)\)", "", name or "", flags=re.I)
    return re.sub(r"\s+", " ", re.sub(r"^\s*(NVIDIA\s+|AMD\s+)?(GeForce\s+)?", "", n)).strip()

def gpu_bandwidth(name, mem_mib=None):
    n = gpu_short(name)
    if n == "RTX 3080" and mem_mib and float(mem_mib) > 11000: return None      # the 12 GB card: 384-bit, no NVIDIA figure
    return BANDWIDTH_GBS.get(n) or _AMD_BW.get(n.lower())

SKIP_T = ("nextn", "mtp", "vision", "visual", "audio", "mm_projector", "draft")
# Embedding tables other than the input one: per-layer token tables (Gemma E-series) and per-layer n-gram tables (28.8 GB of
# a 102 GB Qwen3.8-Flash-Next; counting them put the ceiling at 7.6 tok/s for a server that decodes at 34).
LOOKUP_T = ("per_layer_token_embd", "embed_tokens_per_layer", "ngram_embedding", "ple_embedding")

def _active_bytes(sizes, n_exp, n_used, emb, head):
    """Bytes a decode step must read at minimum: every always-on tensor + the routed experts scaled by used/total.
    The embedding table is a row lookup (skipped) unless it doubles as the output head. Drafter/MTP/vision tensors
    are skipped. A LOWER bound on bytes, so the ceiling it gives is an UPPER bound on single-step speed."""
    act = tot = 0
    for name, b in sizes.items():
        tot += b
        if any(s in name.lower() for s in SKIP_T): continue
        if name.startswith(emb) and any(n.startswith(head) for n in sizes): continue
        if any(t in name for t in LOOKUP_T): continue                           # lookup tables: one row is read per token, not the table
        is_exp = ("_exps" in name or ".experts." in name) and "shexp" not in name and "shared_expert" not in name
        act += b * (n_used / n_exp) if is_exp and n_exp and n_used else b
    return act, tot

# ggml tensor type numbers, read from ggml.h at llama.cpp b12977 (0-43). A number not listed is printed as "ggml type N", never guessed.
GGML_TYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 6: "Q5_0", 7: "Q5_1", 8: "Q8_0", 9: "Q8_1", 10: "Q2_K", 11: "Q3_K", 12: "Q4_K",
              13: "Q5_K", 14: "Q6_K", 15: "Q8_K", 16: "IQ2_XXS", 17: "IQ2_XS", 18: "IQ3_XXS", 19: "IQ1_S", 20: "IQ4_NL", 21: "IQ3_S",
              22: "IQ2_S", 23: "IQ4_XS", 24: "I8", 25: "I16", 26: "I32", 27: "I64", 28: "F64", 29: "IQ1_M", 30: "BF16", 34: "TQ1_0",
              35: "TQ2_0", 39: "MXFP4", 40: "NVFP4", 41: "Q1_0", 42: "Q2_0", 43: "F8_E4M3"}

def precision_of(sizes, types):
    """The weight format most of the bytes are stored in, read from the file's own header: (name, share of tensor bytes)."""
    by = {}
    for name, b in sizes.items():
        if name in types: by[types[name]] = by.get(types[name], 0) + b
    if not by: return None, None
    top = max(by, key=by.get); return top, round(by[top] / sum(by.values()), 3)

def gguf_tensor_sizes(path):
    import struct
    def rd(f, fmt): return struct.unpack("<" + fmt, f.read(struct.calcsize("<" + fmt)))[0]
    def rstr(f): return f.read(rd(f, "Q")).decode("utf-8", "replace")
    SC = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
    def rval(f, t):
        if t == 8: return rstr(f)
        if t == 9:
            it, n = rd(f, "I"), rd(f, "Q")
            if it in SC and it != 8: f.seek(n * struct.calcsize("<" + SC[it]), 1); return None
            v = [rval(f, it) for _ in range(n)]; return v if n < 64 else None
        return rd(f, SC[t])
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF": return None
        rd(f, "I"); nt, nk = rd(f, "Q"), rd(f, "Q"); kv = {}
        for _ in range(nk):
            k = rstr(f); t = rd(f, "I"); kv[k] = rval(f, t)
        infos = []; types = {}
        for _ in range(nt):
            name = rstr(f); nd = rd(f, "I"); [rd(f, "Q") for _ in range(nd)]; tt = rd(f, "I"); types[name] = GGML_TYPES.get(tt, f"ggml type {tt}"); infos.append((name, rd(f, "Q")))
        al = kv.get("general.alignment", 32); start = (f.tell() + al - 1) // al * al
    end = os.path.getsize(path) - start; infos.sort(key=lambda x: x[1])
    sizes = {n: (infos[i + 1][1] if i + 1 < len(infos) else end) - o for i, (n, o) in enumerate(infos)}
    arch = kv.get("general.architecture", "")
    return sizes, kv.get(f"{arch}.expert_count"), kv.get(f"{arch}.expert_used_count"), types

def _emb(sizes):
    """The input embedding table's name prefix: 'model.embed_tokens', or wherever a wrapper model nests it."""
    return next((k.rsplit(".weight", 1)[0] for k in sizes if k.endswith("embed_tokens.weight")), "model.embed_tokens")

def _head(sizes): return next((k.rsplit(".weight", 1)[0] for k in sizes if k.endswith("lm_head.weight")), "lm_head")

ST_BYTES = {"F64": 8, "F32": 4, "F16": 2, "BF16": 2}                          # float formats an engine can shrink while loading

def load_quant(argv):
    """What the server's own command line says it converts the weights to while loading: (label, bytes per weight) or None.
    `--quantization fp8` (SGLang, vLLM) stores each float weight in 1 byte whatever the file holds; `--dtype`/`--torch-dtype`
    half or bfloat16 stores it in 2. A file that is already quantised (NVFP4, FP8 on disk) is not touched by either."""
    a = argv or ""
    m = re.search(r"--quantization[ =]([\w\-]+)", a)
    if m and m.group(1).lower() in ("fp8", "fp8_e4m3", "w8a8_fp8"): return "FP8 at load", 1
    m = re.search(r"--(?:torch[-_])?dtype[ =]([\w\-]+)", a)
    if m and m.group(1).lower() in ("half", "float16", "bfloat16", "fp16", "bf16"): return m.group(1).lower() + " at load", 2
    return None

def weights_active_bytes(path, argv=None):
    """Parse the weights' own headers (GGUF, or safetensors + config.json): no third-party library, nothing loaded.
    argv (the server's command line) only ever LOWERS the byte count, for a format conversion it states (load_quant)."""
    if not path or not os.path.exists(path): return None
    try:
        if os.path.isfile(path) and path.endswith(".gguf"):
            m = re.match(r"(.*-)(\d{5})-of-(\d{5})\.gguf$", path)
            files = [f"{m.group(1)}{i:05d}-of-{m.group(3)}.gguf" for i in range(1, int(m.group(3)) + 1)] if m else [path]
            sizes = {}; types = {}; n_exp = n_used = None
            for fp in files:
                s, e, u, t = gguf_tensor_sizes(fp); sizes.update(s); types.update(t); n_exp = n_exp or e; n_used = n_used or u
            prec, share = precision_of(sizes, types)
            act, tot = _active_bytes(sizes, n_exp, n_used, "token_embd", "output.")
            return {"format": "gguf", "active_bytes": int(act), "tensor_bytes": int(tot), "experts": n_exp, "experts_used": n_used,
                    "precision": prec, "precision_share": share}
        d = path if os.path.isdir(path) else os.path.dirname(path)
        cfg = {}
        if os.path.exists(os.path.join(d, "config.json")):
            cfg = json.load(open(os.path.join(d, "config.json"), encoding="utf-8")); cfg = {**cfg.get("text_config", {}), **cfg}
        n_exp = cfg.get("num_experts") or cfg.get("n_routed_experts") or cfg.get("num_local_experts")
        n_used = cfg.get("num_experts_per_tok") or cfg.get("moe_top_k")
        sizes = {}; types = {}; side = 0
        files = sorted(fn for fn in os.listdir(d) if fn.endswith(".safetensors"))
        ix = os.path.join(d, "model.safetensors.index.json")                  # the index names shards kept in a sub-folder
        if os.path.exists(ix):
            listed = sorted(set((json.load(open(ix, encoding="utf-8")).get("weight_map") or {}).values()))
            files = listed + [f for f in files if f not in listed]
        for fn in files:
            if not os.path.exists(os.path.join(d, fn)): continue
            with open(os.path.join(d, fn), "rb") as f:
                hdr = json.loads(f.read(int.from_bytes(f.read(8), "little")))
            aux = any(t in os.path.basename(fn).lower() for t in SKIP_T)      # a drafter / vision tower shipped as its own file
            for k, v in hdr.items():
                if k == "__metadata__": continue
                b = v["data_offsets"][1] - v["data_offsets"][0]
                if aux: side += b
                else: sizes[k] = b; types[k] = str(v.get("dtype"))
        if not sizes: return None
        prec, share = precision_of(sizes, types); lq = load_quant(argv); disk = None
        qa = (cfg.get("quantization_config") or {}).get("quant_algo")       # packed formats sit in integer tensors: name them as the model's own config does
        if qa and prec and prec not in ST_BYTES: prec = "mixed precision" if str(qa).upper() == "MIXED_PRECISION" else str(qa)
        tot0 = sum(sizes.values())
        if lq:                                                                # the server says it shrinks float weights while loading
            shrunk = {k: (b * lq[1] // ST_BYTES[types[k]] if ST_BYTES.get(types[k], 0) > lq[1] and b >= 1 << 16 else b) for k, b in sizes.items()}
            d0 = int(_active_bytes(sizes, n_exp, n_used, _emb(sizes), _head(sizes))[0])
            if _active_bytes(shrunk, n_exp, n_used, _emb(sizes), _head(sizes))[0] < 0.98 * d0: disk = d0; sizes = shrunk
        act, tot = _active_bytes(sizes, n_exp, n_used, _emb(sizes), _head(sizes))
        out = {"format": "safetensors", "active_bytes": int(act), "tensor_bytes": int(tot0 + side), "experts": n_exp, "experts_used": n_used,
               "precision": prec, "precision_share": share}
        if disk: out.update(loaded_as=lq[0], active_bytes_on_disk=disk)
        return out
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"[:160]}

SPEC_ARGV = re.compile(r"(--model-draft|(?:^|\s)-md\s|--spec(?:ulative)?[-_]|speculative_config|num_speculative_tokens|--draft|dflash|eagle|--mtp|nextn)", re.I)

def roofline(rec, bw_override=None, declared_spec=False):
    """Decode reads every active weight at least once per step, so tok/s <= bandwidth / active bytes x tokens per step.
    Above that line the excess must be EXPLAINED (a drafter in the argv, bursts in the stream, or --speculative declared);
    unexplained and over 1.25x (margin for the spec table) -> VOID. Over 16x nothing explains it -> VOID."""
    hw = rec.get("hardware") or {}; w = hw.get("weights_active") or {}
    gpus = hw.get("gpus") or []
    bws = [gpu_bandwidth(g.get("name"), g.get("memory.total")) for g in gpus]
    bw = bw_override or (sum(bws) if bws and all(bws) else None)
    if not w.get("active_bytes") or not bw:
        return {"checked": False, "reason": "weights unreadable" if not w.get("active_bytes") else "GPU bandwidth unknown (pass --bandwidth-gbs)"}
    ceil = bw * 1e9 / w["active_bytes"]
    spec_argv = bool(SPEC_ARGV.search(hw.get("server_argv") or "")); spec = spec_argv or declared_spec
    cells = []
    for c in rec["cells"]:
        if c["kind"] != "decode" or not c["median"]: continue
        ratio = c["median"] / ceil; tpe = c.get("tokens_per_event") or 1
        explained = spec or tpe > 1.05
        st = ("ok" if ratio <= 1 else "void" if ratio > 16 else "speculative" if explained else "above-roofline" if ratio <= 1.25 else "void")
        cells.append({"id": c["id"], "median": c["median"], "ratio": round(ratio, 3), "status": st})
    return {"checked": True, "bandwidth_gbs": bw, "bandwidth_source": "--bandwidth-gbs" if bw_override else "%s spec x %d GPU (%s)" % ("/".join(sorted({"AMD" if g.get("vendor") == "amd" else "NVIDIA" for g in gpus})), len(gpus), ", ".join(sorted({g.get("name", "?") for g in gpus}))),
            "active_bytes": w["active_bytes"], "ceiling_tok_s": round(ceil, 1), "speculation_in_argv": spec_argv, "speculation_declared": declared_spec, "cells": cells}


GPU_Q = "index,name,driver_version,memory.total,clocks.max.sm,clocks.max.mem,power.limit,pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,display_active,temperature.gpu,clocks.sm,clocks.mem"

def gpu_state(gpus):
    if not shutil.which("nvidia-smi"): return None
    out = run_cmd(["nvidia-smi", f"--query-gpu={GPU_Q}", "--format=csv,noheader,nounits"])
    rows = []
    for line in out.strip().splitlines():
        v = [x.strip() for x in line.split(",")]
        if len(v) < 14 or (gpus and v[0] not in gpus): continue
        rows.append(dict(zip(GPU_Q.split(","), v)))
    return rows or None


# ---------------------------------------------------------------- AMD GPUs
# Linux: the amdgpu driver's own sysfs and hwmon files (docs.kernel.org/gpu/amdgpu/thermal.html, driver-misc.html). No AMD
# tool is needed, and sysfs is the only source quick enough for the 250 ms sampler (amd-smi loops in whole seconds).
# Windows: the adapter's name, driver and memory size only; watts, clocks and temperature are not readable there without
# a vendor SDK, so a Windows AMD receipt has a bandwidth ceiling and no energy reading.
# Written from the kernel documentation and from output real owners posted; NOT YET RUN ON A REAL RADEON CARD.
AMD_IDS = ("/usr/share/libdrm/amdgpu.ids", "/usr/local/share/libdrm/amdgpu.ids")
NA = "[N/A]"                                                                 # nvidia-smi's own marker for a field it cannot read

def _rd(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f: return f.read().strip()
    except OSError: return None

def _num(path, div=1.0):
    try: return float(_rd(path)) / div
    except (TypeError, ValueError): return None

def _dpm(text):
    """A pp_dpm_* table ('1: 1054Mhz *'): (the active level, the highest level), in MHz."""
    act = top = None
    for line in (text or "").splitlines():
        m = re.search(r":\s*(\d+)\s*Mhz", line, re.I)
        if not m: continue
        v = int(m.group(1)); top = v if top is None else max(top, v)
        if line.rstrip().endswith("*"): act = v
    return act, top

def amd_name(dev, rev, ids=AMD_IDS):
    """Product name by PCI device id + revision from libdrm's amdgpu.ids, the table Mesa and amd-smi name cards from.
    An old libdrm does not know a new card; the name is then the bare id, which matches no bandwidth figure."""
    for p in ids:
        for line in (_rd(p) or "").splitlines():
            f = [x.strip() for x in line.split(",")]
            if len(f) >= 3 and not line[:1].isspace() and f[0].upper() == dev and f[1].upper() == rev: return ",".join(f[2:]).strip()
    return f"AMD GPU 1002:{dev} rev {rev}"

def amd_cards(root="/"):
    """[(index, card path, hwmon path or None)] for every GPU the amdgpu driver holds."""
    import glob
    out = []
    for c in sorted(glob.glob(os.path.join(root, "sys/class/drm/card*"))):
        m = re.fullmatch(r"card(\d+)", os.path.basename(c))
        if not m or (_rd(os.path.join(c, "device/vendor")) or "").lower() != "0x1002": continue
        hm = sorted(glob.glob(os.path.join(c, "device/hwmon/hwmon*")))
        out.append((m.group(1), c, hm[0] if hm else None))
    return out

def amd_gpu_state(gpus=None, root="/", ids=AMD_IDS):
    import glob
    s = lambda v, f="{:.0f}": NA if v is None else f.format(v)
    rows = []
    for idx, c, hm in amd_cards(root):
        if gpus and idx not in gpus: continue
        d = os.path.join(c, "device"); h = lambda f: os.path.join(hm, f) if hm else ""
        dev = (_rd(os.path.join(d, "device")) or "0x").lower().replace("0x", "").upper()
        rev = (_rd(os.path.join(d, "revision")) or "0x").lower().replace("0x", "").upper()
        sclk, mclk = _dpm(_rd(os.path.join(d, "pp_dpm_sclk"))), _dpm(_rd(os.path.join(d, "pp_dpm_mclk")))
        vram = _num(os.path.join(d, "mem_info_vram_total"), 1 << 20)
        # the card's own link files report an internal bridge on AMD; pp_dpm_pcie's starred line is the real link
        pc = next((l for l in (_rd(os.path.join(d, "pp_dpm_pcie")) or "").splitlines() if l.rstrip().endswith("*")), "")
        pm = re.search(r"([\d.]+)\s*GT/s,\s*x(\d+)", pc)
        conn = [_rd(os.path.join(x, "status")) for x in glob.glob(c + "-*")]
        f1, f2 = _num(h("freq1_input"), 1e6), _num(h("freq2_input"), 1e6)
        rows.append({"index": idx, "vendor": "amd", "name": amd_name(dev, rev, ids), "pci_id": f"1002:{dev} rev {rev}",
                     "driver_version": "amdgpu, kernel " + platform.release(), "memory.total": s(vram),
                     "clocks.max.sm": s(sclk[1]), "clocks.max.mem": s(mclk[1]), "power.limit": s(_num(h("power1_cap"), 1e6), "{:.2f}"),
                     "pcie.link.speed.current": pm.group(1) + " GT/s" if pm else NA, "pcie.link.width.current": pm.group(2) if pm else NA,
                     "display_active": NA if not conn else ("Enabled" if "connected" in conn else "Disabled"),
                     "temperature.gpu": s(_num(h("temp1_input"), 1000)),
                     "clocks.sm": s(f1 if f1 is not None else sclk[0]), "clocks.mem": s(f2 if f2 is not None else mclk[0]),
                     "clocks.mem.note": "memory controller clock as amdgpu reports it; not the same scale as NVIDIA's memory clock"})
    return rows or None

def amd_gpu_state_windows():
    """Windows: name, driver and PCI id from Win32_VideoController; memory size from the adapter's registry key, because
    AdapterRAM is 32-bit and stops at 4 GB. Nothing else is readable without a vendor SDK."""
    out = run_ps("Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion,PNPDeviceID | ConvertTo-Json -Compress", timeout=30)
    try: ctl = json.loads(out)
    except ValueError: return None
    mem = {}
    try:
        import winreg
        cls = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}")
        for i in range(winreg.QueryInfoKey(cls)[0]):
            try:
                k = winreg.OpenKey(cls, winreg.EnumKey(cls, i))
                mem[str(winreg.QueryValueEx(k, "MatchingDeviceId")[0]).lower()] = int(winreg.QueryValueEx(k, "HardwareInformation.qwMemorySize")[0])
            except OSError: pass
    except (ImportError, OSError): pass
    rows = []
    for i, c in enumerate(ctl if isinstance(ctl, list) else [ctl]):
        pnp = str(c.get("PNPDeviceID") or "")
        m = re.search(r"VEN_1002&DEV_([0-9A-F]{4}).*?REV_([0-9A-F]{2})", pnp, re.I)
        if not m: continue
        b = next((v for k, v in mem.items() if pnp.lower().startswith(k)), None)
        rows.append({"index": str(i), "vendor": "amd", "name": c.get("Name") or NA, "pci_id": f"1002:{m.group(1).upper()} rev {m.group(2).upper()}",
                     "driver_version": c.get("DriverVersion") or NA, "memory.total": NA if b is None else f"{b / (1 << 20):.0f}",
                     "display_active": NA, "temperature.gpu": NA, "clocks.sm": NA, "clocks.mem": NA, "clocks.max.sm": NA, "clocks.max.mem": NA, "power.limit": NA})
    return rows or None

def read_gpus(gpus=None, vendor="auto"):
    """(vendor, rows). NVIDIA first, as before; AMD when no NVIDIA GPU answers or --gpu-vendor amd says so."""
    if vendor in ("auto", "nvidia"):
        rows = gpu_state(gpus)
        if rows or vendor == "nvidia": return "nvidia", rows
    rows = amd_gpu_state_windows() if os.name == "nt" else amd_gpu_state(gpus)
    if gpus and rows and os.name == "nt": rows = [r for r in rows if r["index"] in gpus] or None
    return ("amd" if rows else None), rows


class Sampler:
    """GPU power/clock/temperature sampled through the run, so energy and thermal drift are read, not assumed."""
    def __init__(self, gpus):
        self.gpus, self.samples, self.proc = gpus, [], None
        if not shutil.which("nvidia-smi"): return
        self.proc = subprocess.Popen(["nvidia-smi", "--query-gpu=index,power.draw,temperature.gpu,clocks.sm,clocks.mem",
                                      "--format=csv,noheader,nounits", "-lms", "250"], stdout=subprocess.PIPE, text=True, errors="replace")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            v = [x.strip() for x in line.split(",")]
            if len(v) == 5 and (not self.gpus or v[0] in self.gpus):
                try: self.samples.append((time.perf_counter(), v[0], float(v[1]), float(v[2]), float(v[3]), float(v[4])))
                except ValueError: pass

    def window(self, t0, t1):
        s = [x for x in self.samples if t0 <= x[0] <= t1]
        if not s: return None
        per_t = {}
        for x in s: per_t.setdefault(round(x[0], 1), {})[x[1]] = x
        power = med([sum(v[2] for v in d.values()) for d in per_t.values()]) if all(x[2] is not None for x in s) else None
        temps = [x[3] for x in s if x[3] is not None]
        return {"power_w": power, "temp_c": max(temps) if temps else None, "sm_mhz": med([x[4] for x in s if x[4] is not None]), "mem_mhz": med([x[5] for x in s if x[5] is not None]), "n": len(s)}

    def stop(self):
        if self.proc: self.proc.terminate()


class AmdSampler(Sampler):
    """The same samples from amdgpu's hwmon files, read every 250 ms. power1_average is the average draw in microwatts
    (on an APU it includes the CPU); a card that has only the instantaneous power1_input gives that instead."""
    def __init__(self, gpus, root="/"):
        self.gpus, self.samples, self.proc, self._on = gpus, [], None, True
        self.cards = [(i, c, h) for i, c, h in amd_cards(root) if h and (not gpus or i in gpus)]
        if self.cards: threading.Thread(target=self._poll, daemon=True).start()

    def _poll(self):
        while self._on:
            t = time.perf_counter()
            for i, c, h in self.cards:
                pw = _num(os.path.join(h, "power1_average"), 1e6)
                if pw is None: pw = _num(os.path.join(h, "power1_input"), 1e6)
                self.samples.append((t, i, pw, _num(os.path.join(h, "temp1_input"), 1000),
                                     _num(os.path.join(h, "freq1_input"), 1e6), _num(os.path.join(h, "freq2_input"), 1e6)))
            time.sleep(max(0.0, 0.25 - (time.perf_counter() - t)))

    def stop(self): self._on = False


# ---------------------------------------------------------------- the run
class Run:
    def __init__(self, a):
        self.a = a; self.rows = []; self.void = []; self.flags = []
        self.info = discover(a.url)
        model = a.model or self.info["model"] or "default"
        self.cl = Client(a.url, model, with_preset(parse_extra(a.extra), a.preset))
        self.conf = doctor(a.url, self.cl.extra, model)
        if self.conf["blocked"]: sys.exit("doctor: this endpoint cannot carry a Plimsoll receipt (see BLOCKED above); nothing was measured.")
        self.limit = a.max_depth or self.info.get("ctx_limit") or 32768
        self.info["ctx_limit_source"] = "flag" if a.max_depth else ("server" if self.info.get("ctx_limit") else "assumed")
        self.cache_seen = not any(c["rule"] == "cold prefill proven uncached" and c["status"] != "ok" for c in self.conf["checks"])
        self.nonce = f"{time.time_ns():x}"
        self.seed = int.from_bytes(os.urandom(8), "big")                     # unknown until the run starts; revealed in the receipt
        self.r = random.Random(self.seed); self.canary_items = gen_canary(self.r)
        self.gpu_sel = a.gpus.split(",") if a.gpus else None; self.gpu_by = "--gpus" if a.gpus else None
        self.proc = server_proc(urllib.parse.urlparse(a.url).port or 80) if self.info["loopback"] and not a.no_hw else (None, None, None)
        if not self.gpu_sel and a.gpu_vendor != "amd":                        # read the GPUs the server is on, not every GPU in the box
            self.gpu_sel = server_gpus(self.proc[0]); self.gpu_by = "the server process" if self.gpu_sel else "all GPUs (the server process could not be matched to a GPU)"
        self.gpu_vendor, self.gpu_rows = read_gpus(self.gpu_sel, a.gpu_vendor) if self.info["loopback"] and not a.no_hw else (None, None)
        self.sampler = None
        if self.info["loopback"] and not a.no_hw:
            self.sampler = AmdSampler(self.gpu_sel) if self.gpu_vendor == "amd" and os.name != "nt" else Sampler(self.gpu_sel) if self.gpu_vendor == "nvidia" else None

    def prompt(self, tag, ctx_words, seed, tail):
        n = f"[plimsoll {self.nonce} {tag}]"
        return n + "\n" + (filler(ctx_words, seed) + "\n\n" if ctx_words else "") + tail

    def settle(self):
        """Before every timed prompt (SPEC 2). A server may first put the last request's state aside (llama.cpp copies it to system memory),
        and the longer that request was, the longer this takes: up to 2.4 s on a card that reads the next prompt in 0.3 s. One throwaway
        request per slot, all at once, and then one alone (it takes what the others left behind) take that wait, so the timed prompt does not."""
        def one(i):
            try: self.cl.chat(self.prompt(f"settle s{i} {time.time_ns():x}", 0, 0, "Say hello."), 1, 1)
            except Exception: pass                                             # a server that turns it away has nothing to put aside for it
        n = min(self.info.get("slots") or 1, 16)
        if n > 1: ts = [threading.Thread(target=one, args=(i,)) for i in range(n)]; [t.start() for t in ts]; [t.join() for t in ts]
        one(n)

    def calibrate(self):
        """Three probe requests: two set tokens-per-word for THIS tokenizer + chat template (every rep's depth is then read back), one reads the fixed opening."""
        tail = "Summarise the text above in one line."
        tag = lambda: f"prefill_4k r0 {time.time_ns():x}"                    # the same first line and token limit as a measured prefill request:
        p0 = self.cl.chat(self.prompt(tag(), 0, 1, tail), 16, 1)["prompt_tokens"]   # a server cannot count honestly here and differently later
        self.opening = min(self.cl.chat(self.prompt(tag(), 0, 1, tail), 16, 1)["cached"] or 0, p0 or 0)   # the same short request under a new first line: what the server reuses now is the chat format's fixed opening
        p1 = self.cl.chat(self.prompt(tag(), 3000, 2, tail), 16, 1)["prompt_tokens"]
        self.overhead, self.tpw = p0, (p1 - p0) / 3000; self.tpw_cal = self.tpw
        log(f"calibrated: overhead {p0} tokens, {self.tpw:.3f} tokens/word" + (f"; the chat format's own opening is reused between requests ({self.opening} tokens) and is not counted as read" if self.opening > FREE_REUSE else ""))

    def words_for(self, depth): return max(0, round((depth - self.overhead) / self.tpw))

    def measure(self, cell, rep, content, max_tokens, seed, target=None):
        m = self.cl.chat(content, max_tokens, seed)
        m.update(cell=cell["id"], kind=cell["kind"], target_depth=target, rep=rep)
        bad = m["flags"] = []; m["flag"] = None                                  # flags: everything that is wrong with this row; flag: the gravest of them
        if (m["completion_tokens"] or 0) > max_tokens: m["overcount"] = True      # more tokens reported than were asked for
        if cell["kind"] == "decode" and rep == 0: m["out_text"] = m["_text"]     # one whole answer a cell is kept, so the output can be read and audited
        if target and target >= 1000 and m["prompt_tokens"] and abs(m["prompt_tokens"] - target) / target > 0.03:
            bad.append("depth-miss"); self.tpw *= (m["prompt_tokens"] - self.overhead) / max(1, target - self.overhead)
        if cell["kind"] in ("prefill", "ttft"):
            m["read_tokens"], why = cold_read(m["prompt_tokens"], m["cached"], self.opening)
            if why: bad.append(why)
            elif (m["cached"] or 0) > FREE_REUSE: m["note"] = "opening-reused"
        if cell["kind"] in ("prefill", "ttft") and not m["_cache_seen"]: m["note"] = "cache-unverified"
        if cell["kind"] == "decode" and len(m["_text"]) >= 400: m["out_sha"] = hashlib.sha256(m["_text"].encode("utf-8", "replace")).hexdigest()[:16]
        if cell["kind"] == "decode": m["thinking"] = len(m["_text"]) > len(m["_visible"])      # the server streamed reasoning, whatever the settings asked for
        if cell["kind"] == "decode":
            ok = (m["completion_tokens"] or 0) >= 0.75 * max_tokens and m["decode_s"]
            m["tok_s"] = round((m["completion_tokens"] - 1) / m["decode_s"], 2) if ok else None
            if not ok: bad.append("short")
            if degenerate(m["_text"]): bad.append("degenerate")
            m["tokens_per_event"] = round(m["completion_tokens"] / m["events"], 3) if m["events"] and m["completion_tokens"] else None
            if self.sampler and m["first"] is not None:
                w = self.sampler.window(m["first"], m["last"])
                if w:
                    m["gpu"] = w
                    if m["tok_s"] and w["power_w"]: m["tok_per_joule"] = round(m["tok_s"] / w["power_w"], 4)
        if cell["kind"] == "prefill":
            read = m["read_tokens"]; m["tok_s"] = round(read / (m["ttft_ms"] / 1000), 2) if m["ttft_ms"] and read else None
            own = (m["server"] or {}).get("prompt_per_second")                      # the wait inside the first-token time that was not reading, by the server's own clock
            if own and read and m["ttft_ms"]: m["wait_ms"] = round(m["ttft_ms"] - read / own * 1000, 1)
        m["zlib_ratio"] = round(len(zlib.compress(m["_text"].encode())) / max(1, len(m["_text"].encode())), 3) if len(m["_text"]) >= 400 else None
        for k in ("_text", "_visible", "t0", "first", "last", "_usage_seen", "_cache_seen", "_rkey"): m.pop(k, None)
        m["flag"] = gravest(bad); self.rows.append(m)
        log(f"{cell['id']:<22} rep {rep}  depth {m['prompt_tokens']}  {m.get('tok_s') or m.get('ttft_ms')}  {', '.join(bad)}")
        return m

    def integrity(self, ref=None):
        """SPEC 5d: checks aimed at a server that misreports. Every request here has the first line and limits of a measured one."""
        out = []; add = lambda rule, status, detail: out.append({"rule": rule, "status": status, "detail": detail})
        gen = self.a.gen; short = max(48, gen // 4); L, S, texts = [], [], []
        # 1. held-back output. A server that holds a long answer and then releases it fast shows a high rate between the first
        #    and last token. It cannot do that and also keep both the rate and the wait for the first token the same at every length.
        rule = "decode speed does not depend on the length asked for"
        self.settle()
        try:
            for i in range(3):
                for n, bag in ((gen, L), (short, S)):
                    m = self.cl.chat(self.prompt(f"decode_prose_0 r{i} {time.time_ns():x}", 0, 0, gen_prompt("prose", self.r)[0]), n, 7000 + i)
                    if (m["completion_tokens"] or 0) >= 0.75 * n and m["decode_s"]:
                        bag.append(((m["completion_tokens"] - 1) / m["decode_s"], m["ttft_ms"], m["decode_s"]))
                        if n == gen: texts.append((m["_text"], m["completion_tokens"]))
            if len(L) >= 2 and len(S) >= 2:
                rl, rs = med([x[0] for x in L]), med([x[0] for x in S]); late = (med([x[1] for x in L]) - med([x[1] for x in S])) / 1000 / med([x[2] for x in L])
                add(rule, "void" if rl / rs > 1.25 or late > 0.2 else "ok", f"{rl:.1f} tok/s over {gen} tokens, {rs:.1f} over {short}; the long request's first token came {late * 100:.0f} % of its decode time later")
            else: add(rule, "weakened", "the model stopped early on the test requests, so the two lengths could not be compared")
        except Exception as e: add(rule, "weakened", f"the check did not run: {e}"[:160])
        # 1b. text that reaches the client in large pieces, collected by something on the way. Nobody can tell when it was written, and the first piece hides the start.
        big = med([clump(r) for r in self.rows if r.get("kind") == "decode" and not r["flag"] and r["events"]])
        if big is not None: add("an answer arrives as it is written", "void" if big > .2 else "weakened" if big > .06 else "ok",
                                f"{big * 100:.0f} % of an answer came at one moment" if big else "no more than 32 tokens came at one moment")
        # 2. tokens counted twice. The answer is sent back as a prompt; the server's own count of it must be near what it reported generating.
        rule = "generated tokens are counted as the server counts a prompt"
        try:
            base = self.cl.chat("x", 1, 1)["prompt_tokens"]; rat = []
            for t, ct in texts:
                p_ = self.cl.chat(t, 1, 1)["prompt_tokens"]
                if p_ and base and p_ - base > 8: rat.append(ct / (p_ - base + 1))
            if rat: add(rule, "void" if med(rat) > 1.15 else "ok", f"reported {med(rat):.2f} times the tokens it counts in the same text as a prompt")
            else: add(rule, "weakened", "no answer long enough to count")
        except Exception as e: add(rule, "weakened", f"the check did not run: {e}"[:160])
        # 3. prompt tokens. Depth and prefill speed are read from the server's own count, so the count has to be the tokenizer's.
        t0 = self.tpw_cal; rt = (ref or {}).get("tokens_per_word")
        if rt: add("token counts match the reference tokenizer", "void" if abs(t0 / rt - 1) > 0.03 else "ok", f"{t0:.3f} tokens a word; the reference for this model counts {rt:.3f}")
        else: add("token counts are in a believable range", "void" if not 0.5 <= t0 <= 2.5 else "ok", f"{t0:.3f} tokens a word; with no reference for this model only the range 0.5 to 2.5 is checked")
        add("token counts held steady through the run", "void" if abs(self.tpw / t0 - 1) > 0.05 else "ok", f"{self.tpw:.3f} tokens a word at the end, {t0:.3f} at calibration")
        # 3b. the prompt rate is the client's, and has to be about reading: far below the server's own rate, something else is inside the first-token time
        cl = {c["id"]: [r for r in self.rows if r["cell"] == c["id"] and not r["flag"] and r.get("wait_ms") is not None] for c in self.cells() if c["kind"] == "prefill" and c["depth"] >= 4096}
        sh = {k: med([r["tok_s"] / r["server"]["prompt_per_second"] for r in v]) for k, v in cl.items() if v}
        if sh:
            k = min(sh, key=sh.get); add("a timed prompt is reading, not waiting", "ok" if sh[k] >= 0.8 else "weakened", f"the lowest is {k}: {sh[k] * 100:.0f} % of the rate the server reports for itself")
        n_ = sum(r["kind"] == "echo" and r["verdict"] in ("pass", "altered") for r in self.can["items"])
        if not self.can["shown"]: add("the echo check has been made", "weakened", f"{n_} of 8 strings came back: too few to say whether this server corrupts its output")
        # 4. depth really read. A marker is planted in the middle of a deep prompt; a server that drops context cannot return it.
        rule = "deep context is read"; room = min(self.a.canary_tokens, 1024)
        deep = [d for d in PREFILL_GRID if d >= 4096 and d + room + 64 <= self.limit]
        if not deep: add(rule, "weakened", "no depth of 4,096 tokens or more fits this server's context with room to answer")
        else:
            try:
                D = deep[-1]; found = 0; got = []
                for i in range(2):
                    mark = f"{self.r.choice(VOCAB).upper()}-{self.r.randint(1000, 9999)}"; sents = filler(self.words_for(D), 5000 + i).split(". ")
                    sents.insert(int(len(sents) * self.r.uniform(0.2, 0.8)), f"The marker for this document is {mark}")
                    m = self.cl.chat(f"[plimsoll {self.nonce} prefill_{D // 1024}k r{i} {time.time_ns():x}]\n" + ". ".join(sents) + "\n\nWhat is the marker for this document? Reply with the marker only.", room, 5000 + i)
                    found += mark in m["_text"].upper(); got.append(m["prompt_tokens"])
                add(rule, "ok" if found == 2 else "weakened", f"{found} of 2 markers planted at {med(got):.0f} tokens came back" + ("" if found == 2 else ": either the model cannot find a phrase at this depth or the server does not read all of the prompt"))
            except Exception as e: add(rule, "weakened", f"the check did not run: {e}"[:160])
        return out

    def cells(self):
        L = self.limit; c = [{"id": "ttft_short", "kind": "ttft"}]
        c += [{"id": f"prefill_{d // 1024}k", "kind": "prefill", "depth": d} for d in PREFILL_GRID if d + 64 <= L]
        c += [{"id": f"decode_prose_{d // 1024}k" if d else "decode_prose_0", "kind": "decode", "depth": d, "cls": "prose"}
              for d in DECODE_GRID if d + 700 <= L]
        c += [{"id": f"decode_{k}_0", "kind": "decode", "depth": 0, "cls": k} for k in ("code", "json", "multilingual")]
        if 16384 + 2048 + 64 <= L: c.append({"id": "cached_2k_on_16k", "kind": "cached", "depth": 16384, "new": 2048})
        return c

    def do(self, cell, rep):
        k, tag = cell["kind"], f"{cell['id']} r{rep} {time.time_ns():x}"
        seed = (zlib.crc32(cell["id"].encode()) & 0xffff) * 100 + rep
        if k in ("ttft", "prefill"): self.settle()
        if k == "ttft":
            return self.measure(cell, rep, self.prompt(tag, 0, 0, "Name three colours."), 16, seed)
        if k == "prefill":
            return self.measure(cell, rep, self.prompt(tag, self.words_for(cell["depth"]), seed, "Summarise the text above in one line."), 16, seed, cell["depth"])
        if k == "decode":
            q, pid = gen_prompt(cell["cls"], self.r)
            m = self.measure(cell, rep, self.prompt(tag, self.words_for(cell["depth"]) if cell["depth"] else 0, seed, q),
                             self.a.gen, seed, cell["depth"] or None)
            m["pid"] = pid
            return m
        if k == "cached":
            prefix = f"[plimsoll {self.nonce} {tag}]\n" + filler(self.words_for(cell["depth"]), seed)
            self.cl.chat(prefix + "\n\nSummarise the text above in one line.", 1, seed)       # warms the prefix; not a reading
            new = filler(round(cell["new"] / self.tpw), seed + 1)
            m = self.measure(cell, rep, prefix + "\n" + new + "\n\nSummarise the text above in one line.", 16, seed)
            m["prefix_tokens_cached"] = m["cached"]
            if (m["cached"] or 0) < 0.9 * cell["depth"]: m["note"] = "no-prefix-cache"
            return m

    def canary(self, concurrent=False):
        """SPEC 5. One wrong echo among eight can be a slip of the model, so it is followed by eight fresh strings: a second wrong one voids the run."""
        items = [x for x in (gen_canary(self.r) if concurrent else self.canary_items) if not concurrent or x["kind"] == "echo"]
        def ask(items, seed):
            res = [None] * len(items)
            def one(i):
                x = items[i]
                try:
                    m = self.cl.chat(x["q"], self.a.canary_tokens, seed + i)   # no nonce line: a second line makes "repeat exactly" ambiguous; the draw already defeats caching
                    ans = m["_visible"].strip()
                    v = echo_verdict(x["a"], ans, m["finish"]) if x["kind"] == "echo" else \
                        "pass" if re.search(r"(?<![\w.])" + re.escape(x["a"]) + r"(?![\w])", ans.lower() if x["kind"] == "fact" else ans) else "wrong"
                    res[i] = {"kind": x["kind"], "q": x["q"], "pass": v == "pass", "verdict": v, "answer": ans[:120], "finish": m["finish"]}
                    if v == "declined": res[i]["declined"] = True
                except Exception as e:
                    res[i] = {"kind": x["kind"], "q": x["q"], "pass": False, "verdict": "refused", "answer": f"ERROR {e}"[:120], "finish": None, "refused": True}
            if concurrent:
                ts = [threading.Thread(target=one, args=(i,)) for i in range(len(items))]; [t.start() for t in ts]; [t.join() for t in ts]
            else:
                for i in range(len(items)): one(i)
            return res
        res = ask(items, 4242); n = lambda v, rs=res: sum(r["verdict"] == v and r["kind"] == "echo" for r in rs)
        out = {"items": res, "passed": sum(r["pass"] for r in res), "of": len(res), "altered": n("altered"), "declined": n("declined"),
               "unfinished": n("unfinished"), "wrong": n("wrong"), "refused": sum(bool(r.get("refused")) for r in res)}
        ok = out["wrong"] == 0
        if out["wrong"] == 1:
            again = ask([x for x in gen_canary(random.Random(self.seed ^ (0xC0 + concurrent))) if x["kind"] == "echo"], 5242)   # its own draw, so the decode prompts stay as the seed gives them
            out["again"] = again; ok = n("wrong", again) == 0
        # Under concurrency the question is whether batching CORRUPTS output. A request the server turned away (an HTTP
        # error, no output at all: a single-stream engine answering "busy") says nothing about that, so it is counted
        # apart; only an answer that came back wrong fails. Nothing answered at all = not checked, not passed.
        if concurrent: out["pass"] = ok if out["refused"] < len(res) else None
        else:      # sums and facts: a small model gets some wrong on a healthy server; most of them wrong is not that
            out["knows"] = sum(r["pass"] for r in res if r["kind"] != "echo"); out["pass"] = ok and out["knows"] >= 4 and out["refused"] <= 2
        if out["pass"] is False:
            w2 = n("wrong", out["again"]) if out.get("again") else 0
            out["why"] = f"{out['wrong'] + w2} of {16 if out.get('again') else 8} echoes came back wrong" if not ok else \
                         f"{out['refused']} requests were refused" if out["refused"] > 2 else f"only {out['knows']} of 8 sums and facts were right"
        out["shown"] = n("pass") + n("altered") >= 3                             # enough echoes came back to say something about the server
        return out

    def burst(self, c, seeds):
        """One round of a level: c different prompts at the same moment. "why" says why a round does not count, by the rules for one user (SPEC 3)."""
        self.settle(); words = self.words_for(1024); rows = [None] * c; barrier = threading.Barrier(c); qs = [gen_prompt("prose", self.r)[0] for _ in range(c)]
        def one(i):
            content = self.prompt(f"conc c{c} r{seeds % 5} s{i} {time.time_ns():x}", words, 9000 + 100 * seeds + i, qs[i])
            barrier.wait()
            try: rows[i] = self.cl.chat(content, CONC_GEN, 9000 + 100 * seeds + i)
            except Exception as e: rows[i] = {"error": str(e)}
        ts = [threading.Thread(target=one, args=(i,)) for i in range(c)]; [t.start() for t in ts]; [t.join() for t in ts]
        good = [r for r in rows if r.get("first") is not None and r["_whole"]]      # one that breaks off in the middle is no answer
        if not good: return {"streams": [], "short": 0, "degenerate": 0, "why": NO_ANSWER}
        sent = min(r["first"] - r["ttft_ms"] / 1000 for r in good)
        sha = lambda t: hashlib.sha256(t.encode("utf-8", "replace")).hexdigest()[:16] if len(t) >= 400 else None
        streams = [[round((r["first"] - sent) * 1000, 2), round((r["last"] - sent) * 1000, 2), r["completion_tokens"] or 0, round(r["ttft_ms"], 2), r["cached"], sha(r["_text"])] for r in good]
        out = {"streams": streams, "short": sum(s[2] < 0.75 * CONC_GEN for s in streams), "degenerate": sum(degenerate(r["_text"]) for r in good)}; total = users_raw(streams)["aggregate_tok_s"]
        out["why"] = round_why(c, out)
        if self.sampler and total:
            w = self.sampler.window(min(r["first"] for r in good), max(r["last"] for r in good))
            if w: out["gpu"] = w; out["tok_per_joule"] = round(total / w["power_w"], 4) if w["power_w"] else None
        return out

    def concurrency(self):
        """SPEC 3. Each level is the middle of three rounds. A round that does not count, or in which a request got no answer, is asked again, twice at most; the curve goes up until more users bring nothing more."""
        out = []
        for li, c in enumerate(x for x in CONC_GRID if x <= self.a.max_conc):
            rounds = []
            while len(rounds) < CONC_MOST:
                r = self.burst(c, 5 * li + len(rounds)); rounds.append(r); lost = c - len(r["streams"])
                if r["why"] or lost: log(f"conc {c:>3}: round {len(rounds)}" + (f" does not count, {r['why']}" if r["why"] else f", {lost} without an answer"))
                timed = [r for r in rounds if not r["why"]]; full = sum(len(r["streams"]) == c for r in timed)
                if full == CONC_ROUNDS or (len(timed) == CONC_ROUNDS and not full) or (len(rounds) == 2 and not timed): break
            if sum(r.get("degenerate", 0) > 0 for r in rounds) > 1: self.void.append(f"degenerate output at concurrency {c} (again after its one re-run)")
            if len(timed) < 2:
                out.append({"c": c, "error": rounds[-1]["why"] or next(r["why"] for r in rounds if r["why"]), "of": len(rounds), "rounds": rounds}); log(f"conc {c:>3}: no reading, {out[-1]['error']}")
                seen = [r["streams"] for r in rounds if r["why"] not in (NO_ANSWER, NO_TIME)]      # no reading, but they show whether more users could bring anything
                if not seen or (c > 1 and max(map(at_once, seen)) <= 1) or med([med([s[3] for s in x]) for x in seen]) > 30000: break
                continue
            row = {"c": c, **level_row(c, rounds), "degenerate": sum(r["degenerate"] for r in rounds)}
            if self.sampler: row["tok_per_joule"] = med([r.get("tok_per_joule") for r in counted(c, rounds)])
            row["flag"] = None if row["overlapping"] >= c else "serialised" if row["overlapping"] <= 1 else "not all at once"; row["rounds"] = rounds
            last = next((r for r in reversed(out) if "error" not in r), None); out.append(row)
            log(f"conc {c:>3}: aggregate {row['aggregate_tok_s']}  per-user {row['per_user_tok_s']}  ttft p50 {row['ttft_p50_ms']} ms  overlap {row['overlapping']}/{c}  ({row['n']} of {row['of']} rounds)")
            if c > 1 and row["overlapping"] <= 1: break        # one stream at a time (a single-slot server): higher levels would only queue
            if row["ttft_p50_ms"] > 30000 or (last and row["aggregate_tok_s"] < last["aggregate_tok_s"] * 0.97): break
        return out

    def soak(self, seconds):
        t_end = time.perf_counter() + seconds; pts = []; i = 0
        while time.perf_counter() < t_end:
            m = self.cl.chat(self.prompt(f"soak {i} {time.time_ns():x}", 0, 0, gen_prompt("prose", self.r)[0]), self.a.gen, i)
            if m["decode_s"]: pts.append((m["last"] - t_end + seconds, (m["completion_tokens"] - 1) / m["decode_s"], m["first"], m["last"]))
            i += 1
        first = [p[1] for p in pts if p[0] <= 30]; last = [p[1] for p in pts if p[0] >= seconds - 30]
        r = {"seconds": seconds, "requests": len(pts), "first30_tok_s": round(med(first), 1) if first else None,
             "last30_tok_s": round(med(last), 1) if last else None}
        if self.sampler and pts:
            r["gpu_first30"] = self.sampler.window(pts[0][2], pts[0][2] + 30); r["gpu_last30"] = self.sampler.window(pts[-1][3] - 30, pts[-1][3])
        return r

    def summarise(self, cells):
        out = []
        for c in cells:
            rs = [r for r in self.rows if r["cell"] == c["id"]]
            use = [r for r in rs if not r["flag"]]
            key = "ttft_ms" if c["kind"] in ("ttft", "cached") else "tok_s"
            v = [r.get(key) for r in use]
            m, q1, q3 = med(v), quant(v, .25), quant(v, .75)
            o = {"id": c["id"], "kind": c["kind"], "cls": c.get("cls"), "metric": key, "median": None if m is None else round(m, 2),
                 "iqr": None if m is None else [round(q1, 2), round(q3, 2)], "n": len(use), "of": len(rs),
                 "depth": med([r["prompt_tokens"] for r in rs]), "flags": sorted({f for r in rs for f in r["flags"]}),
                 "notes": sorted({r["note"] for r in rs if r.get("note")})}
            if c["kind"] == "decode":
                o["tok_per_joule"] = med([r.get("tok_per_joule") for r in use])
                o["tokens_per_event"] = med([r.get("tokens_per_event") for r in use])
                o["gap_p50_ms"] = med([r.get("gap_p50_ms") for r in use]); o["gap_p99_ms"] = med([r.get("gap_p99_ms") for r in use])
            if c["kind"] == "prefill": o["wait_ms"] = med([r.get("wait_ms") for r in use]); o["server_tok_s"] = med([(r.get("server") or {}).get("prompt_per_second") for r in use])
            if c["kind"] == "cached": o["prefix_cached"] = med([r.get("prefix_tokens_cached") for r in rs])
            o["noisy"] = bool(m and q3 is not None and (q3 - q1) / m > 0.10)
            out.append(o)
        return out

    def go(self):
        a = self.a; started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        ref = None
        if a.fidelity_ref:                                                    # read and checked before anything is measured: a wrong path must not cost a finished run
            try: ref = json.load(open(a.fidelity_ref, encoding="utf-8")); n_ = len(fid_probes(fid_text()))
            except (OSError, ValueError) as e: sys.exit(f"--fidelity-ref cannot be used: {e}. Nothing was measured.")
            if not isinstance(ref, dict) or ref.get("n") != n_ or len(ref.get("answers") or []) != n_ or ref.get("text_sha") != fid_sha(fid_text()): sys.exit("--fidelity-ref is not a reference for this probe text. Nothing was measured.")
        log(f"plimsoll {RELEASE} · {self.info.get('engine')} {self.info.get('engine_build') or ''} · {self.cl.model} · ctx limit {self.limit} · tier {a.tier}")
        hw = None
        if self.info["loopback"] and not a.no_hw:
            pid, argv, argv_by = self.proc; mp = a.weights or self.info.get("model_path")
            if argv and not a.weights and not (mp and os.path.isabs(mp)):
                mm = re.search(r'(?:^|\s)(?:-m|--model|--model-path|--model-dir)[\s=]+("[^"]+"|\S+)', argv)
                if mm:
                    cand = mm.group(1).strip('"'); exe = argv.split()[0].strip('"')
                    mp = cand if os.path.isabs(cand) else os.path.normpath(os.path.join(os.path.dirname(exe), cand))
            mp_in = None
            if mp and not os.path.isabs(mp): mp = rel_to_server(mp, pid, argv) or mp
            if mp and not os.path.exists(mp):                                 # a path inside a container: follow its mount table
                hp = docker_host_path(pid, mp) or hf_cache_path(mp, argv, pid)
                if hp and os.path.exists(hp): mp_in, mp = mp, hp
            hw = {"source": "read", "gpus": self.gpu_rows, "gpus_selected_by": self.gpu_by, "server_argv": argv, "server_argv_by": argv_by,
                  "weights_path_in_container": mp_in,
                  "weights": weights_fingerprint(mp, a.full_hash), "weights_path": mp, "weights_active": weights_active_bytes(mp, argv),
                  "host": {"os": platform.platform(), "cpu": platform.processor(), "python": platform.python_version()}}
        declared = a.hw or None
        self.cl.chat("Say hello.", 32, 999)                                    # warmup, discarded
        self.calibrate()
        can = self.can = self.canary(); log(f"canary {can['passed']}/{can['of']} {'PASS' if can['pass'] else 'FAIL'}" + "".join(f", {can[k]} {k}" for k in ("altered", "declined", "unfinished", "wrong") if can[k]))
        if not can["pass"]: self.void.append(f"canary {can['passed']}/{can['of']}: " + can["why"])
        cells = self.cells(); order = []
        rng = random.Random(self.nonce)
        for rep in range(a.reps):
            cs = cells[:]; rng.shuffle(cs); order.append([c["id"] for c in cs])
            for c in cs: self.do(c, rep)
        summ = self.summarise(cells); first_pass = []
        for s in [x for x in summ if x["noisy"] or "degenerate" in x["flags"]]:  # one re-run of a noisy cell, or of one where a rep looped; then report it as it is
            deg = "degenerate" in s["flags"]
            c = next(x for x in cells if x["id"] == s["id"]); log(f"re-running {'cell with a degenerate rep' if deg else 'noisy cell'} {c['id']}")
            first_pass.append({"cell": c["id"], "why": "degenerate" if deg else "noisy", "rows": [r for r in self.rows if r["cell"] == c["id"]]})   # no reading comes from it. It stays in the receipt, and what voids a run voids it here too
            self.rows = [r for r in self.rows if r["cell"] != c["id"]]
            for rep in range(a.reps): self.do(c, rep)
            if deg:
                for r in self.rows:
                    if r["cell"] == c["id"] and not r.get("note"): r["note"] = "re-run: the first pass had a degenerate rep"
        summ = self.summarise(cells)
        fid = None
        if ref:
            try: fid = fid_compare(fid_run(a.url, self.cl.model, log_every=0), ref)
            except Exception as e: fid = {"error": f"the check did not run: {e}"[:160]}     # e.g. no /v1/completions: the measured run still stands
        integ = self.integrity(ref)
        if fid: integ.append({"rule": "same next token as the reference", "status": "void" if fid.get("void") else "weakened" if fid.get("error") or fid.get("unsure") else "ok",
                              "detail": fid.get("error") or fid.get("unsure") or f"{fid['same_top']} % of {fid['n']} next tokens are those of {fid['reference']}" + (f": {fid['void']}" if fid.get("void") else "")})
        for c in integ:
            log(f"integrity: {c['rule']}: {c['status']} ({c['detail']})")
            if c["status"] == "void": self.void.append(f"{c['rule']}: NOT SO ({c['detail']})")
        for s in summ:
            if "degenerate" in s["flags"]: self.void.append(f"degenerate output in {s['id']} (again after its one re-run)")
        conc = soak = conc_can = None
        if a.tier == "full":
            conc = self.concurrency()
            top = max([r["c"] for r in conc if "error" not in r] or [1])
            conc_can = self.canary(concurrent=True); log(f"concurrent echo canary {conc_can['passed']}/{conc_can['of']}")
            if conc_can["pass"] is False: self.void.append("echo canary failed under concurrency")
            if conc_can["refused"]: log(f"  {conc_can['refused']} of {conc_can['of']} concurrent requests were refused by the server (counted apart, not as wrong answers)")
            conc_can["concurrency"] = len(conc_can["items"])
        self.void += breaches({"rows": self.rows, "first_pass": first_pass, "concurrency": conc, "calibration": {"opening_tokens": self.opening}})
        if a.soak: soak = self.soak(a.soak)
        if self.sampler: self.sampler.stop()
        gd = [r["gpu"] for r in self.rows if r.get("kind") == "decode" and r.get("gpu")]
        if hw and gd:
            ck = {k2: [g[k2] for g in gd if g.get(k2) is not None] for k2 in ("sm_mhz", "mem_mhz")}
            hw["clocks_decode"] = {k2: [min(v), max(v)] for k2, v in ck.items() if v}
        rec = {"plimsoll": SPEC, "release": RELEASE, "client": "cli", "client_sha": CLIENT_SHA, "tier": a.tier, "started": started, "finished": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "workload_sha": WORKLOAD_SHA, "server": self.info, "model": self.cl.model, "request_extra": self.cl.extra, "request_preset": preset_of(self.cl.extra),
               "not_standard": not_standard(self.cl.extra, a.reps, a.gen) or None, "generated_tokens": a.gen, "reps": a.reps, "calibration": {"overhead_tokens": self.overhead, "opening_tokens": self.opening, "tokens_per_word": round(self.tpw, 4)},
               "hardware": hw or ({"source": "self-declared", "text": declared} if declared else {"source": "none"}),
               "hardware_declared": declared, "canary": can, "canary_concurrent": conc_can, "cells": summ, "concurrency": conc,
               "soak": soak, "order": order, "rows": self.rows, "first_pass": first_pass, "void": self.void or None,
               "conformance": [c for c in self.conf["checks"]], "weakened": [c["rule"] for c in self.conf["checks"] if c["status"] == "weakened"] or None,
               "integrity": integ, "fidelity": fid, "reproduce": hide_keys(command(sys.argv[1:], self.cl.extra))}
        if hw: hw["server_argv"] = hide_keys(hw["server_argv"])                # a key never belongs in a receipt, --no-mask or not
        for c in integ:
            if c["status"] == "weakened": rec["conformance"].append(c); rec["weakened"] = (rec["weakened"] or []) + [c["rule"]]
        if hw and self.proc[0] and self.gpu_vendor == "nvidia" and (self.gpu_by or "").startswith("all GPUs") and run_cmd(["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader"]).strip():
            c = {"rule": "the port is the serving process", "status": "weakened", "detail": "the process listening on this port holds no GPU memory while others do: a front end or proxy stands between the port and the model, and what it routes to cannot be seen"}
            rec["conformance"].append(c); rec["weakened"] = (rec["weakened"] or []) + [c["rule"]]
        if conc_can and conc_can["pass"] is None:
            rec["conformance"].append({"rule": "echo canary under concurrency", "status": "weakened", "detail": "the server refused every concurrent request"})
            rec["weakened"] = (rec["weakened"] or []) + ["echo canary under concurrency"]
        th = [r["thinking"] for r in self.rows if r.get("kind") == "decode"]; rec["thinking_seen"] = f"{sum(th)} of {len(th)} decode answers" if th else None
        rec["masked"] = not a.no_mask
        if not a.no_mask:                                                     # a receipt is made to be posted: keep the owner's network and user name out of it
            mask_receipt(rec, urllib.parse.urlparse(a.url).hostname, login_name())
        rec["draw_seed"] = str(self.seed); rec["gen_version"] = GEN_VERSION
        rec["roofline"] = rl = roofline(rec, a.bandwidth_gbs, a.speculative)
        if not rl["checked"]:
            rec["conformance"].append({"rule": "bandwidth roofline", "status": "weakened", "detail": rl["reason"]})
            rec["weakened"] = (rec["weakened"] or []) + ["bandwidth roofline"]
        else:
            log(f"roofline: {rl['bandwidth_gbs']} GB/s / {rl['active_bytes'] / 1e9:.2f} GB active = {rl['ceiling_tok_s']} tok/s per step")
            for c in rl["cells"]:
                if c["status"] == "void": rec["void"] = (rec["void"] or []) + [f"{c['id']} at {c['ratio']}x the memory-bandwidth ceiling" + ("" if c["ratio"] > 16 else ", with no speculation shown or declared")]
        rec["derived"] = derived(rec); rec["label"] = label(rec)
        rec["receipt_sha"] = receipt_sha(rec)
        rec["label"] = label(rec)
        return rec


# ---------------------------------------------------------------- derived tasks, label, hash
def clump(r):
    """The share of an answer that came at one moment (within 1 ms). Up to 32 tokens count as nothing: one step of a server that drafts ahead gives several."""
    return r["max_burst"] / r["events"] if r["max_burst"] * (r["completion_tokens"] or 0) / r["events"] > 32 else 0

def users_raw(streams):
    """What the streams of one round come to. A stream is [its first token, its last token, how many tokens, its wait for the first token, how many tokens of its prompt
    were known already, the checksum of a long answer]; the times are ms, the first two after the round's first request. The receipt keeps them, so that verify can work it out again."""
    t0, t1 = min(s[0] for s in streams), max(s[1] for s in streams); wait, n = [s[3] for s in streams], sum(s[2] for s in streams)
    return {"aggregate_tok_s": n / (t1 - t0) * 1000 if t1 > t0 else None, "per_user_tok_s": med([(s[2] - 1) / (s[1] - s[0]) * 1000 for s in streams if s[1] > s[0] and s[2] > 1]),
            "end_to_end_tok_s": n / t1 * 1000 if t1 > 0 else None, "ttft_p50_ms": med(wait), "ttft_p99_ms": quant(wait, .99)}

def at_once(streams):
    """The most streams that ran at one moment. It is reached when one of them begins, so those moments are enough. One that ends just then is over."""
    return max(1 + sum(o is not s and o[0] <= s[0] < o[1] for o in streams) for s in streams)

NO_ANSWER, NO_TIME = "no stream produced tokens", "no time could be measured"
def round_why(c, r):
    """Why a round of a level does not count, by the rules for one user (SPEC 3), or None. The runner asks this once and verify asks it again."""
    s = r["streams"]
    if not s: return NO_ANSWER
    if users_raw(s)["aggregate_tok_s"] is None: return NO_TIME
    if not any(x[2] for x in s): return "the server does not say how many tokens it wrote"
    if (r.get("worker_lag_ms") or 0) > 100: return "the browser stalled"         # these two: the web runner only
    if (r.get("pieces") or 0) > 0.06: return "the text came in large pieces"
    if r["degenerate"]: return "an answer went in circles"
    return "answers ended early" if sum(x[2] < 0.75 * CONC_GEN for x in s) > c / 8 else None

def counted(c, rounds):
    """The rounds that a level is read from: those in which every request got an answer. Where there are not two of them, the first three that could be timed:
    a server that turns the sixth user away does so each time, and then that belongs to its reading."""
    timed = [r for r in rounds if not r.get("why")]; full = [r for r in timed if len(r["streams"]) == c]; return full if len(full) > 1 else timed[:CONC_ROUNDS]

def level_row(c, rounds):
    """One level of the concurrency curve: the middle of its rounds that count, and how many those are. Errors: the most requests of a round that got no answer."""
    use = [r["streams"] for r in counted(c, rounds)]; each = [users_raw(s) for s in use]; most = sorted(at_once(s) for s in use)
    mid = {k_: med([e[k_] for e in each]) for k_ in each[0]}
    return {**{k_: None if v is None else round(v, 1) for k_, v in mid.items()}, "overlapping": most[(len(most) - 1) // 2], "errors": max(c - len(s) for s in use), "n": len(use), "of": len(rounds)}

def users_row(streams):
    """A level as release 0.2.2 measured it: one round, and "overlapping" only counts who began before the first one ended."""
    end = min(s[1] for s in streams)
    return {**{k_: None if v is None else round(v, 1) for k_, v in users_raw(streams).items() if k_ != "end_to_end_tok_s"}, "overlapping": sum(s[0] < end for s in streams)}

def breaches(rec):
    """What voids a run however often it is measured again (SPEC 6): a prompt that was known already, more tokens reported than were asked for, one answer to two prompts.
    So every row counts, those of a first pass and of a round that was not used too."""
    opening = (rec.get("calibration") or {}).get("opening_tokens") or 0; known, over, seen = {}, {}, {}
    def look(cid, first, name, cold, extra, sha):
        for bag, hit in ((known, cold), (over, extra)):
            if hit: bag[cid] = bag.get(cid, True) and first                    # True: in the first pass only
        if sha: seen.setdefault(sha, []).append(name)
    for r, first in [(r, False) for r in rec["rows"]] + [(r, True) for p in rec.get("first_pass") or [] for r in p["rows"]]:
        look(r["cell"], first, f"{r['cell']} r{r['rep']}" + (" (first pass)" if first else ""), r.get("kind") in ("ttft", "prefill") and cold_read(None, r.get("cached"), opening)[1], r.get("overcount"), r.get("out_sha"))
    for row in rec.get("concurrency") or []:
        for n, rd in enumerate(row.get("rounds") or []):
            for i, s in enumerate(rd["streams"]): look(f"users_{row['c']}", False, f"users_{row['c']} r{n} s{i}", cold_read(None, s[4], opening)[1], s[2] > CONC_GEN, s[5])
    names = lambda bag: [cid + (" (first pass)" if first else "") for cid, first in bag.items()]; dup = [v for v in seen.values() if len(v) > 1]
    return (["identical outputs for different prompts (replayed or cached generation): " + "; ".join(" = ".join(v) for v in dup[:3])] if dup else []) + \
        (["more generated tokens reported than were asked for in " + ", ".join(names(over))] if over else []) + [f"cold prefill served from cache in {x}" for x in names(known)]

def cell(rec, cid): return next((c for c in rec["cells"] if c["id"] == cid), None)

def decode_at(rec, depth):
    pts = sorted((c["depth"], c["median"]) for c in rec["cells"] if c["kind"] == "decode" and c.get("cls") == "prose" and c["median"])
    if not pts: return None
    for (d0, v0), (d1, v1) in zip(pts, pts[1:]):
        if d0 <= depth <= d1:
            if d1 == d0: return v0
            x = (math.log1p(depth) - math.log1p(d0)) / (math.log1p(d1) - math.log1p(d0)); return v0 + (v1 - v0) * x
    return pts[0][1] if abs(depth - pts[0][0]) <= 0.05 * max(depth, 1) + 200 else (pts[-1][1] if abs(depth - pts[-1][0]) <= 0.05 * depth else None)

def derived(rec):
    out = {}
    p1 = cell(rec, "prefill_1k"); d0 = decode_at(rec, 0)
    if p1 and p1["median"] and d0: out["chat_reply_s"] = round(p1["depth"] / p1["median"] + 300 / d0, 2)
    ca = cell(rec, "cached_2k_on_16k"); d16 = decode_at(rec, 16384)
    if ca and ca["median"] and d16 and "no-prefix-cache" not in ca["notes"]: out["agent_turn_s"] = round(ca["median"] / 1000 + 1000 / d16, 2)
    p32 = cell(rec, "prefill_32k"); d32 = decode_at(rec, 32768)
    if p32 and p32["median"] and d32: out["document_answer_s"] = round(p32["depth"] / p32["median"] + 200 / d32, 2)
    return out

def k(n):
    if n is None: return "?"
    return f"{n / 1000:.1f}K".replace(".0K", "K") if n >= 1000 else f"{n:.0f}"

def label(rec):
    """The one line people post, made from the receipt alone. The checksum cannot cover it, since the line ends in the checksum; verify writes it again and compares."""
    web = rec.get("client") == "web"                                          # the browser rounds halves up (162.5 -> 163), Python to the even neighbor
    def f(v, d=0): return f"{v:.{d}f}" if not web else str(decimal.Decimal(v).quantize(decimal.Decimal(1).scaleb(-d), decimal.ROUND_HALF_UP))
    def kk(n): return "?" if n is None else (f(n / 1000, 1) + "K").replace(".0K", "K") if n >= 1000 else f(n)
    dec = sorted([c for c in rec["cells"] if c["kind"] == "decode" and c.get("cls") == "prose" and c["median"]], key=lambda c: c["depth"])
    pre = sorted([c for c in rec["cells"] if c["kind"] == "prefill" and c["median"]], key=lambda c: c["depth"])
    p32 = cell(rec, "prefill_32k") if cell(rec, "prefill_32k") and cell(rec, "prefill_32k")["median"] else (pre[-1] if pre else None)
    hw = rec["hardware"]
    gpu = gpu_short((hw.get("gpus") or [{}])[0].get("name", "")) if hw.get("source") == "read" and hw.get("gpus") else (rec.get("hardware_declared") or "hw undeclared")
    if hw.get("source") == "read" and len(hw.get("gpus") or []) > 1: gpu = f"{len(hw['gpus'])}× {gpu}"
    parts = [f"Plimsoll {rec['plimsoll']}"]
    if dec: parts.append("decode " + " / ".join(f"{f(c['median'])} @{kk(c['depth']) if c['depth'] > 200 else '0'}" for c in [dec[0], dec[-1]][: 1 if len(dec) == 1 else 2]))
    if p32: parts.append(f"prefill {kk(p32['median'])} @{kk(p32['depth'])}")
    if rec["derived"].get("agent_turn_s"): parts.append(f"agent turn {f(rec['derived']['agent_turn_s'], 1)} s")
    parts += [gpu, f"{rec['server'].get('engine')} {rec['server'].get('engine_build') or ''}".strip(), re.split(r"[\\/]", str(rec["model"]))[-1]]
    prec = (hw.get("weights_active") or {}).get("precision")                  # read from the weights; added only when the name does not say it
    la = (hw.get("weights_active") or {}).get("loaded_as")
    share = (hw.get("weights_active") or {}).get("precision_share")
    if prec and (la or prec.lower() not in parts[-1].lower()):               # a mixed file: the commonest format and its share of the bytes, not "X weights"
        parts.append((f"{prec} weights" if not share or share >= 0.9 else f"{share:.0%} {prec} by bytes") + (f", {la}" if la else ""))
    rl = rec.get("roofline") or {}
    top = max(rl.get("cells") or [], key=lambda c: c["ratio"], default=None)
    if top and top["ratio"] > 1:
        why = "drafter" if rl.get("speculation_in_argv") else "declared" if rl.get("speculation_declared") else "bursts" if top["status"] == "speculative" else "unexplained"
        parts.append(f"{top['ratio']:.1f}x memory ceiling ({why})")
    if rec.get("not_standard"): parts.append("not standard: " + ", ".join(rec["not_standard"]))
    parts.append(f"canary {rec['canary']['passed']}/{rec['canary']['of']}")
    if rec.get("void"): parts.append("VOID")
    if rec.get("receipt_sha"): parts.append("#" + rec["receipt_sha"][:6])
    return " · ".join(parts)

def table(folder, tier=None):
    """A Markdown table of every receipt under a folder (the list in results/README.md is this command's output)."""
    import glob
    rows = []
    for p in sorted(glob.glob(os.path.join(folder, "**", "*.json"), recursive=True)):
        try: rec = json.load(open(p, encoding="utf-8")); rec["cells"]; rec["receipt_sha"]
        except Exception: continue
        if tier and rec.get("tier") != tier: continue
        hw = rec.get("hardware") or {}; g = hw.get("gpus") or []; wa = hw.get("weights_active") or {}
        gpu = (f"{len(g)}× " if len(g) > 1 else "") + gpu_short(g[0].get("name", "")) if hw.get("source") == "read" and g else (rec.get("hardware_declared") or "not read")
        dec = sorted([c for c in rec["cells"] if c["kind"] == "decode" and c.get("cls") == "prose" and c["median"]], key=lambda c: c["depth"])
        pre = sorted([c for c in rec["cells"] if c["kind"] == "prefill" and c["median"]], key=lambda c: c["depth"])
        tt = cell(rec, "ttft_short"); rl = rec.get("roofline") or {}
        over = max([c["ratio"] for c in rl.get("cells") or []] or [0])
        wt = (wa.get("precision") or "") + (", " + wa["loaded_as"] if wa.get("loaded_as") else "")
        rows.append([gpu, f"{rec['server'].get('engine')} {rec['server'].get('engine_build') or ''}".strip(), re.split(r"[\\/]", str(rec["model"]))[-1] + (f" ({wt})" if wt else ""),
                     rec.get("tier") + (" web" if rec.get("client") == "web" else "") + (", not standard" if (rec["not_standard"] if "not_standard" in rec else not_standard(rec.get("request_extra") or {}, rec.get("reps"), rec.get("generated_tokens"))) else ""),
                     f"{dec[0]['median']:.0f}" if dec else "", f"{dec[-1]['median']:.0f} @{k(dec[-1]['depth'])}" if len(dec) > 1 else "",
                     f"{k(pre[-1]['median'])} @{k(pre[-1]['depth'])}" if pre else "", f"{tt['median']:.0f} ms" if tt and tt["median"] else "",
                     f"{over:.2f}×" if rl.get("checked") else "not checked", "VOID" if rec.get("void") else f"{rec['canary']['passed']}/{rec['canary']['of']}",
                     f"[#{rec['receipt_sha'][:6]}]({os.path.relpath(p, folder).replace(os.sep, '/')})"])
    head = ["GPU", "engine", "model (weights)", "tier", "decode tok/s @0", "decode, deepest", "prefill tok/s, deepest", "first token", "of memory ceiling", "canary", "receipt"]
    print("| " + " | ".join(head) + " |"); print("|" + "---|" * len(head))
    for r in sorted(rows, key=lambda r: (r[0], r[1], r[2], r[3])): print("| " + " | ".join(r) + " |")

def canon(o):
    """Canonical form shared with the web runner: integral floats as ints (JS has one number type), keys sorted, UTF-8."""
    if isinstance(o, float): return int(o) if o.is_integer() else o
    if isinstance(o, dict): return {k: canon(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [canon(v) for v in o]
    return o

def receipt_sha(rec):
    r = {k: v for k, v in rec.items() if k not in ("receipt_sha", "label")}
    return hashlib.sha256(json.dumps(canon(r), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()

def same_label(rec):
    """Whether the stored label is the one this receipt gives. Releases before 0.2.1 (they left no "release") worded two parts of it in other ways, what the
    weights are and why a speed is above the memory limit: there the rest of the line is compared."""
    a, b = label(rec), str(rec["label"])
    if rec.get("release"): return a == b
    rest = lambda t: [x for x in t.split(" · ") if not re.search(r" weights(?:,|$)| by bytes(?:,|$)| memory ceiling ", x)]
    return rest(a) == rest(b)

def load_receipt(path):
    """The receipt in a file, or None after a line that says what is wrong with the file."""
    try:
        with open(path, encoding="utf-8") as f: rec = json.load(f)
    except OSError as e: print(f"cannot open {path}: {e.strerror}"); return None
    except (ValueError, RecursionError): rec = None                           # no JSON, or not UTF-8
    if isinstance(rec, dict) and isinstance(rec.get("cells"), list) and isinstance(rec.get("rows"), list) and isinstance(rec.get("receipt_sha"), str): return rec
    print(f"{path} is not a receipt. A receipt has cells, rows and a receipt_sha."); return None


def verify(path):
    rec = load_receipt(path); ok = True
    if rec is None: return False
    if receipt_sha(rec) != rec.get("receipt_sha"): print("HASH MISMATCH: receipt edited after the run"); ok = False
    for c in rec["cells"]:
        use = [r for r in rec["rows"] if r["cell"] == c["id"] and not r["flag"]]
        m = med([r.get(c["metric"]) for r in use])
        if (m is None) != (c["median"] is None) or (m is not None and abs(m - c["median"]) > 0.006):   # not rounded first: of 510.155 the browser makes 510.16 and Python 510.15
            print(f"MISMATCH {c['id']}: stored {c['median']} recomputed {m}"); ok = False
    for r in rec.get("concurrency") or []:                                   # several users: from the streams, which receipts carry since release 0.2.2, and since 0.2.3 in rounds
        for i, x in enumerate(r.get("rounds") or [], 1):                      # why a round was left out has to follow from the round
            why = round_why(r["c"], x)
            if (x.get("why") or None) != why: print(f"MISMATCH {r['c']} users: round {i} stored {x.get('why') or None} recomputed {why}"); ok = False
        if r.get("error") and len(counted(r["c"], r.get("rounds") or [])) > 1: print(f"MISMATCH {r['c']} users: no reading stored, though two rounds count"); ok = False
        if r.get("error") or not (r.get("rounds") or r.get("streams")): continue
        again = level_row(r["c"], r["rounds"]) if r.get("rounds") else dict(users_row(r["streams"]), errors=r["c"] - len(r["streams"]))
        off = [k_ for k_, v in again.items() if (v is None) != (r.get(k_) is None) or (v is not None and abs(v - r[k_]) > 0.11)]   # the browser rounds halves up, Python to the even neighbor
        if off: print(f"MISMATCH {r['c']} users: " + ", ".join(f"{k_} stored {r.get(k_)} recomputed {again[k_]}" for k_ in off)); ok = False
    now = [int(x) for x in re.findall(r"\d+", str(rec.get("release") or ""))[:3]] >= [0, 2, 3]
    if now and "not_standard" not in rec: print("MISSING not_standard: every receipt since release 0.2.3 has it"); ok = False
    if now and any("rounds" not in r for r in rec.get("concurrency") or []): print("MISSING rounds: every level with several users has them since release 0.2.3"); ok = False
    if "not_standard" in rec:                                                 # what is not standard has to be named
        a, b = [list(x or []) for x in (rec["not_standard"], not_standard(rec.get("request_extra") or {}, rec.get("reps"), rec.get("generated_tokens")))]
        if a != b: print(f"MISMATCH what is not standard: stored {', '.join(a) or 'nothing'} recomputed {', '.join(b) or 'nothing'}"); ok = False
    rl = rec.get("roofline") or {}
    if rl.get("checked"):                                                     # re-grade the ceiling from the receipt's own hardware + weights
        again = roofline(rec, rl["bandwidth_gbs"] if rl["bandwidth_source"] == "--bandwidth-gbs" else None, rl.get("speculation_declared", False))
        if [(c["id"], c["status"]) for c in again["cells"]] != [(c["id"], c["status"]) for c in rl["cells"]]:
            print("ROOFLINE MISMATCH: stored grades differ from a re-grade"); ok = False
        if any(c["status"] == "void" for c in again["cells"]) and not rec.get("void"):
            print("ROOFLINE: a decode cell is over the ceiling unexplained, but the receipt is not VOID"); ok = False
    if not rec.get("void"):                                                   # what no later pass makes good must have voided it
        fid = rec.get("fidelity") or {}; other = fid.get("void") if fid.get("steady") is not False or (fid.get("same_top") or 0) < 20 else None      # release 0.2.2 found this out and voided nothing. It also wrote it where the server answers differently each time
        for x in breaches(rec) + ([f"same next token as the reference: NOT SO ({other})"] if other else []): print(f"NOT MARKED VOID: {x}"); ok = False
    if rec.get("label") and not same_label(rec): print(f"LABEL MISMATCH: the receipt gives\n  {label(rec)}\nand its label says\n  {rec['label']}"); ok = False
    print("receipt verifies" if ok else "receipt does NOT verify"); return ok


# ---------------------------------------------------------------- card: receipt -> card.html (+ PNG when a headless browser is present)
def find_browsers():
    """Every Chromium-family browser on the machine, PLIMSOLL_BROWSER first. A browser can be present and still refuse to
    take a headless screenshot (Edge under some policies exits 0 with no file), so the card tries each in turn."""
    cs = [os.environ.get("PLIMSOLL_BROWSER"), r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
          r"C:\Program Files\Microsoft\Edge\Application\msedge.exe", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "/Applications/Chromium.app/Contents/MacOS/Chromium",
          shutil.which("google-chrome"), shutil.which("google-chrome-stable"), shutil.which("chromium"), shutil.which("chromium-browser"),
          shutil.which("microsoft-edge")]
    out = []
    for c in cs:
        if c and os.path.exists(c) and c not in out: out.append(c)
    return out

def find_browser(): return (find_browsers() or [None])[0]

def card(path, out_html=None, png=True, scale=2):
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "card", "card.js")
    if not os.path.exists(src): print("no card drawn: that needs the folder card/ beside plimsoll.py. The receipt is complete without it."); return
    rec = load_receipt(path)
    if rec is None: return False
    js = open(src, encoding="utf-8").read()
    data = json.dumps({k: v for k, v in rec.items() if k != "rows"}).replace("</", "<\\/")
    html = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>Plimsoll card</title>'
            '<style>html,body{margin:0;width:1080px;height:1350px;overflow:hidden;background:#060504}</style></head>'
            f'<body><div id="c"></div><script>{js}</script><script>PlimsollCard.render({data}, document.getElementById("c"));</script></body></html>')
    out_html = out_html or os.path.splitext(path)[0] + "-card.html"
    open(out_html, "w", encoding="utf-8").write(html); print("wrote", out_html)
    if not png: return
    bs = find_browsers()
    if not bs: print("no headless browser found; open the HTML and screenshot it, or set PLIMSOLL_BROWSER"); return
    import tempfile
    out_png = os.path.splitext(out_html)[0] + ".png"
    if os.path.exists(out_png): os.remove(out_png)                           # never leave an older card looking like this run's
    url = "file:///" + os.path.abspath(out_html).replace("\\", "/").lstrip("/") + f"?v={time.time_ns()}"
    for b in bs:
        prof = tempfile.mkdtemp(prefix="plimsoll-browser-")                   # the browser's scratch profile, outside the output folder
        try:
            subprocess.run([b, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", f"--force-device-scale-factor={scale}",
                            "--window-size=1080,1350", f"--user-data-dir={prof}", f"--screenshot={os.path.abspath(out_png)}", url],
                           capture_output=True, timeout=120)
        except Exception: pass
        for _ in range(20):                                                   # the browser's helpers let go of the profile a moment after it exits
            shutil.rmtree(prof, ignore_errors=True)
            if not os.path.exists(prof): break
            time.sleep(0.25)
        if os.path.exists(out_png): print("wrote", out_png); return
    print("no PNG: tried " + ", ".join(os.path.basename(b) for b in bs) + " (open the HTML instead, or set PLIMSOLL_BROWSER)")


# ---------------------------------------------------------------- fidelity probe (prototype; not part of a receipt yet)
# Does this server pick the same next token as the model's original weights? A fixed, public text is cut at N seeded
# places; each cut is sent to the raw completion endpoint for ONE token, decoded greedily. The answers are compared
# with a reference made the same way from the original weights. It needs no logits, so it runs from a browser too.
FID_REPEAT = 8
FID_SAMPLING = {"temperature": 0, "top_k": 1, "top_p": 1, "min_p": 0, "repeat_penalty": 1, "frequency_penalty": 0, "presence_penalty": 0, "seed": 1}

def fid_sha(text): return hashlib.sha256(text.encode()).hexdigest()[:16]
def fid_text(): return open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fidelity", "text.txt"), encoding="utf-8").read()

def fid_probes(text):
    """The prefixes of the text, one per cut in fidelity/probes.json (frozen, so the browser runner and this one send the same bytes).
    Each ends at its cut and starts at the first line break inside its last ctx characters."""
    spec = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fidelity", "probes.json"), encoding="utf-8"))
    if spec["text_sha"] != fid_sha(text): raise SystemExit("fidelity/probes.json was made for a different text")
    out = []
    for cut in spec["cuts"]:
        a = cut - spec["ctx"]; nl = text.find("\n", a, a + 200)
        out.append(text[(nl + 1 if nl >= 0 else a):cut])
    return out

def fid_ask(url, model, prompt):
    body = dict(FID_SAMPLING, model=model, prompt=prompt, max_tokens=1, stream=False, cache_prompt=False)
    return (http_json(url.rstrip("/") + "/v1/completions", body, timeout=120)["choices"][0].get("text") or "")

def fid_run(url, model=None, log_every=100):
    text = fid_text(); probes = fid_probes(text); t0 = time.time(); ans = []
    model = model or (try_json(url.rstrip("/") + "/v1/models") or {}).get("data", [{}])[0].get("id")
    for i, p in enumerate(probes):
        ans.append(fid_ask(url, model, p))
        if log_every and (i + 1) % log_every == 0: log(f"fidelity probe {i + 1}/{len(probes)}")
    again = [[fid_ask(url, model, p) for _ in range(2)] for p in probes[:FID_REPEAT]]
    steady = all(a == ans[i] and b == ans[i] for i, (a, b) in enumerate(again))     # greedy decoding answers the same every time
    return {"plimsoll_fidelity": 1, "text_sha": fid_sha(text), "n": len(ans), "model_id": model,
            "steady": steady, "seconds": round(time.time() - t0, 1), "answers": ans}

def fid_tokens_per_word(url, model):
    """Tokens a filler word for this model's tokenizer, measured the way a run calibrates. Stored in a reference so a run can check a server's counts."""
    cl = Client(url, model, {}); tail = "Summarise the text above in one line."
    p0 = cl.chat("[plimsoll ref a]\n" + tail, 16, 1)["prompt_tokens"]; p1 = cl.chat("[plimsoll ref a]\n" + filler(3000, 2) + "\n\n" + tail, 16, 1)["prompt_tokens"]
    return round((p1 - p0) / 3000, 4)

def fid_compare(run, ref):
    """void: the words are another model's. unsure: nothing can be said. A server that answers differently each time may still be the right model, drawing its words
    by chance as it was told to: then only a share that no such draw explains is void."""
    if run["text_sha"] != ref["text_sha"] or run["n"] != ref["n"]: return {"unsure": "the reference was made from a different probe text"}
    same = sum(a == b for a, b in zip(run["answers"], ref["answers"])); p = same / run["n"]
    out = {"reference": ref.get("name"), "n": run["n"], "same": same, "same_top": round(100 * p, 2), "se": round(100 * (p * (1 - p) / run["n"]) ** 0.5, 2), "steady": run["steady"]}
    if p < (0.5 if run["steady"] else 0.2): out["void"] = f"under {'half' if run['steady'] else 'a fifth of'} the answers match: this does not look like the reference's model"
    elif not run["steady"]: out["unsure"] = f"{out['same_top']} % of {run['n']} next tokens are the reference's, but the server gave different answers to the same greedy request, so its sampling settings are not the probe's"
    return out


def export_workload(out):
    w = {"plimsoll": SPEC, "workload_sha": WORKLOAD_SHA, "gen_version": GEN_VERSION, "vocab": VOCAB, "topics": TOPICS, "langs": LANGS,
         "aspects": ASPECTS, "templates": TEMPLATES, "facts": FACTS, "prefill_grid": PREFILL_GRID, "decode_grid": DECODE_GRID}
    json.dump(w, open(out, "w", encoding="utf-8"), indent=1, ensure_ascii=False); print("wrote", out, WORKLOAD_SHA)


def print_every_letter():
    """Windows writes to a file or a pipe in its older encoding, which lacks most of the world's letters. One it lacks is written as its number (\\u5343) and no longer ends the run."""
    for s in (sys.stdout, sys.stderr):
        try: s.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError, OSError): pass                    # no output at all, or not Python's own

def main():
    print_every_letter()
    ap = argparse.ArgumentParser(description=f"Plimsoll v{RELEASE} — decode/prefill speed standard")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--url", required=True); r.add_argument("--model")
    r.add_argument("--extra", nargs="+", action="extend", metavar="NAME=VALUE", help="settings sent with every request, for sampling and thinking: temperature=0.7 top_p=0.9 chat_template_kwargs.enable_thinking=false. JSON works too. With sampling settings of your own only those are sent, otherwise the standard ones too (--preset). Hold them fixed across anything you compare.")
    r.add_argument("--preset", choices=["standard", "server"], default="standard", help="sampling settings when --extra has none: temperature 1.0, top_p 0.95, top_k 20 (standard), or nothing, so that the server's own hold (server)")
    r.add_argument("--tier", choices=["quick", "full"], default="quick")
    r.add_argument("--reps", type=int, default=STANDARD_REPS, help="rounds for one user (default 5; the label and the card name any other number)")
    r.add_argument("--gen", type=int, default=STANDARD_GEN, help="tokens an answer (default 512; the label and the card name any other number)")
    r.add_argument("--max-depth", type=int); r.add_argument("--max-conc", type=int, default=64)
    r.add_argument("--canary-tokens", type=int, default=4096); r.add_argument("--soak", type=int, default=0)
    r.add_argument("--gpus", help="GPU indices to read and sample, e.g. 0,1 (default all). AMD on Linux: the N of /sys/class/drm/cardN")
    r.add_argument("--gpu-vendor", choices=["auto", "nvidia", "amd"], default="auto", help="auto = NVIDIA if nvidia-smi answers, otherwise AMD")
    r.add_argument("--hw", help="self-declared hardware text (used when it cannot be read)")
    r.add_argument("--no-hw", action="store_true"); r.add_argument("--full-hash", action="store_true")
    r.add_argument("--speculative", action="store_true", help="declare speculative decoding the argv does not show; required to exceed the bandwidth ceiling")
    r.add_argument("--weights", help="path to the weights file/dir, when the server's argv does not show it")
    r.add_argument("--bandwidth-gbs", type=float, help="peak memory bandwidth of the GPUs serving, if not in the NVIDIA/AMD spec table")
    r.add_argument("--no-mask", action="store_true", help="keep the names and addresses of your network and of your home folder in the receipt (by default they are hidden as far as they can be recognized; keys and tokens are always hidden)")
    r.add_argument("--fidelity-ref", help="a reference file for this model (fidelity/refs/): adds the same-top-token check and the tokenizer check. Under half the tokens the same: VOID")
    r.add_argument("--out", default=None)
    v = sub.add_parser("verify"); v.add_argument("receipt")
    dr = sub.add_parser("doctor"); dr.add_argument("--url", required=True); dr.add_argument("--model"); dr.add_argument("--extra", nargs="+", action="extend", metavar="NAME=VALUE"); dr.add_argument("--preset", choices=["standard", "server"], default="standard")
    tb = sub.add_parser("table"); tb.add_argument("folder"); tb.add_argument("--tier", choices=("quick", "full"), help="only receipts of this tier")
    wk = sub.add_parser("workload"); wk.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "workload.json"))
    cd = sub.add_parser("card"); cd.add_argument("receipt"); cd.add_argument("--out"); cd.add_argument("--no-png", action="store_true"); cd.add_argument("--scale", type=int, default=2)
    fd = sub.add_parser("fidelity", help="prototype: compare this server's next-token picks with a reference from the original weights")
    fd.add_argument("--url", required=True); fd.add_argument("--model"); fd.add_argument("--ref", help="reference file to compare with")
    fd.add_argument("--make-ref", help="write a reference from this server (it must be serving the ORIGINAL weights)"); fd.add_argument("--name", help="name stored in a new reference")
    fd.add_argument("--out", help="write the run (answers and all) here")
    a = ap.parse_args()
    if a.cmd == "fidelity":
        run = fid_run(a.url, a.model)
        if a.out: json.dump(run, open(a.out, "w", encoding="utf-8"), ensure_ascii=False)
        if a.make_ref:
            if not run["steady"]: sys.exit("refusing: this server does not answer a greedy request the same way twice")
            json.dump(dict(run, model_id=mask(run["model_id"]), name=a.name or mask(run["model_id"]), tokens_per_word=fid_tokens_per_word(a.url, run["model_id"])), open(a.make_ref, "w", encoding="utf-8"), ensure_ascii=False); print("wrote reference", a.make_ref, run["n"], "probes", run["seconds"], "s")
        if a.ref: print(json.dumps(fid_compare(run, json.load(open(a.ref, encoding="utf-8")))))
        return
    if a.cmd == "verify": sys.exit(0 if verify(a.receipt) else 1)
    if a.cmd == "doctor": sys.exit(1 if doctor(a.url, with_preset(parse_extra(a.extra), a.preset), a.model)["blocked"] else 0)
    if a.cmd == "table": return table(a.folder, a.tier)
    if a.cmd == "workload": return export_workload(a.out)
    if a.cmd == "card": sys.exit(1 if card(a.receipt, a.out, not a.no_png, a.scale) is False else 0)
    rec = Run(a).go()
    out = a.out or f"plimsoll-{time.strftime('%Y%m%d-%H%M%S')}.json"
    json.dump(rec, open(out, "w", encoding="utf-8"), indent=1)
    print("\n" + rec["label"]); print("void: " + "; ".join(rec["void"]) if rec["void"] else "receipt valid"); print("wrote", out)
    try: card(out)                                                            # the receipt is the result; the card is a picture of it
    except OSError as e: print(f"no card drawn ({e}). The receipt is complete without it.")


if __name__ == "__main__":
    main()
