# Plimsoll v0.1 — a decode/prefill speed standard for LLM serving

Status: DRAFT, 2026-12-10, open for testing. Terms follow the IETF LLM-benchmarking drafts where they fit
(draft-gaikwad-llm-benchmarking-terminology); this spec covers what those leave open for single-box serving.

**Design rule: the tool enforces the standard.** A run that breaks a rule is not reported with a caveat; its
receipt is stamped `VOID` with the reason, and the card says so.

## 1. What is measured

Every number is **client-side**: measured from the client against an OpenAI-compatible
`/v1/chat/completions` streaming endpoint. That is what a user of the endpoint experiences. When the engine reports
its own figures (llama.cpp `timings`), they ride beside the client number and are never substituted for it.

| Term | Definition |
|---|---|
| **Depth** | Tokens in the context when the measurement is taken: the request's `usage.prompt_tokens` (chat template included), read back from the server. Never a nominal or word-count figure. |
| **TTFT** | Request sent → first streamed delta carrying `content` **or** `reasoning_content`. |
| **Prefill rate** | `prompt_tokens / TTFT`, on a cold (uncached) prompt. |
| **Decode rate** | `(completion_tokens − 1) / (t_last_delta − t_first_delta)`. Decode phase only; TTFT is excluded. |
| **Event gap** | Time between consecutive streamed deltas; reported as p50/p99 with `tokens_per_event` (speculative engines emit bursts). |
| **Cached prefill** | TTFT of a request whose first P tokens repeat the previous request (a warm prefix) plus N new tokens. Reported as its own cell, never mixed with cold prefill. |
| **Aggregate rate** | Concurrency c: total completion tokens / (first delta of any stream → last delta of any stream). |
| **Per-user rate** | Concurrency c: median of the streams' decode rates. |

## 2. Workload (frozen; hashed into every receipt)

- **Context filler**: deterministic word salad from a fixed 32-word vocabulary, seeded per cell and rep. Content does
  not move non-speculative prefill or decode; it is chosen so no prefix cache can serve it.
- **Every request opens with a unique nonce line.** The server's cached-token count (`timings.cache_n` or
  `usage.prompt_tokens_details.cached_tokens`) is read back on every rep; a cold-prefill rep with more than 64
  cached tokens is **void**.
- **Depth targeting**: two probe requests per run (an empty context and a 3,000-word one) measure tokens-per-word
  for *this* tokenizer and chat template; no engine-specific `/tokenize` is needed. Every rep's depth is read back
  from `usage.prompt_tokens`; a rep outside ±3 % of its target is flagged `depth-miss` and not used. The receipt
  reports the measured depth, not the target.
- **Decode prompts are drawn per run.** Each is generated from a public pool (4 content classes — `prose`, `code`,
  `json`, `multilingual` — × 64 topics × 16 aspects × 8 languages, plus a 4-digit number and two vocabulary words
  the reply must use: 9.1 billion distinct prompts per class, 73 billion for `multilingual`) by a 64-bit seed taken from the OS at run start. The
  seed and each row's prompt id (`pid`) are in the receipt, so every prompt can be rebuilt, but none can be known
  before the run. Speculative decoding speed depends on the text being generated; a decode number without its
  class is incomplete.
- **The canary is drawn the same way**: 8 random echo strings, 4 random arithmetic items, 4 facts from a pool of 24.
  The echo strings are built from ordinary words, numbers and made-up words, never from something that looks like a
  password or a key: a model that refuses to repeat a "secret" would void a healthy server (seen once, on generators
  version gen-2; fixed in gen-3).
- The pool and generators are hashed into the receipt (`workload_sha`, `gen_version`). A changed pool is a new spec
  version.

## 3. Cells

**Quick tier** (target ≤ 10 minutes; runnable from a browser):

