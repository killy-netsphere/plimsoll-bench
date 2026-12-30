# Baseline receipts of version 0.1

One public model file, one official llama.cpp build and one command line, run on every card in our lab.
The [Baseline page](https://plimsollbench.com/baseline/) was built from these files at first. Since 30 December 2026 it
shows the runs of version 0.2, and their receipts are on the site.

- One folder per model file. `tier.json` is the recipe: file, size, sha256, source, build and flags.
- `<card>-r<N>.json` are full-tier Plimsoll receipts, as a rule three valid runs per card. Check any of them with
  `python plimsoll.py verify <file>`. One run is missing: the DGX Spark's first in the Gemma 4 12B folder was taken out on
  30 December 2026 because of a folder name in the file, not because of its numbers.
- A receipt that voided itself is kept here and was not in the table's medians: `spark-r3.json` in the Qwen4 folder and
  `h200-r3.json` in the 4-bit Llama 3.1 8B folder. Two folders hold only voided receipts (Nemotron 3.5 Bolt E2B, and
  Llama 3.1 8B at 2-bit): the model failed the output check of version 0.1 in every run, so the page showed no speed row
  for them.
- The eight folders added on 13 December 2026 were made with a client between versions 0.1 and 0.2 (fingerprint
  `fb3b01ae`, workload `1911a377`) whose source is not in this repository. The receipts verify with the client here.
- `quants.json` (Qwen4 folder) was the summary behind an earlier quant tree on the page: speed, a fidelity comparison
  with the full-precision file, and the tensor formats in each community file. It is a summary, not a receipt. Its `hz_`
  and `per_rung` fields come from an early version of a separate capability test and no longer count.
- The `horizon.json` summaries of that early version were taken out on 30 December 2026.
