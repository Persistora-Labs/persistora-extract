# Benchmarks

Reproducible accuracy, latency and memory measurements for Persistora Extract.

Latest results: [results/LATEST.md](results/LATEST.md). Every number there was measured by
`benchmarks/run.py` on the machine described in the report. Nothing is estimated or copied
from elsewhere.

## Run

```bash
uv sync                                   # or: pip install -e . reportlab psutil
python -m benchmarks.run                  # deterministic (native PDF) + OCR (scanned PNG)
python -m benchmarks.run --per-template 20 --ocr-per-template 8 -v
```

AI modes are opt-in and need a model you run or pay for:

```bash
# Local model server (nothing leaves the machine)
ollama pull qwen3:4b
python -m benchmarks.run --modes local_ai --local-provider ollama --local-model qwen3:4b

# Cloud provider (sends the synthetic documents to the provider; costs money)
export PERSISTORA_OPENAI_API_KEY=...
python -m benchmarks.run --modes cloud_ai --cloud-provider openai --allow-cloud
```

When a mode cannot run (no Ollama server, no API key, `--allow-cloud` missing), the report
records it as **not run** with the reason.

## Dataset

`benchmarks/synthetic.py` generates seeded documents for all nine templates with fictional
companies, people and amounts, together with their ground truth. Invoices come in five
layouts (`classic`, `ruled`, `compact` with EU number/date formats, `minimal` with UK
formats and no colons, and `holdout`); receipts in two; purchase orders in two. Scanned
variants are rendered at 150 dpi with slight rotation, blur and noise.

```bash
python -m benchmarks.synthetic --out benchmarks/datasets/synthetic --per-template 10 --scanned
```

### Limitations, stated plainly

- **Synthetic, and written by the same team as the rules.** Scores on the known layouts are
  an upper bound, not a forecast for real-world documents.
- The **`invoice/holdout`** layout uses label wording the deterministic rules were not written
  for ("Reference", "Issued", "Prepared for", "Levies", "Please Remit"). Its low recall is the honest picture of the
  deterministic engine on unseen layouts; the AI modes exist for this case.
- Ground truth uses `null` when a value is not printed (for example a receipt line with an
  implied quantity of 1). Returning a value there counts as a hallucination.
