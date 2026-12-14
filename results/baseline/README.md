# Baseline receipts

One public model file, one official llama.cpp build and one command line, run on every card in our lab.
The table built from these files is at https://plimsollbench.com/baseline/

- One folder per model file. `tier.json` is the recipe: file, size, sha256, source, build and flags.
- `<card>-r<N>.json` are full-tier Plimsoll receipts, three valid runs per card. Check any of them with
  `python plimsoll.py verify <file>`.
- A receipt that voided itself is kept here and is not in the table's medians (`spark-r3.json` in the Qwen4 folder).
  Two folders hold only voided receipts (Nemotron 3.5 Bolt E2B, and Llama 3.1 8B at 2-bit): the model failed the
  output check in every run, so the page shows no speed row for them.
- The eight folders added on 13 December 2026 were made with a newer client (fingerprint `fb3b01ae`, workload
  `1911a377`) than the one in this repository; its source follows in a later commit. The receipts verify with the
  client here.
- `quants.json` (Qwen4 folder) is the measurement summary behind the page's quant tree: speed, a fidelity comparison
  with the full-precision file, and the tensor formats in each community file. It is a summary, not a receipt.
- `horizon.json` is a summary of a separate capability test (NetSphere's Horizon ladder). It is not part of the
  Plimsoll standard and its transcripts are not published yet.
