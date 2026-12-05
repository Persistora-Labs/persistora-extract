# Persistora Extract: engineering report for v0.1.0-alpha.1

Date: 2026-12-05. Every number in this report was measured in this project or is cited from a
file in the repository. Where something was not done or not verified, the report says so.

## 1. Repository

<https://github.com/Persistora-Labs/persistora-extract> (public, Apache-2.0), default branch
`main`. Description and topics set (`document-ai`, `document-extraction`, `ocr`, `pdf`,
`structured-data`, `ai`, `python`, `fastapi`, `self-hosted`, `json-schema`). The existing
Persistora DB repository was not touched, and Persistora DB is not a dependency.

## 2. Architecture summary

A modular monolith in one Python package ([architecture](architecture/README.md),
[ADRs](adr/README.md)):

- **API** (FastAPI): documents, async extraction jobs, results, corrections, exports, templates,
  saved schemas, settings, providers, samples. Auth with per-tenant isolation, rate limits,
  idempotency keys, cursor pagination, request IDs, one error envelope, OpenAPI.
- **Worker**: the database is the queue (SQLite or PostgreSQL). Atomic claiming, heartbeats,
  retries with backoff, stale-job recovery, cancellation, retention. Each job runs in a spawned
  child process with a timeout and (Linux/macOS) a memory limit.
- **Pipeline**: content-based type detection and limits → parsers (pdfplumber/pypdfium2,
  Pillow, python-docx, openpyxl, CSV/TXT/HTML) → per-page OCR (RapidOCR; Tesseract optional)
  → layout → keyword classification → extraction (deterministic or model-based with
  grounding) → normalisation → JSON Schema validation → cross-field rules → per-field evidence
  and heuristic quality.
- **Web UI**: Next.js static export served by the API (also bundled into release wheels).
- **CLI** (Typer) and **Python SDK** (separate package, httpx).

## 3. Repository structure

```
src/persistora_extract/      API, worker, pipeline, parsers, OCR, extraction, validation,
  api/ parsers/ extraction/  security, storage, DB + Alembic migrations, templates, samples, CLI
  security/ db/ templates/
sdk/python/                  persistora-extract-sdk (HTTP client)
apps/web/                    Next.js + TypeScript + Tailwind UI, Playwright e2e tests
tests/unit, tests/integration, tests/fixtures   pytest suites and synthetic fixtures
benchmarks/                  synthetic data generator, runner, recorded results
examples/                    curl, Python SDK, JavaScript, custom schema
scripts/                     smoke test, UI bundling, fixture generation
docs/                        architecture, ADRs, API, configuration, troubleshooting, security,
                             dependencies, market research, growth, business model, unit
                             economics, release notes, this report
.github/                     CI, release workflow, Dependabot, issue and PR templates
Dockerfile, docker-compose.yml, .env.example, Makefile
```

Size: about 9,600 lines of Python (package, SDK, benchmarks, scripts, examples), 2,100 lines
of Python tests in 19 files, 3,400 lines of TypeScript/TSX.

## 4. Feature matrix

| Area | Feature | State |
|---|---|---|
| Input | PDF (native, scanned), PNG, JPEG, DOCX, XLSX, CSV/TSV, TXT, HTML | implemented, tested |
| Input | Content-based detection; size, page, pixel, text, ZIP limits; XML entity protection | implemented, tested |
| OCR | RapidOCR default, Tesseract optional, auto/force/off per request | implemented; RapidOCR tested and benchmarked; Tesseract integration unit-tested with a fake process, real binary tested in one CI job (not installed locally) |
| Extraction | Deterministic mode (aliases, positions, patterns, header blocks, tables) | implemented, tested, benchmarked |
| Extraction | `local_ai` (Ollama, OpenAI-compatible), `cloud_ai` (OpenAI, Anthropic, Gemini) | implemented; tested with mocked HTTP only; no live model run |
| Extraction | Grounding of model values, hallucination flag | implemented, tested (mocked) |
| Validation | JSON Schema, type normalisation, cross-field rules, per-field status | implemented, tested |
| Results | Evidence (page, text, bbox), heuristic quality with explicit note | implemented, tested |
| Results | Corrections (original kept), JSON and CSV export (formula-safe) | implemented, tested (API and e2e) |
| Templates | 9 templates (3 P0, 6 P1), versioned | implemented, tested on samples, benchmarked |
| API | Async jobs, cancel, idempotency, pagination, rate limits, request IDs, errors, OpenAPI, health/ready/metrics | implemented, tested |
| API | API keys (bootstrap and DB-stored, list/revoke), tenant isolation | implemented, tested |
| Worker | DB queue, retries/backoff, stale recovery, process isolation, timeouts, retention | implemented, tested |
| Storage | Local file system; SQLite and PostgreSQL | SQLite tested locally; PostgreSQL in CI (section 7) |
| Web | Landing with live demo, playground, evidence preview, corrections, export, schema builder, templates, jobs, results, settings, quickstart | implemented, 8 Playwright tests |
| CLI | parse, extract (json/data/csv, --strict), serve, templates, keys, db | implemented, tested |
| SDK | Sync client: upload, extract, wait, result, correct, export, schemas, templates | implemented, tested (incl. against a real server) |
| Deploy | Docker image (non-root, read-only rootfs), Compose with PostgreSQL/Ollama profiles | implemented; verified in CI only (no Docker locally) |
| Not built | Review queue, webhooks, batch API, S3 storage, integrations, confidence calibration, hybrid routing | roadmap |