- Real documents are evaluated separately: see [Real documents: CORD v2 receipts](#real-documents-cord-v2-receipts).

## Real documents: CORD v2 receipts

`benchmarks/cord.py` runs the default local pipeline on photographed receipts from a public,
labelled dataset. Report: [results/CORD_RECEIPTS.md](results/CORD_RECEIPTS.md).

```bash
uv sync --group bench
uv run --group bench python -m benchmarks.cord --split test --label baseline
uv run --group bench python -m benchmarks.cord --compare test-baseline test-candidate
```

**Dataset.** CORD v2, the Consolidated Receipt Dataset by Clova AI (NAVER): 1,000 photographed
Indonesian shop and restaurant receipts (800 train, 100 validation, 100 test) with word boxes
and labels. Licence **CC BY 4.0**, as stated in the original repository
(<https://github.com/clovaai/cord>, checked 2026-12-05). Files come from the Hugging Face copy
`naver-clova-ix/cord-v2` named in that repository, pinned to revision
`7f0115a4b758a71d6473b8d085751692da2fef98` and verified by SHA-256 (`benchmarks/cord.py`,
`FILES`). They are cached in `~/.cache/persistora-extract/cord-v2/` (override with
`--data-dir` or `PERSISTORA_BENCH_DATA`) and never committed. Per-receipt results in
`results/cord-v2/` contain annotated values (amounts, item names) from CORD, shared under the
same licence with attribution. CORD withheld store and payment labels, so for unscored fields
the results record only which field returned a value, never the store name or payment detail
read from the image. Citation: Park et al., *CORD: A Consolidated Receipt Dataset for
Post-OCR Parsing*, Document Intelligence Workshop at NeurIPS 2019.

**Field mapping** (receipt template ← CORD label). Scored: `total_amount` ← `total.total_price`,
`subtotal` ← `sub_total.subtotal_price`, `tax` ← `sub_total.tax_price`, and line items
`description` / `quantity` / `amount` ← `menu.nm` / `menu.cnt` / `menu.price`. Not scored,
because CORD v2 does not annotate them (store and payment labels were removed from the public
release): `merchant_name`, `receipt_number`, `transaction_date`, `payment_method`,
`currency`, `tip`. The report counts how often the engine returned a value for them.

**Empty versus not annotated.** When a receipt has no annotation for a scored label (no
`tax_price`, say), the value is treated as known empty and a returned value counts as
"returned, none annotated". This assumes CORD labels every printed occurrence of these
classes. A check on the development split supports it. A label search on the OCR text (tax,
PB1, Pajak, PPN; subtotal; total, each followed by an amount) finds no such line on any of the
53 receipts without a tax annotation, 33 without a subtotal or 2 without a total. On receipts
that have the annotation, it finds one on 26 of 47, 52 of 67 and 89 of 98. Sub-items
(`menu.sub`: toppings, add-ons) are not line items in the ground truth; a returned row that
matches one is reported but not counted as spurious. Service charge, discounts, cash and
change are not mapped (the template has no such fields).

**Selection.** All 100 receipts of the `test` split are the evaluation set, ordered by
`image_id`; no sampling. The 100 `validation` receipts are the development set: failures were
analysed and the engine fix was developed only on them. Exclusions are listed per run
(`summary.json`, `exclusions`): on `test`, two receipts annotate tax as "-" (not an amount,
not scored), and two annotate subtotal or tax twice (a match with either counts).

**Scoring.** Every image goes through `run_extraction` with the `receipt` template and default
settings (local only, RapidOCR, deterministic), the same call the API worker makes; ground
truth is used only for scoring. Annotated amounts are parsed with Indonesian grouping
("60.000" = 60,000; two trailing digits are cents; a trailing "-" is not a sign). Amounts match
within ±0.01, text after case, whitespace and trailing-punctuation normalisation, so an OCR
error in an item name counts as wrong. Line items are aligned in document order by dynamic
programming (a pair needs at least one equal cell); unpaired annotated rows are missing,
unpaired returned rows spurious.

**Evidence location.** For each returned value whose field has an annotated box on that
receipt, the evidence must be on page 1 and its box must cover at least half of the annotated
value box (key words such as "TOTAL" excluded) while being at most three annotated lines tall.
Line-item evidence is the whole row, so it is checked against any annotated box of that column.
Boxes are image pixels; all image sizes matched the annotations.

## Metrics

| Metric | Definition |
|---|---|
| Precision | correct non-empty predictions / non-empty predictions |
| Recall | correct non-empty predictions / non-empty ground-truth values |
| Exact accuracy | identical value, over all leaves (empty-and-empty counts as correct) |
| Normalized accuracy | equal after case/whitespace/punctuation normalisation; numbers within ±0.01 |
| Table accuracy | cell precision/recall (rows aligned in document order) and share of rows fully correct |
| Schema validity | share of outputs that validate against the template's JSON Schema |
| Missing-field rate | ground truth present, nothing returned |
| Hallucination rate | value returned where the ground truth is empty, over all returned values |
| Latency | wall time per document for `run_extraction` (parse + OCR + extract + validate), one process |
| Throughput | pages per minute, sequential, one process |
| Peak memory | peak resident memory of the benchmark process for that mode (separate process per mode) |
| Cost | provider-reported tokens times list price for AI modes; deterministic modes make no API calls |

## Output

- `results/<date>/summary.json`: configuration, machine, aggregates per mode, template and layout.
- `results/<date>/documents.json`: one row per document with every mismatch listed.
- `results/<date>/summary.md` and `results/LATEST.md`: the human-readable report.
