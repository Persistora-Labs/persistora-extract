# Troubleshooting

Start with the two health endpoints and the job's error code:

```bash
curl -s http://localhost:8000/ready      # {"status": "ready", "checks": {"database": true, "storage": true, "worker": true}}
curl -s http://localhost:8000/v1/extractions/<job-id> | jq '.status, .stage, .error'
docker compose logs persistora           # or the terminal running `persistora-extract serve`
```

Every error response contains a `request_id`; include it (and the error `code`) when you report
a problem. Never attach real customer documents to an issue.

## Server and setup

| Symptom | Cause and fix |
|---|---|
| `/ready` returns 503 with `"storage": false` | The data directory is not writable. In Docker keep the `/data` volume (the root filesystem is read-only); locally check permissions of `PERSISTORA_DATA_DIR`. |
| `/ready` returns 503 with `"worker": false` | The worker thread stopped. Check the logs for the exception and restart. If you run API-only replicas, set `PERSISTORA_WORKER_ENABLED=false` there and run a worker elsewhere. |
| Jobs stay `queued` | No worker is running for this database (see above), or all worker threads are busy with long OCR jobs. Raise `PERSISTORA_WORKER_THREADS` if you have CPU cores to spare. |
| `address already in use` | Another process uses port 8000. Use `persistora-extract serve --port 8010` or change the published port in `docker-compose.yml`. |
| The web UI says "Cannot reach the API" | When the UI is served by the API (Docker, `--web-dir`), they share an origin and this should not happen; check `/ready`. When running `npm run dev` on port 3000, set the API base under Settings (or `NEXT_PUBLIC_API_BASE`) and keep `PERSISTORA_CORS_ORIGINS` including `http://localhost:3000`. |
| `/` returns 404 but `/docs` works | The web UI was not built or `PERSISTORA_WEB_DIR` is not set. Run `cd apps/web && npm ci && npm run build`, then `persistora-extract serve --web-dir apps/web/out`. |
| `ModuleNotFoundError: psycopg` | PostgreSQL support is an extra: `uv sync --extra postgres` or `pip install "persistora-extract[postgres]"`. |

## Authentication and limits

| Symptom | Cause and fix |
|---|---|
| `401 unauthorized` | Auth is enabled. Send `Authorization: Bearer <key>` (or `X-API-Key`). In the web UI, paste the key under Settings. Create keys with `persistora-extract keys create --tenant <name>`. |
| `404 not_found` for an ID you just created | The ID belongs to another tenant (a different API key), or the document expired under `PERSISTORA_RETENTION_HOURS`. |
| `429 rate_limited` | More than `PERSISTORA_RATE_LIMIT_PER_MINUTE` requests per minute from one client or tenant. Wait for `Retry-After` seconds or raise the limit. |
| `413 file_too_large` | Raise `PERSISTORA_MAX_UPLOAD_MB`, or split the document. |
| `422 limit_exceeded` | A page, pixel, text or ZIP-expansion limit was hit; the message names it. Raise the matching `PERSISTORA_MAX_*` setting only if you trust the source. |

## Documents

| Symptom | Cause and fix |
|---|---|
| `415 unsupported_file_type` | The content is not PDF, PNG, JPEG, DOCX, XLSX, CSV, TXT or HTML. Detection uses the bytes, not the file name. TIFF, GIF, WebP, BMP, legacy `.doc`/`.xls`, PPTX and archives are not supported yet; convert to PDF or PNG. |
| Job fails with `encrypted_document` | Password-protected PDFs are not supported. Remove the password first. |
| Job fails with `corrupt_document` | The file is truncated or malformed. Re-export it from the source application. |
| Job fails with `processing_timeout` | Large scanned documents on slow CPUs. OCR takes several seconds per page on CPU. Raise `PERSISTORA_JOB_TIMEOUT_SECONDS`, lower `PERSISTORA_OCR_DPI` (e.g. 150), or process fewer pages (`max_pages`). |
| Job fails with `ocr_unavailable` | `PERSISTORA_OCR_ENGINE=tesseract` but the binary is missing, or an invalid `PERSISTORA_TESSERACT_LANG`. Install Tesseract or switch back to `rapidocr`. |
| Scans are slow | Expected on CPU (about 4–5 s per page on the benchmark laptop). The first OCR job also loads the model. Native PDFs with a text layer skip OCR. |
| A scanned PDF returns little text | Pages are rotated more than a few degrees, very low resolution, or handwritten. Rescan at 200–300 dpi; handwriting is not supported in this alpha. |
| DOCX/XLSX/TXT results have no boxes on a preview | These formats have no page geometry; evidence shows the source text instead. This is expected. |