## 5. Supported document formats

| Format | Parser | Geometry | Tested with |
|---|---|---|---|
| PDF, text layer | pdfplumber + pypdfium2 | words, lines, boxes; previews | fixtures, 90 benchmark documents |
| PDF, scanned | pypdfium2 render + OCR | OCR boxes; previews | fixtures, samples |
| PNG, JPEG | Pillow + OCR | OCR boxes; previews | fixtures, 36 benchmark documents |
| DOCX | python-docx | none (one logical page) | fixture |
| XLSX | openpyxl (defusedxml) | none (sheet = page) | fixture, XXE test |
| CSV / TSV | csv | none | fixtures |
| TXT, HTML | built-in | none | fixtures |

Rejected with explicit errors: TIFF, GIF, WebP, BMP, legacy Office, PPTX, archives,
executables, encrypted PDFs, empty files.

## 6. Extraction providers

| Provider | Mode | Allowed in local-only mode | Verification |
|---|---|---|---|
| none (deterministic) | `deterministic` | yes | tests and benchmarks |
| Ollama | `local_ai` | yes (local/private address) | mocked HTTP tests; not run against a live server (no Ollama on the build machine) |
| OpenAI-compatible server | `local_ai` | yes if local/private | mocked HTTP tests |
| OpenAI (`json_schema` structured output) | `cloud_ai` | no | mocked HTTP tests |
| Anthropic (forced tool call) | `cloud_ai` | no | mocked HTTP tests |
| Gemini (response schema, with fallback) | `cloud_ai` | no | mocked HTTP tests |

No paid API was called during development, testing or benchmarking.

## 7. Test execution results

Local (Windows 11, Python 3.12.10, 2026-12-05):

| Suite | Result |
|---|---|
| `pytest` (unit + integration, including OCR and process isolation) | **214 passed**, 1 skipped (real Tesseract: binary not installed), 0 failed |
| `ruff check` / `ruff format --check` | clean |
| Web: `tsc --noEmit`, `next build` | clean |
| Playwright e2e (real server, Edge) | **8 passed**, 1 skipped (screenshot generator, opt-in) |
| Smoke test against a local server | passed (UI, native PDF, OCR) |
| Release wheel installed in a clean venv, server started from it, smoke test | passed |
| Python, JavaScript examples against a local server | ran successfully |

GitHub Actions CI on the pushed `main` (run 47492634107, commit `16e9ddb`):

| Job | Result |
|---|---|
| Lint (`ruff check`, `ruff format --check`) | passed |
| Tests, Ubuntu, Python 3.11 / 3.13 | 214 passed, 1 skipped (Tesseract not installed there) |
| Tests, Ubuntu, Python 3.12 (Tesseract installed) | **215 passed**, including the real-Tesseract test |
| Tests, Windows, Python 3.12 / macOS, Python 3.12 | 214 passed, 1 skipped |
| Line coverage of `persistora_extract` | **91%** (4,331 statements, 407 missed) |
| PostgreSQL 17 integration tests | 52 passed |
| Web: typecheck, build, Playwright e2e (Chromium) | 8 passed |
| Docker: build, run with read-only root filesystem and all capabilities dropped, smoke test, `examples/curl.sh`, non-root check | passed |

