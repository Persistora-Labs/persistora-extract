# Architecture

Persistora Extract is a **modular monolith**: one Python package that runs as a single process
(API server plus background worker threads), with each job executed in a short-lived child
process. A database holds metadata and the job queue; a storage backend holds document bytes
and page previews. The web UI is a static export served by the same process. There is no
message broker, no cache server and no microservice. Decisions and their reasons are recorded
in the [ADRs](../adr/README.md).

## Design principles

1. **Documents are untrusted.** Validate before parsing, parse in an isolated process, treat
   text as data, never as instructions.
2. **Nothing leaves the machine unless configured.** Local-only mode is the default and is
   enforced on every outbound provider request.
3. **Every value is verifiable.** Fields carry evidence (page, text, bounding box), validation
   results and a heuristic quality indicator that says it is heuristic.
4. **Deterministic first.** A useful result without any AI model; models are optional
   accelerators for unfamiliar layouts.
5. **Small, replaceable stages.** Each pipeline stage is a plain function with explicit
   inputs and outputs.

## Components

```mermaid
flowchart LR
    subgraph Clients
        UI["Web UI<br/>(Next.js static export)"]
        SDK["Python SDK"]
        CLI["CLI"]
        HTTP["Any HTTP client"]
    end

    subgraph Server["persistora-extract serve (one process)"]
        API["FastAPI app<br/>auth · rate limits · idempotency<br/>request IDs · error envelope"]
        W["Job worker<br/>threads claim jobs from the DB"]
        STATIC["Static files<br/>(web UI)"]
    end

    subgraph Job["Child process per job"]
        P["Pipeline<br/>detect → parse → OCR → classify<br/>→ extract → validate"]
    end

    DB[("Database<br/>SQLite or PostgreSQL")]
    FS[("Storage<br/>local file system")]
    LLM["Optional model provider<br/>Ollama / OpenAI-compatible (local)<br/>OpenAI / Anthropic / Gemini (cloud, BYO key)"]

    UI --> STATIC
    UI & SDK & HTTP --> API
    CLI -->|"extract / parse (no server)"| P
    CLI -->|serve| API
    API --> DB
    API --> FS
    W --> DB
    W --> FS
    W -->|spawn, timeout, kill| P
    P -.->|"only in local_ai / cloud_ai mode,<br/>through the network guard"| LLM
```

| Module | Responsibility |
|---|---|
| `api/app.py`, `api/routes.py`, `api/deps.py`, `api/schemas.py` | HTTP layer: routing, auth and tenants, rate limiting, idempotency, request IDs, security headers, error envelope, OpenAPI |
| `worker.py` | Durable job execution: claim, heartbeat, retry with backoff, timeout, cancellation, process isolation, stale-job recovery, retention, page previews |
| `pipeline.py` | The extraction pipeline as plain functions (`run_parse`, `run_extraction`) used by the worker, the CLI and tests |
| `security/` | File-type detection, size and decompression limits, filename sanitising, network guard, secret redaction, instruction-like text detection |
| `parsers/` | PDF (pdfplumber + pypdfium2), images, DOCX/XLSX (python-docx, openpyxl), CSV/TXT/HTML; produce one `ParsedDocument` model |
| `ocr.py` | OCR engines (RapidOCR default, Tesseract optional) returning lines and words with boxes and confidences |
| `layout.py` | Line and segment grouping from word geometry |
| `classify.py` | Keyword-based document type classification |
| `extraction/deterministic.py`, `fields.py`, `kv.py`, `normalize.py` | Rule- and layout-based extraction: label aliases, value positions, tables, normalisation of dates, amounts and currencies |
| `extraction/llm.py`, `providers.py` | Model-based extraction: prompt with delimited document text, provider adapters, JSON parsing, grounding of every value against the document |
| `validation.py` | JSON Schema validation, cross-field rules, per-field validation status |
| `templates/` | Versioned built-in templates (schema + rules + keywords) |
| `export.py` | JSON and CSV export, with corrections applied and formula injection neutralised |
| `db/` | SQLAlchemy models and Alembic migrations |
| `storage.py` | Storage protocol and the local file-system implementation |
| `cli.py` | Typer CLI |
| `sdk/python` | Separate `persistora-extract-sdk` package (HTTP client only) |
| `apps/web` | Next.js app exported to static files |

## Extraction data flow

```mermaid
flowchart TD
    A["Upload bytes + filename"] --> B{"Size limit"}
    B -->|too large| X1["413 file_too_large"]
    B --> C["Content-based type detection<br/>magic bytes, ZIP inspection, text sniffing"]
    C -->|unknown / unsupported / bomb| X2["415 unsupported_file_type<br/>422 limit_exceeded / empty_document"]
    C --> D["Parser for the type"]
    D --> E{"Page has a text layer?"}
    E -->|"no, or ocr=force"| F["Render page → OCR<br/>(RapidOCR / Tesseract)"]
    E -->|yes| G["Words with boxes"]
    F --> G
    G --> H["Layout: lines, segments, tables, key-values"]
    H --> I["Classification (keywords)"]
    I --> J{"Mode"}
    J -->|deterministic| K["Aliases, positions, patterns,<br/>table column mapping"]
    J -->|local_ai / cloud_ai| L["Provider call with delimited text<br/>→ JSON → grounding against document"]
    K --> M["Normalise types<br/>(dates, amounts, currency)"]
    L --> M
    M --> N["JSON Schema validation"]
    N --> O["Cross-field rules<br/>(sums, line math, date order)"]
    O --> P["Per-field status, evidence,<br/>validation, heuristic quality"]
    P --> Q["Result JSON<br/>(+ CSV export, corrections)"]
```