## Extraction quality

| Symptom | Cause and fix |
|---|---|
| Fields are `missing` on a document from a new supplier | The deterministic engine finds values by their labels. Add the supplier's label wording to the field's `x-persistora.aliases` in a custom schema (start from the template in the schema builder), or use `local_ai` with a local model. |
| Dates are off by day/month | Ambiguous numeric dates (`03/04/2024`) use `PERSISTORA_DATE_ORDER` (`MDY` default). Set `DMY` for most of Europe. Unambiguous formats are parsed regardless. |
| Amounts with comma decimals are wrong | Mixed separators in one document can confuse detection. Report a synthetic example; meanwhile `local_ai` may handle it. |
| A rule fails (`totals_reconcile`, `line_items_sum`) | Either a value was extracted wrongly or the document itself does not add up (discounts, shipping lines). The rule result shows `expected` and `actual`; correct the value or adjust the rules in a custom schema. |
| A model returned a value flagged `grounded: false` | The value was not found in the document text. Treat it as unverified; check the evidence and correct it if needed. |
| Quality says `high` but the value is wrong | Quality scores are heuristics, not calibrated probabilities. Use validation results and evidence, and report the case. |

## AI providers

| Symptom | Cause and fix |
|---|---|
| `403 local_only_violation` | Local-only mode blocks cloud or public endpoints. To use a cloud provider on purpose, set `PERSISTORA_LOCAL_ONLY=false` and its API key. |
| `400 provider_not_configured` | No key or URL for that provider. Set the `PERSISTORA_<PROVIDER>_*` variables and restart. `/v1/providers` shows what is configured. |
| Ollama: connection refused from Docker | `localhost` inside the container is the container. Use the Compose `ollama` profile with `PERSISTORA_OLLAMA_BASE_URL=http://ollama:11434`, or the host's LAN IP. `host.docker.internal` resolves to a private address and is allowed in local-only mode where Docker provides it. |
| `provider_error` with HTTP 404 from Ollama | The model is not pulled: `ollama pull qwen3:4b` (or set `PERSISTORA_OLLAMA_MODEL`). |
| `provider_error: invalid JSON` | Small local models sometimes break the output format. Retry, use a larger model, or reduce the schema to the fields you need. |
| Cloud extraction is slow or times out | Raise `PERSISTORA_PROVIDER_TIMEOUT_SECONDS`; long documents are truncated to the first 60,000 characters for model modes (a warning says so). |

## Development

| Symptom | Cause and fix |
|---|---|
| `uv: command not found` in the venv | uv is a separate tool: install it (`pipx install uv` or the official installer) and run `uv sync` from the repository root. |
| Playwright cannot find a browser | `npx playwright install chromium`, or use an installed browser with `PW_CHANNEL=msedge` / `chrome`. |
| e2e tests cannot start the server | Set `PERSISTORA_PYTHON` to the interpreter with the package installed (`.venv/bin/python`, or `.venv\Scripts\python.exe` on Windows) and build the UI first (`npm run build`). |
| Tests are slow on Windows | Process isolation uses `spawn`, which costs about a second per job. `pytest -m "not slow"` skips the slowest tests. |