All jobs also passed on the previous run (47492156729). Each test job reports two deprecation
warnings from third-party packages (FastAPI's telemetry module importing a deprecated
OpenTelemetry API, and Starlette's test client about `httpx`); neither affects the product.
Python 3.13 had reported 22 unclosed SQLite connections from engines that were never
disposed; those were fixed in `16e9ddb` and this run reports none.

## 8. Benchmark results

From [benchmarks/results/LATEST.md](../benchmarks/results/LATEST.md) (seed 2026, one laptop,
8 logical CPUs, CPU only, synthetic documents):

| Mode | Docs | Field P / R / F1 | Hallucination | Table rows correct | Schema valid | p50 / p95 latency | Throughput | Peak RSS |
|---|---|---|---|---|---|---|---|---|
| Deterministic, native PDF | 90 | 100.0 / 98.4 / 99.2% | 0.0% | 100% | 97.8% | 0.027 / 0.071 s | 1,531 pages/min | 78 MB |
| Deterministic + OCR, scanned PNG | 36 | 99.1 / 99.1 / 99.1% | 0.0% | 100% | 100% | 4.42 / 8.85 s | 12.4 pages/min | 561 MB |
| `invoice/holdout` (unfamiliar wording) | 2 | F1 46.2%, 70% fields missing | 0.0% | 100% | | 0.039 s | | |
| Local AI, cloud AI | | **not run** (no Ollama; cloud needs explicit opt-in and money) | | | | | | |

Limits: synthetic data written by the same team as the rules (upper bound for known
layouts); no public real-world dataset evaluated yet.

## 9. Security review

Summary of [the threat model](security/THREAT_MODEL.md) and [SECURITY.md](../SECURITY.md):

- Mitigated and tested: type confusion, path traversal, decompression and ZIP bombs, XML
  entity attacks (XXE regression test added during this review, plus `defusedxml`), oversized
  uploads, remote `$ref`, CSV formula injection, cross-tenant access, key leakage (redaction),
  outbound data leaks (local-only guard), prompt injection triggering actions (no tool calling
  exists), hung or crashing parsers (process isolation with kill), clickjacking and content
  sniffing (headers), uploaded HTML (sandboxed CSP on content download).
- Changes made during the review: configurable per-job memory limit; `keys list` / `keys revoke`
  commands; XLSX parse errors mapped to `corrupt_document`.
- Residual risks: DNS rebinding against the local-only check, prompt injection altering values
  (flagged, not prevented), in-memory per-process rate limiting, no encryption at rest, auth off
  by default for local use, native-parser memory-safety bugs (contained, not prevented).
- No independent audit. No compliance certification claimed.

## 10. Dependency and licence review

[docs/DEPENDENCIES.md](DEPENDENCIES.md): 70 Python runtime packages reviewed from the lockfile.
No GPL or AGPL in the runtime. PyMuPDF (AGPL) deliberately avoided. Weak copyleft, used
unmodified: psycopg (LGPL-3.0, optional extra), FFmpeg inside the OpenCV wheel (LGPL-2.1),
certifi and tqdm (MPL-2.0). OCR models: PP-OCR ONNX models bundled by RapidOCR, Apache-2.0
upstream. Web: the shipped static bundle contains only MIT code (Next.js, React); LGPL `sharp`
and CC-BY `caniuse-lite` are build-time only.

## 11. Screenshots

Generated from the running app by `apps/web/e2e/screenshots.spec.ts` (fictional documents):
[landing](screenshots/landing.png), [scanned invoice result with evidence](screenshots/result-scanned-invoice.png),
[playground](screenshots/playground.png), [schema builder](screenshots/schema-builder.png),
[templates](screenshots/templates.png), [job history](screenshots/jobs.png),
[settings](screenshots/settings.png).

## 12. Docker quick start

```bash
git clone https://github.com/Persistora-Labs/persistora-extract && cd persistora-extract
docker compose up -d                          # http://localhost:8000 (SQLite, local-only)
docker compose --profile postgres up -d       # plus PostgreSQL (set PERSISTORA_DATABASE_URL)
docker compose --profile ollama up -d         # plus a local Ollama server
```

The image was not built on the development machine (no Docker there); CI builds it, runs it
with a read-only root filesystem and no capabilities, checks it is non-root, and runs the
smoke test and the curl example against it (section 7).

## 13. API, SDK and CLI examples

See [API.md](API.md) and [examples/](../examples/). In short:

```bash
curl -F file=@invoice.pdf http://localhost:8000/v1/documents
curl -H 'Content-Type: application/json' -d '{"document_id":"doc_...","template":"invoice"}' http://localhost:8000/v1/extractions
curl http://localhost:8000/v1/extractions/ext_.../result
persistora-extract extract invoice.pdf --template invoice --format data
```

```python
from persistora_extract_sdk import PersistoraClient
with PersistoraClient("http://localhost:8000") as c:
    print(c.extract_file("invoice.pdf", template="invoice")["data"])
```

## 14. Known bugs and limitations

- Deterministic extraction misses fields on unfamiliar label wording (holdout F1 46.2%).
- AI modes are verified only against mocked provider responses; no live model was run.
- Quality scores are heuristic, not calibrated.
- Process isolation costs about 1.0 s per job on Windows (spawn + imports), which dominates
  small native PDFs (ADR 0010). A warm process pool would fix this.
- The rate limiter is per process and in memory; there is no per-tenant queue quota.
- No handwriting, non-Latin OCR tuning, complex merged-cell tables or multi-column papers.
- Mermaid diagrams were reviewed by hand; rendering was not machine-checked locally.
- `pip install .` from a source checkout serves the API only unless the UI is built and
  bundled (`scripts/bundle_web.py`); release wheels include the UI.
- Not on PyPI or a container registry yet (names `persistora-extract` and
  `persistora-extract-sdk` are unregistered on PyPI as of 2026-12-05).

## 15. Estimated infrastructure and inference costs

From [UNIT_ECONOMICS.md](UNIT_ECONOMICS.md) (measured throughput plus labelled assumptions,
e.g. $0.04 per vCPU-hour, 50% utilisation, conservative 8 vCPUs per process):

| Path | Cost per 1,000 pages (all-in planning value) |
|---|---|
| Native PDF, deterministic | about $0.20 (compute $0.007) |
| Scanned, OCR | about $1.05 (compute $0.11–$0.86 depending on cores used) |
| Cheap cloud LLM pass-through (luna/haiku class) | +$0.35 |
| Mid-tier cloud LLM | +$7.00 |
| Local model on CPU / GPU (unmeasured estimate) | +$10.67 / +$2.78 |

Self-hosted users pay only their own compute; with bring-your-own-key, model costs go directly
to their provider. No paid infrastructure was created for this project.

## 16. Competitive differentiation

Based on [MARKET_RESEARCH.md](MARKET_RESEARCH.md): commercial parsers put on-prem/VPC behind
enterprise contracts; Persistora Extract is self-hosted first. It works without any model,
gives evidence and validation for every value, flags ungrounded model output, keeps an
end-to-end permissive dependency tree, and enforces local-only networking by default. Where it
is weaker today: accuracy on varied real-world layouts and maturity, compared with cloud
document APIs and established open-source parsers. The landing page says so.

## 17. Commercial opportunities

[BUSINESS_MODEL.md](BUSINESS_MODEL.md): open-source core plus optional services. The most
likely first revenue is support for self-hosted deployments in regulated mid-market teams;
hosted tiers ($19 / $49 / $149 hypotheses with proposed 2,000 / 7,500 / 30,000 page quotas)
model at 74–87% gross margin for deterministic and OCR processing, but are unvalidated.
Nothing is for sale, no billing exists, and nine hypotheses (H1–H9) must be tested with
customers first.

## 18. Prioritised next ten features

1. Real-world benchmark on licensed public datasets (FUNSD, CORD, SROIE after licence review).
2. Hybrid routing: deterministic first, a local model only for missing or failed fields, with
   per-document policy on what may leave the network.
3. Live local-model benchmark (Ollama, several sizes) on CPU and GPU.
4. Review queue for low-quality or rule-failing fields, with an audit trail.
5. Learn label aliases from corrections (opt-in, stored per tenant).
6. Webhooks for job completion (signed, retried).
7. Batch upload and JSONL/CSV batch export.
8. S3-compatible storage backend.
9. MCP server exposing extraction as a tool (local-only by default).
10. Warm worker process pool and per-tenant queue quotas.

## 19. Release readiness assessment

| Check | State |
|---|---|
| Vertical slice works end to end (UI, API, SDK, CLI) | yes, verified locally |
| Automated tests pass locally | yes (214 Python, 8 e2e) |
| CI green on `main` | yes (run 47492634107: all 10 jobs passed) |
| Docker image builds and passes smoke test | yes, in CI (no Docker on the build machine) |
| Documentation, licence review, threat model, release notes | yes |
| Honest benchmark published | yes (synthetic only, stated) |
| Tag `v0.1.0-alpha.1` and GitHub release | prepared, not created: waiting for owner decision |
| PyPI and container registry publishing | not configured: needs a PyPI trusted publisher and owner approval |
| Private vulnerability reporting and Discussions (linked from SECURITY.md and issue templates) | disabled: needs owner decision |

Verdict: ready for a clearly labelled alpha once the owner approves the release.
Not ready for production use with sensitive data without the hardening checklist in the threat
model.

## 20. Recommended next development prompt

> Continue Persistora Extract from v0.1.0-alpha.1 (read README.md, ROADMAP.md, docs/REPORT.md and
> docs/architecture first). Goal for v0.2.0-alpha.1: measurable accuracy on real documents.
> (1) Review the licences of FUNSD, CORD and SROIE, add adapters for those that allow it to
> `benchmarks/`, map their labels to our templates, and publish results whatever they show.
> (2) Implement hybrid routing: run deterministic extraction first and send only missing or
> rule-failing fields to a configured local model, with a per-request policy that forbids
> cloud providers for documents classified as sensitive; ground and validate as today.
> (3) Benchmark `local_ai` with Ollama (two model sizes, CPU) and record latency, memory and
> accuracy. (4) Add a warm worker process pool. Keep all existing tests green, add tests for
> every change, never call paid APIs in CI, and do not claim numbers you did not measure.
