# REST API

The server publishes an OpenAPI 3.1 document at `/openapi.json`, with interactive docs at
`/docs` (Swagger UI) and `/redoc`. This page explains the conventions and the main flow.
Runnable examples: [`examples/`](../examples/).

Base URL in the examples: `http://localhost:8000`.

## Conventions

| Topic | Behaviour |
|---|---|
| Versioning | All resources under `/v1`. Breaking changes get a new prefix. |
| Auth | Off by default. With `PERSISTORA_AUTH_ENABLED=true`, send `Authorization: Bearer <key>` or `X-API-Key: <key>`. Each key belongs to a tenant; you only see your tenant's data. |
| Request IDs | Every response has `X-Request-ID`. Send your own `X-Request-ID` (1–128 characters from `A-Z a-z 0-9 _ . : -`) to correlate requests; anything else is replaced. |
| Errors | `{"error": {"code", "message", "request_id", "details"}}` with a stable `code` (table below). |
| Idempotency | `POST /v1/documents` and `POST /v1/extractions` accept `Idempotency-Key`. A repeat with the same body returns the original resource with `Idempotent-Replayed: true`; a different body with the same key returns `409 conflict`. |
| Pagination | List endpoints take `limit` (1–100) and `cursor`; responses are `{"object": "list", "data", "has_more", "next_cursor"}`. Newest first. |
| Rate limits | Per client IP (auth off) or per tenant (auth on), `PERSISTORA_RATE_LIMIT_PER_MINUTE` (240). Exceeding it returns `429 rate_limited` with `Retry-After`. |
| Async jobs | Extraction is asynchronous: `POST /v1/extractions` returns `202` with a job; poll `GET /v1/extractions/{id}` until `status` is `succeeded`, `failed` or `cancelled`. |
| Limits | Upload size, pages, image pixels, ZIP expansion and text length are limited (see [CONFIGURATION.md](CONFIGURATION.md)). |

## Endpoints

| Method and path | Purpose |
|---|---|
| `GET /health` | Liveness: process is up |
| `GET /ready` | Readiness: database and storage reachable, worker running |
| `GET /metrics` | Prometheus metrics (requests, latency, jobs) |
| `POST /v1/documents` | Upload a document (multipart field `file`) → `201` document |
| `GET /v1/documents` | List documents |
| `GET /v1/documents/{id}` | Document metadata |
| `GET /v1/documents/{id}/content` | Original bytes (sandboxed, `no-store`) |
| `GET /v1/documents/{id}/pages/{n}/image` | Rendered page preview (PNG) for PDFs and images |
| `DELETE /v1/documents/{id}` | Delete the document, previews and all its extractions |
| `POST /v1/extractions` | Queue an extraction → `202` job |
| `GET /v1/extractions` | List jobs; filter with `status` and `document_id` |
| `GET /v1/extractions/{id}` | Job status, stage, attempts, error, summary |
| `POST /v1/extractions/{id}/cancel` | Cancel a queued or running job |
| `GET /v1/extractions/{id}/result` | Full result (data, fields, evidence, validation) |
| `PUT /v1/extractions/{id}/corrections` | Save corrected values `{"data": {...}}`; validated, original kept, changes logged in the review history |
| `GET /v1/extractions/{id}/export?format=json\|csv&corrected=true` | Download JSON or CSV (every field, extracted or corrected) |
| `GET /v1/extractions/{id}/review` | Invoice review: reviewed values (problems first), validation re-run, unresolved issues, approval, history |
| `POST /v1/extractions/{id}/review/corrections` | Correct reviewed fields `{"changes": {"tax": 52.0}, "reviewer": "Dana"}` |
| `POST /v1/extractions/{id}/review/approve` | Approve `{"reviewer": "Dana", "acknowledge_issues": false}` |
| `GET /v1/extractions/{id}/review/export?format=csv\|json` | Approved values only; `409 approval_required` until approved |
| `DELETE /v1/extractions/{id}` | Delete one extraction |
| `POST /v1/batches`, `GET /v1/batches`, `GET /v1/batches/{id}` | Batches of invoices: create `{"name": "..."}`, list, and one batch with its items in review-queue order, counts and the next item to review |
| `POST /v1/batches/{id}/files` | Add one file (multipart `file`); `201` with the item, or `200` and `Batch-Duplicate: true` if the same content is already in the batch. A refused file is listed with its error. |
| `POST /v1/batches/{id}/items/{item_id}/retry` | Extract a failed file again; `409 not_retryable` otherwise |
| `PUT /v1/batches/{id}/position` | Remember the item the reviewer opened last `{"item_id": "bit_..."}` |
| `GET /v1/batches/{id}/export/summary` | What the batch export would hold: approved rows and every file left out, with the reason |
| `GET /v1/batches/{id}/export` | One CSV row per approved invoice of the batch; `409 nothing_approved` if none |
| `GET /v1/templates`, `GET /v1/templates/{name}` | Built-in templates with schema and rules |
| `POST /v1/schemas`, `GET /v1/schemas`, `GET /v1/schemas/{id}`, `DELETE /v1/schemas/{id}` | Saved custom schemas |
| `GET /v1/settings` | Effective non-secret settings (limits, local-only, OCR engine) |
| `GET /v1/providers` | Provider status: configured, blocked by local-only, default model. Never keys. |
| `GET /v1/samples`, `POST /v1/samples/{name}` | Bundled fictional samples; POST creates a document from one |

