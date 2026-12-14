#!/usr/bin/env python3
"""Tests that need no GPU, no model and no network: python -m unittest discover -s tests -v

They cover the parts a receipt's honesty rests on: a whole run against the stand-in engine, the verifier refusing an
edited receipt, each cheat being caught, the weight-header readers (GGUF and safetensors), the bandwidth ceiling's grades,
the AMD reader against a file tree laid out as the amdgpu driver lays it out, and every published receipt in results/.
"""
import contextlib, glob, io, json, os, shutil, struct, subprocess, sys, tempfile, threading, unittest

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
        with Engine() as url: cls.path, cls.rec = run(url, cls.tmp)

    def test_valid_and_verifies(self):
        r = self.rec
        self.assertIsNone(r["void"]); self.assertEqual((r["canary"]["passed"], r["canary"]["of"]), (16, 16))
        self.assertTrue(quiet(P.verify, self.path)[0])
        self.assertEqual(r["receipt_sha"], P.receipt_sha(r)); self.assertIn("#" + r["receipt_sha"][:6], r["label"])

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

    def test_receipt_names_its_client_and_is_masked(self):
        self.assertEqual(self.rec["client"], "cli"); self.assertEqual(self.rec["client_sha"], P.CLIENT_SHA); self.assertTrue(self.rec["masked"])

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
    def test_wrong_answers_are_void(self): self.assertIn("canary", self._void(wrong=True))
    def test_prefill_served_from_cache_is_void(self): self.assertIn("served from cache", self._void(cached=True))
    def test_a_server_that_keeps_looping_is_void(self): self.assertIn("degenerate output", " | ".join(run(self.url_loop(10 ** 6), self.tmp, "--gen", "160")[1]["void"] or []))

    def test_one_looping_answer_gets_one_re_run_and_says_so(self):
        rec = run(self.url_loop(1), self.tmp, "--gen", "160")[1]
        self.assertFalse(rec["void"])
        self.assertTrue(any("degenerate" in n for c in rec["cells"] for n in c["notes"]))


class FullTier(unittest.TestCase):
    def test_a_refusal_under_load_is_not_a_wrong_answer(self):
        """A single-stream server that answers "503 busy" to simultaneous requests is slow, not corrupt: no VOID for that."""
        with tempfile.TemporaryDirectory() as tmp, Engine(busy=True) as url:
            rec = run(url, tmp, "--tier", "full", "--max-conc", "2")[1]
        cc = rec["canary_concurrent"]
        self.assertGreater(cc["refused"], 0); self.assertNotIn("echo canary failed under concurrency", rec["void"] or [])
        self.assertTrue(all(i["pass"] for i in cc["items"] if not i.get("refused")))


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
            if os.path.basename(p) in ("tier.json", "horizon.json", "quants.json"): continue   # recipes and summaries, not receipts
            with self.subTest(receipt=os.path.relpath(p, ROOT)): self.assertTrue(quiet(P.verify, p)[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