| Cell | Grid |
|---|---|
| TTFT, short prompt | ~128 tokens |
| Cold prefill | depths 1K, 4K, 16K, 32K, 64K, 128K (cut at the server's context limit) |
| Decode, prose | depths 0, 16K, 32K, 64K (cut at the limit); 512 generated tokens |
| Decode, other classes | code, json, multilingual at depth 0 |
| Cached prefill | 2,048 new tokens on a warm 16K prefix |

**Full tier** (CLI only) adds:
- **Concurrency curve**: c = 1, 2, 4, 8, 16, 32, 64 (stops early when aggregate falls or TTFT p50 exceeds 30 s);
  distinct `prose` prompts on a 1K context, 256 tokens each. Reports aggregate, per-user, TTFT p50/p99, and
  how many streams actually overlapped (a stream that never overlapped the others = the client or a queue
  serialised it; the cell is flagged).
- **Hardware state read from the machine** (only when the server runs on the machine the bench runs on: a loopback
  address, or one of the machine's own addresses): GPU name, driver, max and observed clocks, power cap, PCIe link,
  temperature, whether the GPU drives a display; the serving process's argv; a weights fingerprint (size + sha256 of
  the first 64 MiB; `--full-hash` for the whole file). On NVIDIA the GPUs read are the ones the server process holds
  memory on, not every GPU in the box (`--gpus` overrides); the receipt says which rule picked them
  (`gpus_selected_by`). A server in a container is found through the container runtime, and its weights path is
  followed through the container's own mount table.
- **Energy**: GPU power sampled during each decode cell → **tokens per joule**.
- **Soak** (optional, `--soak SECONDS`): continuous decode; reports first-30 s vs last-30 s rate with clocks and
  temperature (burst vs sustained).

## 4. Statistics

- 1 warmup request, discarded.
- **5 reps per cell**; the reading is the **median**, with the IQR beside it.
- **Reps run rep-major in shuffled cell order** (rep 1 of every cell, then rep 2 ...), so slow drift (thermals,
  background load) spreads over all cells instead of landing on one.
- A cell whose IQR exceeds 10 % of its median is re-run once; if it still does, it is reported and flagged `noisy`.
- A decode rep that generates fewer than 75 % of the requested tokens is `short` and is not used.

## 5. Correctness (mandatory)

A speed number from a body producing wrong tokens is not a speed number.

1. **Canary**: 16 questions drawn per run (§2), run with the run's own sampling settings: 8 exact-echo items (a
   kernel that corrupts tokens fails these first), 4 arithmetic, 4 one-word facts. **Pass = every echo item and at
   least 14 of 16.**
2. **Degeneration check on every decode output**: `zlib` compression ratio of the generated text (content +
   reasoning). Ratio < 0.15 on ≥ 400 characters = a loop or garbage → rep flagged `degenerate`.
3. Full tier: the 8 echo items are also sent **all at once**, after the concurrency curve (some engines corrupt only
   under batching). A request the server turns away with an HTTP error (a single-stream engine answering
   "busy") is counted apart as *refused*: only an answer that comes back wrong fails. If every concurrent request is
   refused, the check is listed as weakened, not passed.

A cell with a degenerate rep is run again once, in full, and its rows carry a note saying so (a small model at
temperature 1 loops now and then: 1 run in 5 on a 4B model at 32K depth in the lab). Canary fail, or a degenerate
rep in the re-run → the receipt is `VOID`.

## 5b. Conformance — the doctor runs first

Any OpenAI-compatible engine can be measured, including custom ones. Before any measurement, `plimsoll.py doctor`
probes the endpoint and grades every rule this engine lets Plimsoll enforce. The grades go into the receipt
(`conformance`); every rule graded *weakened* is listed on the card as "not verifiable: ...".

