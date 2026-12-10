# Configuration

All settings are environment variables with the prefix `PERSISTORA_`. They can also be put in a
`.env` file in the working directory (see [`.env.example`](../.env.example)). Values below are
the defaults from `src/persistora_extract/config.py`.

## Storage and server

| Variable | Default | Description |
|---|---|---|
| `PERSISTORA_DATA_DIR` | `./data` (`/data` in Docker) | Documents, previews and the SQLite database |
| `PERSISTORA_DATABASE_URL` | SQLite in the data dir | SQLAlchemy URL, e.g. `postgresql+psycopg://user:pass@host:5432/db` (needs the `postgres` extra) |
| `PERSISTORA_WEB_DIR` | none (`/app/web` in Docker) | Directory with the built web UI to serve at `/` |
| `PERSISTORA_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated origins allowed to call the API from a browser (empty in Docker) |
| `PERSISTORA_RETENTION_HOURS` | `0` | Delete documents, previews and results, and the files of past exports, after N hours; `0` keeps them. Export history records stay |
| `PERSISTORA_STAFF_SESSION_HOURS` | `12` | How long a staff sign-in (e-mail and password) lasts, 1–720 hours |
| `PERSISTORA_PUBLIC_URL` | none | The workspace address (e.g. `https://pilot.example.com`), for the invitation links `persistora-extract staff invite` prints; empty prints the path only |
| `PERSISTORA_EXPORT_PROFILES_FILE` | none | JSON file with accounting CSV profiles (column mappings) offered next to the built-in generic one; an invalid file stops the server at start. See [exports/ACCOUNTING_CSV.md](exports/ACCOUNTING_CSV.md) |
| `PERSISTORA_PILOT_CONTACT` | none | Where the public home page's **Request a pilot** button points: an e-mail address (opened as `mailto:`) or an `https://` URL such as a form or booking page. Empty, or any other value, hides the button (an unusable value logs a warning). Public: `GET /v1/public-info` returns it without an API key, with `auth_enabled`, `retention_hours` and `local_only` |
| `PERSISTORA_SUPPORT_CONTACT` | the pilot contact | Where the bookkeeper guide (`/guide/`) tells customers to report a wrong extraction, ask for a copy of their data or close their account: an e-mail address or an `https://` URL. Empty uses `PERSISTORA_PILOT_CONTACT`. Public, in `GET /v1/public-info` as `support_contact` |

`persistora-extract serve` takes `--host` (default `127.0.0.1`), `--port` (default `8000`),
`--web-dir` and `--workers` (job worker threads; overrides `PERSISTORA_WORKER_THREADS`). The
Docker image binds `0.0.0.0` inside the container; Compose publishes it on
`127.0.0.1` only. `serve` prints a warning (and still starts) when it binds a non-loopback address
or when `PERSISTORA_ALLOWED_HOSTS` names a non-loopback host while authentication is off.

## Security

