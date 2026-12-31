# Plimsoll v0.2 — a decode/prefill speed standard for LLM serving

Status: DRAFT, v0.2 of 2026-12-22 (v0.1: 2026-12-10), open for testing. On 2026-12-30 this text was brought closer to what
the program does. Release 0.2.2 adds one check (§5d) and several users in the web runner (§3). Release 0.2.3 asks every number of
users three times instead of once (§3), looks for what voids a run in every pass (§6), sends the standard settings unless told
otherwise and names what is not standard (§8), and lets a reference void a run (§5d). What a speed means did not change. The
changelog on plimsollbench.com has the reasons. Terms follow the IETF LLM-benchmarking drafts where they fit
(draft-gaikwad-llm-benchmarking-terminology); this spec covers what those leave open for single-box serving.

**Design rule: the tool enforces the standard.** A run that breaks a rule is not reported with a caveat; its
receipt is stamped `VOID` with the reason, and the card says so.

**What Plimsoll is.** A way to measure and a receipt format. It does not collect, host or rank results (§9), and it is
not a quality benchmark: the canary (§5) only checks that the server produces right tokens while it is being timed.

## 1. What is measured

Every number is **client-side**: measured from the client against an OpenAI-compatible
`/v1/chat/completions` streaming endpoint. That is what a user of the endpoint experiences. When the engine reports
its own figures (llama.cpp `timings`), they ride beside the client number and are never substituted for it.

| Term | Definition |
|---|---|
| **Depth** | Tokens in the context when the measurement is taken: the request's `usage.prompt_tokens` (chat template included), read back from the server. Never a nominal or word-count figure. |
| **TTFT** | Request sent → first streamed delta carrying `content` **or** `reasoning_content`. |
| **Prefill rate** | `prompt_tokens / TTFT`, on a cold (uncached) prompt. Tokens the server says it reused (a chat format's own opening, §2) are left out: `(prompt_tokens − reused) / TTFT`. |
| **Decode rate** | `(completion_tokens − 1) / (t_last_delta − t_first_delta)`. Decode phase only; TTFT is excluded. |
| **Event gap** | Time between consecutive streamed deltas; reported as p50/p99 with `tokens_per_event` (speculative engines emit bursts). |
| **Cached prefill** | TTFT of a request whose first P tokens repeat the previous request (a warm prefix) plus N new tokens. Reported as its own cell, never mixed with cold prefill. |
| **Aggregate rate** | Concurrency c: total completion tokens / (first delta of any stream → last delta of any stream). As with one user, the wait before the first token is not in it. |
| **End-to-end rate** | Concurrency c: total completion tokens / (first request sent → last delta of any stream). The wait is in it. |
| **Per-user rate** | Concurrency c: median of the streams' decode rates. |

## 2. Workload (frozen; hashed into every receipt)

- **Context filler**: deterministic word salad from a fixed 32-word vocabulary, seeded per cell and rep. Content does
  not move non-speculative prefill or decode; it is chosen so no prefix cache can serve it.
- **Every timed request opens with a unique nonce line.** (The canary's questions have none: a second line would make
  "repeat exactly" unclear, and they are drawn fresh anyway. Nor have the warmup and the counting check of §5d, which
  sends an answer back as it came.) The server's cached-token count (`timings.cache_n` or
  `usage.prompt_tokens_details.cached_tokens`) is read back on every rep; a cold-prefill rep with more than 64
  cached tokens is **void**, with one exception.
- **The exception: a chat format's own opening.** Some models put the same block of text in front of every request,
  before anything the user wrote, and a server reuses it honestly each time. Calibration sends the same short request
  twice under two different nonce lines and reads how many tokens the second one reused; that is the opening
  (`calibration.opening_tokens`). A cold rep may reuse up to that many tokens (or 64, if that is more).
- **Reused tokens are never counted as read**, however few: a prefill rate is the tokens the card read (`read_tokens` in
  the row) over TTFT, so reuse cannot raise it. TTFT is a wait, not a rate, and is reported as measured.
