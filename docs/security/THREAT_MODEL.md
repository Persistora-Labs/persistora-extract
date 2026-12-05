# Threat model

Scope: Persistora Extract v0.1.0-alpha.1 (API server, worker, pipeline, web UI, CLI, SDK,
Docker image). Method: data-flow diagram plus STRIDE per trust boundary. Reviewed 2026-12-05
by the project maintainers; **no independent security audit has been performed.**

## Assets

| Asset | Why it matters |
|---|---|
| Uploaded documents and page previews | Often contain personal, financial or commercial data |
| Extraction results and corrections | Same sensitivity as the documents |
| Provider API keys (OpenAI, Anthropic, Gemini, OpenAI-compatible) | Billing and data access at the provider |
| Persistora API keys | Access to a tenant's documents |
| Availability of the service | Extraction is often part of a business workflow |
| Host system (files, network position) | The server parses untrusted native formats |

## Trust boundaries

```mermaid
flowchart LR
    U["Client<br/>(browser, SDK, curl)<br/>untrusted"] -->|"TB1: HTTP API<br/>auth, limits, validation"| API["API process"]
    D["Document content<br/>untrusted"] -.->|"carried in uploads"| API
    API -->|"TB2: job handoff<br/>bytes + spec"| C["Child process<br/>parsers, OCR, extraction"]
    API <--> DB[("Database")]
    API <--> FS[("Storage")]
    C -->|"TB3: outbound HTTP<br/>local-only guard"| M["Model provider<br/>local or cloud"]
    M -.->|"model output<br/>untrusted"| C
    OP["Operator<br/>(env vars, CLI)<br/>trusted"] --> API
```

- **TB1, client to API.** Clients and everything they send are untrusted, including filenames,
  declared content types, JSON Schemas and rules.
- **TB2, API to job process.** The document's bytes cross into native parsers (pdfminer,
  PDFium, Pillow, OpenCV, onnxruntime, lxml, openpyxl). The child process is the containment.
- **TB3, job to model provider.** The document text leaves the process; the response is
  untrusted model output.
- **The document content itself** is untrusted on every boundary, including text that looks
  like instructions.

## Threats and mitigations (STRIDE)

Status: **M** = mitigated and covered by an automated test, **P** = partially mitigated,
**A** = accepted risk or operator responsibility.

### Spoofing

| Threat | Mitigation | Status | Evidence |
|---|---|---|---|
| Unauthenticated access to an exposed server | `PERSISTORA_AUTH_ENABLED=true` with API keys (bootstrap keys from env, or keys created with `persistora-extract keys create`, revoked with `keys revoke`); keys stored as SHA-256 hashes; constant-time comparison for bootstrap keys | M (when enabled) | `test_auth_and_tenant_isolation`, `test_db_api_keys`, `test_keys_list_and_revoke_blocks_requests` |
| Auth disabled by default on a network-exposed deployment | Defaults bind to `127.0.0.1`; Compose publishes on loopback only; docs require auth and TLS before exposure | A | `docker-compose.yml`, SECURITY.md |
| API key theft from the browser | Key kept in `localStorage` of the operator's browser, sent only to the same origin; strict CSP without third-party script sources | P | CSP header test in `test_request_id_and_security_headers` |

### Tampering

| Threat | Mitigation | Status | Evidence |
|---|---|---|---|
| Path traversal through filenames | Filenames are display-only after sanitising; storage keys are generated IDs, validated, and resolved inside the storage root | M | `test_path_traversal_in_filename_is_neutralised`, `test_storage_rejects_traversal` |
| Type confusion (an executable renamed `.pdf`, a PDF declared as an image) | Type detected from content; declared type and extension ignored for binary formats | M | `test_content_wins_over_extension`, `test_rejects_unsupported`, `test_rejects_random_binary` |
| XML entity attacks in DOCX/XLSX (XXE, billion laughs) | python-docx parses with `resolve_entities=False`; openpyxl uses defusedxml; parse errors map to `corrupt_document` | M | `test_xlsx_external_entities_are_not_resolved` |
| Remote `$ref` in user schemas making the server fetch URLs | Only local `#` references allowed; size, depth and property-count limits | M | `check_user_schema`, schema error tests |
| CSV formula injection in exports opened in spreadsheets | Values starting with `=`, `+`, `-`, `@`, tab or CR are prefixed | M | `test_csv_export_neutralises_formulas` |
| Replayed or duplicated create requests | `Idempotency-Key` returns the original resource; a different body with the same key is a conflict | M | `test_idempotency` |

### Repudiation

| Threat | Mitigation | Status | Evidence |
|---|---|---|---|
| No trace of who did what | Every response carries `X-Request-ID` (also in error bodies); jobs record tenant, timestamps, attempts and worker ID; corrections are stored next to the original result, which is never overwritten | P | `test_request_id_and_security_headers`; access logs come from the reverse proxy or uvicorn |
| No tamper-proof audit log | Not implemented in the alpha | A | ROADMAP.md (review queue and audit trail) |

### Information disclosure

