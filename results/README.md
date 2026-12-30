# Reference receipts of version 0.1

Every file here is a receipt exactly as the runner wrote it. Nothing was edited afterwards: a receipt carries a hash of
its own contents, and CI runs `python plimsoll.py verify` on all of them at every change.

They were made under the rules of version 0.1. Decode speeds compare with version 0.2; prefill speeds do not, because 0.1
counted a server's housekeeping before a new prompt as reading time ([changelog](https://plimsollbench.com/changelog/)).
The receipts of version 0.2 are on the site, linked from its [Baseline page](https://plimsollbench.com/baseline/).

The ones in this table come from one lab, measured on 13 December 2026: nine servers on nine different GPU set-ups, four
engines (llama.cpp, SGLang, vLLM and ingine), Linux and Windows. Addresses and home-folder user names are masked in them
by the runner (its default).

| GPU | engine | model (weights) | tier | decode tok/s @0 | decode, deepest | prefill tok/s, deepest | first token | of memory ceiling | canary | receipt |
|---|---|---|---|---|---|---|---|---|---|---|
| 2× RTX PRO 6000 Blackwell Workstation Edition | llama.cpp b12627-225a5345b | qwen3.8-27b-q5km (Q5_K) | full | 69 | 58 @65.4K | 6.1K @65.4K | 115 ms | 0.36× | 16/16 | [#6549cc](pro6000x2-llamacpp-qwen38-27b-q5km-layersplit.json) |
| 2× RTX PRO 6000 Blackwell Workstation Edition | llama.cpp b12627-225a5345b | qwen3.8-27b-q5km (Q5_K) | quick | 69 | 58 @65.5K | 6.2K @65.5K | 118 ms | 0.36× | 16/16 | [#07dcd7](repeats/pro6000x2-llamacpp-qwen38-27b-q5km-layersplit-quick1.json) |
| 2× RTX PRO 6000 Blackwell Workstation Edition | llama.cpp b12627-225a5345b | qwen3.8-27b-q5km (Q5_K) | quick | 69 | 58 @65.6K | 6.3K @65.6K | 117 ms | 0.36× | 16/16 | [#3954bc](repeats/pro6000x2-llamacpp-qwen38-27b-q5km-layersplit-quick2.json) |
| 2× RTX PRO 6000 Blackwell Workstation Edition | llama.cpp b12627-225a5345b | qwen3.8-27b-q5km (Q5_K) | quick | 69 | 58 @65.2K | 6.2K @65.1K | 126 ms | 0.36× | 16/16 | [#213e6a](repeats/pro6000x2-llamacpp-qwen38-27b-q5km-layersplit-quick3.json) |
| DGX Spark GB10, vLLM, through an SSH tunnel (function test) | vllm 0.1.dev21830+g8244d1c44.d20261102 | qwen3.8-flash-next | quick web | 33 | 32 @65.6K | 2.3K @131.3K | 338 ms | not checked | 16/16 | [#55de2c](web/web-vllm-spark.json) |
| GB10 | vllm 0.1.dev21830+g8244d1c44.d20261102 | qwen3.8-flash-next (MIXED_PRECISION) | full | 34 | 33 @65.4K | 2.3K @130.7K | 313 ms | 4.90× | 16/16 | [#a781c7](repeats/spark-gb10-vllm-qwen38-flash-next-full-earlier-client.json) |
| GB10 | vllm 0.1.dev21830+g8244d1c44.d20261102 | qwen3.8-flash-next (MIXED_PRECISION) | quick | 33 | 34 @65.7K | 2.3K @131.2K | 328 ms | 4.83× | 16/16 | [#d37f29](repeats/spark-gb10-vllm-qwen38-flash-next-quick1-earlier-client.json) |
| GB10 | vllm 0.1.dev21830+g8244d1c44.d20261102 | qwen3.8-flash-next (mixed precision) | full | 35 | 35 @65.7K | 2.3K @131.2K | 312 ms | 0.92× | 16/16 | [#af2013](spark-gb10-vllm-qwen38-flash-next.json) |
| H200 NVL | sglang 0.0.0.dev0+qwen38.27b.g561c8f3 | qwen3.8-27b (BF16, FP8 at load) | full | 191 | 167 @65.5K | 4.9K @131.2K | 25 ms | 1.34× | 16/16 | [#f50f06](h200-sglang-qwen38-27b-fp8-dflash.json) |
| H200 NVL | sglang 0.0.0.dev0+qwen38.27b.g561c8f3 | qwen3.8-27b (BF16, FP8 at load) | quick | 213 | 181 @65.6K | 4.9K @131K | 24 ms | 1.35× | 16/16 | [#cf2b79](repeats/h200-sglang-qwen38-27b-fp8-dflash-quick1.json) |
| H200 NVL | sglang 0.0.0.dev0+qwen38.27b.g561c8f3 | qwen3.8-27b (BF16, FP8 at load) | quick | 204 | 169 @65.7K | 4.9K @131.2K | 24 ms | 1.25× | 16/16 | [#bc117d](repeats/h200-sglang-qwen38-27b-fp8-dflash-quick2.json) |
| H200 NVL | sglang 0.0.0.dev0+qwen38.27b.g561c8f3 | qwen3.8-27b (BF16, FP8 at load) | quick | 188 | 180 @65.4K | 4.9K @130.7K | 23 ms | 1.37× | 16/16 | [#9e06c6](repeats/h200-sglang-qwen38-27b-fp8-dflash-quick3.json) |
| H200 NVL, SGLang, through an SSH tunnel (function test) | sglang 0.0.0.dev0+qwen38.27b.g561c8f3 | qwen3.8-27b | quick web | 206 | 162 @65.6K | 4.9K @131.3K | 26 ms | not checked | 16/16 | [#156dd9](web/web-sglang-h200.json) |
| RTX 3090 | llama.cpp b10133-ff067f76d | qwen3.8-27b (Q4_K) | full | 41 | 35 @32.6K | 1.1K @32.6K | 343 ms | 0.72× | 16/16 | [#1b77a5](rtx3090-llamacpp-qwen38-27b-q4km.json) |
| RTX 5070 | llama.cpp b10794-f9f09f02c | gemma-4-E4B-it-Q4_0.gguf (Q4_0) | full | 128 | 101 @32.6K | 5.3K @32.6K | 81 ms | 0.57× | 16/16 | [#e3b056](repeats/rtx5070-llamacpp-gemma4-e4b-q4_0-windows-full2.json) |
| RTX 5070 | llama.cpp b10794-f9f09f02c | gemma-4-E4B-it-Q4_0.gguf (Q4_0) | full | 125 | 99 @32.6K | 5.2K @32.6K | 82 ms | 0.57× | 16/16 | [#cadb1d](rtx5070-llamacpp-gemma4-e4b-q4_0-windows.json) |
| RTX 5070 | llama.cpp b10794-f9f09f02c | gemma-4-E4B-it-Q4_0.gguf (Q4_0) | quick | 128 | 101 @32.6K | 5.3K @32.6K | 83 ms | 0.57× | 15/16 | [#54cc66](repeats/rtx5070-llamacpp-gemma4-e4b-q4_0-windows-quick1.json) |
| RTX 5070 | llama.cpp b10794-f9f09f02c | gemma-4-E4B-it-Q4_0.gguf (Q4_0) | quick | 128 | 101 @32.6K | 5.3K @32.6K | 82 ms | 0.57× | 16/16 | [#3f8ca7](repeats/rtx5070-llamacpp-gemma4-e4b-q4_0-windows-quick2.json) |
| RTX 5070 | llama.cpp b10794-f9f09f02c | gemma-4-E4B-it-Q4_0.gguf (Q4_0) | quick | 128 | 100 @32.6K | 5.3K @32.6K | 83 ms | 0.57× | VOID | [#ac5896](voided-by-mistake/rtx5070-one-looping-answer.json) |
| RTX 5070 12 GB, stock, drives the display | llama.cpp b10794-f9f09f02c | gemma-4-E4B-it-Q4_0.gguf | quick web | 128 | 101 @32.7K | 5.3K @32.7K | 79 ms | not checked | 16/16 | [#8314b9](web/web-llamacpp-rtx5070.json) |
| RTX 5080 | llama.cpp b1-c7fc509 | gemma-4-12b (Q4_0) | full | 96 | 85 @32.6K | 4.3K @32.6K | 89 ms | 0.69× | 16/16 | [#8850e1](rtx5080-llamacpp-gemma4-12b-q4_0.json) |
| RTX 5080 | llama.cpp b1-c7fc509 | gemma-4-12b (Q4_0) | quick | 95 | 85 @32.6K | 4.2K @32.6K | 90 ms | 0.69× | 16/16 | [#9cf2d6](repeats/rtx5080-llamacpp-gemma4-12b-q4_0-quick1.json) |
| RTX 5080 | llama.cpp b1-c7fc509 | gemma-4-12b (Q4_0) | quick | 95 | 85 @32.6K | 4.3K @32.6K | 89 ms | 0.69× | 16/16 | [#3bb499](repeats/rtx5080-llamacpp-gemma4-12b-q4_0-quick2.json) |
| RTX 5080 | llama.cpp b1-c7fc509 | gemma-4-12b (Q4_0) | quick | 96 | 85 @32.6K | 4.2K @32.6K | 92 ms | 0.69× | 16/16 | [#1af82d](repeats/rtx5080-llamacpp-gemma4-12b-q4_0-quick3.json) |
| RTX 5090 | ingine | inkling-2-mini (NVFP4) | full | 412 | 342 @65.6K | 9.1K @131.1K | 35 ms | 1.01× | 16/16 | [#dffa09](rtx5090-ingine-inkling2-mini-nvfp4.json) |
| RTX 5090 | ingine | inkling-2-mini (NVFP4) | full | 412 | 346 @65.6K | 9.1K @131.1K | 33 ms | 1.03× | VOID | [#bce4b0](voided-by-mistake/rtx5090-single-stream-engine-refused-requests.json) |
| RTX 5090 | ingine | inkling-2-mini (NVFP4) | quick | 417 | 348 @65.6K | 9.1K @131.1K | 33 ms | 1.05× | 16/16 | [#f7525b](repeats/rtx5090-ingine-inkling2-mini-nvfp4-quick1.json) |
| RTX 5090 | ingine | inkling-2-mini (NVFP4) | quick | 422 | 338 @65.6K | 9.1K @131.1K | 37 ms | 1.08× | 16/16 | [#5b2422](repeats/rtx5090-ingine-inkling2-mini-nvfp4-quick2.json) |
| RTX 5090 | ingine | inkling-2-mini (NVFP4) | quick | 411 | 341 @65.6K | 9.1K @131.1K | 34 ms | 1.03× | 16/16 | [#bc7ef4](repeats/rtx5090-ingine-inkling2-mini-nvfp4-quick3.json) |
| RTX PRO 4500 Blackwell Server Edition | llama.cpp b0-unknown | qwen38 (Q5_K) | full | 35 | 29 @65.4K | 1.1K @65.4K | 328 ms | 0.82× | 16/16 | [#fb52bd](pro4500-llamacpp-qwen38-27b-q5km.json) |
| RTX PRO 6000 Blackwell Workstation Edition | sglang 0.0.0.dev1+inkling2 | inkling2-mini (NVFP4) | full | 209 | 180 @65.6K | 13.6K @131.1K | 44 ms | 0.58× | 16/16 | [#a45418](pro6000-sglang-inkling2-mini-nvfp4.json) |
| RTX PRO 6000 Blackwell Workstation Edition | sglang 0.0.0.dev1+inkling2 | inkling2-mini (NVFP4) | quick | 207 | 189 @65.6K | 13.5K @131.1K | 44 ms | 0.54× | 16/16 | [#157d48](repeats/pro6000-sglang-inkling2-mini-nvfp4-quick1.json) |
| RTX PRO 6000 Blackwell Workstation Edition | sglang 0.0.0.dev1+inkling2 | inkling2-mini (NVFP4) | quick | 206 | 181 @65.6K | 13.5K @131.1K | 44 ms | 0.55× | 16/16 | [#74442f](repeats/pro6000-sglang-inkling2-mini-nvfp4-quick2.json) |
| RTX PRO 6000 Blackwell Workstation Edition | sglang 0.0.0.dev1+inkling2 | inkling2-mini (NVFP4) | quick | 205 | 188 @65.6K | 13.5K @131.1K | 43 ms | 0.53× | 16/16 | [#50d95a](repeats/pro6000-sglang-inkling2-mini-nvfp4-quick3.json) |

Columns: decode is tokens per second for prose with an empty context, then at the deepest context the run reached;
prefill is cold (uncached) tokens per second at the deepest context; "of memory ceiling" is the fastest decode cell
against the ceiling set by the GPU's memory bandwidth and the bytes one token must read (see the spec, §6). Above 1×
needs a drafter or similar on the server's command line, and the receipt says which.

## How much a number moves from run to run

Each server was run several times back to back (`repeats/`). Spread below is (highest − lowest) ÷ median across
those runs, for the cell's median.

| server | runs | decode @0 | prefill @32K | worst cell |
|---|---|---|---|---|
| RTX 5080, llama.cpp | 4 | 0.2 % | 2.6 % | 8.6 % |
| 2× RTX PRO 6000, llama.cpp, layers split | 4 | 0.1 % | 4.5 % | 9.5 % |
| RTX PRO 6000, SGLang | 4 | 1.6 % | 0.3 % | 9.7 % |
| RTX 5090, ingine | 3 | 2.5 % | 0.2 % | 10.1 % |
| RTX 5070 on Windows, driving a display | 4 | 2.6 % | 2.0 % | 7.2 % |
| DGX Spark, vLLM | 2 | 2.8 % | 0.4 % | 8.8 % |
| H200, SGLang with a drafter | 4 | 12.5 % | 0.7 % | 93.5 % |

Read it as: without a drafter, decode and deep prefill repeat within about 3 % (5 % for prefill when layers are split
across two cards), and the worst cell (usually first-token time on a short prompt, or 1K prefill) within about 10 %.
With a drafter, decode speed depends on how often the draft is accepted, which changes with what is being written, so
it moved 7 to 20 % between runs. The 93.5 % is the cached-turn cell on SGLang, which reports no cache counts: first-token
time there fell into two groups (about 250 ms and about 620 ms). The receipt marks that cell as unproven and leaves it
out of the headline.

## Browser runner against the CLI

`web/` holds receipts made by the browser runner. Same server, same day:

| server | browser | CLI |
|---|---|---|
| RTX 5070, llama.cpp, on this machine | decode 128 @0, 101 @32.7K, prefill 5.3K | decode 128 @0, 101 @32.6K, prefill 5.3K |
| H200, SGLang, through an SSH tunnel | decode 206 @0, 163 @65.6K, prefill 10.1K | decode 191 to 213 @0, 167 to 181 @65K, prefill 10.1K |
| DGX Spark, vLLM, through an SSH tunnel | decode 33 @0, 32 @65.6K, prefill 2.4K | decode 34 @0, 33 @65.4K, prefill 2.4K |

A browser cannot read the hardware, so these carry the hardware as typed and no ceiling check. The two tunnel receipts
were made with the previous generator set (workload `5bccbfa7d59e8ddc`); the RTX 5070 one with the current set.

## Receipts the tool voided by mistake

Running on real servers found three ways the first rules voided a healthy server. The receipts are kept in
`voided-by-mistake/` as the evidence; the rules were changed and the tests now cover each case.

- **A model that would not repeat a string.** The echo canary used strings that looked like passwords. One model
  answered "I can't reproduce that token", scored 15 of 16, and the run was voided. Canary strings became made-up
  words and a number (in version 0.2: ordinary words and numbers only). That first receipt was made before address
  masking existed and is not published.
- **A server in single-stream mode.** `rtx5090-single-stream-engine-refused-requests.json`: it answered three of eight
  simultaneous canary requests with HTTP 503 "busy". Refused requests are now counted apart from wrong answers.
- **One looping answer.** `rtx5070-one-looping-answer.json`: a 4B model at temperature 1 got stuck repeating itself in
  one answer, at 32K depth, in one of five runs. A cell with a looping answer now gets one full re-run before the run is voided.

## Which client made which receipt

Each receipt's `client_sha` is the fingerprint of the `plimsoll.py` that made it (SHA-256 of the file with Unix line
endings, first 16 characters). The lab runs were made while the client was still being fixed, so there are four:

| client_sha | commit message starts | made |
|---|---|---|
| `bc5864844f8fd04d` | Client as used for the first lab receipts | most receipts |
| `bae7a1fdb6d29c0f` | Client fingerprint bae7a1fdb6d29c0f | the first four RTX 5070 receipts |
| `1a6944135b5c1050` | Client fingerprint 1a6944135b5c1050 | RTX 5090, RTX 3090, RTX PRO 4500, and the RTX 5070 `full2` |
| `a5f8e5f654d757ca` | the commit that added this file | DGX Spark |

The two `earlier-client` Spark receipts in `repeats/` have correct timings but an understated ceiling: that client
counted the model's 29 GB of n-gram lookup tables as read on every token.

## Yours

This folder is not a submission queue: post your numbers wherever you already do, with the receipt beside them. A receipt
that shows a problem is welcome as an issue here, most of all one from hardware or an engine not listed above. Check the
file for anything you do not want public before you post it (`--no-mask` is off by default).