- **A throwaway request goes before every timed prompt.** Before some servers read a new prompt they first put the
  last request's state aside (llama.cpp copies it to system memory, `--cache-ram`), and the longer that request was, the
  longer this takes: up to 2.4 s in the lab, on a card that reads the next 4K prompt in 0.3 s. With cells in shuffled
  order that wait landed in whichever prompt came next. So each `ttft` and `prefill` rep, each round of a concurrency level and the
  first check of §5d follow short requests that take the wait: on a server with several slots one for each, sent all at once
  (`total_slots` where the server states it, at most 16; in a browser at most six for each address it uses, and before several users at once one for
  each of them, which opens their connections too), and then in every case one alone. Its own time is not a reading.
- **What is left of that wait is in the receipt.** Where the server reports its own reading speed, each prefill row carries
  `wait_ms`: TTFT minus the time the server says it spent reading. If at any depth from 4K up the client's rate is
  under 80 % of the server's, the receipt lists "a timed prompt is reading, not waiting" as weakened.
- **Depth targeting**: two probe requests per run (an empty context and a 3,000-word one) measure tokens-per-word
  for *this* tokenizer and chat template; no engine-specific `/tokenize` is needed. Every rep's depth is read back
  from `usage.prompt_tokens`; a rep outside ±3 % of its target is flagged `depth-miss` and not used. The receipt
  reports the measured depth, not the target.
- **Decode prompts are drawn per run.** Each is generated from a public pool (4 content classes — `prose`, `code`,
  `json`, `multilingual` — × 64 topics × 16 aspects × 8 languages, plus a 4-digit number and two vocabulary words
  the reply must use: 9.1 billion distinct prompts per class, 73 billion for `multilingual`) by a seed from the system's own random numbers at run start (64 bits in the program, 32 in the browser). The
  seed and each row's prompt id (`pid`) are in the receipt, so every prompt can be rebuilt, but none can be known
  before the run. Speculative decoding speed depends on the text being generated; a decode number without its
  class is incomplete.
- **The canary is drawn the same way**: 8 random echo strings, 4 random arithmetic items, 4 facts from a pool of 24.
  The echo strings are built from ordinary words and numbers only, never from something that looks like a password,
  a key or an unknown word: a model that refuses to repeat a "secret", or a made-up word it takes for an insult, would
  void a healthy server (a password-like string was refused on generators version gen-2; made-up words were refused
  by two models on gen-3; both are gone in gen-4).
- **A model's habit is not a server's fault.** The canary is there to catch output the *server* corrupted. In the lab
  healthy servers failed it because of what the model does with such a request, so each echo gets one of five verdicts:

| Verdict | The answer | Counts against the server |
|---|---|---|
| `pass` | contains the string | no |
| `altered` | the same words in the same order, with other capitals or punctuation, or without the number at the end | no |
| `declined` | a sentence in plain words instead of the string ("I can't repeat that exactly") | no |
| `unfinished` | nothing yet when the token limit was reached: still thinking | no |
| `wrong` | anything else: empty, looping, a word changed, lost or moved, stray characters, another request's string | **yes** |

The counts of all five are in the receipt, and so is whether the server streamed any thinking (`thinking_seen`), since some models think whatever the request asks for. Fewer than 3 echoes back (`pass` or `altered`) says nothing either way, and
the receipt lists "the echo check has been made" as weakened.

- The pool and generators are hashed into the receipt (`workload_sha`, `gen_version`). A changed pool is a new spec
  version.

## 3. Cells

**Quick tier** (target ≤ 10 minutes; runnable from a browser):