## Creating an extraction

```json
{
  "document_id": "doc_...",
  "template": "invoice",
  "mode": "deterministic",
  "ocr": "auto"
}
```

| Field | Values |
|---|---|
| `document_id` | from `POST /v1/documents` |
| one of `template`, `schema`, `schema_id` | built-in template name, an inline JSON Schema, or a saved schema ID |
| `rules` | optional cross-field rules (see the invoice template for examples) |
| `mode` | `deterministic` (default), `local_ai`, `cloud_ai`; inferred from `provider` when omitted |
| `provider` | `ollama`, `openai_compatible` (local); `openai`, `anthropic`, `gemini` (cloud) |
| `model` | provider model name; defaults from configuration |
| `ocr` | `auto` (pages without text), `force`, `off` |
| `max_pages` | process only the first N pages |
| `include_layout` | include lines and words with boxes in the result's `document` section |

Requests are checked before queuing: unknown template, invalid schema, unconfigured provider or
a cloud provider in local-only mode fail immediately with `4xx`.

## The result

```jsonc
{
  "object": "extraction_result",
  "extraction": {"mode": "deterministic", "template": "invoice", "template_version": "1.0.0", ...},
  "data": {"invoice_number": "43777", "total_amount": 2000.0, "line_items": [ ... ]},
  "fields": [
    {
      "path": "invoice_number",
      "value": "43777",
      "status": "extracted",                 // or "missing"
      "method": "deterministic:next_segment",
      "evidence": {"page": 1, "text": "Bill To: Invoice Number: 43777", "bbox": [536.98, 112.86, 562.0, 121.86]},
      "validation": {"status": "valid", "messages": []},
      "quality": {"kind": "heuristic", "score": 0.88, "level": "high", "signals": ["method=next_segment", "alias_rank=0"]},
      "grounded": null,                      // true/false for model modes
      "notes": []
    }
  ],
  "validation": {
    "schema_valid": true,
    "errors": [],
    "rules": [{"id": "totals_reconcile", "status": "passed", "expected": 2000.0, "actual": 2000.0, ...}],
    "summary": {"fields_total": 23, "fields_extracted": 21, "fields_missing": 2, "rules_passed": 4, ...}
  },
  "classification": {"label": "invoice", "method": "keyword_heuristic", ...},
  "document": {"file_type": "pdf", "page_count": 1, "ocr_used": false, "pages": [ ... ]},
  "warnings": [],
  "usage": null,                             // tokens and model for AI modes
  "timings_ms": {"parse": 440, "extract": 12, "validate": 0, "total": 454},
  "quality_note": "Quality scores are heuristic indicators ... not statistically calibrated probabilities."
}
```

`bbox` is `[x0, y0, x1, y1]` in the page's unit (`pt` for PDFs, `px` for images) with the origin
at the top left. Formats without geometry (DOCX, XLSX, CSV, TXT, HTML) have `bbox: null`.

## Reviewing an invoice

Extractions made with the `invoice` template can be reviewed and approved before export. The
review covers six fields: `vendor_name`, `invoice_number`, `invoice_date`, `subtotal`, `tax`
and `total_amount`. The web UI's **Review invoice** button on a result uses these endpoints.

```bash
curl http://localhost:8000/v1/extractions/ext_.../review
curl -H 'Content-Type: application/json' -d '{"changes": {"tax": 52.0}, "reviewer": "Dana"}' \
  http://localhost:8000/v1/extractions/ext_.../review/corrections
curl -H 'Content-Type: application/json' -d '{"reviewer": "Dana"}' \
  http://localhost:8000/v1/extractions/ext_.../review/approve
curl -OJ 'http://localhost:8000/v1/extractions/ext_.../review/export?format=csv'
```

