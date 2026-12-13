# Plimsoll Bench — a decode/prefill speed standard for LLM serving

Version 0.1, draft, open for testing. Site and browser runner: https://plimsollbench.com/
Questions, broken runs and anything that confused you: open an issue here, or write to hello@netsphere.com.ai.

A Plimsoll line is the mark on a ship's hull that shows how deep it may sit. This one shows how fast a model serves as
its context fills, with the same rules for everyone and a receipt anyone can check.

"142 tokens a second" means little on its own. At what context depth? Counted how? With the answer cached? Was the
output even right? Plimsoll fixes those choices, measures from the client side of any OpenAI-compatible endpoint, and
writes down everything needed to check the number afterwards.

## What you get from one run

- **A label** to paste:
  `Plimsoll 0.1 · decode 132 @0 / 113 @16.4K · prefill 5.4K @32.6K · agent turn 9.3 s · RTX 5070 · llama.cpp b10794 · gemma-4-E4B-it-Q4_0 · canary 16/16 · #7043f0`
- **A card** (1080×1350 PNG) to post.
- **A receipt** (JSON, hashed) that anyone can re-check: `plimsoll.py verify receipt.json` recomputes every reading from
  the raw rows and refuses an edited file.

## Run it

In a browser, with nothing to install: open https://plimsollbench.com/run/ and point it at a server on your own machine.
The page talks only to the address you type; nothing is uploaded.

From a terminal (Python 3.9 or newer, standard library only, one file):

```
python plimsoll.py doctor --url http://127.0.0.1:8080      # which rules this engine lets Plimsoll enforce
python plimsoll.py run --url http://127.0.0.1:8080 --extra '{"temperature":1.0,"top_p":0.95,"top_k":20}'
python plimsoll.py run --url http://127.0.0.1:8080 --tier full          # + concurrency curve, energy, hardware read
python plimsoll.py verify plimsoll-<date>.json
python plimsoll.py card plimsoll-<date>.json                              # re-render the card
```

Run it on the machine the server runs on. It then reads the hardware itself: which GPUs the server process is on, their
clocks and power, the server's real command line, and the weights file's own header. Useful flags when it cannot:
`--weights PATH`, `--bandwidth-gbs N`, `--speculative`, `--gpus 0,1`, `--hw "text"`.

A receipt is made to be posted, so network addresses and home-folder user names are masked in it by default
(`--no-mask` keeps them).

## The rules, in one breath

