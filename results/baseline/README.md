# Baseline receipts

One public model file, one official llama.cpp build and one command line, run on every card in our lab.
The table built from these files is at https://plimsollbench.com/baseline/

- One folder per model file. `tier.json` is the recipe: file, size, sha256, source, build and flags.
- `<card>-r<N>.json` are full-tier Plimsoll receipts, three valid runs per card. Check any of them with
  `python plimsoll.py verify <file>`.
- A receipt that voided itself is kept here and is not in the table's medians (`spark-r3.json` in the Qwen4 folder).
- `horizon.json` is a summary of a separate capability test (NetSphere's Horizon ladder). It is not part of the
  Plimsoll standard and its transcripts are not published yet.
