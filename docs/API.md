# REST API

The server publishes an OpenAPI 3.1 document at `/openapi.json`, with interactive docs at
`/docs` (Swagger UI) and `/redoc`. This page explains the conventions and the main flow.
Runnable examples: [`examples/`](../examples/).

Base URL in the examples: `http://localhost:8000`.

## Conventions

| Topic | Behaviour |
|---|---|
| Versioning | All resources under `/v1`. Breaking changes get a new prefix. |
| Staff roles | With staff sign-in, each account is an owner, approver or preparer, for every client or only some; the server enforces it on every endpoint below. Another client's data answers `404`; a missing permission `403 permission_denied`. API keys keep full access except the team. See [ROLES_AND_ACCESS.md](ROLES_AND_ACCESS.md). |
| Auth | Off by default. On when `PERSISTORA_API_KEYS` is set (unless `PERSISTORA_AUTH_ENABLED=false` is set explicitly, which logs a warning) or with `PERSISTORA_AUTH_ENABLED=true`. Send `Authorization: Bearer <key>` or `X-API-Key: <key>`. Each key belongs to a tenant; you only see your tenant's data. More than `PERSISTORA_AUTH_FAILURES_PER_MINUTE` (10) wrong keys from one address answer `429 rate_limited`, even for a correct key, until the budget refills. With auth on, `/metrics` needs a key too. |
| Hosts and origins | The server answers only to the hosts in `PERSISTORA_ALLOWED_HOSTS` (default `localhost,127.0.0.1,[::1]`; ports ignored; `*` turns the check off); any other `Host` header gets `400 invalid_host`. `/health` and `/ready` answer any host. `POST`, `PUT`, `PATCH` and `DELETE` requests that carry an `Origin` header from another site get `403 cross_origin_blocked`; requests without `Origin` (curl, the SDK, scripts) are not affected. |
| Request IDs | Every response has `X-Request-ID`. Send your own `X-Request-ID` (1–128 characters from `A-Z a-z 0-9 _ . : -`) to correlate requests; anything else is replaced. |
| Errors | `{"error": {"code", "message", "request_id", "details"}}` with a stable `code` (table below). |
| Idempotency | `POST /v1/documents` and `POST /v1/extractions` accept `Idempotency-Key`. A repeat with the same body returns the original resource with `Idempotent-Replayed: true`; a different body with the same key returns `409 conflict`. |
| Pagination | List endpoints take `limit` (1–100) and `cursor`; responses are `{"object": "list", "data", "has_more", "next_cursor"}`. Newest first. |
| Rate limits | Per client IP (auth off) or per tenant (auth on), `PERSISTORA_RATE_LIMIT_PER_MINUTE` (240). Exceeding it returns `429 rate_limited` with `Retry-After`. |
| Async jobs | Extraction is asynchronous: `POST /v1/extractions` returns `202` with a job; poll `GET /v1/extractions/{id}` until `status` is `succeeded`, `failed` or `cancelled`. |
| Limits | Upload size, pages, image pixels, ZIP expansion (50 MB by default) and text length are limited (see [CONFIGURATION.md](CONFIGURATION.md)). Request bodies are counted as they arrive, so a chunked upload without `Content-Length` is also cut off with `413 file_too_large`. |

## Endpoints