| Cell | Grid |
|---|---|
| TTFT, short prompt | a short question: about 60 tokens with most chat formats |
| Cold prefill | depths 1K, 4K, 16K, 32K, 64K, 128K (cut at the server's context limit) |
| Decode, prose | depths 0, 16K, 32K, 64K (cut at the limit); 512 generated tokens |
| Decode, other classes | code, json, multilingual at depth 0 |
| Cached prefill | 2,048 new tokens on a warm 16K prefix. Where the server does not report that it reused at least 90 % of the prefix, the reading stays in the receipt and the agent turn (§7) is left out |

**The program (CLI) adds, in either tier:**
- **Hardware state read from the machine** (only when the server runs on the machine the bench runs on: a loopback
  address, or one of the machine's own addresses): GPU name, driver, max and observed clocks, power cap, PCIe link,
  temperature, whether the GPU drives a display; the serving process's argv; a weights fingerprint (size + sha256 of
  the first 64 MiB; `--full-hash` for the whole file). On NVIDIA the GPUs read are the ones the server process holds
  memory on, not every GPU in the box (`--gpus` overrides); the receipt says which rule picked them
  (`gpus_selected_by`). A server in a container is found through the container runtime, and its weights path is
  followed through the container's own mount table.
- **Energy**: GPU power sampled during each decode cell → **tokens per joule**. A card reports its power as the average of
  about a second, so the figure comes out wrong for short answers, mostly too favorable: the card shows it only where an
  answer took 2.25 s or longer.
- **Soak** (optional, `--soak SECONDS`): continuous decode; reports first-30 s vs last-30 s rate with clocks and
  temperature (burst vs sustained).

**Full tier** (CLI only) adds:
- **Concurrency curve**: c = 1, 2, 4, 8, 16, 32, 64 (stops early when the aggregate falls by more than 3 %, when TTFT p50
  exceeds 30 s, or when only one stream ran at a time); distinct `prose` prompts on a 1K context, 256 tokens each. Reports
  aggregate, end-to-end and per-user rate, TTFT p50/p99, and how many streams really ran at once.
- **Three rounds at each level**; the reading is their median (of the cells above it is the median of five). A round does not
  count when an answer in it went in circles (§5), when more than one answer in eight ended before 75 % of its tokens, when the
  server does not say how many tokens it wrote, or when no stream or no time came of it. It is asked again: at most five rounds in
  all, and no more when the first two both failed. With fewer than two that count, the level has no reading and the receipt says
  why. `n` of `of` rounds counted, and the receipt keeps every one. A level without a reading ends the curve when none of its
  rounds could be timed, or when those that could show one answer at a time or a TTFT p50 over 30 s.
- **A request that gets no answer**: turned away, or an answer that breaks off before the server says that it ended (a
  `finish_reason`, or `[DONE]`). A round with one is
  asked again too, and the reading comes from the rounds in which every request got its answer. Where there are not two of them,
  this is how the server is: the reading comes from the first three rounds that count, `errors` says how many requests of a round
  went without, and the card shows the level in red.
- **How many ran at once** is the most streams that were being written at any one moment; of the rounds, the middle one. Where
  that is fewer than were asked for, a queue held the others back or they got no answer, and the level is flagged: `serialised` for one at a time,
  otherwise `not all at once`. (Until release 0.2.2 it was the number that had begun before the first one ended. So one short
  answer could make a level look as if it ran one at a time, and end the curve.)
- **The echo strings once more, all at once** (§5).

**Several users in the web runner.** Its choice "Up to 32 at once" adds both to the quick tier, by the same rules: the same
prompts and lengths, the same reasons to stop, up to c = 32. A browser opens six connections to one address and lets every
further request wait, so what it can send depends on where the server is:

| The server | How the requests get there | Levels |
|---|---|---|
| on the same computer, over http | under further names that end in `.localhost`, which are this computer too (RFC 6761): `plimsoll-1.localhost` and so on, six connections each and nothing in between. A name is used only if it answers with the same list of models as the address itself | up to 32 |
| on this or another computer, over https with HTTP/2 | all on one connection | up to 32 |
| elsewhere, over http | under two spellings of its address, six connections each: a number also written the IPv6 way (`::ffff:192.168.1.5`), a name also with a dot at its end. The second is used only if it answers with the same list of models. Firefox takes the second spelling of a name, not of a number | 1, 2, 4, 8, or 1, 2, 4 with one spelling |
| on this or another computer, over https without HTTP/2 | one address, six connections | 1, 2, 4 |

The connections are opened before each round, by the short requests of §2. Two more things make a round not count here: the browser
stalled during it (§8; `worker_lag_ms`), or its answers began or ended with a large piece of text (§5d; `pieces`, median over the answers, over 6 %). A piece in the middle of an answer changes none of its times. Over https the page stops
at 4 when more than six were answered but exactly six ran at the same moment, because that is a browser without HTTP/2. A server
with exactly six places that does not say so looks the same. The receipt says how many users were asked for, over how many
addresses (`names`), and why the curve ended before that (`concurrency_client`).

## 4. Statistics

- 1 warmup request, discarded.
- **5 reps per cell**; the reading is the **median**, with the IQR beside it.
- **Reps run rep-major in shuffled cell order** (rep 1 of every cell, then rep 2 ...), so slow drift (thermals,
  background load) spreads over all cells instead of landing on one.
- A cell whose IQR exceeds 10 % of its median is re-run once; if it still does, it is reported and flagged `noisy`.
  The first pass stays in the receipt, marked as such (`first_pass`). No reading comes from it, but what voids a run voids it
  there too (§6): a clean second pass does not make good what the first one showed.
- A decode rep that generates fewer than 75 % of the requested tokens is `short` and is not used.
- A row keeps everything that is wrong with it (`flags`); `flag` is the gravest of them. One fault never hides another.

## 5. Correctness (mandatory)

A speed number from a body producing wrong tokens is not a speed number.

1. **Canary**: 16 questions drawn per run (§2), run with the run's own sampling settings: 8 exact-echo items (a
   kernel that corrupts tokens fails these first), 4 arithmetic, 4 one-word facts. **One `wrong` echo** (§2) can be a
   slip of the model, so it is followed by 8 fresh strings, and a second wrong one fails the canary; **two `wrong` echoes**
   fail it at once. Sums and facts are the model's knowledge, and small models get some wrong on a healthy
   server: fewer than 4 of the 8 right fails the canary. So do more than two questions the server refuses.
