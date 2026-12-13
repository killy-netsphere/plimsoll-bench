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

The first reference receipts are being added.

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