| Threat | Mitigation | Status | Evidence |
|---|---|---|---|
| Documents sent to a third-party AI service without consent | Local-only mode on by default; every provider request is checked (host resolved, must be loopback/private/link-local); redirects not followed; cloud providers rejected with `local_only_violation` | M | `test_cloud_provider_blocked_by_local_only`, `test_is_local_url`, provider guard tests |
| Provider keys leaked through API, UI or logs | Keys are `SecretStr`, never serialised; `/v1/settings` and `/v1/providers` report only "configured"; error messages and logs pass through a redaction filter | M | `test_redaction_patterns`, `test_logging_filter_scrubs`, provider status tests |
| Cross-tenant access | Every query filters by tenant; storage keys are tenant-prefixed; foreign IDs return 404 | M | `test_auth_and_tenant_isolation` |
| Documents kept longer than needed | `PERSISTORA_RETENTION_HOURS` deletes documents, previews and results; `DELETE` endpoints remove files and rows | M | `test_retention_deletes_expired_documents`, playground delete e2e test |
| Stored data readable by someone with disk access | Not encrypted by the application | A | Use volume/disk encryption |
| Uploaded HTML executing in the operator's browser | Original content is served with `Content-Security-Policy: default-src 'none'; sandbox`, `nosniff` and `Cache-Control: no-store`; the UI renders extracted text as text, never as HTML | M | content endpoint headers |
| Clickjacking of the UI | `X-Frame-Options: DENY`, `frame-ancestors 'none'` | M | security headers test |

### Denial of service

| Threat | Mitigation | Status | Evidence |
|---|---|---|---|
| Huge uploads | `PERSISTORA_MAX_UPLOAD_MB` (25) checked from `Content-Length` and again on the bytes | M | `test_upload_size_limit` |
| Decompression bombs (images, ZIP containers) | Pixel limit checked before decoding; ZIP entry count and total uncompressed size checked before extraction | M | `test_decompression_bomb_image_rejected_before_decode`, `test_zip_bomb_is_rejected` |
| Pathological PDFs (huge page counts, parser hangs) | Page limit; each job in a child process with a wall-clock timeout (killed) and, on Linux/macOS, an address-space limit | M | `test_process_timeout_kills_child`, `test_process_isolation_runs_job_in_child` |
| Request floods | In-memory per-IP and per-tenant rate limit (`PERSISTORA_RATE_LIMIT_PER_MINUTE`) | P | `test_rate_limit`; limit is per process, put a proxy in front for internet exposure |
| Queue flooding with many jobs | Rate limit applies; worker threads bound concurrency | P | No per-tenant queue quota yet |
| Very large spreadsheets and text | Cell and character caps | M | parser limits |

### Elevation of privilege

| Threat | Mitigation | Status | Evidence |
|---|---|---|---|
| Prompt injection in a document making the system run tools, commands or requests | The pipeline has no tool calling and no code paths that execute document content; the model can only return JSON; text sits in `<document>` delimiters with explicit instructions to treat it as data; instruction-like text is detected and reported as a warning | M | `test_injection_document_does_not_change_behaviour`, `test_instruction_detection` |
| Prompt injection changing extracted values | Every value is grounded against the document; ungrounded values are flagged and scored low; schema and cross-field rules still apply | P | LLM grounding tests in `tests/unit/test_providers.py`; cannot be fully prevented |
| Memory-safety bugs in native parsers (PDFium, Pillow, OpenCV, lxml) | Isolated child process, non-root container user, read-only root filesystem, dropped capabilities, `no-new-privileges`; Dependabot updates | P | Dockerfile, docker-compose.yml, CI Docker job |
| Container escape impact | Runs as UID 10001 without capabilities | P | CI checks `id -u` is not 0 |

## Residual risks and known limitations

1. **DNS rebinding** between the local-only host check and the connection could let a hostile
   DNS server redirect a provider request. Mitigation for strict environments: restrict egress
   with a firewall or network policy, and configure providers by IP address.
2. **Prompt injection can still alter values** returned by a model. Review fields flagged
   ungrounded or low quality; prefer deterministic mode for high-stakes fields.
3. **The rate limiter is in memory** and per process; it resets on restart and is not shared
   across replicas.
4. **No encryption at rest** by the application.
5. **Authentication is off by default** for local use.
6. **Malicious PDFs targeting PDFium or Pillow vulnerabilities** are contained, not prevented;
   keep the image updated.
7. **Model output is parsed as JSON only**, but a model on a compromised provider could return
   misleading values with fabricated evidence quotes that happen to occur in the document.

## Deployment hardening checklist

- [ ] Keep the default `PERSISTORA_LOCAL_ONLY=true` unless you have approved a cloud provider,
      and prefer providers or tiers that do not train on your data.
- [ ] Turn on authentication (`PERSISTORA_AUTH_ENABLED=true`) before any network exposure, and
      put a TLS-terminating reverse proxy in front.
- [ ] Set `PERSISTORA_RETENTION_HOURS` to the shortest period your process allows.
- [ ] Store `PERSISTORA_DATA_DIR` on an encrypted volume; back up the database.
- [ ] Restrict outbound network access of the container to the model endpoints you use.
- [ ] Keep the read-only root filesystem, dropped capabilities and non-root user from the
      Compose file.
- [ ] Rotate API keys (`persistora-extract keys create`, then `keys revoke <id>`), and keep provider keys in a secret
      store, not in images or code.
- [ ] Watch `/metrics` and logs for error spikes and rate-limit hits.

## Review cadence

Revisit this document for every minor release, when a new parser, provider or storage backend
is added, and after any security report.
