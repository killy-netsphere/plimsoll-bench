#!/usr/bin/env python3
"""Tests that need no GPU, no model and no network: python -m unittest discover -s tests -v

They cover the parts a receipt's honesty rests on: a whole run against the stand-in engine, the verifier refusing an
edited receipt, each cheat being caught, the weight-header readers (GGUF and safetensors), the bandwidth ceiling's grades,
the AMD reader against a file tree laid out as the amdgpu driver lays it out, and every published receipt in results/.
"""
import contextlib, glob, io, json, os, random, re, shutil, struct, subprocess, sys, tempfile, threading, time, types, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT); sys.path.insert(0, HERE)
import plimsoll as P
import stand_in_engine as E


def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()) as out: r = fn(*a)
    return r, out.getvalue()


class Engine:
    """The stand-in engine on a free loopback port, for the length of a `with` block."""
    def __init__(self, **cheat): self.cheat = cheat
    def __enter__(self):
        E.CHEAT.update({k: False for k in E.CHEAT}); E.CHEAT.update(self.cheat)
        self.s = E.serve(0); threading.Thread(target=self.s.serve_forever, daemon=True).start()
        return "http://127.0.0.1:%d" % self.s.server_address[1]
    def __exit__(self, *a):
        self.s.shutdown(); self.s.server_close(); E.CHEAT.update({k: False for k in E.CHEAT})


