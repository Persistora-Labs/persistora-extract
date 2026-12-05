# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/) (Python packages use the PEP 440 spelling, e.g.
`0.1.0a1` for `v0.1.0-alpha.1`).

## [Unreleased]

### Added

- **Invoice review and approval** in the web UI and API. A **Review invoice** button on an
  invoice result opens a review screen: vendor, invoice number, invoice date, subtotal, tax and
  total with missing and failing fields first, the page with each value's evidence box, and
  validation re-run on the reviewed values. Corrections are stored apart from the extractor's
  result, with the field, previous value, new value, reviewer name and time. An invoice is
  approved by name; changing an approved value requires approval again. **Download approved
  CSV** exports one row per approved invoice. The existing exports are unchanged. Endpoints:
  `/v1/extractions/{id}/review` (see `docs/API.md`). Demo: `docs/pilot/REVIEW_DEMO.md`.
- **Real-document benchmark** on 100 photographed receipts from the public CORD v2 test split
  (CC BY 4.0): `uv run --group bench python -m benchmarks.cord`. It scores totals, tax and line
  items, checks where the evidence points, and compares two runs receipt by receipt. Report:
  `benchmarks/results/CORD_RECEIPTS.md`. The dataset is downloaded at a pinned revision and
  never committed.
- **Invoice baseline** on 1,250 generated invoices from 50 layouts, FATURA's test split (CC BY
  4.0; third-party synthetic, not real invoices): `uv run python -m benchmarks.fatura`. Field
  F1 is 90.5%, vendor name 57.8% and tax 0.0%. It also counts wrong values that passed
  validation (297 of 323, all names; no wrong total). Report: `benchmarks/results/INVOICES.md`.
- **Commercial roadmap** for a first paying bookkeeping firm (`ROADMAP.md`), with a founder
  interview script for paid 30-day pilots (`docs/pilot/INTERVIEW_SCRIPT.md`).

### Fixed

- Receipts in zero-decimal currencies such as Indonesian rupiah: item rows with whole amounts
  ("25.000", "16,500") are now read, "Rp" amounts parse and give currency IDR, and a totals
  line with an amount ends the item block even when no item row was read before it. On the
  CORD test split, overall F1 rose from 19.8% to 56.0%. Totals and payment lines can still be
  returned as items when the totals label is misread (see the report).

## [0.1.0-alpha.1] - 2026-12-05

First public alpha. Everything below is implemented and covered by automated tests; see
`docs/REPORT.md` for the test and benchmark runs behind this release.

### Added

- **Document parsing** for native PDF, scanned PDF, PNG, JPEG, DOCX, XLSX, CSV/TSV, TXT and HTML:
  text per page with line and word geometry (PDF and images), tables, key-value pairs, metadata,
  page previews and keyword-based document classification. File type is detected from content.
- **Local OCR** with RapidOCR (ONNX, CPU; Apache-2.0) by default, Tesseract as an optional
  engine, automatic per-page OCR for pages without a text layer.
- **Schema-driven extraction** from built-in templates or any JSON Schema (2020-12 subset), in
  three modes: `deterministic` (rules and layout, no AI), `local_ai` (Ollama or any
  OpenAI-compatible local server) and `cloud_ai` (OpenAI, Anthropic, Gemini; bring your own key).
- **Per-field results**: value, status, method, evidence (page, text, bounding box), validation
  messages and a *heuristic* quality score that is labelled as not calibrated. AI results are
  grounded against the document text; values that cannot be found are flagged, never silently
  kept as verified.
- **Validation**: JSON Schema validation, type normalisation (dates, amounts with US/EU
  separators, currencies) and cross-field rules (sums, line-item math, date order).
- **Nine templates**: invoice, receipt and purchase order (P0); bank statement, resume,
  contract, utility bill, shipping document and insurance document (P1).
- **REST API** (FastAPI, OpenAPI at `/docs`): documents, asynchronous extraction jobs with
  cancellation, results, manual corrections, JSON/CSV export, templates, saved schemas,
  settings, providers and bundled samples. Request IDs, idempotency keys, cursor pagination,
  per-client and per-tenant rate limits, a structured error envelope, `/health`, `/ready` and `/metrics`.
- **Durable job worker** backed by the database (SQLite or PostgreSQL) with heartbeats, automatic
  retries with backoff, stale-job recovery, timeouts, process isolation and data retention.
- **Optional API-key authentication** with per-key tenant isolation (`persistora-extract keys`).
- **Web UI** (Next.js static export served by the API): landing page with a live demo on bundled
  samples, playground with evidence highlighting on page previews, corrections and export,
  schema builder, template gallery, job history, results page, settings and quickstart.
- **CLI** (`persistora-extract parse|extract|serve|templates|keys|db`) and a **Python SDK**
  (`persistora-extract-sdk`, synchronous client).
- **Security controls**: upload size, page, pixel, text and ZIP-expansion limits; local-only
  network guard for AI providers; secrets redaction; filename sanitisation; CSV formula
  injection protection; security headers.
- **Benchmarks**: synthetic dataset generator for all templates and a benchmark runner with
  field, table, latency, throughput and memory metrics. Results in `benchmarks/results/`.
- **Deployment**: Docker image (non-root, read-only root filesystem), Docker Compose with
  optional PostgreSQL and Ollama profiles, `.env.example`, Makefile.
- **CI**: lint, tests on Linux/Windows/macOS and Python 3.11–3.13, PostgreSQL, Playwright
  end-to-end tests and a Docker smoke test.

### Known limitations

- Accuracy figures come from a synthetic dataset written by the same team as the rules; no
  public real-world benchmark has been run yet. The deterministic engine misses many fields on
  layouts with unfamiliar label wording (see the `invoice/holdout` benchmark row).
- Local and cloud AI modes are tested against recorded provider responses, not live models, in
  CI. They were not benchmarked for this release.
- Handwriting, rotated scans beyond small angles, multi-column scientific papers, charts and
  formulas are out of scope for this alpha.
- See [SECURITY.md](SECURITY.md) and `docs/security/THREAT_MODEL.md` for security limitations.

[Unreleased]: https://github.com/Persistora-Labs/persistora-extract/compare/v0.1.0-alpha.1...HEAD
[0.1.0-alpha.1]: https://github.com/Persistora-Labs/persistora-extract/releases/tag/v0.1.0-alpha.1
