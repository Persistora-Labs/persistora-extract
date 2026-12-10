# Real-document benchmark: CORD v2 receipts

The default local pipeline (`receipt` template, RapidOCR, deterministic extraction, nothing sent
to a network service) on **100 photographed Indonesian shop and restaurant receipts** from the
public CORD v2 test split. These numbers describe this document type only: receipts in
Indonesian rupiah, photographed, mostly from food and drink outlets. They say nothing about
invoices, other languages, scanned PDFs or native PDFs.

Method details, field mapping and licence: [benchmarks/README.md](../README.md#real-documents-cord-v2-receipts).
Per-receipt results: [cord-v2/](cord-v2/) (`documents.json` lists every mismatch).

**Latest figures.** The tables below are for the engine change described here. A later fix
(`0c2a6f8`, two tax-rate misreads) raised the total to **71.4%** F1 and all scored fields to
**56.3%** on the same test split, with every other field unchanged (run 2026-12-06:
[cord-v2/test-candidate-0c2a6f8/](cord-v2/test-candidate-0c2a6f8/summary.md); comparison in
[INVOICES.md](INVOICES.md#real-receipts-regression-check)). The beta stabilisation re-ran it with
no change (56.3% before and after, [COMMERCIAL_READINESS.md](../../docs/COMMERCIAL_READINESS.md)).
These are the figures the README and the website quote.

## Reproduce

```bash
uv run --group bench python -m benchmarks.cord --split test --label candidate
```

The first run downloads the two parquet files (476 MB, SHA-256-verified) into
`~/.cache/persistora-extract/cord-v2/`. The run takes about 3.5 minutes on the machine below.
For the baseline, run the same command with the engine source of commit `902642c` checked out
(`git checkout 902642c -- src`, then `git checkout HEAD -- src` afterwards) and
`--label baseline`. Compare two runs with
`uv run --group bench python -m benchmarks.cord --compare test-baseline test-candidate`.

## Setup

| | |
|---|---|
| Dataset | CORD v2 ([clovaai/cord](https://github.com/clovaai/cord); Park et al., NeurIPS 2019 Document Intelligence Workshop), Hugging Face copy `naver-clova-ix/cord-v2` at revision `7f0115a4b758a71d6473b8d085751692da2fef98` |
| Licence | CC BY 4.0, checked at the original repository on 2026-12-05. Raw images are not committed. |
| Evaluation sample | All 100 receipts of the `test` split, in `image_id` order. No sampling. Untouched until the candidate engine was frozen. |
| Development sample | All 100 receipts of the `validation` split. Failure analysis and the engine change used only these. |
| Exclusions (test) | Receipts 60 and 65 annotate tax as "-" (not scored). Receipts 13 and 99 annotate subtotal or tax twice (a match with either counts). No receipt was dropped. |
| Scored fields | `total_amount`, `subtotal`, `tax`, and line items (`description`, `quantity`, `amount`). |
| Not scored | `merchant_name`, `receipt_number`, `transaction_date`, `payment_method`, `currency`, `tip`: CORD v2 does not annotate them (store and payment labels were removed from the public release). |
| Baseline code | `ae9f5d3`: the benchmark harness on the unmodified engine (engine source identical to `902642c` on `main`) |
| Candidate code | `cde9569` (receipt reader, rupiah amounts) plus `6ad01a0` (currency evidence for rupiah, which no scored field uses); results recorded at `1dedb15` |
| Machine | Intel Core, family 6 model 142 (8 logical CPUs), 15.8 GB RAM, Windows 11, Python 3.12.10, CPU only. RapidOCR 3.10.0, onnxruntime 1.32.0, Pillow 13.0.0. |
| Where the commits are | The work was squash-merged into `main` as `e3dc487` ([#7](https://github.com/Persistora-Labs/persistora-extract/pull/7)), so `ae9f5d3`, `cde9569`, `6ad01a0` and `1dedb15` are not on `main`. They remain reachable from the pull request: `git fetch origin pull/7/head`. `main` at `e3dc487` holds the candidate engine. |

**Matching.** Amounts match within ±0.01 after parsing; annotated amounts are read with
Indonesian grouping ("60.000" = 60,000). Text matches after case, whitespace and
trailing-punctuation normalisation, so an OCR typo in an item name counts as a wrong value.
Line items are aligned in document order by dynamic programming. A returned row and an
annotated row pair only if at least one cell is equal. Unpaired annotated rows count as missing
values, unpaired returned rows as values returned where nothing is annotated. When a receipt
has no annotation for a scored field, the field is treated as known empty, not as unannotated
(test: 5 receipts have no total, 35 no subtotal, 57 no tax).

**Evidence location.** For a returned value whose field has an annotated box on that receipt,
the evidence must be on page 1 and its box must cover at least half of the annotated value box
(key words such as "TOTAL" excluded) while being at most three annotated lines tall. Line-item
evidence is the whole row, checked against any annotated box of that column. For line items,
"correct value" in the evidence table means the value equals some annotated value of that
column on the receipt.

## Baseline: unmodified engine (`ae9f5d3`), test split

| Field | Annotated | Returned | Correct | Missing | Wrong | Returned, none annotated | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| total_amount | 95 | 70 | 54 | 26 | 15 | 1 | 77.1% | 56.8% | 65.5% |
| subtotal | 65 | 44 | 42 | 23 | 0 | 2 | 95.5% | 64.6% | 77.1% |
| tax | 41 | 8 | 7 | 33 | 1 | 0 | 87.5% | 17.1% | 28.6% |
| line_items.description | 251 | 21 | 0 | 247 | 4 | 17 | 0.0% | 0.0% | 0.0% |
| line_items.quantity | 220 | 2 | 1 | 219 | 0 | 1 | 50.0% | 0.4% | 0.9% |
| line_items.amount | 246 | 21 | 3 | 242 | 1 | 17 | 14.3% | 1.2% | 2.2% |
| **all scored fields** | 918 | 166 | 107 | 790 | 21 | 38 | 64.5% | 11.7% | 19.8% |

Line items: 251 annotated rows, 22 returned, 0 fully correct. The engine's receipt reader only
accepted amounts with cents, and rupiah receipts print whole amounts ("25.000"), so 90 of the
100 test receipts returned no rows. Processing failures: 0 of 100. Latency per receipt:
p50 1.52 s, p95 3.51 s.
Outputs valid against the template schema: 70% (every invalid output lacks the required total).

## Candidate: engine change, test split

| Field | Annotated | Returned | Correct | Missing | Wrong | Returned, none annotated | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| total_amount | 95 | 74 | 58 | 22 | 15 | 1 | 78.4% | 61.1% | 68.6% |
| subtotal | 65 | 47 | 45 | 20 | 0 | 2 | 95.7% | 69.2% | 80.3% |
| tax | 41 | 9 | 8 | 32 | 1 | 0 | 88.9% | 19.5% | 32.0% |
| line_items.description | 251 | 236 | 107 | 89 | 55 | 74 | 45.3% | 42.6% | 43.9% |
| line_items.quantity | 220 | 76 | 75 | 145 | 0 | 1 | 98.7% | 34.1% | 50.7% |
| line_items.amount | 246 | 237 | 154 | 83 | 9 | 74 | 65.0% | 62.6% | 63.8% |
| **all scored fields** | 918 | 679 | 447 | 391 | 80 | 152 | 65.8% | 48.7% | 56.0% |

Line items: 251 annotated rows, 239 returned, 163 paired, 68 fully correct. Processing
failures: 0 of 100. Latency per receipt: p50 1.75 s, p95 3.70 s. Outputs valid against the
schema: 74%.

**Latency.** End-to-end time is almost all OCR, and it varies between runs on this laptop. Two
candidate runs on test gave p50 1.63 s and 1.75 s, against 1.52 s for the baseline. On
validation the candidate was faster than the baseline (1.58 s against 1.65 s). The extraction
step alone, timed on cached OCR output of the 100 development receipts (best of 5 per receipt),
takes p50 2.5 ms and p95 3.9 ms before the change, and 3.4 ms and 5.1 ms after it.

| Evidence location (test) | Checked, baseline → candidate | Points at the annotated region | Correct values pointing there |
|---|---|---|---|
| total_amount | 69 → 73 | 58 (84%) → 62 (85%) | 54/54 → 58/58 |
| subtotal | 42 → 45 | 42 (100%) → 45 (100%) | 42/42 → 45/45 |
| tax | 8 → 9 | 8 (100%) → 9 (100%) | 7/7 → 8/8 |
| line_items.description | 21 → 237 | 10 (48%) → 165 (70%) | 0/0 → 107/107 |
| line_items.quantity | 2 → 76 | 1 (50%) → 75 (99%) | 1/1 → 75/75 |
| line_items.amount | 21 → 237 | 10 (48%) → 169 (71%) | 0/5 → 157/168 |

Every checked value cited page 1, the only page. Every correct total, subtotal and tax cited
the annotated line; evidence that misses the region comes from wrong or extra values.

## The engine change

Developed on the validation split only, then frozen before the test split was scored:

1. **Whole-number amounts with thousands grouping** count as money in receipt item rows
   (`16,500`, `40.000`), alongside amounts with cents. A leading zero is not money (phone
   numbers such as `021.555.123`), and plain integers stay quantities.
2. **"Rp", "Rp." and "RP" read as rupiah**, so "Total Rp 39.600" parses, the currency
   becomes IDR, and the currency evidence cites that line.
3. **The item block ends at the totals block** even when an item count precedes the label
   ("4 Total 31.000"). A totals line that comes before any item now ends the block if it
   carries an amount. Before, it was skipped, and the payment lines after it could become items.

Regression tests: `tests/unit/test_deterministic.py` (rupiah item rows, phone number, counted
total line, payment lines when items cannot be read, rupiah currency) and
`tests/unit/test_normalize.py` (`Rp` amounts and currency). The synthetic benchmark
(`python -m benchmarks.run`) gives the same accuracy on every line before and after the
change (deterministic F1 99.2%, OCR 99.1%, `invoice/holdout` 46.2%, 0 errors), measured at
`cde9569`. `6ad01a0` acts only on rupiah text, which no synthetic document contains.

| Split | Overall F1 | Total F1 | Line-item amount F1 | Rows fully correct | Receipts gained / regressed |
|---|---|---|---|---|---|
| validation (development) | 23.1% → 61.9% | 74.7% → 78.9% | 0.9% → 68.8% | 0 → 64 of 221 | 75 / 7 |
| **test (evaluation)** | **19.8% → 56.0%** | **65.5% → 68.6%** | **2.2% → 63.8%** | **0 → 68 of 251** | **69 / 5** |

A receipt gained when more of its annotated values were correct. It regressed when fewer
were, or when as many were correct but more values were wrong or extra.

**Regressions.** No receipt lost a correct value on either split. All 12 regressed receipts
(5 test, 7 validation) gained extra line items from the totals and payment block. The engine
could not read their item rows and returned lines such as "TOTAL Re", "Total.", "CASH",
"CHANGE", "Debet Card", "PB1:" or "SubTTL" as items. Rows like these are the main reason
values returned where nothing is annotated rose from 38 to 152 on test.

**Gains.** Line items went from essentially absent to 63.8% F1 on amounts. Total, subtotal and
tax gained 4, 3 and 1 receipts, with no losses. The total gain alone is within noise
(4 of 4 changed receipts improved; two-sided sign test p = 0.125). With 95 annotated totals, a
recall of 61.1% has a 95% interval of about 51–70%.

## Remaining failures (candidate, test split)

Ranked by values affected:

1. **Line-item quantity missing: 145 values in 66 receipts.** 79 are on rows that were
   returned (41 receipts). In the development receipts inspected, the quantity is a lone "1"
   printed before the item that the OCR detector does not return at all. Lowering RapidOCR's
   detection and recognition thresholds recovered 1 of 5 such digits in a probe of three
   receipts. The other 66 belong to rows not returned at all (failure 3).
2. **Totals, tax and payment lines returned as items: 74 rows (148 values) in 32 receipts.**
   At least 55 carry a summary label: total or subtotal (15), payment or change (15), tax or
   service (13), discount (4), item count (1), and 7 OCR-misspelled labels such as "Subttal",
   "Ph1 10%" and "AHOUNT". Category headings ("FOOD", "BEVERAGES") account for 5 more. This
   failure caused every regression.
3. **Item rows not returned: 88 rows in 43 receipts** (89 descriptions, 83 amounts missing). On
   the development split, at least 19 of 67 such rows (10 receipts) print the description on
   one line and "2x @12.000 24.000" on the next, a layout the reader does not join. Most of
   the rest have garbled or rotated OCR text.

Also notable: tax is missing on 32 of 41 annotated test receipts. On the development split,
about half of the missing taxes are printed under "PB1" or "Pajak", labels the template does
not know. In 11 test receipts a small integer such as 2, 3 or 9 was returned as the total,
most likely an item count printed near the total. 55 descriptions differ from the annotation, mostly through
OCR character errors ("AVOCADD COFFEE").

## Next task

End receipt item blocks at the summary block reliably. Give the receipt reader one vocabulary
for total, subtotal, tax and service, payment, change, discount and item-count lines,
including Indonesian labels ("PB1", "Pajak", "Tunai", "Kembali") and OCR-tolerant matching of
misread labels ("SUBTTL", "Subttal", "TOTAL Re"). Use it to stop item rows, and to find tax
under those labels. This is the largest failure the extraction code controls: 74 extra rows in
32 test receipts, every regression, and, on development receipts, about half of the missing
taxes. Develop it on validation and
measure it on test with `--compare`. The larger missing-quantity count is mostly an OCR
detection problem and needs separate OCR work.

## Limitations

- One document type: photographed Indonesian receipts in rupiah. Several receipts within a
  split appear to come from the same outlet (development receipts 14 and 15; test receipts 73,
  79 and 86). The splits probably share outlets, so the test score is not fully independent
  of development. Nothing here measures invoices.
- 100 evaluation receipts. Confidence intervals are wide for the scalar fields (see above).
- Merchant, date, receipt number and payment method are not annotated in CORD v2 and are not
  measured.
- "Known empty" assumes CORD labels every printed total, subtotal and tax. On the development
  split, a label search found no printed tax, subtotal or total line on any receipt without
  that annotation, but the search finds only about half of the annotated tax lines. A tax
  printed under an unusual label could still go unnoticed.
- Strict text matching: an item name with one OCR character error counts as wrong.
- The same team wrote the engine change and the scorer. The test split was held out, but the
  development and test receipts come from the same collection.
- Latency is for a laptop CPU, one receipt at a time. OCR accounts for nearly all of it.
  Peak memory (about 2.2 GB) is the benchmark process, including the loaded dataset.