- **The original is kept.** Reviewed values are stored next to the extractor's result, which
  never changes: `GET /result` returns both, and `GET /export?corrected=false` returns the
  original. Every change is appended to the review history with the field, previous value,
  new value, reviewer and time.
- **Validation runs again** on the reviewed values: the template's JSON Schema and its rules
  (totals reconcile, line items, dates). `fields` lists problems first.
- **Issues.** `blocking` issues (a required field empty, a value of the wrong type) prevent
  approval. `warning` issues (a failed rule, an optional field that was not found) must be
  fixed, or acknowledged with `"acknowledge_issues": true`; acknowledged issues are stored with
  the approval.
- **Status** is `not_reviewed`, `in_review`, `approved` or `changed_after_approval`. Any
  correction to a reviewed field after approval, through either corrections endpoint, withdraws
  the approval: the approved export answers `409 approval_required` until someone approves
  again.
- **Approved CSV:** a header row and one row per invoice with the six fields (amounts with two
  decimals), then `corrected_fields`, `approved_by`, `approved_at`, `document` and
  `extraction_id`. Cells a spreadsheet would read as a formula are prefixed with `'`. The JSON
  format adds the original values and the history.
- **Reviewer names are typed in, not authenticated.** With API-key authentication, reviews are
  isolated per tenant like every other resource.

- **Field status** `check` means the extractor returned a value but doubts it (two names could
  be the supplier, two tax lines with different amounts); its reasons are in `review_reasons`
  and in `issues` as warnings, and they clear when a reviewer changes the value.

## Batches

A batch is one client's invoices for a period, reviewed one by one with the review endpoints
above and exported together.

```bash
curl -H 'Content-Type: application/json' -d '{"name": "Juniper Street Bakery, November"}'   http://localhost:8000/v1/batches
curl -F file=@invoice-1.pdf http://localhost:8000/v1/batches/bat_.../files
curl http://localhost:8000/v1/batches/bat_...
curl http://localhost:8000/v1/batches/bat_.../export/summary
curl -OJ http://localhost:8000/v1/batches/bat_.../export
```

- **Queue order.** Items come back in the order a reviewer should open them: `must_fix` (a
  required value empty or invalid), `check` (a value missing, a rule failed or the extractor
  doubted a value), `failed`, `ready` (every check passes), `processing`, `approved`; upload
  order within each. `next_item_id` is the first one that still needs a reviewer.
- **Resume.** `last_item_id` is the item opened last (`PUT .../position`); the web UI returns
  there after a refresh or a restart. Corrections and approvals are the extraction's review,
  stored on the server.
- **Retry** creates a new extraction for that one file; the other files keep theirs. The same
  content added twice is one item.
- **Export.** The [approved invoices CSV](exports/APPROVED_INVOICES_CSV.md), the same columns as
  the single-invoice approved CSV, one row per approved invoice in upload order, with the values
  as approved. Not approved, changed after approval, failed and processing files are left out
  and listed by the summary.

Values are checked on input: amounts as plain numbers (`52.0` or `"52.00"`, no thousands
separators), dates as `YYYY-MM-DD`, text up to 500 characters. Anything else answers
`422 invalid_value` with `details.field`.

## Errors

| HTTP | `code` | Meaning |
|---|---|---|
| 422 | `invalid_request` | Malformed request or conflicting parameters; for body validation failures `details.errors` lists the fields |
| 400 | `provider_not_configured` | The provider has no URL or key configured |
| 401 | `unauthorized` | Missing or invalid API key |
| 403 | `local_only_violation` | A cloud or public endpoint was requested in local-only mode |
| 404 | `not_found` | Unknown resource, or another tenant's resource |
| 409 | `conflict`, `result_not_ready` | State conflict (cancel a finished job, reused idempotency key, result not ready) |
| 409 | `review_not_available`, `unresolved_issues`, `review_blocked`, `approval_required` | Review not offered for this template; warnings not acknowledged or blocking issues left; approved export before approval |
| 422 | `invalid_value` | A reviewed value does not fit its field (`details.field` names it) |
| 413 | `file_too_large` | Upload exceeds `PERSISTORA_MAX_UPLOAD_MB` |
| 415 | `unsupported_file_type` | Content is not a supported format |
| 422 | `empty_document`, `limit_exceeded`, `invalid_schema` | Input rejected |
| 429 | `rate_limited` | Slow down; see `Retry-After` |
| 502 | `provider_error` | The model provider failed or returned invalid output |

Job failures are reported on the job (`status: failed`, `error.code`), for example
`corrupt_document`, `encrypted_document`, `processing_timeout`, `ocr_unavailable`,
`provider_error`, `local_only_violation`.
