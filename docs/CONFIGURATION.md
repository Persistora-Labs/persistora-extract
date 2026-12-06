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
| `PERSISTORA_RETENTION_HOURS` | `0` | Delete documents, previews and results after N hours; `0` keeps them |
| `PERSISTORA_EXPORT_PROFILES_FILE` | none | JSON file with accounting CSV profiles (column mappings) offered next to the built-in generic one; an invalid file stops the server at start. See [exports/ACCOUNTING_CSV.md](exports/ACCOUNTING_CSV.md) |

`persistora-extract serve` takes `--host` (default `127.0.0.1`), `--port` (default `8000`) and
`--web-dir`. The Docker image binds `0.0.0.0` inside the container; Compose publishes it on
`127.0.0.1` only.

## Security

| Variable | Default | Description |
|---|---|---|
| `PERSISTORA_LOCAL_ONLY` | `true` | Refuse every provider endpoint that is not loopback, private or link-local |
| `PERSISTORA_AUTH_ENABLED` | `false` | Require an API key on `/v1` endpoints |
| `PERSISTORA_API_KEYS` | none | Bootstrap keys `tenant:key,tenant2:key2` (hashed in memory). Or use `persistora-extract keys create` |
| `PERSISTORA_RATE_LIMIT_PER_MINUTE` | `240` | Requests per minute per client IP (auth off) or tenant (auth on) |

## Limits

| Variable | Default | Description |
|---|---|---|
| `PERSISTORA_MAX_UPLOAD_MB` | `25` | Maximum upload size |
| `PERSISTORA_MAX_PAGES` | `100` | Pages (or sheets) processed per document |
| `PERSISTORA_MAX_IMAGE_PIXELS` | `50000000` | Images larger than this are rejected before decoding |
| `PERSISTORA_MAX_ZIP_UNCOMPRESSED_MB` | `200` | DOCX/XLSX expansion limit (zip-bomb protection) |
| `PERSISTORA_MAX_TEXT_CHARS` | `5000000` | Text extracted per document |
| `PERSISTORA_JOB_TIMEOUT_SECONDS` | `300` | Wall-clock limit per job; the job process is killed |
| `PERSISTORA_JOB_MEMORY_LIMIT_MB` | `4096` | Address-space limit of a job process on Linux/macOS (`0` = off) |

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