The `ParsedDocument` model (`models.py`) is the contract between parsing and extraction:
pages with size and unit, lines and words with bounding boxes, OCR confidences, tables and
metadata. Formats without geometry (DOCX, XLSX, CSV, TXT, HTML) produce lines without boxes,
and the UI shows text instead of invented boxes.

## Asynchronous job sequence

```mermaid
sequenceDiagram
    autonumber
    participant C as Client (UI / SDK / curl)
    participant A as API
    participant DB as Database
    participant S as Storage
    participant W as Worker thread
    participant P as Child process

    C->>A: POST /v1/documents (multipart file)
    A->>A: size limit, type detection, filename sanitising
    A->>S: put {tenant}/{document_id}/original
    A->>DB: insert Document
    A-->>C: 201 document {id, file_type, ...}

    C->>A: POST /v1/extractions {document_id, template | schema, mode}
    Note over A: a repeated Idempotency-Key returns the same extraction
    A->>A: validate schema, provider and local-only policy
    A->>DB: insert Extraction (status=queued)
    A-->>C: 202 extraction {id, status: queued}

    loop poll interval
        W->>DB: claim next queued job (atomic update, attempts+1)
    end
    W->>S: get original bytes
    W->>P: spawn with bytes + spec + settings
    P->>P: parse → OCR → extract → validate
    P-->>W: progress messages, result or error
    W->>DB: heartbeat, progress stage
    alt success
        W->>S: put page previews
        W->>DB: status=succeeded, result
    else retryable error
        W->>DB: status=queued, next_attempt_at (backoff)
    else timeout or cancel
        W->>P: kill
        W->>DB: status=failed (processing_timeout) or cancelled
    end

    C->>A: GET /v1/extractions/{id}
    A-->>C: status, stage, error
    C->>A: GET /v1/extractions/{id}/result
    A-->>C: data, fields with evidence, validation
```

## Job lifecycle

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: claimed by a worker
    queued --> cancelled: cancel
    running --> succeeded
    running --> queued: retryable error, attempts left (backoff)
    running --> failed: permanent error, timeout, or attempts exhausted
    running --> cancelled: cancel (child process killed)
    running --> queued: worker died (no heartbeat), attempts left
    succeeded --> [*]
    failed --> [*]
    cancelled --> [*]
```

Jobs survive restarts because the queue is the database. A worker that dies leaves a job in
`running` without heartbeats; the maintenance loop requeues it (or fails it when attempts are
exhausted).

## Data model

```mermaid
erDiagram
    API_KEYS {
        string id
        string tenant_id
        string name
        string key_hash "SHA-256, raw key never stored"
        string prefix
        datetime revoked_at
    }
    DOCUMENTS {
        string id
        string tenant_id
        string filename "sanitised"
        string file_type
        int size_bytes
        string sha256
        int page_count
        int preview_pages
        datetime expires_at
    }
    EXTRACTIONS {
        string id
        string tenant_id
        string document_id
        string status
        string stage
        json spec "schema, rules, mode, provider"
        json result
        json corrected_data
        string error_code
        int attempts
        datetime heartbeat_at
        datetime next_attempt_at
        bool cancel_requested
    }
    SCHEMAS {
        string id
        string tenant_id
        string name
        json json_schema
        json rules
    }
    IDEMPOTENCY_RECORDS {
        string tenant_id
        string endpoint
        string key
        string request_hash "conflict if the body differs"
        string resource_id
    }
    DOCUMENTS ||--o{ EXTRACTIONS : "has"
```

Every row carries a `tenant_id`. With authentication enabled each API key maps to a tenant,
and every query filters by it; storage keys are prefixed by tenant. With authentication off,
everything belongs to the `default` tenant. (Column lists are abbreviated; see `db/__init__.py`.)

## Deployment

| Topology | How | Notes |
|---|---|---|
| Laptop / single server | `docker compose up -d` or `persistora-extract serve` | SQLite and local storage under `PERSISTORA_DATA_DIR` |
| Server with PostgreSQL | `docker compose --profile postgres up -d`, set `PERSISTORA_DATABASE_URL` | Several API instances can share one PostgreSQL; job claiming is an atomic update |
| With a local model | `docker compose --profile ollama up -d`, `PERSISTORA_OLLAMA_BASE_URL=http://ollama:11434` | Stays inside the private network, allowed in local-only mode |
| Library / batch | `persistora-extract extract` or `from persistora_extract.pipeline import run_extraction` | No server, no database |

Scaling options, in order: more worker threads (`PERSISTORA_WORKER_THREADS`), more replicas
against PostgreSQL with shared storage, a separate worker-only deployment
(`PERSISTORA_WORKER_ENABLED=false` on API replicas). An S3-compatible storage backend is on
the roadmap; the `Storage` protocol is the extension point.

## Extension points

- **Templates**: add `templates/<name>/v1.json` (schema, rules, keywords).
- **Providers**: implement the provider interface in `providers.py`; all HTTP goes through
  `make_http_client` so the local-only guard applies.
- **OCR engines**: add an engine in `ocr.py` returning words with boxes and confidences.
- **Parsers**: add a parser in `parsers/` producing a `ParsedDocument`, and its detection
  rule in `security/filetype.py`.
- **Storage**: implement the `Storage` protocol.