| Method and path | Purpose |
|---|---|
| `GET /health` | Liveness: process is up |
| `GET /ready` | Readiness: database and storage reachable, and every worker thread alive and not stalled (`checks.worker_threads`); 503 otherwise |
| `GET /metrics` | Prometheus metrics (requests, latency, jobs) |
| `POST /v1/documents` | Upload a document (multipart field `file`) → `201` document |
| `GET /v1/documents` | List documents |
| `GET /v1/documents/{id}` | Document metadata |
| `GET /v1/documents/{id}/content` | Original bytes (sandboxed, `no-store`) |
| `GET /v1/documents/{id}/pages/{n}/image` | Rendered page preview (PNG) for PDFs and images |
| `DELETE /v1/documents/{id}` | Delete the document, previews and all its extractions |
| `POST /v1/extractions` | Queue an extraction → `202` job |
| `GET /v1/extractions` | List jobs; filter with `status` and `document_id` |
| `GET /v1/extractions/{id}` | Job status, stage, attempts, error, summary, and the document's `filename` and `file_type` |
| `POST /v1/extractions/{id}/cancel` | Cancel a queued or running job |
| `GET /v1/extractions/{id}/result` | Full result (data, fields, evidence, validation). With stored corrections, `corrected_data` and `corrected_validation` (schema and rule checks of the corrected values); `validation` stays the extractor's own |
| `PUT /v1/extractions/{id}/corrections` | Save corrected values `{"data": {...}}`, replacing earlier ones; checked against the schema and rules (the result reports what fails; it is stored anyway), original kept, changes logged in the review history. `NaN` and infinite numbers are refused with `422` |
| `GET /v1/extractions/{id}/export?format=json\|csv&corrected=true` | Download JSON or CSV (every field, extracted or corrected) |
| `GET /v1/extractions/{id}/review?profile=accounting` | Invoice review: reviewed values (problems first), validation re-run, unresolved issues, approval, history, the batch and client, possible duplicates, and readiness for an accounting export profile |
| `POST /v1/extractions/{id}/review/corrections` | Correct reviewed fields or enter accounting fields `{"changes": {"tax": 52.0, "account_code": "6100"}, "reviewer": "Dana"}` |
| `POST /v1/extractions/{id}/review/duplicates` | Decide on a possible duplicate `{"other_extraction_id": "ext_...", "decision": "duplicate" \| "not_duplicate", "reason": "...", "reviewer": "Dana"}` |
| `POST /v1/extractions/{id}/review/approve` | Approve `{"reviewer": "Dana", "acknowledge_issues": false, "expected_version": 3}` (`expected_version` optional; `409 review_changed` if the review changed) |
| `GET /v1/extractions/{id}/review/export?format=csv\|json` | Approved values only; `409 approval_required` until approved |
| `DELETE /v1/extractions/{id}` | Delete one extraction |
| `POST /v1/clients`, `GET /v1/clients`, `GET /v1/clients/{id}`, `PATCH /v1/clients/{id}` | Client workspaces of a firm: create `{"name", "accounting_system", "default_currency"}`, list, read, change |
| `DELETE /v1/clients/{id}` | Delete a client without batches; `409 client_has_batches` (with `details.batches`) until its batches are deleted or moved |
| `POST /v1/batches`, `GET /v1/batches?client_id=`, `GET /v1/batches/{id}`, `PATCH /v1/batches/{id}` | Batches of invoices: create `{"name": "...", "client_id": "cli_..."}` (client optional), list (all, one client's, or `client_id=none`), one batch with its items in review-queue order, counts and the next item to review; rename or move to a client |
| `POST /v1/batches/{id}/files` | Add one file (multipart `file`); `201` with the item, or `200` and `Batch-Duplicate: true` if the same content is already in the batch. A refused file is listed with its error. |
| `DELETE /v1/batches/{id}` | Delete the batch with every file uploaded to it: stored documents, extractions, reviews and approvals. Files still processing are stopped; other batches are not touched |
| `GET /v1/batches/{id}/items/{item_id}` | One item of a batch. A file whose document was deleted stays listed with state and queue `removed`, is counted in `counts.removed` (not `failed`) and is left out of exports |
| `POST /v1/batches/{id}/items/{item_id}/retry` | Extract a failed file again; `409 not_retryable` otherwise |
| `PUT /v1/batches/{id}/position` | Remember the item the reviewer opened last `{"item_id": "bit_..."}` |
| `GET /v1/batches/{id}/export/summary?profile=` | What the batch export would hold: approved rows and every file left out, with the reason; with `profile=accounting` also counts, every reason, the columns and the cells protected against formulas |
| `GET /v1/batches/{id}/export?profile=` | One CSV row per approved invoice of the batch; `409 nothing_approved` if none. With `profile=accounting` (or a custom profile), the [accounting CSV](exports/ACCOUNTING_CSV.md); `409 nothing_exportable` if no invoice qualifies |
| `POST /v1/batches/{id}/exports` | Export the batch and record it `{"profile": null, "allow_repeat": false}`: `201` with the export record (who, when, which invoices and approvals, checksum, `download_url`). `409 already_exported` (details: who exported which invoice, when) when an earlier export of the batch held some of these invoices and `allow_repeat` is not set. A retry (same `Idempotency-Key`, or the same caller and file within 10 minutes) returns the existing record with `200` |
| `GET /v1/exports?batch_id=`, `GET /v1/exports/{id}` | Export history, newest first: `exported_by` (`name`, `type` staff or api_key, `verified`), `items`, `repeated`, `downloads`, `file_available`. `GET .../export` calls are recorded too |
| `GET /v1/exports/{id}/download` | The exact file of a past export (counted, not a new export); `410 export_file_removed` after retention or batch deletion |
| `GET /v1/export-profiles` | The batch export formats: the default approved CSV and each accounting profile, with columns and required values. All answer `verified_import: false` |
| `GET /v1/templates`, `GET /v1/templates/{name}` | Built-in templates with schema and rules |
| `POST /v1/schemas`, `GET /v1/schemas`, `GET /v1/schemas/{id}`, `DELETE /v1/schemas/{id}` | Saved custom schemas |
| `GET /v1/settings` | Effective non-secret settings (limits, local-only, OCR engine) |
| `POST /v1/auth/sign-in` | Staff sign-in `{"email", "password"}`: a session token (`pss_…`) to send as `Authorization: Bearer`, valid `PERSISTORA_STAFF_SESSION_HOURS`. `401` for a wrong pair (same message for an unknown address). No API key needed |
| `POST /v1/auth/invitation`, `POST /v1/auth/accept-invite` | Show an invitation `{"token"}` (with its `role` and `role_label`), and set the password from it `{"token", "password"}` (once; 12+ characters) and sign in. Invitations are created by the firm's owner (`POST /v1/staff`) or an operator (`persistora-extract staff invite --role`) |
| `POST /v1/auth/sign-out`, `GET /v1/auth/me` | End this staff sign-in; who this request is from (`staff`, `api_key` or `local`), its tenant, `role`, `permissions`, `all_clients` and `clients` |
| `GET /v1/staff`, `POST /v1/staff` | Owners: the firm's team (role, clients, state, last sign-in); invite `{"email", "display_name", "role", "client_ids", "days"}` → `201` with the one-time `invitation.url` |
| `PATCH /v1/staff/{id}`, `POST /v1/staff/{id}/invitation` | Owners: change `{"role", "all_clients", "client_ids", "disabled"}` (`409 last_owner`, `409 cannot_disable_self`, `422 no_clients`); a new invitation link |
| `GET /v1/onboarding` | The firm's getting-started checklist (invite, client, upload, review, approve, export), counted within the caller's clients |
| `GET /v1/public-info` | No API key needed: the pilot contact link (`PERSISTORA_PILOT_CONTACT`, or `null`), the support contact (`PERSISTORA_SUPPORT_CONTACT`, else the pilot contact), `auth_enabled`, `retention_hours`, `local_only`. For the public home page and the guide |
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
review covers eight fields read from the document, `vendor_name`, `invoice_number`,
`invoice_date`, `due_date`, `currency`, `subtotal`, `tax` and `total_amount`, and three
**accounting fields** that only a reviewer enters: `account_code`, `tax_code` and
`description`. The web UI's **Review invoice** button on a result uses these endpoints.

```bash
curl http://localhost:8000/v1/extractions/ext_.../review
curl -H 'Content-Type: application/json' -d '{"changes": {"tax": 52.0}, "reviewer": "Dana"}' \
  http://localhost:8000/v1/extractions/ext_.../review/corrections
curl -H 'Content-Type: application/json' -d '{"reviewer": "Dana", "expected_version": 3}' \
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
- **Version and safe approval.** Every review response has `version`: the number of review
  events (corrections, entered values, duplicate decisions, approvals) recorded for the invoice.
  It only grows. Send the `version` you reviewed as `expected_version` when approving: if the
  invoice changed since, nothing is approved and the answer is `409 review_changed` with
  `details.current_version`; reload and approve again. Without `expected_version` approval
  behaves as before. Either way approval is atomic: it records the values current when it
  commits, and a correction that commits during the approval makes it fail with
  `review_changed` instead of approving stale values.
- **Approved CSV:** a header row and one row per invoice with the six fields (amounts with every
  decimal the value has and at least two: `10.005` stays `10.005`, `1234` is `1234.00`; never
  rounded), then `corrected_fields`, `approved_by`, `approved_at`, `document` and
  `extraction_id`. Cells a spreadsheet would read as a formula are prefixed with `'`, and so is
  any part of a cell after `;`, a tab or a line break; cells containing `;` or a tab are quoted.
  Negative amounts stay numbers. The JSON format adds the original values and the history.
- **Amounts are stored exactly or refused.** At most four decimals, and no more significant
  digits than a stored number keeps exactly (about 15): `99999999999999.99` is refused with
  `422 invalid_value` rather than saved as `...98`.
- **Reviewer names are typed in, not authenticated.** A reviewer name, a batch name and a
  duplicate decision's reason must not be blank (`422`); surrounding spaces are dropped. With API-key authentication, reviews are
  isolated per tenant like every other resource.
- **Where a value came from.** Each field has `origin` (`document` or `entered`) and
  `value_source`: `extracted` (as read), `corrected` (changed by a reviewer), `entered` (an
  accounting field a reviewer typed) or `empty`. Accounting fields are never filled in
  automatically; an empty `due_date` or accounting field is not an issue (`status: empty`).
- **Accounting fields** take text up to 100 characters (`account_code`, `tax_code`) or 500
  (`description`). `currency` must be a three-letter ISO 4217 code; it is stored upper case. The
  client's default currency is offered on the review screen when the invoice shows none, and is
  saved as the reviewer's correction only when the reviewer chooses it.
- **The approved CSV keeps its six columns.** Due date, currency and the accounting fields go
  into the [accounting CSV](exports/ACCOUNTING_CSV.md), not into the approved CSV, whose
  published columns are unchanged. Editing any reviewed or accounting field after approval
  withdraws the approval.
- **Context.** The review also returns `batch` and `client` (when the extraction belongs to a
  batch), `duplicates` and `duplicate_summary` (below), and `accounting`: whether the current
  values would go into the accounting export once approved, with `problems` listing why not.
  `?profile=` picks the profile (default `accounting`).

- **Field status** `check` means the extractor returned a value but doubts it (two names could
  be the supplier, two tax lines with different amounts); its reasons are in `review_reasons`
  and in `issues` as warnings, and they clear when a reviewer changes the value. Other reasons:
  a date that reads as day/month or month/day with nothing in the document to settle it; an
  amount whose separator could mean thousands or decimals; a currency code found only in
  running text (not next to an amount or after a currency or total label) or amounts printed in
  more than one currency; and a value an AI model returned that is not in the document text.

## Batches

A batch is one client's invoices for a period, reviewed one by one with the review endpoints
above and exported together.

```bash
curl -H 'Content-Type: application/json' -d '{"name": "Juniper Street Bakery", "default_currency": "USD"}' \
  http://localhost:8000/v1/clients
curl -H 'Content-Type: application/json' -d '{"name": "November 2026", "client_id": "cli_..."}' \
  http://localhost:8000/v1/batches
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
  and listed by the summary. `?profile=accounting` gives the [accounting CSV](exports/ACCOUNTING_CSV.md)
  instead; `?profile=approved` is the default file.

## Clients

A client is one of the firm's customers: a workspace for its batches, and the scope in which
duplicate invoices are looked for.

- `name` (1–200 characters) is unique within the tenant, ignoring case and extra spaces:
  a second client with the same name answers `409 client_exists` with `details.client_id`.
  `accounting_system` (up to 100 characters) is a note for the team; it does not choose the
  export format. `default_currency` is a three-letter code or `null`.
- `PATCH` changes only the keys sent; `null` clears an optional key. The response includes
  `batches`, the number of the client's batches.
- A batch without a client works as before. `PATCH /v1/batches/{id}` with `client_id` puts an
  existing batch under a client (or `null` takes it out); its files and approvals stay.
- **Clients are not access control.** Everyone with the tenant's API key sees every client of
  that tenant. Tenants (API keys) remain the security boundary: another tenant's clients,
  batches, reviews, documents and exports answer `404`, and duplicates are never looked for
  across tenants.

## Duplicate invoices

Each processed invoice in a batch is compared with the other invoices of the same client (all
its batches), or of the same batch when the batch has no client. Supplier names are compared
after ignoring case, accents, punctuation and legal forms (`Co.`, `Ltd`, `GmbH`...); invoice
numbers after ignoring case, spaces, punctuation and leading zeros (`INV-00042` = `inv 42`).

| Level | When |
|---|---|
| `likely` | same supplier and same invoice number |
| `possible` | same invoice number and the same total or date; or the same supplier, total and date |

This is a heuristic check, not proof: two genuine invoices can share these values, and a
duplicate with a misread number is missed.

- `GET .../review` lists `duplicates`: each match with its `level`, the `other` invoice
  (extraction, item, batch and file name), `signals` (supplier, number, date, currency, total:
  this invoice's value, the other's, and whether they are the same), the latest `decision` and
  whether it is `resolved`. In a batch, each item has a `duplicates` summary (`likely`,
  `possible`, `unresolved`, `marked_duplicate_of`) and the batch `counts.duplicates`.
- An invoice with an **unresolved likely** duplicate goes to the `check` group of the queue and
  is left out of accounting exports until someone decides.
- `POST .../review/duplicates` records the decision for the pair, with the reason and reviewer:
  `duplicate` (this invoice is the duplicate of the other: left out of accounting exports) or
  `not_duplicate` (both are genuine). A later decision on the same pair replaces it; the
  history keeps both. Only a current match can be decided (`409 not_a_duplicate_match`).
  Nothing is deleted: both files, extractions and reviews stay.
- The default approved CSV does not change: a duplicate decision does not remove an approved
  invoice from it.

Values are checked on input: amounts as plain numbers with at most four decimals (`52.0` or
`"52.00"`, no thousands separators; `12.34567` is refused rather than rounded), dates as
`YYYY-MM-DD`, text up to 500 characters. Anything else answers
`422 invalid_value` with `details.field`.

## Errors

| HTTP | `code` | Meaning |
|---|---|---|
| 422 | `invalid_request` | Malformed request or conflicting parameters; for body validation failures `details.errors` lists the fields |
| 400 | `provider_not_configured` | The provider has no URL or key configured |
| 400 | `invalid_host` | The `Host` header is not in `PERSISTORA_ALLOWED_HOSTS` |
| 403 | `cross_origin_blocked` | A `POST`/`PUT`/`PATCH`/`DELETE` from another site's page (`Origin` header not allowed) |
| 401 | `unauthorized` | Missing or invalid API key |
| 403 | `permission_denied` | The staff account's role cannot do this (`details.role`, `details.permission`); the message says whom to ask |
| 403 | `client_access_required` | An account limited to some clients asked for work that belongs to no client |
| 409 | `last_owner`, `cannot_disable_self` | The firm would be left without an active owner; an owner disabling themselves |
| 403 | `local_only_violation` | A cloud or public endpoint was requested in local-only mode |
| 404 | `not_found` | Unknown resource, or another tenant's resource |
| 409 | `conflict`, `result_not_ready` | State conflict (cancel a finished job, reused idempotency key, result not ready) |
| 409 | `review_not_available`, `unresolved_issues`, `review_blocked`, `approval_required` | Review not offered for this template; warnings not acknowledged or blocking issues left; approved export before approval |
| 409 | `review_changed` | The review changed since it was read (`expected_version` differs, or a correction committed during the approval); `details.current_version` |
| 422 | `invalid_value` | A reviewed value does not fit its field (`details.field` names it) |
| 409 | `client_exists` | A client with that name exists in this tenant (`details.client_id`) |
| 409 | `not_a_duplicate_match` | The duplicate decision names an invoice that is not a current match |
| 409 | `nothing_approved`, `nothing_exportable`, `not_retryable` | Batch export with no approved invoice, accounting export with no invoice that qualifies (`details` has the counts and reasons), retry of a file that did not fail |
| 422 | `unknown_export_profile` | `profile` names no export profile (`details.profiles` lists them) |
| 413 | `file_too_large` | Upload exceeds `PERSISTORA_MAX_UPLOAD_MB` (request bodies over that plus 1 MB, chunked or not) |
| 415 | `unsupported_file_type` | Content is not a supported format |
| 422 | `empty_document`, `limit_exceeded`, `invalid_schema` | Input rejected |
| 429 | `rate_limited` | Slow down; see `Retry-After`. Also after too many wrong API keys from one address |
| 502 | `provider_error` | The model provider failed or returned invalid output |

Job failures are reported on the job (`status: failed`, `error.code`), for example
`corrupt_document`, `encrypted_document`, `processing_timeout`, `ocr_unavailable`,
`provider_error`, `local_only_violation`.
