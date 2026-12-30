# Baseline receipts of version 0.1

One public model file, one official llama.cpp build and one command line, run on every card in our lab.
The [Baseline page](https://plimsollbench.com/baseline/) was built from these files at first. Since 30 December 2026 it
shows the runs of version 0.2, and their receipts are on the site.

- One folder per model file. `tier.json` is the recipe: file, size, sha256, source, build and flags.
- `<card>-r<N>.json` are full-tier Plimsoll receipts, as a rule three valid runs per card. Check any of them with
  `python plimsoll.py verify <file>`.
- The DGX Spark's seven runs were taken out on 30 December 2026: three in the Gemma 4 12B folder and four in the Qwen4
  folder, one of which had voided itself. The reason was a home folder name in the files, not their numbers. The Spark's
  runs of version 0.2 are on the site.
- A receipt that voided itself is kept here and was not in the table's medians: `h200-r3.json` in the 4-bit Llama 3.1 8B
  folder. Two folders hold only voided receipts (Nemotron 3.5 Bolt E2B, and Llama 3.1 8B at 2-bit): the model failed the
  output check of version 0.1 in every run, so the page showed no speed row for them.
- The eight folders added on 13 December 2026 were made with a client between versions 0.1 and 0.2 (fingerprint
  `fb3b01ae`, workload `1911a377`) whose source is not in this repository. The receipts verify with the client here.
- The summaries `horizon.json` and `quants.json` were taken out on 30 December 2026. They held scores from an early
  version of a separate capability test, and those scores no longer count.