Depth is **tokens in the context, read back from the server**, never a nominal figure. Prefill is cold, proven
uncached on every rep. Decode is timed over the decode phase only, in four content classes (speculative decoding
speed depends on the text), drawn fresh for every run from a public pool by a seed nobody knows beforehand. Five reps,
median, interquartile range, cells in shuffled order. **Every run carries a correctness canary**: a server that answers
wrong, loops, or corrupts under batching gets a receipt stamped **VOID**, and the card says so. **Cheating is VOID
too**: identical outputs for different prompts (replay), and decode faster than the memory can be read (bandwidth ÷
active weight bytes, from the weights' own headers) with no drafter or declared speculation to explain it. Declared
speculation above that ceiling stays valid but is printed on the card and the label. Full definitions:
[SPEC.md](SPEC.md).

## What it has been run on

Receipts for every row are in [results/](results/), each made by the CLI in this repository on the machine named, and
re-verified by CI on every change.

| GPU | engine | model (weights) | tier | decode tok/s @0 | decode, deepest | prefill tok/s, deepest | first token | of memory ceiling | canary | receipt |
|---|---|---|---|---|---|---|---|---|---|---|
| 2× RTX PRO 6000 Blackwell Workstation Edition | llama.cpp b12627-225a5345b | qwen3.8-27b-q5km (Q5_K) | full | 69 | 58 @65.4K | 6.1K @65.4K | 115 ms | 0.36× | 16/16 | [#6549cc](results/pro6000x2-llamacpp-qwen38-27b-q5km-layersplit.json) |
| GB10 | vllm 0.1.dev21830+g8244d1c44.d20261102 | qwen3.8-flash-next (mixed precision) | full | 35 | 35 @65.7K | 2.3K @131.2K | 312 ms | 0.92× | 16/16 | [#af2013](results/spark-gb10-vllm-qwen38-flash-next.json) |
| H200 NVL | sglang 0.0.0.dev0+qwen38.27b.g561c8f3 | qwen3.8-27b (BF16, FP8 at load) | full | 191 | 167 @65.5K | 4.9K @131.2K | 25 ms | 1.34× | 16/16 | [#f50f06](results/h200-sglang-qwen38-27b-fp8-dflash.json) |
| RTX 3090 | llama.cpp b10133-ff067f76d | qwen3.8-27b (Q4_K) | full | 41 | 35 @32.6K | 1.1K @32.6K | 343 ms | 0.72× | 16/16 | [#1b77a5](results/rtx3090-llamacpp-qwen38-27b-q4km.json) |
| RTX 5070 | llama.cpp b10794-f9f09f02c | gemma-4-E4B-it-Q4_0.gguf (Q4_0) | full | 125 | 99 @32.6K | 5.2K @32.6K | 82 ms | 0.57× | 16/16 | [#cadb1d](results/rtx5070-llamacpp-gemma4-e4b-q4_0-windows.json) |
| RTX 5080 | llama.cpp b1-c7fc509 | gemma-4-12b (Q4_0) | full | 96 | 85 @32.6K | 4.3K @32.6K | 89 ms | 0.69× | 16/16 | [#8850e1](results/rtx5080-llamacpp-gemma4-12b-q4_0.json) |
| RTX 5090 | ingine | inkling-2-mini (NVFP4) | full | 412 | 342 @65.6K | 9.1K @131.1K | 35 ms | 1.01× | 16/16 | [#dffa09](results/rtx5090-ingine-inkling2-mini-nvfp4.json) |
| RTX PRO 4500 Blackwell Server Edition | llama.cpp b0-unknown | qwen38 (Q5_K) | full | 35 | 29 @65.4K | 1.1K @65.4K | 328 ms | 0.82× | 16/16 | [#fb52bd](results/pro4500-llamacpp-qwen38-27b-q5km.json) |
| RTX PRO 6000 Blackwell Workstation Edition | sglang 0.0.0.dev1+inkling2 | inkling2-mini (NVFP4) | full | 209 | 180 @65.6K | 13.6K @131.1K | 44 ms | 0.58× | 16/16 | [#a45418](results/pro6000-sglang-inkling2-mini-nvfp4.json) |

Repeat runs, the browser runner's receipts, run-to-run spread and the three cases where the first rules voided a healthy
server are in [results/README.md](results/README.md).

Not yet run by anyone we know of: a real AMD Radeon card (the AMD reader is written from the kernel's documentation and
is tested here only against a copy of the driver's file layout), Apple Silicon, Intel Arc, Ollama, LM Studio, and Safari
for the browser runner. A receipt from any of these, working or broken, is the most useful thing you can send.

## Send a receipt

Open a pull request that adds your receipt to `results/` (any file name ending in `.json`), or attach it to an issue.
CI runs `plimsoll.py verify` on it: the hash, every reading recomputed from the raw rows, the speed ceiling re-graded.
A receipt is self-reported until someone else reproduces it; the file carries the command to do that.

## Tests

```
python -m unittest discover -s tests -v
```

No GPU, no model, no network: about half a minute. A whole run goes against `tests/stand_in_engine.py`; the verifier
is shown an edited receipt and a forged one; a replaying server, a wrong-answering server and a server that serves
"cold" prefill from cache are each shown to end in VOID; the weight-header readers are checked on files built in the
test; the speed ceiling's grades are checked one by one.

## Files

| file | what |
|---|---|
| `SPEC.md` | the standard, v0.1 draft |
| `plimsoll.py` | the reference CLI: `run`, `verify`, `card`, `doctor`, `workload` |
| `card/card.js` | the card renderer, shared by the CLI and the browser runner |
| `web/index.html`, `web/worker.js` | the browser runner (quick tier) and its measuring worker |
| `web/workload.json` | the public prompt and canary pool, exported by `plimsoll.py workload` |
| `tests/` | the tests, the stand-in engine, and `mock_engine.py`, a proxy that makes a real engine look odd or dishonest |
| `results/` | receipts |

The card's PNG needs Chrome, Edge or Chromium on the machine (or `PLIMSOLL_BROWSER=/path/to/browser`); without one the
card is still written as an HTML file. Hardware and energy readings come from `nvidia-smi` on NVIDIA and from the
`amdgpu` driver's own files on AMD under Linux. AMD under Windows gives the card's name and memory size only: enough
for the speed ceiling, no energy reading. The browser runner cannot read hardware, sample power, or run more than about
six streams at once, so those stay CLI-only.

## Licence

MIT. The standard itself (SPEC.md) may be implemented by anyone.