| Probe | ok | weakened (run goes ahead, disclosed) | blocked (no receipt) |
|---|---|---|---|
| streamed deltas | ≥ 2 deltas | — | not streaming per token |
| usage in the stream | `prompt_tokens` + `completion_tokens` | — | absent: depth cannot be read back |
| cached-token count | reported | absent: prefill is cold by construction (unique first line) but not proven per rep | — |
| prefix reuse | a repeat is served from cache | absent: the agent-turn figure is left blank | — |
| context limit | read from the server | assumed 32,768 unless `--max-depth` | — |
| engine identity | engine + build reported | not reported | — |
| tokens per event, reasoning field, stream overlap | (information, recorded) | | |

## 5c. Gaming

The pool is public; the draw is not. The rules that keep a tuned or cheating engine from producing a valid receipt:

- **Per-run draw** (§2): outputs cannot be precomputed, memorised or cached ahead of the run, and a drafter tuned to
  the pool gains only what a good general drafter gains on varied text.
- **Replay**: every decode prompt is different, so two identical long outputs can only come from replayed or cached
  generation. Any two decode outputs with the same sha256 → `VOID`.
- **Bandwidth roofline** (CLI, loopback): a decode step must read every active weight at least once, so a
  single-step engine cannot exceed `peak memory bandwidth ÷ active weight bytes`. Active bytes are read from the
  weights' own headers (GGUF, or safetensors + `config.json`): every always-on tensor, routed experts scaled by
  used/total, embedding lookups and drafter/MTP/vision tensors skipped — a lower bound on bytes, so the ceiling is
  an upper bound on speed. Where the server's own command line says it converts the weights while loading
  (`--quantization fp8`: one byte a weight; `--dtype bfloat16`: two), float tensors are counted at the loaded size
  and the receipt keeps both figures (`active_bytes`, `active_bytes_on_disk`, `loaded_as`); the count is only ever
  lowered this way, never raised. Bandwidth is the maker's stated figure for each GPU read from the machine (summed across GPUs: the right
  bound when the cards work in parallel, a loose one when layers are split across cards and only one works at a time),
  matched on the exact name the driver reports (a substring match would put a 4070 Ti SUPER on the 4070 Ti's figure), or
  `--bandwidth-gbs`. NVIDIA: the figure on nvidia.com, by the `nvidia-smi` name. AMD: the "Memory Bandwidth" or "Peak
  Memory Bandwidth" field of the card's page on amd.com (never "Effective Memory Bandwidth", which is a cache figure),
  by the name in libdrm's `amdgpu.ids` on Linux or the adapter name on Windows. A card with no published figure
  (4060 Ti, 3080 12 GB, mobile Radeons) leaves the ceiling unchecked. Each decode cell is graded: **ok** (≤ 1× the ceiling); **speculative** (above it, with a
  drafter in the server argv, bursts in the stream, or `--speculative` declared); **above-roofline** (up to 1.25×
  with nothing to explain it: inside the margin allowed for the spec table, flagged on the card); **VOID** (above
  1.25× with nothing to explain it, or above 16× whatever is declared: no drafter on varied text accepts 16 tokens
  per weight read). The card draws the
  ceiling on the decode chart. Where the weights cannot be read (remote endpoint, browser) the roofline is listed
  as *not verifiable*.
- **Speculation is allowed and disclosed**, never hidden: tokens per streamed event is on every decode cell and the
  card shows it beside each content class.
- **Correctness**: the canary and the degeneration check catch an engine whose draft tokens are accepted without
  real verification once its output goes wrong.

## 6. Conditions that void a receipt

Canary fail · a degenerate rep (after its one re-run) · a cold-prefill rep served from cache (after its one re-run) · identical outputs for
different prompts · a decode cell above 16× the bandwidth roofline · the web runner's measuring worker stalled in more than 10% of
requests (or in every rep of a cell) · the request settings changed mid-run. A
*blocked* doctor result produces no receipt at all. VOID receipts are kept and published as VOID;
they are evidence.

## 7. Derived task times (marked "derived" everywhere they appear)

Computed from the measured cells by log-depth interpolation; never extrapolated past a measured depth.

| Task | Definition |
|---|---|
| **Chat reply** | TTFT at 1K + 300 tokens at the decode rate at depth 0 |
| **Agent turn** | cached prefill (2K new on the warm prefix) + 1,000 tokens at the decode rate at 16K |
| **Document answer** | cold TTFT at 32K + 200 tokens at the decode rate at 32K (needs a ≥ 32K cell) |

## 8. Disclosure (the receipt)

The receipt is a JSON file, hashed (`receipt_sha` = sha256 of the canonical JSON without that field). It carries:
spec version, the client that made it (`cli` with a hash of the `plimsoll.py` file used, or `web`), tier, start/end
time, endpoint class (`loopback`, `own-address`, or `remote` with measured RTT), engine and build as reported by the
server, model id, every request field the client sent (sampling, thinking/effort settings), the
workload sha, every rep row, the cell readings, the canary, the derived tasks, the hardware block (read or
self-declared, and marked which), and a **reproduce command**.

**Request settings.** Only sampling and thinking settings may be added to the bench's requests. The keys the bench
sets itself (`model`, `messages`, `prompt`, `max_tokens`, `max_completion_tokens`, `n_predict`, `stream`,
`stream_options`, `n`, `seed`, `stop`, `best_of`, `echo`) are refused before a run starts: merged in, they would cut
decode short, stop per-token timing or replace the run's own seeds. The web runner offers presets ("Standard" =
temperature 1.0, top_p 0.95, top_k 20, the recommended one; "Server defaults" = send nothing) and records the
preset (`request_preset`) and the thinking choice (`thinking`) beside `request_extra`.

