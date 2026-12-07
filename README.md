# Persistora Extract

**Any document. Structured data. Your infrastructure.**

**Website and live sample: <https://persistora-labs.github.io/persistora-extract/>.** Select an
extracted invoice total and see where it came from in the original document, in your browser with
nothing to install (a precomputed example; your own files need the self-hosted app below).

Open-source, privacy-first document intelligence. Persistora Extract turns PDFs, scans, photos
and business documents into **validated JSON that matches your schema**, with **evidence for
every value** (page, supporting text and bounding box). It runs on your own machine or server.
By default nothing leaves it: extraction works without any AI model, and local or cloud models
are optional add-ons you configure yourself.

[![CI](https://github.com/Persistora-Labs/persistora-extract/actions/workflows/ci.yml/badge.svg)](https://github.com/Persistora-Labs/persistora-extract/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
![Status: alpha](https://img.shields.io/badge/status-alpha-orange.svg)

![A scanned invoice with evidence boxes next to the extracted, validated fields](docs/screenshots/result-scanned-invoice.png)

> **Alpha software (v0.1.0-alpha.1).** It works end to end and is covered by automated tests,
> but accuracy has only been measured on synthetic documents, and the deterministic engine
> misses many fields on layouts with unfamiliar label wording. Read
> [what it is and is not](#limitations) before relying on it.

## Why

- **Your documents stay with you.** Self-hosted by default. Local-only mode blocks every
  outbound model request that is not on your machine or private network, unless you turn it off.
- **No AI subscription needed.** Rules, layout analysis and bundled local OCR handle known
  layouts with no model at all. Add [Ollama](https://ollama.com) or an OpenAI-compatible local
  server, or your own OpenAI, Anthropic or Gemini key, for harder documents.
- **Verifiable output.** Every value carries its page, source text and box, a validation
  status and a quality level that is clearly labelled as a heuristic. Values a model returns
  that cannot be found in the document are flagged, never silently trusted.
- **Review before export.** For invoices, a review screen lists missing and failing fields
  first, keeps the extractor's value next to every correction with the reviewer's name and the
  time, and exports a CSV of approved values only ([screenshot](docs/screenshots/review-invoice.png)).
- **Monthly batches for bookkeeping firms.** One workspace per client; upload a month of
  supplier invoices at once, review them problems first, enter account and tax codes, resolve
  duplicate warnings across the client's months, and download a CSV for the accounting system
  with every invoice left out listed and explained ([bookkeeping quickstart](docs/pilot/BOOKKEEPING_QUICKSTART.md)).
  The accounting CSV is a generic format: no import into QuickBooks Online, Xero or another
  product has been verified yet.
- **Your schema, validated.** Nine built-in templates or any JSON Schema, plus cross-field
  rules: totals add up, line items multiply out, due dates follow issue dates.
- **API, SDK, CLI and web UI** over one pipeline, in one container, under Apache-2.0 with no
  GPL or AGPL code in the core ([licence review](docs/DEPENDENCIES.md)).

## Quickstart

### Docker (API and web UI)

```bash
git clone https://github.com/Persistora-Labs/persistora-extract
cd persistora-extract
docker compose up -d          # builds the image; then open http://localhost:8000
```

Open <http://localhost:8000>, click a sample on the landing page, and inspect the result:
every value is linked to a box on the page. Then try your own document in the **Playground**.
Configuration: copy [`.env.example`](.env.example) to `.env`.

### From source

Prerequisites: Python 3.11–3.13 and [uv](https://docs.astral.sh/uv/). Node.js 22+ only if you
want the web UI.

```bash
uv sync
uv run persistora-extract extract tests/fixtures/invoice.pdf --template invoice --format data

# API server (docs at http://127.0.0.1:8000/docs)
uv run persistora-extract serve

# API + web UI
cd apps/web && npm ci && npm run build && cd ../..
uv run persistora-extract serve --web-dir apps/web/out
```

The packages are not on PyPI yet. The wheel attached to each GitHub release includes the
web UI, so `pip install persistora_extract-<version>-py3-none-any.whl` followed by
`persistora-extract serve` gives you the full app. `pip install .` from a clone works as well
(API only unless you run `python scripts/bundle_web.py` after building the UI).

The server answers only to `localhost`, `127.0.0.1` and `[::1]` by default. To reach it from
another machine or through a hostname, add that name to `PERSISTORA_ALLOWED_HOSTS` and set
`PERSISTORA_API_KEYS` (setting keys turns authentication on). See
[docs/CONFIGURATION.md](docs/CONFIGURATION.md).

### Check the whole workflow

```bash
uv run python scripts/customer_workflow.py      # or: make workflow
```

Starts a server on a new temporary data folder and runs a bookkeeper's workflow on fictional
invoices: upload, extraction, evidence, correction, approval, JSON and CSV export, a batch with
a failed file and a retry, the review queue, duplicates and the accounting CSV. It restarts the
server midway and checks that nothing was lost. It prints PASS or FAIL for every check.

### API, SDK and CLI

```bash
curl -F file=@invoice.pdf http://localhost:8000/v1/documents                         # → {"id": "doc_..."}
curl -H 'Content-Type: application/json' -d '{"document_id": "doc_...", "template": "invoice"}' \
  http://localhost:8000/v1/extractions                                                # → 202 {"id": "ext_...", "status": "queued"}
curl http://localhost:8000/v1/extractions/ext_.../result                              # once status is "succeeded"
```

```python
from persistora_extract_sdk import PersistoraClient

with PersistoraClient("http://localhost:8000") as client:
    result = client.extract_file("invoice.pdf", template="invoice")
    print(result["data"]["total_amount"], result["validation"]["schema_valid"])
```

```bash
persistora-extract extract scan.jpg --schema my-schema.json --output result.json
persistora-extract extract invoice.pdf -t invoice --format csv -o invoice.csv --strict   # exit 3 if validation fails
```

More: [API reference](docs/API.md) · [runnable examples](examples/) · interactive docs at `/docs`.

## What you get back

```jsonc
{
  "data": {"invoice_number": "43777", "invoice_date": "2025-05-31", "total_amount": 2000.0, "line_items": [ ... ]},
  "fields": [{
    "path": "invoice_number", "value": "43777", "status": "extracted",
    "method": "deterministic:next_segment",
    "evidence": {"page": 1, "text": "Bill To: Invoice Number: 43777", "bbox": [536.98, 112.86, 562.0, 121.86]},
    "validation": {"status": "valid", "messages": []},
    "quality": {"kind": "heuristic", "score": 0.88, "level": "high", "signals": ["method=next_segment", "alias_rank=0"]}
  }, ...],
  "validation": {"schema_valid": true, "rules": [{"id": "totals_reconcile", "status": "passed", ...}], ...},
  "document": {"file_type": "pdf", "page_count": 1, "ocr_used": false, ...},
  "quality_note": "Quality scores are heuristic indicators ... not statistically calibrated probabilities."
}
```

## Supported documents

| Format | Notes | Tested |
|---|---|---|
| PDF with a text layer | text, words with positions, tables, page previews | yes |
| Scanned PDF | per-page OCR when a page has no text layer | yes |
| PNG, JPEG | OCR, previews | yes |
| DOCX | paragraphs and tables; no page geometry | yes |
| XLSX | sheets as tables | yes |
| CSV / TSV, TXT, HTML | text and tables; scripts and styles ignored | yes |

Not supported yet (clear `415` error): TIFF, GIF, WebP, BMP, legacy `.doc`/`.xls`, PPTX,
archives, password-protected PDFs. File types are detected from content, not from the name.

**Templates:** invoice, receipt, purchase order (P0); bank statement, resume, contract, utility
bill, shipping document, insurance document (P1). Each is a versioned JSON Schema with label
aliases and validation rules. Build your own in the schema builder or as a JSON file.

## Extraction modes

| Mode | Provider | Where data goes | Notes |
|---|---|---|---|
| `deterministic` (default) | none | nowhere | Label aliases, layout positions, patterns, table columns. Same input, same output |
| `local_ai` | `ollama`, `openai_compatible` | your machine or private network | Allowed in local-only mode |
| `cloud_ai` | `openai`, `anthropic`, `gemini` | the provider you configure | Needs `PERSISTORA_LOCAL_ONLY=false` and your key |

OCR uses [RapidOCR](https://github.com/RapidAI/RapidOCR) (ONNX, CPU, models bundled) by
default, with Tesseract as an option. Model-based extraction sends the document text inside
delimiters with instructions to treat it as data; returned values are grounded against the
document and then validated exactly like deterministic results.

## Benchmarks

Measured with `python -m benchmarks.run` on one laptop (8 logical CPUs, CPU only) on
**synthetic** documents generated by the same team that wrote the rules. Full report, method
and per-layout rows: [benchmarks/results/LATEST.md](benchmarks/results/LATEST.md).

| Path | Field F1 | Hallucination rate | Table rows correct | Latency p50 per document | Peak memory |
|---|---|---|---|---|---|
| Native PDF, deterministic (90 docs) | 99.2% | 0.0% | 100% | 0.027 s | 78 MB |
| Scanned PNG, deterministic + OCR (36 docs) | 99.1% | 0.0% | 100% | 4.4 s | 561 MB |
| Unfamiliar invoice wording (`invoice/holdout`, 2 docs) | **46.2%** | 0.0% | 100% | 0.039 s | |

The holdout row is the honest picture for new layouts: the deterministic engine leaves
fields empty rather than guessing, and AI modes exist for that case. Local and cloud AI modes
were not benchmarked for this release.

**Real receipts.** On 100 photographed Indonesian receipts (the public CORD v2 test split,
CC BY 4.0), the default local pipeline scores F1 71.4% on the total, 80.3% on the subtotal,
32.0% on tax and 63.8% on line-item amounts, 56.3% over all scored fields (measured
2026-12-07). These figures apply to this receipt type only. Method, failures and how to reproduce:
[benchmarks/results/CORD_RECEIPTS.md](benchmarks/results/CORD_RECEIPTS.md).

**Generated invoices from another team.** No real invoices have been measured yet. On 1,250
invoices from FATURA's test split (generated from 50 layouts by another research team; CC BY
4.0), field F1 is 98.6%, and 97.8% on the 25 layouts held out from development. Invoice
number, dates, currency, tax and total score 99.7–100%, and none of 1,050 totals was wrong.
The supplier name is the weakest field (91.9%; 88.4% on held-out layouts). These are clean,
machine-rendered invoices: expect lower accuracy on scans and photos. Details:
[benchmarks/results/INVOICES.md](benchmarks/results/INVOICES.md).

## Security and privacy

- Uploads are untrusted: content-based type detection, size, page, pixel, text and
  ZIP-expansion limits, XML entity protection, and each job runs in a separate process with a
  timeout and memory limit.
- Text inside a document is data, never instructions. The pipeline has no tool calling, and
  documents cannot trigger commands or network requests.
- Provider keys stay on the server and are redacted from errors and logs.
- API-key authentication with per-tenant isolation, on as soon as `PERSISTORA_API_KEYS` is set;
  wrong keys are rate-limited per address. Retention-based deletion.
- Answers only to allowed host names (localhost by default) and refuses state-changing
  requests from other web sites, so a malicious page cannot drive a server running on your
  machine. Upload size limits apply while the request streams in.
- Local-only by default: the default mode makes no network requests, and AI modes may reach
  only model servers on loopback or private addresses, never through a configured proxy,
  unless you allow cloud providers.
- No compliance certification is claimed. Self-hosting keeps data under your control; making
  your deployment compliant is your responsibility.

See [SECURITY.md](SECURITY.md) and the [threat model](docs/security/THREAT_MODEL.md).

## Limitations

- Real-document accuracy has been measured only on photographed Indonesian receipts (CORD v2,
  overall F1 56%). All other figures, invoices included, come from synthetic documents (ours,
  and FATURA's generated invoices). Expect lower accuracy on layouts you have not tuned
  aliases for. On invoices, supplier names are the known weak spot, and invoices with several
  tax lines are flagged for review rather than summed.
- Quality scores are heuristics, not calibrated probabilities.
- No handwriting recognition; OCR is tuned for printed Latin-script text.
- Multi-column scientific papers, charts, formulas and complex merged-cell tables are out of
  scope for this alpha.
- The built-in rate limiter is per process; use a reverse proxy for internet-facing setups.
- On Windows there is no per-job memory limit (the job timeout still applies).
- The Docker image and PostgreSQL support are verified in CI, not on every platform.
- The accounting CSV has not been imported into any accounting product. It is a generic
  format; a firm's own template is mapped with a profile file and is compatible only once a
  real import has been checked. Duplicate warnings are heuristic. Reviewer names are typed in;
  there are no user accounts or roles.
- An invoice that prints no currency is left out of the accounting CSV until a reviewer sets
  the currency (the client's default currency is offered, never applied automatically).
- Not yet used by a customer: no bookkeeping firm has run a batch through it. What is and is not
  tested: [docs/COMMERCIAL_READINESS.md](docs/COMMERCIAL_READINESS.md).

## Documentation

| Topic | |
|---|---|
| Architecture, diagrams and decisions | [docs/architecture](docs/architecture/README.md), [ADRs](docs/adr/README.md) |
| REST API | [docs/API.md](docs/API.md) (and `/docs` on a running server) |
| Bookkeeping firms: clients, batches, review, accounting CSV | [docs/pilot/BOOKKEEPING_QUICKSTART.md](docs/pilot/BOOKKEEPING_QUICKSTART.md), [accounting CSV](docs/exports/ACCOUNTING_CSV.md), [approved invoices CSV](docs/exports/APPROVED_INVOICES_CSV.md) |
| Configuration | [docs/CONFIGURATION.md](docs/CONFIGURATION.md) |
| Troubleshooting | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |
| Security | [SECURITY.md](SECURITY.md), [threat model](docs/security/THREAT_MODEL.md) |
| Dependencies and licences | [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) |
| Benchmarks | [benchmarks/](benchmarks/README.md) |
| Engineering report for this release | [docs/REPORT.md](docs/REPORT.md) |
| Commercial readiness: what is tested, score and blockers | [docs/COMMERCIAL_READINESS.md](docs/COMMERCIAL_READINESS.md) |
| Market research, strategy | [market research](docs/MARKET_RESEARCH.md), [growth](docs/GROWTH_STRATEGY.md), [business model](docs/BUSINESS_MODEL.md), [unit economics](docs/UNIT_ECONOMICS.md) |

## Screenshots

| Playground | Schema builder |
|---|---|
| ![Playground](docs/screenshots/playground.png) | ![Schema builder](docs/screenshots/schema-builder.png) |
| **Templates** | **Job history** |
| ![Templates](docs/screenshots/templates.png) | ![Jobs](docs/screenshots/jobs.png) |

## Roadmap and contributing

Next: measuring accuracy on permissioned pilot batches from bookkeeping firms, an import
mapping checked against a pilot firm's accounting system, webhooks, S3-compatible storage and
integrations (MCP, LangChain, LlamaIndex, n8n). See [ROADMAP.md](ROADMAP.md).

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). Please never attach real customer documents to issues.

## License

[Apache License 2.0](LICENSE). Copyright 2026 Persistora Labs. See [NOTICE](NOTICE) for
third-party attributions.
