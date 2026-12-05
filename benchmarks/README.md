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
- No public real-world dataset has been evaluated yet. Public datasets such as FUNSD, CORD
  and SROIE are candidates; each needs a licence review (some restrict commercial use) and a
  mapping from its labels to our schemas before results can be published.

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