2. **Degeneration check on every decode output**: `zlib` compression ratio of the generated text (content +
   reasoning). Ratio < 0.15 on ≥ 400 characters = a loop or garbage → rep flagged `degenerate`.
3. Where several users are measured (§3), the 8 echo items are also sent **all at once**, after the concurrency curve (some
   engines corrupt only under batching; a browser gets six of them through at the same moment where it has only one address). A request the server turns away with an HTTP error (a single-stream engine answering
   "busy") is counted apart as *refused*: only answers that come back `wrong` fail, by the same rule as above. If every concurrent request is
   refused, the check is listed as weakened, not passed.

A cell with a degenerate rep is run again once, in full, and its rows carry a note saying so (a small model at
temperature 1 loops now and then: 1 run in 5 on a 4B model at 32K depth in the lab). With several users the same holds for a
round. Canary fail, a degenerate rep in the re-run, or degenerate output in two rounds of one level → the receipt is `VOID`.

## 5b. Conformance — the doctor runs first

Any OpenAI-compatible engine can be measured, including custom ones. Before any measurement, `plimsoll.py doctor`
probes the endpoint and grades every rule this engine lets Plimsoll enforce. The grades go into the receipt
(`conformance`); every rule graded *weakened* is listed on the card under "Not confirmed in this run". The web runner asks
no questions beforehand: it lists the same rules as weakened when the run has shown that they could not be enforced.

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

- **Per-run draw** (§2): outputs cannot be precomputed, memorized or cached ahead of the run, and a drafter tuned to
  the pool gains only what a good general drafter gains on varied text.
- **Replay**: every decode prompt is different, so two identical long outputs can only come from replayed or cached
  generation. Any two outputs of 400 characters or more with the same sha256 → `VOID`, in a first pass and with several users too.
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
  by the name in libdrm's `amdgpu.ids` on Linux or the adapter name on Windows. The program knows 31 NVIDIA names and
  42 AMD names; any other card leaves the ceiling unchecked (for some no figure is published: 4060 Ti, 3080 12 GB, mobile
  Radeons) unless `--bandwidth-gbs` gives it. Each decode cell is graded: **ok** (≤ 1× the ceiling); **speculative** (above it, with a
  drafter in the server argv, bursts in the stream, or `--speculative` declared); **above-roofline** (up to 1.25×
  with nothing to explain it: inside the margin allowed for the spec table, flagged on the card); **VOID** (above
  1.25× with nothing to explain it, or above 16× whatever is declared: no drafter on varied text accepts 16 tokens
  per weight read). The card draws the
  ceiling on the decode chart. Where the weights cannot be read (remote endpoint, browser) the roofline is listed
  as *weakened*.