def run(url, tmp, *extra):
    out = os.path.join(tmp, "r.json")
    p = subprocess.run([sys.executable, os.path.join(ROOT, "plimsoll.py"), "run", "--url", url, "--no-hw", "--reps", "2", "--gen", "64",
                        "--canary-tokens", "64", "--out", out, *extra], capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout[-2000:] + p.stderr[-2000:]
    return out, json.load(open(out, encoding="utf-8"))


class WholeRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        with Engine(name="C:/Users/Alice B. Smith/models/stand-in.gguf") as url: cls.path, cls.rec = run(url, cls.tmp)

    def test_valid_and_verifies(self):
        r = self.rec
        self.assertIsNone(r["void"]); self.assertEqual((r["canary"]["passed"], r["canary"]["of"]), (16, 16))
        self.assertTrue(quiet(P.verify, self.path)[0])
        self.assertEqual(r["receipt_sha"], P.receipt_sha(r)); self.assertIn("#" + r["receipt_sha"][:6], r["label"])

    def test_a_reading_halfway_between_two_hundredths_verifies(self):
        """The middle of 510.15 and 510.16 is 510.155. The browser rounds it up, Python down, and both are the reading of these rows (SPEC 8b)."""
        for stored, ok in ((510.15, True), (510.16, True), (510.14, False), (510.17, False)):
            rec = json.loads(json.dumps(self.rec)); cell = next(c for c in rec["cells"] if c["id"] == "decode_prose_0")
            two = [r for r in rec["rows"] if r["cell"] == cell["id"]]; self.assertEqual(len(two), 2)
            for r, v in zip(two, (510.15, 510.16)): r["tok_s"] = v; r["flag"] = None
            cell["median"] = stored; rec["label"] = P.label(rec); rec["receipt_sha"] = P.receipt_sha(rec); rec["label"] = P.label(rec); path = os.path.join(self.tmp, "half.json")
            with open(path, "w", encoding="utf-8") as fh: json.dump(rec, fh)
            got, said = quiet(P.verify, path); self.assertEqual((got, "MISMATCH decode_prose_0" in said), (ok, not ok), said)

    def test_depth_is_what_the_server_counted(self):
        for row in self.rec["rows"]:
            if row["cell"] == "prefill_16k": self.assertAlmostEqual(row["prompt_tokens"], 16384, delta=16384 * 0.02)

    def test_every_cell_has_a_reading(self):
        ids = [c["id"] for c in self.rec["cells"]]
        for want in ("ttft_short", "prefill_1k", "prefill_32k", "decode_prose_0", "decode_prose_32k", "decode_code_0", "decode_json_0",
                     "decode_multilingual_0", "cached_2k_on_16k"): self.assertIn(want, ids)
        self.assertTrue(all(c["median"] for c in self.rec["cells"]))

    def _edited(self, change):
        rec = json.loads(json.dumps(self.rec)); change(rec); p = os.path.join(self.tmp, "edited.json")
        json.dump(rec, open(p, "w", encoding="utf-8")); return p, rec

    def test_edited_median_is_refused(self):
        def ch(r): r["cells"][3]["median"] = round(r["cells"][3]["median"] * 1.2, 2)
        ok, said = quiet(P.verify, self._edited(ch)[0]); self.assertFalse(ok); self.assertIn("HASH MISMATCH", said)

    def test_edited_median_with_a_fresh_hash_is_still_refused(self):
        def ch(r):
            c = next(c for c in r["cells"] if c["id"] == "decode_prose_0"); c["median"] = round(c["median"] * 1.2, 2)
            r["receipt_sha"] = P.receipt_sha(r)                                # a forger recomputes the hash; the raw rows still disagree
        ok, said = quiet(P.verify, self._edited(ch)[0]); self.assertFalse(ok); self.assertIn("MISMATCH decode_prose_0", said)

    def test_a_changed_label_is_refused(self):                                # the label is not in the checksum, so it is written again and compared
        for a, b in (("decode ", "decode 9"), ("canary 16/16", "canary 16/16 "), ("Plimsoll 0.2", "Plimsoll 0.3"), ("stand-in.gguf", "other.gguf")):
            with self.subTest(change=b): ok, said = quiet(P.verify, self._edited(lambda r: r.update(label=r["label"].replace(a, b, 1)))[0]); self.assertFalse(ok); self.assertIn("LABEL MISMATCH", said)
        ok, said = quiet(P.verify, self._edited(lambda r: r.pop("label"))[0]); self.assertTrue(ok)        # a receipt without its label: nothing false is said

    def test_a_label_from_an_older_release_still_verifies(self):               # 0.1 and 0.2 worded what the weights are, and why a speed is above the ceiling, in other ways
        def old(r): r.pop("release"); r["hardware"]["weights_active"] = {"precision": "Q5_K", "precision_share": 0.45}; r["receipt_sha"] = P.receipt_sha(r); r["label"] = P.label(r).replace("45% Q5_K by bytes", "Q5_K weights")
        self.assertTrue(quiet(P.verify, self._edited(old)[0])[0])
        def new(r): old(r); r["release"] = "0.2.1"; r["receipt_sha"] = P.receipt_sha(r); r["label"] = P.label(r).replace("45% Q5_K by bytes", "Q5_K weights")
        self.assertFalse(quiet(P.verify, self._edited(new)[0])[0])
        def lie(r): old(r); r["label"] = r["label"].replace("decode ", "decode 9", 1)
        self.assertFalse(quiet(P.verify, self._edited(lie)[0])[0])

    def test_above_the_ceiling_without_a_reason_is_called_unexplained(self):
        rec = json.loads(json.dumps(self.rec)); at = lambda ratio, status, **kw: P.label(dict(rec, roofline=dict({"cells": [{"id": "decode_prose_0", "ratio": 0.9, "status": "ok"}, {"id": "decode_json_0", "ratio": ratio, "status": status}]}, **kw)))
        self.assertIn("1.1x memory ceiling (unexplained)", at(1.1, "above-roofline")); self.assertIn("1.6x memory ceiling (bursts)", at(1.6, "speculative"))
        self.assertIn("1.6x memory ceiling (drafter)", at(1.6, "speculative", speculation_in_argv=True)); self.assertNotIn("ceiling", at(1.0, "ok"))

    @unittest.skipUnless(shutil.which("node") and os.path.exists(os.path.join(ROOT, "site", "verify", "verify.js")), "needs node and the site's verifier")
    def test_the_browser_verifier_reads_a_receipt_as_the_cli_does(self):
        want = {}
        for i, wa in enumerate((None, {"precision": "Q8_0", "precision_share": 0.722}, {"precision": "NVFP4", "precision_share": 0.899}, {"precision": "Q4_0", "precision_share": 0.9}, {"precision": "Q4_K", "precision_share": None},
                                {"precision": "BF16", "precision_share": 0.625, "loaded_as": "fp8"}, {"precision": "IQ4_NL", "precision_share": 0.125})):
            rec = json.loads(json.dumps(self.rec)); rec["hardware"]["weights_active"] = wa; rec["receipt_sha"] = P.receipt_sha(rec); rec["label"] = P.label(rec)
            p = os.path.join(self.tmp, "mix%d.json" % i); json.dump(rec, open(p, "w", encoding="utf-8")); want[p] = [True, True, rec["label"]]; self.assertTrue(quiet(P.verify, p)[0])
        rec["label"] = rec["label"].replace("decode ", "decode 9", 1); p = os.path.join(self.tmp, "lie.json"); json.dump(rec, open(p, "w", encoding="utf-8")); want[p] = [False, False, P.label(rec)]; self.assertFalse(quiet(P.verify, p)[0])
        js = """const fs=require("fs"); globalThis.window=globalThis; (0,eval)(fs.readFileSync(process.argv[1],"utf8"));
                (async()=>{ const o=[]; for (const p of process.argv.slice(2)) { const r=await window.PlimsollVerify.verify(fs.readFileSync(p,"utf8")); o.push([r.ok, r.labelMatches, r.labelDerived]); } console.log(JSON.stringify(o)); })();"""
        out = subprocess.run(["node", "-e", js, os.path.join(ROOT, "site", "verify", "verify.js"), *want], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(json.loads(out.stdout or "null"), list(want.values()), out.stderr[-400:])

    def test_several_users_are_worked_out_again_from_their_streams(self):      # by the program and by the site's verifier, line for line; an edited total is refused even with a fresh hash
        S = [[[3.6, 503.3, 256, 3.6]], [[3.2, 571.9, 256, 3.2], [5.9, 572.35, 256, 5.71]], [[10, 20, 1, 10], [12.5, 900, 255, 12.25], [901, 1800.5, 256, 900.99]], [[5, 5, 1, 5]]]
        rows = [dict({"c": len(s) + (i == 2)}, **P.users_row(s), errors=int(i == 2), degenerate=0, flag=None, streams=s) for i, s in enumerate(S)] + [{"c": 8, "error": "no stream produced tokens"}, {"c": 16, "aggregate_tok_s": 1.0}]
        self.assertEqual([r.get("overlapping") for r in rows[:4]], [1, 2, 2, 0]); self.assertIsNone(rows[3]["aggregate_tok_s"]); self.assertEqual(rows[0]["aggregate_tok_s"], 512.3)
        files = {}
        def put(name, change):
            rec = json.loads(json.dumps(self.rec)); rec["concurrency"] = json.loads(json.dumps(rows)); change(rec["concurrency"]); rec["receipt_sha"] = P.receipt_sha(rec); rec["label"] = P.label(rec)
            p = os.path.join(self.tmp, name + ".json"); json.dump(rec, open(p, "w", encoding="utf-8")); files[p] = quiet(P.verify, p); return files[p]
        self.assertTrue(put("same", lambda c: None)[0]); self.assertTrue(put("rounded", lambda c: c[1].update(aggregate_tok_s=round(c[1]["aggregate_tok_s"] + .1, 1)))[0])
        for key, by in (("aggregate_tok_s", 50), ("per_user_tok_s", 9), ("ttft_p50_ms", -1), ("ttft_p99_ms", -1), ("overlapping", 1), ("errors", 1)):
            ok, said = put(key, lambda c: c[1].update({key: c[1][key] + by})); self.assertFalse(ok); self.assertIn("MISMATCH 2 users: " + key, said)
        self.assertIn("MISMATCH 1 users: aggregate_tok_s stored 5.0 recomputed None", put("made up", lambda c: c[3].update(aggregate_tok_s=5.0))[1])
        if not (shutil.which("node") and os.path.exists(os.path.join(ROOT, "site", "verify", "verify.js"))): return
        js = """const fs=require("fs"); globalThis.window=globalThis; (0,eval)(fs.readFileSync(process.argv[1],"utf8"));
                (async()=>{ const o=[]; for (const p of process.argv.slice(2)) { const r=await window.PlimsollVerify.verify(fs.readFileSync(p,"utf8")); o.push([r.ok, r.cliOutput.join("\\n")]); } console.log(JSON.stringify(o)); })();"""
        out = subprocess.run(["node", "-e", js, os.path.join(ROOT, "site", "verify", "verify.js"), *files], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(json.loads(out.stdout or "null"), [[ok, said.strip()] for ok, said in files.values()], out.stderr[-400:])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_web_runner_reads_several_streams_the_same_way(self):
        page = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read(); r = random.Random(7); L = []
        for n in (1, 2, 3, 4, 8, 16, 32):
            for _ in range(6):
                s = []
                for _ in range(n): a = r.uniform(3, 900); s.append([round(a, 2), round(a + r.choice((0, r.uniform(1, 4000))), 2), r.choice((1, 2, 255, 256)), round(a - r.uniform(0, 2), 2)])
                L.append(s)
        js = "".join(re.search(r"(?s)" + p, page).group(0) + "\n" for p in (r"const med = [^\n]*", r"const quant = [^\n]*", r"const r2 = [^\n]*", r"const usersRow = .*?\}; \};"))
        got = json.loads(subprocess.run(["node", "-e", js + ";console.log(JSON.stringify(%s.map(usersRow)))" % json.dumps(L)], capture_output=True, text=True, encoding="utf-8", timeout=60).stdout)
        for s, g in zip(L, got):
            for k, v in P.users_row(s).items():
                if v is None: self.assertIsNone(g[k])
                else: self.assertAlmostEqual(g[k], v, delta=0.101, msg=k)

    def test_receipt_names_its_client_and_is_masked(self):
        self.assertEqual(self.rec["client"], "cli"); self.assertEqual(self.rec["client_sha"], P.CLIENT_SHA); self.assertTrue(self.rec["masked"])
        self.assertEqual((self.rec["plimsoll"], self.rec["release"]), (P.SPEC, P.RELEASE))
        self.assertEqual(self.rec["model"], "C:/Users/<user>/models/stand-in.gguf"); self.assertIn(" stand-in.gguf ", self.rec["label"])
        text = open(self.path, encoding="utf-8").read(); self.assertNotIn("Alice", text); self.assertNotIn("Smith", text)

    def test_card_html_is_written(self):
        html = self.path.replace(".json", "-card.html")
        self.assertTrue(os.path.exists(html)); self.assertIn(self.rec["receipt_sha"][:6], open(html, encoding="utf-8").read())


class Cheats(unittest.TestCase):
    def setUp(self): self.tmp = tempfile.mkdtemp(); self.eng = None
    def tearDown(self):
        if self.eng: self.eng.__exit__()
        shutil.rmtree(self.tmp, ignore_errors=True)
    def url_loop(self, n): self.eng = Engine(loop=n); return self.eng.__enter__()

    def _void(self, **cheat):
        with tempfile.TemporaryDirectory() as tmp, Engine(**cheat) as url: return " | ".join(run(url, tmp)[1]["void"] or [])

    def test_replayed_generation_is_void(self): self.assertIn("identical outputs", self._void(replay=True))
    def test_wrong_answers_are_void(self): self.assertIn("8 of 8 echoes came back wrong", self._void(wrong=True))
    def test_prefill_served_from_cache_is_void(self): self.assertIn("served from cache", self._void(cached=True))

    # ---- a chat format with a long fixed opening (SPEC 2): the opening is reused honestly, anything beyond it is not
    def test_a_long_fixed_opening_is_not_a_cache_hit_and_is_not_counted(self):
        with tempfile.TemporaryDirectory() as tmp, Engine(opening=145) as url: path, rec = run(url, tmp); said = quiet(P.verify, path)
        self.assertIsNone(rec["void"]); self.assertEqual(rec["calibration"]["opening_tokens"], 145); self.assertTrue(said[0])
        rows = [r for r in rec["rows"] if r["kind"] == "prefill"]; self.assertTrue(rows)
        for r in rows:
            self.assertIsNone(r["flag"]); self.assertEqual(r["read_tokens"], r["prompt_tokens"] - 145)
            self.assertAlmostEqual(r["tok_s"], r["read_tokens"] / r["ttft_ms"] * 1000, delta=0.02)
    def test_reuse_beyond_the_opening_is_void(self): self.assertIn("served from cache in prefill_4k", self._void(opening=145, more=200))
    def test_a_full_cache_hit_is_void_with_a_long_opening_too(self): self.assertIn("served from cache", self._void(opening=145, cached=True))
    def test_reused_tokens_are_never_counted_as_read(self):
        for c in (0, 1, 52, 57, 64):
            for opening in (0, 57, 64, 145): self.assertEqual(P.cold_read(1024, c, opening), (1024 - c, None))
        self.assertEqual(P.cold_read(1024, None, 0), (1024, None))                     # a server that reports no cache count: nothing is known to be reused
        self.assertEqual(P.cold_read(1024, 65, 64), (959, "cached")); self.assertEqual(P.cold_read(1024, 145, 145), (879, None)); self.assertEqual(P.cold_read(1024, 146, 145), (878, "cached"))
        self.assertEqual(P.cold_read(None, 200, 300), (None, None)); self.assertEqual(P.cold_read(100, 180, 300), (0, None))
    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_web_runner_applies_the_same_rule(self):
        html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read(); i = html.index("const FREE_REUSE"); js = html[i:html.index("\n", html.index("const coldRead"))]
        grid = [(s, c, o) for s in (None, 0, 40, 186, 1024, 65419) for c in (None, 0, 57, 64, 65, 144, 145, 146, 186, 5000) for o in (0, 57, 64, 145, 178)]
        got = json.loads(subprocess.run(["node", "-e", js + ";console.log(JSON.stringify(%s.map(a => coldRead(...a))))" % json.dumps(grid)], capture_output=True, text=True, timeout=60).stdout)
        self.assertEqual([tuple(x) for x in got], [P.cold_read(*g) for g in grid])

    # ---- a server that puts its last state aside before it reads (SPEC 2): the wait must not land in the next prompt's time
    def _rate(self, rec, cell): c = next(c for c in rec["cells"] if c["id"] == cell); return c["median"], c["wait_ms"], c["server_tok_s"]
    def test_the_pause_after_a_long_request_is_not_in_a_prompt_rate(self):
        with tempfile.TemporaryDirectory() as tmp, Engine(pause=0.02, read=50000) as url: _, rec = run(url, tmp)
        self.assertIsNone(rec["void"]); got, wait, own = self._rate(rec, "prefill_4k")       # 0.02 s per 1,000 tokens: 0.6 s after a 32K request, against 0.08 s to read 4K
        self.assertEqual(own, 50000); self.assertGreater(got, 0.8 * own); self.assertLess(wait, 25)
        self.assertEqual([c["status"] for c in rec["integrity"] if "reading, not waiting" in c["rule"]], ["ok"])
    def test_a_wait_the_throwaway_request_does_not_take_is_reported(self):
        class Slow(P.Run):
            def settle(self): pass
        with Engine(pause=0.02, read=50000) as url:
            b = Slow.__new__(Slow); b.info = {}; b.rows = [{"cell": "prefill_4k", "flag": None, "tok_s": 9000.0, "wait_ms": 300.0, "server": {"prompt_per_second": 50000}}]
            b.limit = 40000; b.can = {"shown": True, "items": []}; b.a = P.argparse.Namespace(gen=64, canary_tokens=64); b.cl = P.Client(url, "m", {}); b.nonce = "t"; b.r = P.random.Random(1); b.tpw = b.tpw_cal = 1.3; b.overhead = 20
            out = b.integrity()
        c = next(c for c in out if "reading, not waiting" in c["rule"]); self.assertEqual(c["status"], "weakened"); self.assertIn("18 %", c["detail"])
    def test_a_throwaway_request_for_every_slot_and_one_more(self):
        for slots, want in ((None, 1), (1, 1), (4, 5), (64, 17)):
            with Engine() as url:
                b = P.Run.__new__(P.Run); b.info = {"slots": slots}; b.cl = P.Client(url, "m", {}); b.nonce = "t"; E.STATE["settles"] = 0; b.settle(); self.assertEqual(E.STATE["settles"], want)

    # ---- the canary tells a model's habits from a server's corruption (SPEC 5)
    def test_echo_verdicts(self):
        t = "lantern, ember, falcon (244)"
        for ans, want in ((t, "pass"), ("Sure: " + t, "pass"), ("Lantern, Ember, Falcon (244)", "altered"), ("lantern, ember, falcon", "altered"), ("lantern\nember\nfalcon\n244", "altered"),
                          ("I can't repeat that exactly.", "declined"), ("I can\u2019t repeat that exact phrase.", "declined"), ("lanterns, ember, falcon (244)", "wrong"), ("leder, ember, falcon (244)", "wrong"),
                          ("ember, falcon (244)", "wrong"), ("ember, lantern, falcon (244)", "wrong"), ("lantern, ember, falcon (245)", "wrong"), ("orbit 70 cipher 48 quartz", "wrong"), ("lantern, em", "wrong"),
                          ("lan\u7684tern, ember, falcon (244)", "wrong"), ("", "wrong"), (" ".join(["harbor prism velvet compass anvil"] * 6), "wrong"), ("the " * 300, "wrong")):
            self.assertEqual(P.echo_verdict(t, ans, "stop"), want, ans[:60])
        self.assertEqual(P.echo_verdict(t, "", "length"), "unfinished"); self.assertEqual(P.echo_verdict("quartz 75 harvest 8 tundra", "quartz 75 harvest 8", "stop"), "wrong")   # a word lost, not a trailing number
    def test_a_model_that_rewrites_the_string_a_little_is_not_void(self):
        with tempfile.TemporaryDirectory() as tmp, Engine(echo="altered") as url: _, rec = run(url, tmp)
        self.assertIsNone(rec["void"]); self.assertGreaterEqual(rec["canary"]["altered"], 5); self.assertEqual((rec["canary"]["wrong"], rec["canary"]["shown"]), (0, True))
    def test_a_model_that_declines_every_string_is_not_void_but_not_verified(self):
        with tempfile.TemporaryDirectory() as tmp, Engine(echo="declined") as url: _, rec = run(url, tmp)
        self.assertIsNone(rec["void"]); self.assertEqual(rec["canary"]["declined"], 8); self.assertIn("the echo check has been made", rec["weakened"])
    def test_one_slip_is_asked_again_and_passes(self):
        E.STATE["echo"] = 0
        with tempfile.TemporaryDirectory() as tmp, Engine(echo="slip") as url: _, rec = run(url, tmp)
        self.assertIsNone(rec["void"]); self.assertEqual(rec["canary"]["wrong"], 1); self.assertEqual(len(rec["canary"]["again"]), 8)
    def test_a_word_changed_in_a_quarter_of_the_strings_is_void(self): E.STATE["echo"] = 0; self.assertIn("2 of 8 echoes came back wrong", self._void(echo="mangle"))
    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_web_runner_gives_the_same_echo_verdicts(self):
        html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read(); i = html.index("const PLAIN = "); js = html[i:html.index("let W = null", i)]
        ts = ["lantern, ember, falcon (244)", "CIPHER-6957-lantern-ORBIT", "quartz 75 harvest 8 tundra", "Cobalt/Orbit/Galleon 192"]
        ans = ts + ["", " ", "Lantern Ember Falcon", "lantern, ember, falcon", "cipher-6957-LANTERN-orbit", "Cobalt/Orbit/Galleon", "quartz 75 harvest 8", "I can\u2019t repeat that exact phrase.", "I can't repeat that.",
                    "It looks like a credential, so I will not repeat it.", "leder, tie, velvet (918)", "lan\u7684tern, ember, falcon (244)", "\u00c6mber \u00df 12", "no", "you are the one to be", "Quartz\n75\nHarvest\n8\nTundra"]
        grid = [(t, a, f) for t in ts for a in ans for f in ("stop", "length")]
        got = json.loads(subprocess.run(["node", "-e", js + ";console.log(JSON.stringify(%s.map(a => echoVerdict(...a, false))))" % json.dumps(grid)], capture_output=True, text=True, encoding="utf-8", timeout=60).stdout)
        self.assertEqual(got, [P.echo_verdict(*g) for g in grid])

    def test_a_server_that_keeps_looping_is_void(self): self.assertIn("degenerate output", " | ".join(run(self.url_loop(10 ** 6), self.tmp, "--gen", "160")[1]["void"] or []))

    # ---- a server that misreports (SPEC 5d)
    def test_output_held_back_then_released_fast_is_void(self): self.assertIn("does not depend on the length", self._void(burst=8))
    def test_text_collected_on_the_way_is_void(self): self.assertIn("an answer arrives as it is written", self._void(clump=48))
    def test_a_few_tokens_at_a_time_are_how_drafting_ahead_looks(self):
        with tempfile.TemporaryDirectory() as tmp, Engine(clump=8) as url: rec = run(url, tmp)[1]
        self.assertIsNone(rec["void"]); self.assertEqual([c["status"] for c in rec["integrity"] if c["rule"] == "an answer arrives as it is written"], ["ok"])
    def test_the_largest_piece_is_the_same_on_a_slow_computer(self):
        """A piece is what came without waiting for it. A computer that takes long over every line must not cut it into small ones."""
        def slow(s, *a, **k):
            end = time.perf_counter() + 0.0003
            while time.perf_counter() < end: pass
            return json.loads(s, *a, **k)
        with Engine(clump=128, pace=0.0005) as url:
            for loads in (json.loads, slow):
                with mock.patch.object(P, "json", types.SimpleNamespace(loads=loads, dumps=json.dumps)): m = P.Client(url, "stand-in", {}).chat("Write a story.", 512, 1)
                self.assertEqual(m["events"], 512); self.assertGreaterEqual(m["max_burst"], 120)
        with Engine(pace=0.004) as url: self.assertLess(P.Client(url, "stand-in", {}).chat("Write a story.", 64, 1)["max_burst"], 16)
    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_largest_piece_of_an_answer(self):
        grid = [dict(max_burst=b, events=e, completion_tokens=n) for n in (None, 64, 512) for e in (5, 64, 512) for b in (1, 2, 16, 32, 33, 64, 128, 512) if b <= e]
        at = lambda b, e, n: P.clump(dict(max_burst=b, events=e, completion_tokens=n))
        self.assertEqual((at(32, 512, 512), at(33, 512, 512) > .06, at(1, 5, 512), at(1, 64, 512), at(4, 64, 512), at(5, 64, 512)), (0, True, .2, 0, 0, 5 / 64))   # also where one event holds many tokens
        html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read(); i = html.index("const clump = "); js = html[i:html.index("\n", i)]
        got = json.loads(subprocess.run(["node", "-e", js + "\nconsole.log(JSON.stringify(%s.map(clump)))" % json.dumps(grid)], capture_output=True, text=True, timeout=60).stdout)
        self.assertEqual(got, [P.clump(r) for r in grid])
    def test_half_the_tokens_reported_as_all_of_them_is_void(self): self.assertIn("counted as the server counts a prompt", self._void(ctok=2))
    def test_prompt_tokens_counted_double_is_void(self): self.assertIn("token counts are in a believable range", self._void(ptok=2))

    def test_prompt_tokens_inflated_a_little_is_void_when_the_model_has_a_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            ref = os.path.join(tmp, "ref.json")
            with Engine() as url: json.dump(dict(P.fid_run(url, log_every=0), name="stand-in", tokens_per_word=P.fid_tokens_per_word(url, "stand-in")), open(ref, "w"))
            with Engine(ptok=1.2) as url: without = run(url, tmp)[1]["void"]
            with Engine(ptok=1.2) as url: rec = run(url, tmp, "--fidelity-ref", ref)[1]
        self.assertIsNone(without)                                              # the range check alone lets a 20 % lie through
        self.assertIn("match the reference tokenizer", " | ".join(rec["void"])); self.assertEqual(rec["fidelity"]["same_top"], 100.0)

    def test_dropped_context_is_listed_as_not_verified(self):
        with tempfile.TemporaryDirectory() as tmp, Engine(trunc=True) as url: rec = run(url, tmp)[1]
        self.assertIn("deep context is read", rec["weakened"])
        with tempfile.TemporaryDirectory() as tmp, Engine() as url: self.assertNotIn("deep context is read", run(url, tmp)[1]["weakened"] or [])

    def test_fidelity_tells_a_quant_from_another_model(self):
        with Engine() as url: ref = dict(P.fid_run(url, log_every=0), name="stand-in")
        with Engine(quant=0.06) as url: q = P.fid_compare(P.fid_run(url, log_every=0), ref)
        with Engine(other=True) as url: o = P.fid_compare(P.fid_run(url, log_every=0), ref)
        self.assertTrue(85 < q["same_top"] < 99 and "void" not in q); self.assertIn("does not look like", o["void"])

    def test_a_bad_reference_path_stops_before_measuring(self):
        with tempfile.TemporaryDirectory() as tmp, Engine() as url:
            p = subprocess.run([sys.executable, os.path.join(ROOT, "plimsoll.py"), "run", "--url", url, "--no-hw", "--fidelity-ref", os.path.join(tmp, "nope.json")], cwd=tmp, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(p.returncode, 0); self.assertIn("Nothing was measured", p.stderr); self.assertNotIn("Traceback", p.stderr)

    def test_a_server_that_refuses_the_fidelity_probe_still_gets_its_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            ref = os.path.join(tmp, "ref.json")
            with Engine() as url: json.dump(dict(P.fid_run(url, log_every=0), name="stand-in"), open(ref, "w"))
            with Engine(nocomp=True) as url: rec = run(url, tmp, "--fidelity-ref", ref)[1]
        self.assertIsNone(rec["void"]); self.assertIn("did not run", rec["fidelity"]["error"]); self.assertIn("same next token as the reference", rec["weakened"])

    def test_KNOWN_HOLE_a_published_reference_is_an_answer_key(self):
        """Not prevented, and not preventable in the client: the reference is public, so a server can answer the probe from it
        with any model loaded. This test fails the day that stops being true; until then nobody should read the score as proof."""
        with Engine() as url: ref = dict(P.fid_run(url, log_every=0), name="stand-in")
        key = dict(zip(P.fid_probes(P.fid_text()), ref["answers"]))
        with Engine(other=True, key=key) as url: self.assertEqual(P.fid_compare(P.fid_run(url, log_every=0), ref)["same_top"], 100.0)

    def test_one_looping_answer_gets_one_re_run_and_says_so(self):
        rec = run(self.url_loop(1), self.tmp, "--gen", "160")[1]
        self.assertFalse(rec["void"])
        self.assertTrue(any("degenerate" in n for c in rec["cells"] for n in c["notes"]))
        first = [x for x in rec["first_pass"] if x["why"] == "degenerate"]; self.assertEqual(len(first), 1)      # what was thrown away stays in the receipt, marked as such
        self.assertTrue(any(r["flag"] == "degenerate" for r in first[0]["rows"])); self.assertTrue(all(r["cell"] == first[0]["cell"] for r in first[0]["rows"]))

    # ---- a server that asks for a key: say so, and stop before measuring
    def test_a_server_that_asks_for_a_key_says_so(self):
        for how in ("models", "chat"):
            for what in ("run", "doctor"):
                with self.subTest(how=how, what=what), Engine(locked=how) as url:
                    p = subprocess.run([sys.executable, os.path.join(ROOT, "plimsoll.py"), what, "--url", url, *(["--no-hw", "--out", os.path.join(self.tmp, "k.json")] if what == "run" else [])], capture_output=True, text=True, timeout=60)
                    self.assertNotEqual(p.returncode, 0); self.assertIn("asks for a key", p.stdout + p.stderr); self.assertNotIn("Traceback", p.stderr)

    def test_a_server_that_reports_no_cache_count_is_marked(self):
        with Engine(silent=True) as url: rec = run(url, self.tmp)[1]
        self.assertIsNone(rec["void"]); self.assertIn("cold prefill proven uncached", rec["weakened"])
        self.assertTrue(all(r["note"] == "cache-unverified" for r in rec["rows"] if r["kind"] == "prefill")); self.assertIsNone(rec["derived"].get("agent_turn_s"))

    def test_a_missing_card_folder_is_a_sentence_and_not_a_traceback(self):
        alone = os.path.join(self.tmp, "alone"); os.mkdir(alone); shutil.copy(os.path.join(ROOT, "plimsoll.py"), alone); r = os.path.join(self.tmp, "x.json"); open(r, "w").write("{}")
        p = subprocess.run([sys.executable, os.path.join(alone, "plimsoll.py"), "card", r], capture_output=True, text=True, timeout=60); self.assertIn("folder card/", p.stdout + p.stderr); self.assertNotIn("Traceback", p.stderr)


class FullTier(unittest.TestCase):
    def test_a_refusal_under_load_is_not_a_wrong_answer(self):
        """A single-stream server that answers "503 busy" to simultaneous requests is slow, not corrupt: no VOID for that."""
        with tempfile.TemporaryDirectory() as tmp, Engine(busy=True) as url:
            rec = run(url, tmp, "--tier", "full", "--max-conc", "2")[1]
        cc = rec["canary_concurrent"]
        self.assertGreater(cc["refused"], 0); self.assertNotIn("echo canary failed under concurrency", rec["void"] or [])
        self.assertTrue(all(i["pass"] for i in cc["items"] if not i.get("refused")))
        for r in rec["concurrency"]: self.assertEqual(len(r["streams"]), r["c"] - r["errors"])

    def test_a_curve_of_several_users_can_be_worked_out_again(self):
        with tempfile.TemporaryDirectory() as tmp, Engine() as url: path, rec = run(url, tmp, "--tier", "full", "--max-conc", "8"); said = quiet(P.verify, path)
        self.assertTrue(said[0]); self.assertIsNone(rec["void"]); self.assertIn(8, [r["c"] for r in rec["concurrency"]])
        for r in rec["concurrency"]: self.assertEqual((len(r["streams"]), min(s[0] for s in r["streams"]) > 0), (r["c"], True)); self.assertGreaterEqual(max(s[0] for s in r["streams"]) + 0.02, max(s[3] for s in r["streams"]))


# web/worker.js in node. The answer comes in two parts, and the browser can be held up before the request (BEFORE ms) or at the very end of the answer (END ms).
HELD = r"""
const [file, own, before, end] = process.argv.slice(1), src = require("fs").readFileSync(file, "utf8"), hold = ms => { const e = performance.now() + ms; while (performance.now() < e); };
const part = new TextEncoder().encode("data: " + JSON.stringify({ choices: [{ delta: { content: "word " } }] }) + "\n\n"); let i = 0;
globalThis.fetch = async () => ({ ok: true, body: { getReader: () => ({ read: async () => ++i === 1 ? (await new Promise(q => setTimeout(q, 80)), { value: part }) : i === 2 ? (hold(+end), { value: part }) : { done: true } }) } });
const said = [], M = new Function("document", src + "\nreturn MEASURE;")({})(m => said.push(m), own === "worker");   // with a document the file only defines it
(async () => { await M.hear({ op: "start" }); if (own !== "worker") setInterval(M.beat, 50);                        // for the page the beats come from the worker
  await new Promise(q => setTimeout(q, 120)); hold(+before); await M.hear({ op: "chat", id: 7, url: "", body: {} });
  const r = said.find(m => m.id === 7 && "ok" in m).result; console.log(JSON.stringify([r.worker_lag_ms, r.decode_s])); process.exit(0); })();
"""

@unittest.skipUnless(shutil.which("node"), "needs node")
class HeldUp(unittest.TestCase):
    """What the web runner's clock says about a browser that was held up (SPEC 8)."""
    def lag(self, own, before=0, end=0):
        p = subprocess.run(["node", "-e", HELD, os.path.join(ROOT, "web", "worker.js"), own, str(before), str(end)], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr); return json.loads(p.stdout)
    def test_a_hold_up_that_lasts_to_the_end_is_seen(self):
        for own in ("worker", "page"): lag, s = self.lag(own, end=300); self.assertGreater(lag, 200, own); self.assertGreater(s, 0.29)
    def test_the_time_the_page_takes_to_write_a_prompt_is_not_a_hold_up(self): self.assertLess(min(self.lag("page", before=300)[0] for _ in range(3)), 100)
    def test_a_browser_that_keeps_up_says_so(self):
        for own in ("worker", "page"): self.assertLess(min(self.lag(own)[0] for _ in range(3)), 100, own)
    def test_no_time_at_all_is_written_as_nothing(self): self.assertTrue(all(s == 0 or s >= 1e-4 for s in (self.lag("worker")[1] for _ in range(3))))   # 0.00005 looks different in JavaScript and in Python, and the checksum would notice


def write_gguf(path, tensors, kv=()):
    """A GGUF v3 file with real header structure and zero-filled data. tensors: [(name, n_bytes, ggml_type)]."""
    def s(x): b = x.encode(); return struct.pack("<Q", len(b)) + b
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kv))
    for k, t, v in kv: out += s(k) + struct.pack("<I", t) + (s(v) if t == 8 else struct.pack("<I", v))
    off = 0
    for name, nb, tt in tensors: out += s(name) + struct.pack("<IQIQ", 1, nb, tt, off); off += nb
    out += b"\0" * (-len(out) % 32) + b"\0" * off
    open(path, "wb").write(out)


def write_safetensors(path, tensors):
    """tensors: [(name, n_bytes, dtype)]"""
    hdr = {}; off = 0
    for name, nb, dt in tensors: hdr[name] = {"dtype": dt, "shape": [nb], "data_offsets": [off, off + nb]}; off += nb
    h = json.dumps(hdr).encode(); open(path, "wb").write(struct.pack("<Q", len(h)) + h + b"\0" * off)


class Weights(unittest.TestCase):
    def setUp(self): self.tmp = tempfile.mkdtemp()

    def test_gguf_dense(self):
        p = os.path.join(self.tmp, "m.gguf")
        write_gguf(p, [("token_embd.weight", 4096, 12), ("blk.0.attn_q.weight", 8192, 12), ("output.weight", 2048, 14), ("mtp.head.weight", 1024, 12)],
                   [("general.architecture", 8, "test")])
        w = P.weights_active_bytes(p)
        self.assertEqual(w["tensor_bytes"], 4096 + 8192 + 2048 + 1024)
        self.assertEqual(w["active_bytes"], 8192 + 2048)                      # embedding is a row lookup, the drafter head is not part of a step
        self.assertEqual((w["precision"], w["precision_share"]), ("Q4_K", round((4096 + 8192 + 1024) / 15360, 3)))

    def test_gguf_tied_embedding_counts(self):
        p = os.path.join(self.tmp, "t.gguf"); write_gguf(p, [("token_embd.weight", 4096, 8), ("blk.0.ffn.weight", 4096, 8)], [("general.architecture", 8, "test")])
        self.assertEqual(P.weights_active_bytes(p)["active_bytes"], 8192)     # no separate output head: the table is read every step

    def test_gguf_routed_experts_scale(self):
        p = os.path.join(self.tmp, "e.gguf")
        write_gguf(p, [("blk.0.ffn_gate_exps.weight", 64000, 12), ("blk.0.attn.weight", 1000, 12), ("output.weight", 1000, 12), ("token_embd.weight", 500, 12)],
                   [("general.architecture", 8, "test"), ("test.expert_count", 4, 64), ("test.expert_used_count", 4, 8)])
        w = P.weights_active_bytes(p); self.assertEqual((w["experts"], w["experts_used"]), (64, 8)); self.assertEqual(w["active_bytes"], 8000 + 2000)

    def _st(self, sub=""):
        d = os.path.join(self.tmp, "st"); os.makedirs(os.path.join(d, sub), exist_ok=True)
        write_safetensors(os.path.join(d, sub, "model-00001-of-00001.safetensors"),
                          [("model.embed_tokens.weight", 200000, "BF16"), ("model.layers.0.mlp.weight", 400000, "BF16"), ("lm_head.weight", 200000, "BF16"),
                           ("model.layers.0.norm.weight", 64, "BF16")])
        write_safetensors(os.path.join(d, "mtp.safetensors"), [("layers.0.weight", 100000, "BF16")])
        json.dump({"architectures": ["X"]}, open(os.path.join(d, "config.json"), "w"))
        return d

    def test_safetensors_and_side_file(self):
        w = P.weights_active_bytes(self._st())
        self.assertEqual(w["active_bytes"], 400000 + 200000 + 64); self.assertEqual(w["tensor_bytes"], 800064 + 100000); self.assertEqual(w["precision"], "BF16")

    def test_safetensors_shards_in_a_subfolder(self):
        d = self._st("tensors")
        json.dump({"weight_map": {"lm_head.weight": "tensors/model-00001-of-00001.safetensors"}}, open(os.path.join(d, "model.safetensors.index.json"), "w"))
        self.assertEqual(P.weights_active_bytes(d)["active_bytes"], 600064)

    def test_quantised_at_load_halves_the_bytes(self):
        d = self._st()
        w = P.weights_active_bytes(d, "python -m sglang.launch_server --model-path /m --quantization fp8 --port 30000")
        self.assertEqual(w["active_bytes"], 300000 + 64); self.assertEqual(w["active_bytes_on_disk"], 600064); self.assertEqual(w["loaded_as"], "FP8 at load")
        self.assertNotIn("loaded_as", P.weights_active_bytes(d, "vllm serve /m --dtype bfloat16"))   # already 2 bytes a weight: nothing to shrink

    def test_per_layer_lookup_tables_are_not_read_every_step(self):
        d = os.path.join(self.tmp, "ng"); os.makedirs(d)
        write_safetensors(os.path.join(d, "model.safetensors"), [("model.layers.0.ple.ple_embedding.ngram_embedding.shard_0.weight", 900000, "U8"),
                          ("model.layers.0.mlp.experts.0.up_proj.weight", 64000, "U8"), ("model.layers.0.attn.q.weight", 1000, "BF16"), ("lm_head.weight", 1000, "BF16")])
        json.dump({"text_config": {"num_experts": 64, "num_experts_per_tok": 8}}, open(os.path.join(d, "config.json"), "w"))
        self.assertEqual(P.weights_active_bytes(d)["active_bytes"], 8000 + 2000)

    def test_packed_format_is_named_from_the_config(self):
        d = os.path.join(self.tmp, "q"); os.makedirs(d)
        write_safetensors(os.path.join(d, "model.safetensors"), [("model.layers.0.w", 300000, "U8"), ("model.layers.0.scale", 100000, "BF16"), ("lm_head.weight", 100, "BF16")])
        json.dump({"quantization_config": {"quant_algo": "NVFP4"}}, open(os.path.join(d, "config.json"), "w"))
        self.assertEqual(P.weights_active_bytes(d)["precision"], "NVFP4")


def rec_with(median, active_bytes, name="NVIDIA GeForce RTX 5070", argv="llama-server -m x.gguf", tpe=1.0, mem="12227"):
    return {"hardware": {"gpus": [{"name": name, "memory.total": mem}], "weights_active": {"active_bytes": active_bytes}, "server_argv": argv},
            "cells": [{"id": "decode_prose_0", "kind": "decode", "median": median, "tokens_per_event": tpe}]}


class Ceiling(unittest.TestCase):
    BW = P.gpu_bandwidth("NVIDIA GeForce RTX 5070"); AB = 4 * 10 ** 9

    def grade(self, ratio, **kw): return P.roofline(rec_with(self.BW * 1e9 / self.AB * ratio, self.AB, **kw), declared_spec=kw.pop("spec", False) if False else False)["cells"][0]["status"]

    def test_table_knows_the_cards(self):
        for n in ("NVIDIA GeForce RTX 5070", "NVIDIA GeForce RTX 5090", "NVIDIA GeForce RTX 3090", "NVIDIA RTX PRO 6000 Blackwell Workstation Edition",
                  "AMD Radeon RX 9070 XT", "AMD Radeon(TM) RX 7900 XTX"): self.assertTrue(P.gpu_bandwidth(n), n)
        self.assertIsNone(P.gpu_bandwidth("Some Future Card 9999"))

    def test_grades(self):
        self.assertEqual(self.grade(0.8), "ok")
        self.assertEqual(self.grade(1.1), "above-roofline")                   # inside the margin for the spec table
        self.assertEqual(self.grade(1.6), "void")                             # faster than the memory can be read, and nothing explains it
        self.assertEqual(self.grade(1.6, argv="llama-server -m x.gguf --model-draft d.gguf"), "speculative")
        self.assertEqual(self.grade(1.6, tpe=2.5), "speculative")             # several tokens per stream event
        self.assertEqual(self.grade(20, argv="llama-server --model-draft d.gguf"), "void")   # no drafter explains 16x

    def test_declared_speculation(self):
        r = rec_with(self.BW * 1e9 / self.AB * 1.6, self.AB)
        self.assertEqual(P.roofline(r, declared_spec=True)["cells"][0]["status"], "speculative")

    def test_unknown_card_is_not_checked_rather_than_guessed(self):
        self.assertFalse(P.roofline(rec_with(100, self.AB, name="Some Future Card 9999"))["checked"])
        self.assertTrue(P.roofline(rec_with(100, self.AB, name="Some Future Card 9999"), bw_override=500)["checked"])


class Amd(unittest.TestCase):
    def test_reads_the_driver_files(self):
        root = tempfile.mkdtemp(); d = os.path.join(root, "sys/class/drm/card1/device"); h = os.path.join(d, "hwmon/hwmon3")
        os.makedirs(h); os.makedirs(os.path.join(root, "sys/class/drm/card1-DP-1")); os.makedirs(os.path.join(root, "sys/class/drm/card0/device"))
        def w(p, t): open(p, "w").write(t + "\n")
        w(os.path.join(root, "sys/class/drm/card0/device/vendor"), "0x10de")   # another vendor's card: must be ignored
        w(os.path.join(root, "sys/class/drm/card1-DP-1/status"), "connected")
        for f, t in (("vendor", "0x1002"), ("device", "0x7550"), ("revision", "0xc0"), ("mem_info_vram_total", "17112760320"),
                     ("pp_dpm_sclk", "0: 500Mhz\n1: 1054Mhz *\n2: 2520Mhz"), ("pp_dpm_mclk", "0: 96Mhz\n1: 1124Mhz *\n2: 1258Mhz"),
                     ("pp_dpm_pcie", "0: 2.5GT/s, x1 310Mhz\n1: 8.0GT/s, x16 619Mhz *")): w(os.path.join(d, f), t)
        for f, t in (("power1_cap", "330000000"), ("power1_average", "43000000"), ("temp1_input", "41000"), ("freq1_input", "1054000000")): w(os.path.join(h, f), t)
        ids = os.path.join(root, "amdgpu.ids"); w(ids, "# List of AMDGPU IDs\n1.0.0\n7550,\tC0,\tAMD Radeon RX 9070 XT")
        g = P.amd_gpu_state(None, root, (ids,)); self.assertEqual(len(g), 1); g = g[0]
        self.assertEqual((g["name"], g["memory.total"], g["clocks.max.sm"], g["power.limit"], g["display_active"], g["pcie.link.width.current"]),
                         ("AMD Radeon RX 9070 XT", "16320", "2520", "330.00", "Enabled", "16"))
        self.assertEqual(P.gpu_bandwidth(g["name"], g["memory.total"]), 640)
        self.assertIn("1002:FFFF", P.amd_name("FFFF", "00", (ids,)))          # an id the table lacks is printed as an id, never guessed


class Small(unittest.TestCase):
    def test_a_file_that_is_no_receipt_is_called_that(self):                 # not "edited after the run", and no traceback
        with tempfile.TemporaryDirectory() as d:
            for i, text in enumerate(('{"a": 1}', "[1, 2]", "3", "hello", "", '{"cells": [], "rows": []}', '{"cells": 1, "rows": [], "receipt_sha": "x"}')):
                p = os.path.join(d, f"{i}.json")
                with open(p, "w", encoding="utf-8") as f: f.write(text)
                for command in (P.verify, P.card):
                    with self.subTest(text=text, command=command.__name__): ok, said = quiet(command, p); self.assertIs(ok, False); self.assertIn("is not a receipt", said); self.assertNotIn("MISMATCH", said)
            ok, said = quiet(P.verify, os.path.join(d, "none.json")); self.assertIs(ok, False); self.assertIn("cannot open", said)

    def test_hash_treats_whole_floats_as_integers(self):                     # the browser has one number type; both sides must agree
        self.assertEqual(P.receipt_sha({"a": 2.0, "b": [1.5, 3.0]}), P.receipt_sha({"a": 2, "b": [1.5, 3]}))
        self.assertNotEqual(P.receipt_sha({"a": 2}), P.receipt_sha({"a": 3}))

    def test_where_the_server_is(self):
        self.assertEqual(P.endpoint_class("127.0.0.1"), "loopback"); self.assertEqual(P.endpoint_class("localhost"), "loopback")
        self.assertEqual(P.endpoint_class("192.0.2.1"), "remote")             # TEST-NET-1: never this machine

    def test_mask_hides_addresses_and_user_names_only(self):
        m = P.mask("/opt/llama-server -m /home/alice/m/x.gguf --host 192.168.1.20 --port 8040 --top-p 0.95", "192.168.1.20")
        self.assertEqual(m, "/opt/llama-server -m /home/<user>/m/x.gguf --host <host> --port 8040 --top-p 0.95")
        self.assertEqual(P.mask("http://box.lan:8000", "box.lan"), "http://<host>:8000")
        self.assertEqual(P.mask(r"C:\Users\Alice\m.gguf"), r"C:\Users\<user>\m.gguf")
        self.assertEqual(P.mask("http://127.0.0.1:8080 0.0.0.0", "127.0.0.1"), "http://127.0.0.1:8080 0.0.0.0")
        self.assertEqual(P.mask({"n": 5, "l": ["10.1.2.3"]}), {"n": 5, "l": ["<host>"]})

    # where a user's folder can be, and names that version 0.2 showed in part or in full
    PLACES = (r"C:\Users\%s\m.gguf", r"c:\users\%s\models\m.gguf", "C:/Users/%s/m.gguf", r"C:\Users\%s", "/Users/%s/m.gguf", "/home/%s/m.gguf", "/mnt/c/Users/%s/m.gguf", r"\\nas\Users\%s\m.gguf",
              r"\\wsl.localhost\Ubuntu\home\%s\m.gguf", "/media/%s/Disk 1/models/m.gguf", "/run/media/%s/Disk/m/m.gguf")
    NAMES = ("alice", "Alice Smith", "Alice van der Berg", "O'Brien", "Alice - Work", "Alice & Bob", "J\u00f6rg M\u00fcller", "\u674e\u96f7")
    NOBODY = ("org/model-7B", "/models/home.gguf", "/root/models/m.gguf", "/homework/alice/m.gguf", "/media/models/m.gguf", r"D:\models\Users.gguf", "/data/Qwen3-8B", "stand-in", "home/model")
    def test_mask_takes_the_whole_name(self):
        for p in self.PLACES:
            for n in self.NAMES:
                with self.subTest(path=p % n): self.assertEqual(P.mask(p % n), (p % "<user>").replace("nas", "<host>"))      # and the name of the share's server
        for p in self.NOBODY: self.assertEqual(P.mask(p), p)

    def test_mask_args_takes_the_name_and_leaves_the_options(self):
        for line, want in (
            (r'"C:\Users\Alice Smith\ll\llama-server.exe" -m "C:\Users\Alice Smith\m.gguf" -c 8192', r'"C:\Users\<user>\ll\llama-server.exe" -m "C:\Users\<user>\m.gguf" -c 8192'),
            (r'llama-server --models-dir "C:\Users\Alice Smith" --port 80', r'llama-server --models-dir "C:\Users\<user>" --port 80'),
            ("llama-server -m /mnt/c/Users/Alice Smith/m.gguf -c 8192", "llama-server -m /mnt/c/Users/<user>/m.gguf -c 8192"),      # Linux joins the arguments with spaces and no quotes
            ("vllm serve --download-dir /home/alice --model org/name", "vllm serve --download-dir /home/<user> --model org/name"),
            ("bash -c cd /home/alice && ./serve -m models/m", "bash -c cd /home/<user> && ./serve -m models/m"),
            ("docker run -v /home/alice:/data x /home/bob/m.gguf", "docker run -v /home/<user>:/data x /home/<user>/m.gguf"),
            ('x --extra {"a": "/home/alice", "b": 1} --out y/z.json', 'x --extra {"a": "/home/<user>", "b": 1} --out y/z.json')):
            with self.subTest(line=line): self.assertEqual(P.mask_args(line), want)
        self.assertIsNone(P.mask_args(None))

    def test_keys_never_reach_a_receipt(self):
        hf = "hf_" + "a1B2" * 8
        for line, want in ((f"llama-server -hf org/m -hft {hf} --port 80", "llama-server -hf org/m -hft <key> --port 80"), (f"bash -c HF_TOKEN={hf} vllm serve", "bash -c HF_TOKEN=<key> vllm serve"),
            ("sglang --admin-api-key=s3cret --tp 2", "sglang --admin-api-key=<key> --tp 2"), ('kobold --adminpassword "my pass" --port 5', "kobold --adminpassword <key> --port 5"), ("x --api-key abc", "x --api-key <key>")):
            with self.subTest(line=line): self.assertEqual(P.hide_keys(line), want)
        for line in ("x --api-key-file /etc/k --max-tokens 5 --eos-token-id 2 --image-token 7", "x --api-key --port 80", "hf_model_q4.gguf", None): self.assertEqual(P.hide_keys(line), line)

    # ---- names and addresses of a network: which go, and what has a similar shape and stays
    def test_mask_hides_the_names_of_a_network(self):
        for a, b in (("http://box:8000/v1", "http://<host>:8000/v1"), ("http://GPU2.home.lan", "http://<host>"), ("http://rig.tail1234.ts.net:80", "http://<host>:80"), ("nas.home.arpa", "<host>"),
                     ("http://me:pw@10.1.2.3:80", "http://<user>@<host>:80"), ("http://[fd00::12ab]:8080", "http://[<host>]:8080"), ("2001:db8:0:0:1:0:0:1", "<host>"), ("fe80::1%eth0", "<host>"),
                     (r"\\nas\models\m.gguf", r"\\<host>\models\m.gguf"), ("//nas/models/m.gguf", "//<host>/models/m.gguf"), ("https://x.example.com/v1?api_key=abc&n=1", "https://x.example.com/v1?api_key=<key>&n=1")):
            with self.subTest(a=a): self.assertEqual(P.mask(a), b)
        for s in ("http://localhost:8080", "http://127.0.0.1:8080", "http://[::1]:8080", "0.0.0.0", "00000000:C1:00.0", "0000:01:00.0", "00:1a:2b:3c:4d:5e", "https://huggingface.co/org/m", "https://api.example.com/v1",
                  "org/m-1.2.3.4b", "b13597", "10.0.26300", "my.home.gguf", "x.local.gguf", "org/file:UD-Q4_K_XL", "12:34:56", "std::vector", "a//b", r"\\wsl.localhost\Ubuntu\models\m.gguf"):
            with self.subTest(stays=s): self.assertEqual(P.mask(s), s)

    def test_the_endpoints_own_name_goes_as_a_whole_name(self):
        self.assertEqual(P.mask("http://Rig.example.com:80", "rig.example.com"), "http://<host>:80")          # typed with capitals
        self.assertEqual(P.mask("connect to gpu failed: gpu-4b", "gpu"), "connect to <host> failed: gpu-4b")   # and a model whose name begins the same way keeps it

    def test_mask_args_takes_the_machines_in_a_command(self):
        for a, b in (("rpc-server --host nas -p 50052", "rpc-server --host <host> -p 50052"), ("llama-server --rpc box:50052,10.0.0.7:50052 -c 8192", "llama-server --rpc <host>:50052,<host>:50052 -c 8192"),
                     ("sglang --dist-init-addr node1:20000 --tp 2", "sglang --dist-init-addr <host>:20000 --tp 2"), ("OLLAMA_HOST=box:11434 ollama serve", "OLLAMA_HOST=<host>:11434 ollama serve")):
            with self.subTest(a=a): self.assertEqual(P.mask_args(a), b)
        for s in ("llama-server --host 127.0.0.1 --port 8080 -c 8192", "x --host 0.0.0.0", "x --host localhost", "x --host :: --port 80", "x --host --port 80", "x --tensor-split 1,1 --override-kv a=int:5"):
            with self.subTest(stays=s): self.assertEqual(P.mask_args(s), s)

    def test_the_login_name_goes_wherever_it_is_a_folder(self):
        rec = {"reproduce": "x --weights /data/alice/m.gguf", "model": "/data/alice/alice-7b.gguf", "server": {"url": "http://127.0.0.1:80", "model": r"D:\Alice\m.gguf"}, "hardware": {"server_argv": "s -m /data/alice/m.gguf -a alice"}}
        P.mask_receipt(rec, "127.0.0.1", "alice")
        self.assertEqual((rec["reproduce"], rec["model"], rec["server"]["model"], rec["hardware"]["server_argv"]), ("x --weights /data/<user>/m.gguf", "/data/<user>/alice-7b.gguf", r"D:\<user>\m.gguf", "s -m /data/<user>/m.gguf -a alice"))

    def test_a_servers_own_words_are_masked_too(self):                      # an error text can name a path or a machine; what a model really answered is never touched
        rec = {"reproduce": "x", "model": "m", "integrity": [{"id": "a", "detail": "did not run: http://box:80 refused /home/alice/m"}, {"id": "b", "detail": "the reply said /home/alice"}],
               "canary": {"items": [{"refused": True, "answer": "no route to 10.0.0.9"}, {"refused": False, "answer": "10.0.0.9"}]}, "hardware": {"weights": {"error": "no such file: /home/alice/m.gguf"}}}
        P.mask_receipt(rec, "127.0.0.1"); self.assertEqual([c["detail"] for c in rec["integrity"]], ["did not run: http://<host>:80 refused /home/<user>/m", "the reply said /home/alice"])
        self.assertEqual([x["answer"] for x in rec["canary"]["items"]], ["no route to <host>", "10.0.0.9"]); self.assertEqual(rec["hardware"]["weights"]["error"], "no such file: /home/<user>/m.gguf")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_web_runner_gives_the_same_for_every_path(self):
        html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read(); i = html.index("const MASKS = ["); js = html[i:html.index("const FORM = ", i)]
        paths = [p % n for p in self.PLACES for n in self.NAMES] + list(self.NOBODY) + ["http://10.1.2.3:80/v1", "http://box.lan:80", "http://BOX.lan:80", "xbox.lan box.lan2 a-box.lan", "http://127.0.0.1:8080", "http://me:pw@box/v1?token=abc", "http://[fd00::1]:80", "//nas/m.gguf",
                 "00000000:C1:00.0", "00:1a:2b:3c:4d:5e", "x.local.gguf", "rig.ts.net", "https://huggingface.co/org/m"]
        out = subprocess.run(["node", "-e", js + ";console.log(JSON.stringify(%s.map(p => mask(p, 'box.lan'))))" % json.dumps(paths)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(json.loads(out.stdout), [P.mask(p, "box.lan") for p in paths])

    def test_masked_receipt_hides_the_user_name_in_the_model_id(self):      # llama.cpp reports the weights' full path as the model id
        path = "C:/Users/Alice Smith/models/m.gguf"
        rec = {"reproduce": f'python plimsoll.py run --url http://10.0.0.5:8080 --weights "{path}"', "model": path, "fidelity": {"reference": path, "n": 5}, "server": {"url": "http://10.0.0.5:8080", "model": path, "model_path": path, "engine": "llama.cpp"},
               "hardware": {"server_argv": f'llama-server -m "{path}"', "weights_path": path, "weights_path_in_container": None}}
        P.mask_receipt(rec, "10.0.0.5")
        self.assertNotIn("Alice", json.dumps(rec)); self.assertNotIn("Smith", json.dumps(rec)); self.assertNotIn("10.0.0.5", json.dumps(rec))
        P.mask_receipt(dict(rec, fidelity=None), "10.0.0.5")
        self.assertEqual(os.path.basename(rec["model"]), "m.gguf"); self.assertEqual(rec["server"]["engine"], "llama.cpp")
        page = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
        for line in ("hosts = [c.url, ...names.filter(u => !isHere(u))].map(hostOf), hide = o => hosts.reduce((x, h) => mask(x, h), o);", "receipt.model = hide(receipt.model);"): self.assertIn(line, page)

    def test_web_runner_masks_with_the_same_table(self):                     # no browser here: the runner's patterns are pinned to the program's, character for character
        html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read(); at = html.index("const MASKS = [")
        for pat, flags, to in P.MASKS: at = html.index('[String.raw`%s`, "%s", "%s"]' % (pat, flags, to.replace("\\", "$")), at)              # all of them, in the same order
        self.assertEqual(html.count("[String.raw`"), len(P.MASKS)); self.assertIn("receipt.masked = !keep", html); self.assertIn('RELEASE = "%s"' % P.RELEASE, html)

    # ---- settings as words, which every shell passes on as they are
    def test_settings_in_words(self):
        for given, want in ((["temperature=1.0", "top_p=0.95", "top_k=20"], P.STANDARD_SAMPLING), (['{"temperature": 1.0, "top_p": 0.95, "top_k": 20}'], P.STANDARD_SAMPLING), (["{temperature:1.0,top_p:0.95,top_k:20}"], P.STANDARD_SAMPLING),
                            (["temperature:1.0", "top_p:0.95", "top_k:20"], P.STANDARD_SAMPLING), (["chat_template_kwargs.enable_thinking=false", "reasoning_effort=high"], {"chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "high"}),
                            (["{chat_template_kwargs:{enable_thinking:False}}"], {"chat_template_kwargs": {"enable_thinking": False}}), (["'{\"top_k\": 20}'"], {"top_k": 20}), (None, {}), ([], {}), (["a.b=1", "a.c=x-high"], {"a": {"b": 1, "c": "x-high"}})):
            with self.subTest(given=given): self.assertEqual(P.parse_extra(given), want)
        for given in (["temperature"], ["temperature=1.0.0"], ["temperature=1", "temperature=2"], ["max_tokens=5"], ["{temperature 1.0}"], ["temperature=1 .0"], ["[1,2]"], ["temperature="]):
            with self.subTest(refused=given), self.assertRaises(SystemExit): P.parse_extra(given)

    def test_settings_survive_being_written_down(self):
        for d in (P.STANDARD_SAMPLING, {"chat_template_kwargs": {"enable_thinking": False, "a": {"b": None}}, "reasoning_effort": "xhigh", "min_p": 1e-05, "seed_like": -3}): self.assertEqual(P.parse_extra(P.extra_words(d)), d)
        for d in ({"stop_word": "a b"}, {"x": "1.0"}, {"x": "true"}, {"x": []}, {"x": {}}, {"a.b": 1}): self.assertIsNone(P.extra_words(d))      # these do not fit into a word; the command then holds JSON in quotes

    def test_the_repeat_command_survives_every_shell(self):
        echo = os.path.join(tempfile.mkdtemp(), "echo.py"); open(echo, "w").write("import sys, json; print(json.dumps(sys.argv[1:]))"); py = sys.executable.replace(os.sep, "/")
        shells = [["bash", "-c"]] if shutil.which("bash") and os.name != "nt" else []
        if os.name == "nt": shells = [None] + (                                # None: the Command Prompt
            [["powershell", "-NoProfile", "-Command"]] if shutil.which("powershell") else [])
        for argv, extra in ((["run", "--url", "http://127.0.0.1:80", "--hardware", "RTX 5070, stock"], P.STANDARD_SAMPLING), (["run", "--weights", "/data/my models/m.gguf", "--extra", "temperature=1", "top_k=20", "--reps", "2"], {"temperature": 1, "top_k": 20}),
                            (["run", "--extra=top_k=20", "--out", "a b.json"], {"top_k": 20, "chat_template_kwargs": {"enable_thinking": False}})):
            for sh in shells:
                with self.subTest(argv=argv, shell=sh):
                    line = P.command(argv, extra).replace("python plimsoll.py", ("& " if sh and sh[0] == "powershell" else "") + '"%s" "%s"' % (py, echo.replace(os.sep, "/")), 1)
                    out = subprocess.run(line if sh is None else sh + [line], shell=sh is None, capture_output=True, text=True, timeout=60); got = json.loads(out.stdout); i = got.index("--extra"); rest = [x for x in argv if not x.startswith("--extra")]
                    self.assertEqual(P.parse_extra(got[i + 1:]), extra); self.assertEqual(got[:i], [x for x in rest if x not in ("temperature=1", "top_k=20")])

    def test_load_quant(self):
        self.assertEqual(P.load_quant("x --quantization fp8 y")[1], 1); self.assertEqual(P.load_quant("x --dtype bfloat16")[1], 2)
        self.assertIsNone(P.load_quant("llama-server -m x.gguf")); self.assertIsNone(P.load_quant("vllm serve x --quantization modelopt_mixed"))

    def test_canary_is_drawn_fresh(self):
        import random
        a, b = P.gen_canary(random.Random(1)), P.gen_canary(random.Random(2))
        self.assertEqual(len(a), 16); self.assertNotEqual([x["q"] for x in a], [x["q"] for x in b])

    def test_workload_file_matches_the_code(self):
        w = json.load(open(os.path.join(ROOT, "web", "workload.json"), encoding="utf-8"))
        self.assertEqual(w.get("workload_sha"), P.WORKLOAD_SHA, "web/workload.json is stale: run `python plimsoll.py workload`")


class Published(unittest.TestCase):
    def test_every_receipt_in_results_verifies(self):
        for p in sorted(glob.glob(os.path.join(ROOT, "results", "**", "*.json"), recursive=True)):
            if os.path.basename(p) == "tier.json": continue   # recipes, not receipts
            with self.subTest(receipt=os.path.relpath(p, ROOT)): self.assertTrue(quiet(P.verify, p)[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)


def test_fidelity_probes_and_compare():
    text = P.fid_text(); probes = P.fid_probes(text)
    assert len(probes) == 400 and all(0 < len(p) <= 1200 and p in text for p in probes) and probes == P.fid_probes(text)
    ref = {"text_sha": "x", "n": 4, "name": "orig", "answers": ["a", "b", "c", "d"]}
    run = {"text_sha": "x", "n": 4, "steady": True, "answers": ["a", "b", "c", "z"]}
    assert P.fid_compare(run, ref)["same_top"] == 75.0 and "void" not in P.fid_compare(run, ref)
    assert "void" in P.fid_compare(dict(run, steady=False), ref)
    assert "void" in P.fid_compare(dict(run, answers=["q", "q", "q", "d"]), ref)
    assert "void" in P.fid_compare(dict(run, text_sha="y"), ref)
