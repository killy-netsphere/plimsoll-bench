# Plimsoll Bench — a decode/prefill speed standard for LLM serving

Version 0.2.3. Its rules are version 0.2, a draft, open for testing. Site and browser runner: https://plimsollbench.com/
Questions, broken runs and anything that confused you: open an issue here, or write to hello@netsphere.com.ai.

A Plimsoll line is the mark on a ship's hull that shows how deep it may sit. This one shows how fast a model serves as
its context fills, with the same rules for everyone and a receipt anyone can check.

Plimsoll is a way to measure and a receipt format. It is not a leaderboard: it does not collect, host or rank results.
Post your label and card wherever you already share numbers, with the receipt beside them.

"142 tokens a second" means little on its own. At what context depth? Counted how? With the answer cached? Was the
output even right? Plimsoll fixes those choices, measures from the client side of any OpenAI-compatible endpoint, and
writes down everything needed to check the number afterwards.

## What you get from one run

- **A label** to paste:
  `Plimsoll 0.2 · decode 72 @0 / 61 @65.2K · prefill 2.7K @32.6K · agent turn 15.9 s · RTX 5070 · llama.cpp b12977-1579b0254 · gemma-4-12b-it-qat-q4_0.gguf · canary 16/16 · #c0a420`
- **A card** (a PNG, 2160×2700) to post.
- **A receipt** (JSON, hashed) that anyone can re-check: `plimsoll.py verify receipt.json` checks the file against its
  own hash, works out the reading of every cell again from the raw rows, and the figures for several users from the times
  of every stream, looks again for the faults that no later try makes good, grades the speeds against the memory ceiling again and writes the label again, so a number changed by hand is caught, in the file or in the label. (The hash has no
  key: it cannot show that the run took place, or stop a careful forgery. Only repeating the run does, and the receipt
  carries the command. A browser version of the same check is at https://plimsollbench.com/verify/.)

## Run it

In a browser, with nothing to install: open https://plimsollbench.com/run/ and point it at a server on your own machine,
for one user or for up to 32 at once. The page talks only to your server; nothing is uploaded. Chrome and Edge also
reach a server elsewhere in your network from there, with up to 8 users at once.

From a terminal (Python 3.9 or newer, standard library only, one file):

```
python plimsoll.py doctor --url http://127.0.0.1:8080      # which rules this engine lets Plimsoll enforce
python plimsoll.py run --url http://127.0.0.1:8080
python plimsoll.py run --url http://127.0.0.1:8080 --tier full          # + up to 64 users at once, three rounds each
python plimsoll.py verify plimsoll-<date>.json
python plimsoll.py card plimsoll-<date>.json                              # re-render the card
```

Run it on the machine the server runs on. In both tiers it then reads the hardware itself: which GPUs the server process
is on, their clocks and power, the server's real command line, and the weights file's own header. Useful flags when it
cannot: `--weights PATH`, `--bandwidth-gbs N`, `--speculative`, `--gpus 0,1`, `--hw "text"`.

Every request goes out with temperature 1.0, top_p 0.95 and top_k 20. `--extra temperature=0.7 top_p=0.9` sends your own
sampling settings instead, `--preset server` leaves them to the server. The label and the card name whatever is not
standard: other sampling settings, fewer rounds, shorter answers. Settings that would change what is measured, such as
`ignore_eos` or `cache_salt`, are refused.

A receipt is made to be posted. So addresses and names of a private network, and the user name in the path of a home
folder, are masked in it (`--no-mask` keeps them), and keys and tokens always are. Only what can be recognized as such is
masked: a folder or a model you named after yourself stays. Read the start command in a receipt before you post it.

## The rules, in one breath

Depth is **tokens in the context, read back from the server**, never a nominal figure. Prefill is cold: every
prompt is new, and where the server reports how much it reused, each rep is proven uncached (where it does not, the card
says so). A throwaway request goes first, so that the server's housekeeping after the last one is not
timed as reading. Decode is timed over the decode phase only, in four content classes (speculative decoding speed
depends on the text), drawn fresh for every run from a public pool by a seed nobody knows beforehand. Five reps,
median, interquartile range, cells in shuffled order. **Every run carries a correctness canary**: a server that answers
wrong or runs in circles gets a receipt stamped **VOID**, and the card says so. With several users the strings are sent once
more, all at the same moment (six at a time where a browser has one address for the server). **Engine-side shortcuts are VOID too**: identical outputs for different prompts (replay), a cold prompt
that the server knew already, also when the cell was measured again and came out clean, and
decode more than 1.25 times as fast as the memory can be read (bandwidth ÷ active weight bytes, from the weights' own
headers) with no drafter or declared speculation to explain it. The program knows the bandwidth of 31 NVIDIA and 42 AMD
names; for any other card give it with `--bandwidth-gbs`. Speed above the ceiling that has an explanation stays valid and
is printed on the card and the label. Full definitions: [SPEC.md](SPEC.md).

## What it has been run on

One model file on eight cards: Gemma 4 12B (Q4_0, 7.0 GB) with llama.cpp b12977, thinking off, measured from 21 to 23
December 2026. Each number is the middle one of three full runs.

| GPU | decode tok/s, empty context | at 16K | at 32K | prefill tok/s at 32K | first token |
|---|---|---|---|---|---|
| RTX 5070 | 72 | 67 | 65 | 2.7K | 59 ms |
| RTX 5080 | 103 | 95 | 92 | 4.6K | 38 ms |
| RTX 3090 | 89 | 83 | 80 | 2.7K | 51 ms |
| RTX 5090 | 161 | 150 | 145 | 7.7K | 31 ms |
| RTX PRO 4500 Blackwell | 87 | 80 | 78 | 3.3K | 48 ms |
| RTX PRO 6000 Blackwell | 158 | 148 | 145 | 8.6K | 26 ms |
| DGX Spark | 31 | 29 | 28 | 1.8K | 93 ms |
| H200 NVL | 163 | 156 | 153 | 5.0K | 34 ms |

The RTX 5070 was also drawing a Windows desktop; the other machines run Linux. The H200 used the CUDA 12.8 variant of
the same build. The RTX PRO 6000 was timed while the cards beside it ran tests of their own.

The receipts behind these rows, and those of 14 more model files, are on the site: https://plimsollbench.com/baseline/.
[results/](results/) here holds the lab's receipts of version 0.1. Their decode speeds compare with version 0.2, their
prefill speeds do not; the [changelog](https://plimsollbench.com/changelog/) says why.

Not yet run by anyone we know of: a real AMD Radeon card (the AMD reader is written from the kernel's documentation and
is tested here only against a copy of the driver's file layout), a model on Apple Silicon (the tests pass on a Mac with an
M4 Max, but nothing has been timed there), Intel Arc, Ollama and LM Studio. A receipt from any of these, working or broken,
is the most useful thing you can send.

Safari does not let the Runner on the site reach a server on the same computer (WebKit bug 171934). Use Chrome, Edge or
Firefox, or the copy of the Runner that comes with this repository (`python -m http.server` in this folder,
then http://127.0.0.1:8000/web/): release 0.2.1 of it worked in Safari, and with it Firefox too reaches a server elsewhere in
your network.

A browser opens no more than six connections to one address. So the Runner calls a server on the same computer under six
names, such as `plimsoll-1.localhost`, which all are that computer; a server elsewhere gets up to 8 users from it, or up to 32
over https with HTTP/2. For more, make it a server of this computer (`ssh -N -L 8080:127.0.0.1:8080 you@host`, then
http://127.0.0.1:8080), or use the program. llama.cpp answers other computers only when it was started with
`--host 0.0.0.0`; the ssh line does without that. So far the Runner's several users, and servers at another address, have been
tested against stand-in servers on one PC only, not with a model and not between two machines.

## Where receipts go

Wherever you already post numbers. `results/` is not a submission queue: it holds the lab's reference receipts of
version 0.1 and the ones the tool is tested against, and CI runs `plimsoll.py verify` on each (the hash, every reading
recomputed from the raw rows, the speed ceiling graded again).

While 0.x is a draft, a receipt that shows a problem is welcome: attach it to an issue. A VOID on an engine you trust is
the most useful kind. A receipt is self-reported until someone else reproduces it; the file carries the command to do that.

## Tests

```
python -m unittest discover -s tests -v
```

No GPU, no model, no network: five to ten minutes, depending on the computer. A whole run goes against `tests/stand_in_engine.py`; the verifier is
shown an edited receipt, a forged one, one with another label and one with another total for several users; a replaying server, a wrong-answering server, a server that serves "cold"
prefill from cache, one that holds its output back, one whose text arrives in large pieces, one that misreports its token
counts and one that answers with another model than the reference's are each shown to end in VOID; a model that only rewrites the canary's strings a little is shown not to; the weight-header readers are checked on
files built in the test; the speed ceiling's grades are checked one by one.

## Files

| file | what |
|---|---|
| `SPEC.md` | the standard, v0.2 draft |
| `plimsoll.py` | the reference CLI: `run`, `verify`, `card`, `doctor`, `table`, `workload`, `fidelity` |
| `card/card.js` | the card renderer, shared by the CLI and the browser runner |
| `web/index.html`, `web/worker.js` | the browser runner (quick tier) and its measuring worker |
| `web/workload.json` | the public prompt and canary pool, exported by `plimsoll.py workload` |
| `fidelity/` | text and cut points for `plimsoll.py fidelity`, a prototype: does a server pick the same next token as the original weights? |
| `tests/` | the tests, the stand-in engine, and `mock_engine.py`, a proxy that makes a real engine look odd or dishonest |
| `results/` | receipts of version 0.1 |

The card's PNG needs Chrome, Edge or Chromium on the machine (or `PLIMSOLL_BROWSER=/path/to/browser`); without one the
card is still written as an HTML file. Hardware and energy readings come from `nvidia-smi` on NVIDIA and from the
`amdgpu` driver's own files on AMD under Linux. AMD under Windows gives the card's name and memory size only: enough
for the speed ceiling, no energy reading. The browser runner cannot read hardware or sample power, so those stay CLI-only.

## License

MIT. The standard itself (SPEC.md) may be implemented by anyone.