- **Speculation is allowed and disclosed**, never hidden: tokens per streamed event is in every decode cell, and the
  card shows it beside each content class where it is above 1.05.
- **Correctness**: the canary and the degeneration check catch an engine whose draft tokens are accepted without
  real verification once its output goes wrong.

## 5d. A server that misreports (in force since 2026-12-21; text in large pieces since release 0.2.2)

§5c keeps a server from replaying or caching. These checks are for one that reports numbers that are not so. Each
request carries the first line and token limit of a measured one, so a server cannot behave for the check alone. The
exception is the counting check, which has to send an answer back as it came.

| Check | How | If it fails |
|---|---|---|
| Output held back, then released fast | three answers at the full length and three at a quarter of it: the long answers must not come more than 1.25× faster than the short ones, nor may their first token come later by more than 20 % of their decode time | `VOID` |
| Text that arrives in large pieces | the most tokens of a decode answer that came at one moment (within 1 ms), as a share of the answer, median over the decode rows. Up to 32 tokens count as nothing: one step of a server that drafts ahead gives several. Something on the way that collects text, such as a proxy, hides when it was written; Chrome and Edge do so themselves over HTTP/2 (§8). For several users in the web runner see §3 | over 6 %: *weakened* ("an answer arrives as it is written"); over 20 %: `VOID` |
| Fewer tokens generated than reported | a row reporting more tokens than were asked for; and three answers sent back as prompts, where the server's own count must be within 1.15× of what it reported generating | `VOID` |
| Another model than the one named | with a reference for this model (`--fidelity-ref`; none is published yet), the share of next tokens that are the ones the original weights pick, over the reference's probes. It asks without chance (temperature 0), and some of them three times, to see whether the server answers steadily | under 50 %: `VOID`. Where it does not, it may be the right model drawing its words by chance: *weakened*, and `VOID` under 20 %. No answer: *weakened* ("same next token as the reference") |
| Prompt tokens over-counted | with a reference for this model (`--fidelity-ref`; none is published yet), tokens per filler word must match it within 3 %; without one they must lie between 0.5 and 2.5; the figure at the end of the run must be within 5 % of calibration | `VOID` |
| A wait inside the timed prompt | the client's prefill rate against the server's own at every depth from 4K up (§2) | *weakened* under 80 % |
| Context dropped | two markers planted in the middle of a prompt at the deepest prefill depth with room to answer must both come back | *weakened* ("deep context is read"): a small model can fail this honestly |
| A front end on the port (CLI, loopback) | the process listening on the port holds no GPU memory while another does | *weakened* ("the port is the serving process") |

In the web runner a request of the first check during which the browser stalled (§8) is asked once more, and left out if it
stalls again: a browser that was held up says nothing about the server.

One whole answer per decode cell is kept in the receipt (`out_text`), so anyone can read what was generated.

What these do not stop, and nothing in a client can: a second, smaller model answering the timed requests while the
named one answers the checks (the bandwidth ceiling catches it on the CLI unless speculation is declared; with a
reference, the tokenizer check catches it when the two models count tokens differently); a server with no model at all on a remote
or browser run, where there are no weights to read; the fidelity probe answered from its published reference; and a
receipt written or edited by hand and hashed again (§8b). The answer to all four is a second party repeating the run.

## 6. Conditions that void a receipt

- **The answers**: the canary fails (§5), alone or with several users at once; a cell whose output degenerates again in its
  one re-run; degenerate output in two rounds of one level of the concurrency curve; identical outputs for different prompts (§5c).
- **The prompt**: a cold request that was served from cache beyond the chat format's own opening (§2).
- **The speed**: a decode cell above 1.25× the bandwidth roofline with nothing to explain it, or above 16× whatever explains
  it (§5c).