| Variable | Default | Description |
|---|---|---|
| `PERSISTORA_LOCAL_ONLY` | `true` | Refuse every provider endpoint that is not loopback, private or link-local. While on, provider requests never use `HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY` or the system proxy (with `false` they do) |
| `PERSISTORA_AUTH_ENABLED` | `false`, or `true` when `PERSISTORA_API_KEYS` is set | Require an API key on `/v1` endpoints and `/metrics`. Setting `PERSISTORA_API_KEYS` turns it on; an explicit `PERSISTORA_AUTH_ENABLED=false` keeps it off (the server logs a warning at startup) |
| `PERSISTORA_API_KEYS` | none | Bootstrap keys `tenant:key,tenant2:key2` (hashed in memory); turns authentication on. Keys shorter than 16 characters log a warning. Or use `persistora-extract keys create` (with `PERSISTORA_AUTH_ENABLED=true`) |
| `PERSISTORA_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | Host names the server answers to (comma list; ports ignored; `*.example.com` matches subdomains; `*` turns the check off). Other `Host` headers get `400 invalid_host`. Add your hostname or LAN IP when the server is reached by another name, e.g. behind a reverse proxy. `/health` and `/ready` answer any Host |
| `PERSISTORA_RATE_LIMIT_PER_MINUTE` | `240` | Requests per minute per client IP (auth off) or tenant (auth on) |
| `PERSISTORA_AUTH_FAILURES_PER_MINUTE` | `10` | Requests with a wrong API key allowed per client IP per minute; after that every keyed request from that IP gets `429` until the budget refills (`0` turns it off). Requests without a key are not counted |

**Browser protection.** Besides the Host allow-list, `POST`, `PUT`, `PATCH` and `DELETE` requests
that carry an `Origin` header are refused with `403 cross_origin_blocked` unless the origin is the
server itself, is listed in `PERSISTORA_CORS_ORIGINS`, or its hostname is in
`PERSISTORA_ALLOWED_HOSTS` (a `*` entry does not count here). `Origin: null` is always refused.
Requests without `Origin` (curl, the SDK, scripts) are not affected. Request bodies are counted as
they arrive: anything beyond `PERSISTORA_MAX_UPLOAD_MB` plus 1 MB of multipart overhead gets
`413 file_too_large`, also for chunked uploads without `Content-Length`.

## Limits

| Variable | Default | Description |
|---|---|---|
| `PERSISTORA_MAX_UPLOAD_MB` | `25` | Maximum upload size |
| `PERSISTORA_MAX_PAGES` | `100` | Pages (or sheets) processed per document |
| `PERSISTORA_MAX_IMAGE_PIXELS` | `50000000` | Images larger than this are rejected before decoding |
| `PERSISTORA_MAX_ZIP_UNCOMPRESSED_MB` | `50` (was `200`) | DOCX/XLSX expansion limit (zip-bomb protection), checked at upload and again in the parser |
| `PERSISTORA_MAX_TEXT_CHARS` | `5000000` | Text extracted per document. DOCX and XLSX stop reading as soon as it is passed |
| `PERSISTORA_JOB_TIMEOUT_SECONDS` | `300` | Wall-clock limit per job; the job process is killed |
| `PERSISTORA_JOB_MEMORY_LIMIT_MB` | `4096` | Address-space limit of a job process on Linux/macOS (`0` = off). **Not applied on Windows** (see below) |

On Windows there is no per-job memory cap: a hostile document within the other limits can make a
job process use a lot of memory until the job timeout kills it. When you run the server natively on
Windows for more than one user, keep `PERSISTORA_MAX_UPLOAD_MB`, `PERSISTORA_MAX_PAGES` and
`PERSISTORA_MAX_ZIP_UNCOMPRESSED_MB` low, or run the Docker image (Linux), where the cap applies.

## Worker

| Variable | Default | Description |
|---|---|---|
| `PERSISTORA_WORKER_ENABLED` | `true` | Run the job worker in the server process |
| `PERSISTORA_WORKER_THREADS` | `2` | Jobs processed in parallel per server process |
| `PERSISTORA_ISOLATION` | `process` | `process` (child process per job, killable) or `thread` |
| `PERSISTORA_MAX_ATTEMPTS` | `3` | Attempts for retryable failures (exponential backoff, capped at 60 s) |
| `PERSISTORA_POLL_INTERVAL_SECONDS` | `0.5` | How often idle workers look for jobs |

## OCR and parsing

| Variable | Default | Description |
|---|---|---|
| `PERSISTORA_OCR_ENGINE` | `rapidocr` | `rapidocr` (bundled), `tesseract` (needs the binary) or `none` |
| `PERSISTORA_OCR_DPI` | `200` | Render resolution for OCR of PDF pages |
| `PERSISTORA_TESSERACT_CMD` | `tesseract` | Path to the Tesseract binary |
| `PERSISTORA_TESSERACT_LANG` | `eng` | Tesseract language(s), e.g. `eng+deu` |
| `PERSISTORA_DATE_ORDER` | `MDY` | Tie-breaker for ambiguous numeric dates such as `03/04/2024` (`MDY`, `DMY`, `YMD`) |

## AI providers (all optional)

Nothing is sent to a provider unless an extraction request names it. Cloud providers also need
`PERSISTORA_LOCAL_ONLY=false`.

| Variable | Default | Description |
|---|---|---|
| `PERSISTORA_PROVIDER_TIMEOUT_SECONDS` | `120` | Per request |
| `PERSISTORA_PROVIDER_MAX_RETRIES` | `2` | Retries on 429 and 5xx |
| `PERSISTORA_OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server (`http://ollama:11434` with the Compose profile) |
| `PERSISTORA_OLLAMA_MODEL` | `qwen3:4b` | Default model |
| `PERSISTORA_OPENAI_COMPATIBLE_BASE_URL` | none | Any OpenAI-compatible server (vLLM, llama.cpp, LM Studio, ...), e.g. `http://localhost:8080/v1` |
| `PERSISTORA_OPENAI_COMPATIBLE_API_KEY` | none | If the server needs one |
| `PERSISTORA_OPENAI_COMPATIBLE_MODEL` | none | Model name on that server |
| `PERSISTORA_OPENAI_API_KEY` | none | Enables `openai` |
| `PERSISTORA_OPENAI_BASE_URL` | `https://api.openai.com/v1` | |
| `PERSISTORA_OPENAI_MODEL` | `gpt-6-luna` | |
| `PERSISTORA_ANTHROPIC_API_KEY` | none | Enables `anthropic` |
| `PERSISTORA_ANTHROPIC_BASE_URL` | `https://api.anthropic.com` | |
| `PERSISTORA_ANTHROPIC_MODEL` | `claude-haiku-5-5` | |
| `PERSISTORA_GEMINI_API_KEY` | none | Enables `gemini` |
| `PERSISTORA_GEMINI_BASE_URL` | `https://generativelanguage.googleapis.com` | |
| `PERSISTORA_GEMINI_MODEL` | `gemini-3.5-flash-lite` | |

Default cloud model names were current list-price models on 2026-12-05 (see
`docs/MARKET_RESEARCH.md`); set your own with the `*_MODEL` variables or per request. Before
enabling a cloud provider, check its data-retention and training terms for your account tier.
