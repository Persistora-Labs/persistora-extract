# Examples

All examples talk to a running server (`docker compose up -d` or `persistora-extract serve`).
Set `PERSISTORA_URL` if it is not `http://localhost:8000`, and `PERSISTORA_API_KEY` if
authentication is enabled. Sample documents: `tests/fixtures/` (fictional data).

| File | What it shows |
|---|---|
| [`curl.sh`](curl.sh) | Upload with an idempotency key, queue an extraction, poll, print values and evidence, export CSV (needs `curl` and `jq`) |
| [`python_sdk.py`](python_sdk.py) | SDK one-call extraction, validation and rules, fields needing review, a saved custom schema, corrections, export, deletion |
| [`javascript/extract.mjs`](javascript/extract.mjs) | Plain `fetch` from Node.js 20+ (works the same in a browser) |
| [`schemas/invoice_minimal.json`](schemas/invoice_minimal.json) | A custom JSON Schema with `x-persistora` label aliases |

```bash
./examples/curl.sh tests/fixtures/invoice.pdf invoice
python examples/python_sdk.py tests/fixtures/invoice.pdf
node examples/javascript/extract.mjs tests/fixtures/receipt_scanned.jpg receipt
```

Without a server, the CLI runs the same pipeline in-process:

```bash
persistora-extract extract tests/fixtures/invoice.pdf --template invoice --format data
persistora-extract extract tests/fixtures/invoice.pdf --schema examples/schemas/invoice_minimal.json
```

The Python and JavaScript examples were run against a local server for this release; the curl
example runs in CI against the Docker image.