- **The counts**: more generated tokens reported than were asked for, and every check of §5d marked `VOID` in its table.
- **The clock** (web runner): the measuring worker stalled in more than 10 % of the requests for one user, or in every rep of
  a cell.

Three of these no later pass can make good: a cold prompt that was known already, more tokens reported than were asked for, and the
same output for two prompts. They void the run in a cell's first pass, and in a round that did not count, as they do in the rows
that the readings come from. `verify` looks for all three again, and refuses a receipt that shows one and is not marked void.
(Before release 0.2.3 the first pass was not looked at, and the finding that another model answered voided nothing. Before release 0.2.1 it was not even kept, so an older receipt with a cell
that was run again cannot be checked for this.)

A *blocked* doctor result produces no receipt at all. A void run still writes one, with its reasons: it is evidence too.

## 7. Derived task times (marked "derived" everywhere they appear)

Computed from the measured cells by log-depth interpolation; never extrapolated past a measured depth.

| Task | Definition |
|---|---|
| **Chat reply** | TTFT at 1K + 300 tokens at the decode rate at depth 0 |
| **Agent turn** | cached prefill (2K new on the warm prefix) + 1,000 tokens at the decode rate at 16K |
| **Document answer** | cold TTFT at 32K + 200 tokens at the decode rate at 32K (needs a ≥ 32K cell) |

## 8. Disclosure (the receipt)

The receipt is a JSON file, hashed: `receipt_sha` is the SHA-256 of its canonical JSON without the fields `receipt_sha` and
`label` (keys sorted, no spaces, UTF-8, whole numbers without a decimal point). It carries:
spec version and release, the client that made it (`cli` with a hash of the `plimsoll.py` file used, or `web`), tier, start/end
time, endpoint class (`loopback`, `own-address`, or `remote`), the time a request that needs no model takes there and back
(`rtt_ms_median`: the program measures it for a remote server; the web runner always, because an address of this computer can
be the near end of a tunnel; the card shows it from 5 ms up), engine and build as reported by the server, model id, every request field the client sent (sampling, thinking/effort settings), the
workload sha, every rep row, the first pass of a cell that was run again, the cell readings, the concurrency curve with every round
(`rounds`) and six fields for every stream in it (`streams`: its first and its last token in ms after the round's first request, its
tokens, its TTFT, how many tokens of its prompt the server knew already, and the checksum of its text), the canary, the derived tasks, the hardware block (read or
self-declared, and marked which), and a **reproduce command**.

**What is left out.** A receipt is made to be posted, so the fields that hold addresses, paths, commands and a server's error
texts are masked before the hash is taken: names and addresses of a private network become `<host>`, the name of a home
folder `<user>`, a key or password `<key>`. Only what can be recognized is masked. A name that nothing marks as one stays:
read the start command in a receipt before you post it. `--no-mask` keeps everything but the keys.

**Request settings.** Sampling and thinking settings may be added to the bench's requests. The keys the bench
sets itself (`model`, `messages`, `prompt`, `max_tokens`, `max_completion_tokens`, `n_predict`, `stream`,
`stream_options`, `n`, `seed`, `stop`, `best_of`, `echo`) are refused before a run starts: merged in, they would cut
decode short, stop per-token timing or replace the run's own seeds. Settings that change what is measured are refused too: the
length of an answer (`ignore_eos`, `min_tokens`, ...), what the server may reuse or knows beforehand (`cache_salt`, `cache_prompt`,
`prediction`, ...), what an answer may hold (`response_format`, `grammar`, `logit_bias`, `tools`, ...), and work besides writing it
(`logprobs`, ...). A name that is on no list is sent as written, because servers learn new settings all the time, and is named as
below. On the command line settings are words, which every
shell passes on as they are: `--extra temperature=1.0 top_p=0.95 top_k=20`, with a dot for a setting inside another
(`chat_template_kwargs.enable_thinking=false`); JSON works too. Both clients send the standard sampling settings unless told otherwise: temperature 1.0,
top_p 0.95, top_k 20. (Before release 0.2.3 the program sent only what `--extra` said.) With sampling settings of your own, only those are sent; with none among your settings, the standard ones go along. "The server's
own" sends none (`--preset server`). The receipt records which it was (`request_preset`: `standard`, `server` or `custom`) and, from
the web runner, the thinking choice (`thinking`), beside `request_extra`.