**Visuals.** The web runner usually shares the GPU it measures. Its animation is drawn on software canvases at
10 frames a second, with no CSS animation; the receipt records `visuals: on|off`. (A 30 fps GPU-drawn version cost
12% decode at depth 0 in an interleaved A/B on an RTX 5070 that drives the display; the software version measured
1.000x, 95% interval 0.94-1.06, over 20 pairs on the same machine.)

**Timing in the web runner.** The request, the stream and the clock run in a dedicated worker, not on the page's
main thread, which browsers slow when a tab is hidden. The worker runs a 50 ms heartbeat; a request during which it
fell more than 100 ms behind is flagged `stalled` and excluded like any flagged rep. The tab may be hidden or the
window minimised: the receipt records `timing.page_hidden_s` and the page's own timer lag as facts, not void reasons.
(Checked 2026-12-11 on an RTX 5070 that drives the display, llama.cpp, quick tier, interleaved, 3 rounds per arm:
Chrome 159 and Firefox 162, tab in front vs another tab in front vs window minimised. Hidden pages' own timers fell
up to 59.8 s behind in Chrome and 0.8 s in Firefox; the worker's never more than 16 ms. Hidden/front, median over
decode and prefill cells: Chrome 1.06 and 1.05, Firefox 1.05 and 1.05; decode alone within noise. The visible
window, not the animation, slows short prompts on a GPU that also drives the screen: prefill at 1K read about 25%
lower in front, animation on or off (on/off 0.98 over 3 pairs). Safari is untested.)

**The label** (one line, for posts):
`Plimsoll 0.1 · decode 132 @0 / 111 @16K · prefill 5.9K @32K · agent turn 9.2 s · RTX 5070 · llama.cpp b10794 · gemma-4-E4B Q4_0 · canary 16/16 · #a1b2c3`

## 9. Results

Receipts are submitted by pull request to the `results/` folder of the public repository
(https://github.com/killy-netsphere/plimsoll-bench). CI runs `plimsoll.py verify` on every receipt there: it checks
the hash, recomputes every reading from the rep rows and re-grades the bandwidth ceiling. Review is the trust layer: a receipt
is self-reported until someone reproduces it with the embedded command.

## 10. Out of scope for v0.1

Multi-node serving; quality scoring beyond the canary; cost per token; non-OpenAI-compatible APIs.