**What is not standard is named.** A standard run has five rounds, answers of 512 tokens and the standard sampling settings.
Whatever departs from that, and any setting the program does not know, stands in the receipt (`not_standard`), in the label
("not standard: 1 round instead of 5, answers of 128 tokens instead of 512") and on the card. Such a run is valid; it only does not
compare with a standard one. Thinking settings are not in that list: they stand in the receipt.

**Visuals.** The web runner usually shares the GPU it measures. Its animation is drawn on software canvases at
10 frames a second, with no CSS animation; the receipt records `visuals: on|off`. (Decode at depth
0, drawing on against off, in turns on an RTX 5070 that drives the display, mean of the pairs: a 30 fps GPU-drawn version
0.95×, 95 % interval 0.83 to 1.07 over 8 pairs; the software drawing of versions 0.1 and 0.2 1.00×, 0.93 to 1.07 over 20
pairs. Neither shows a cost. The drawing of 0.2.1 keeps to the same rules and repaints about as many pixels as before; what
it costs has not been measured.)

**Which servers the web runner reaches.** The page on the site has https, and a browser lets such a page call a server without
it only within limits. On the same computer: Chrome, Edge and Firefox, not Safari. On another computer in the network: Chrome
and Edge, after the visitor has allowed it. A server with https and a certificate the browser accepts: Chrome, Edge
and Firefox; Safari has not been tried. From the copy in the package, opened at `http://127.0.0.1:8000/web/`, Chrome, Edge and
Firefox reach all of them; Safari has been tried there with release 0.2.1, a server on the same computer and one user. A server
on another computer has to listen to the network, which llama.cpp does only when started with `--host 0.0.0.0`. All of this was
tried on one PC: "another computer" was a second address of it.

**Timing in the web runner.** The request, the stream and the clock run in a dedicated worker, not on the page's
main thread, which browsers slow when a tab is hidden. The worker runs a 50 ms heartbeat; a request during which it
fell more than 100 ms behind is flagged `stalled` and excluded like any flagged rep. Since release 0.2.2 the heartbeat is
looked at once more when an answer ends: before, a hold-up that lasted to the very end could go unnoticed. The tab may be
hidden or the window minimized: the receipt records `timing.page_hidden_s` and the page's own timer lag as facts, not void reasons.
(Checked 2026-12-11 on an RTX 5070 that drives the display, llama.cpp, quick tier, interleaved, 3 rounds per arm:
Chrome 159 and Firefox 162, tab in front vs another tab in front vs window minimized. Hidden pages' own timers fell
up to 59.8 s behind in Chrome and 0.8 s in Firefox; the worker's never more than 16 ms. Hidden/front, median over
decode and prefill cells: Chrome 1.06 and 1.05, Firefox 1.05 and 1.05; decode alone within noise. The visible
window, not the animation, slows short prompts on a GPU that also drives the screen: prefill at 1K read about a quarter
lower in front, animation on or off (on/off 0.98 over 3 pairs). In Safari 26.3 the copy from the download, release 0.2.1,
completed whole runs against a stand-in server; speeds have not been compared there.)

**The clock in the page.** One case cannot run in a worker: Chrome and Edge let the page itself call a server without https on
another computer, but not a worker (tried in version 159 of both). For such a server the same code runs in the page, held
against beats that the worker sends, and the receipt says `timing.clock: page`. The time the page takes to write a long prompt,
before the request leaves, is not a stall. Checked on 2026-12-31 against a stand-in server that writes down when it sent each
token, 30 decode rows a run: 510.3 tokens a second in Chrome and 510.5 in Edge, and 510.6 in Chrome behind another tab, where the
server wrote 510.2. Three runs behind another tab at the same time, on a PC half busy with other work, stalled for up to 2.7 s,
in the page and in the worker alike, and were all `VOID`.

**Text over HTTP/2.** Chrome and Edge hand over what arrives on such a connection when it pauses. Against the same kind of
server, 357 tokens a second were read as 357. At 971 single answers were read up to three times too fast, because most of an
answer came at one moment; §5d marks that run `VOID`. Nothing between the two was tried. Firefox hands the text over as it
comes, and over HTTP/1.1 so do Chrome and Edge (972 read, 971 written).

**What the browser adds with several users.** Against these servers, HTTP/2 in Chrome and Edge left out, the totals at every
level, up to 6,000 tokens a second, were within 0.6 % of what the server wrote in Chrome and Edge, and within 1.5 % in Firefox.
In Chrome against twelve faster servers that were difficult on purpose, all tested at the same moment, they were within 2.2 %
in every round. The browser takes its own time to send the requests: the middle wait for the first word was longer than the
server's own by 2 to 5 ms at 8 users in Chrome and Edge and by 10 to 18 ms in Firefox, and at 32 users by 6 to 32 ms and by
41 to 100 ms.

**The label** (one line, for posts):
`Plimsoll 0.2 · decode 132 @0 / 111 @16K · prefill 5.9K @32K · agent turn 9.2 s · RTX 5070 · llama.cpp b10794 · gemma-4-E4B Q4_0 · canary 16/16 · #a1b2c3`

`@` stands for the tokens in front of the answer, or for the length of the text that was read; `canary` for the questions
answered right; `#` for the start of the checksum. What is not standard stands before the canary ("not standard: ..."), and
`VOID` after it. The format of the weights is added where the model's name does not say
it, and the highest speed against the bandwidth ceiling where it is above 1×, with the reason, or "unexplained". The
checksum cannot cover a line that ends in the checksum: `verify` writes the label again from the receipt and compares.

## 8b. What a receipt shows, and what it does not

A receipt is self-reported. `plimsoll.py verify`, and the verify page on the site, check that the file matches the hash
written into it, that every reading (the median of each cell) follows from its own raw rows to within 0.006, which leaves room for
rounding to two places (a browser rounds halves up, Python to the even neighbor), and that the label is the one
the receipt gives; where the bandwidth ceiling was checked, it is graded again. Since release 0.2.2 a receipt carries the times of
every stream of the concurrency curve, and the figures for several users are worked out from them again; since 0.2.3 so are the
reasons why a round was left out, and what is not standard about the run (§8). A receipt that shows one of the three faults no
later pass makes good (§6), or that another model answered (§5d), has to be marked void. The spread, the energy
and the task times are covered by the hash alone, and in older receipts so are the figures for several users. That catches an honest mistake, a number edited by hand and an engine that cut a corner.

It does not show that the run took place on the hardware named. The hash is not a signature, the seed is drawn on the
machine that runs the bench, and someone who controls that machine can write a file that is consistent with itself, or
edit one and hash it again. The
answer to that is reproduction: every receipt says how to repeat it, one made by the program with the command itself, and
until someone has done that a number is a claim with its working shown.

The rules of §5c are aimed at the engine, not at the person running the bench. They keep a server from answering from a
store, replaying output or passing the memory ceiling unexplained while an honest client measures it.

## 9. Where results go

Plimsoll does not collect, host or rank results. Post the label and the card wherever numbers are already shared, and
attach or link the receipt so that a reader can check it.

The `results/` folder of the public repository (https://github.com/killy-netsphere/plimsoll-bench) is not a submission
queue. It holds the lab's reference receipts of version 0.1 (those of version 0.2 are on the site, linked from its Baseline page) and the receipts the tool is tested against, valid
and VOID. CI runs `plimsoll.py verify` on every one: the hash, every reading recomputed from the rep rows, the bandwidth
ceiling graded again.

While 0.x is a draft, a receipt that shows a problem (a VOID on an engine you trust, a rule that misfires) is welcome as
an issue on that repository.

## 10. Out of scope for v0.2

Multi-node serving; quality scoring beyond the canary; cost per token; non-OpenAI-compatible APIs.
