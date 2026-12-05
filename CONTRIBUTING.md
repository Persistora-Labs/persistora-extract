# Contributing to Persistora Extract

Thanks for considering a contribution. This project turns documents into validated structured
data on infrastructure you control, so two things matter more than anything else: **results
must be honest** (no invented values, no invented benchmark numbers) and **documents must stay
private** (nothing leaves the machine unless the operator configures it).

## Ground rules

- **Never commit real customer or personal documents.** Use the synthetic generator
  (`benchmarks/synthetic.py`), the fixtures in `tests/fixtures/`, or public samples whose
  licence allows redistribution (state the licence next to the file).
- **No secrets** in code, tests, fixtures, screenshots or logs.
- **Core tests must not call paid AI APIs.** Provider adapters are tested with fake HTTP
  transports (`httpx.MockTransport`); see `tests/unit/test_providers.py`.
- **Claims need evidence.** Accuracy or performance statements in docs or the UI must come from
  `benchmarks/` output that anyone can reproduce.
- **Mark experimental features** as experimental in code, docs and the UI.
- Be kind. See the [Code of Conduct](CODE_OF_CONDUCT.md).

## Development setup

Prerequisites: Python 3.11–3.13, [uv](https://docs.astral.sh/uv/), Node.js 22+ (26 recommended)
for the web UI.

```bash
git clone https://github.com/Persistora-Labs/persistora-extract
cd persistora-extract
uv sync                           # Python package, SDK and dev tools into .venv
uv run pytest -q -m "not slow"    # fast test suite (about a minute)
uv run persistora-extract serve   # API on http://127.0.0.1:8000 (docs at /docs)
```

Web UI:

```bash
cd apps/web
npm ci
npm run build                     # static export into apps/web/out
cd ../..
uv run persistora-extract serve --web-dir apps/web/out
```

For UI work with hot reload run `NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000 npm run dev` (port
3000) next to `serve`. CORS allows `localhost:3000` by default. The API base can also be set in
the UI under Settings.

Public website (GitHub Pages): the same app built with `npm run build:site` into
`apps/web/out-site`, served under `/persistora-extract/`. It has no backend: it shows a sample
precomputed by `uv run python scripts/build_site_sample.py` (rerun it when the pipeline changes;
CI fails while the committed sample is stale). Preview it with `npm run serve:site`, test it with
`npm run e2e:site`. `.github/workflows/pages.yml` deploys it from `main`.

The `Makefile` wraps the common commands (`make test`, `make lint`, `make web-e2e`, `make bench`).

## Tests

| Suite | Command | Notes |
|---|---|---|
| Unit + integration | `uv run pytest -q` | includes OCR and process-isolation tests (`-m "not slow"` skips the slowest) |
| PostgreSQL | `PERSISTORA_TEST_DATABASE_URL=postgresql+psycopg://... uv run pytest tests/integration` | needs `uv sync --extra postgres`; the database is reset |
| Web e2e | `cd apps/web && npm run build && npx playwright test` | starts the real server; set `PERSISTORA_PYTHON` to `.venv`'s interpreter |
| Website e2e | `cd apps/web && npm run build:site && npm run e2e:site` | static site only, desktop and mobile; no Python needed |
| Docker smoke | `docker build -t pe . && docker run -p 8000:8000 pe` then `python scripts/smoke_test.py` | |
| Benchmarks | `uv run python -m benchmarks.run` | writes `benchmarks/results/<date>/` |

Add tests with every behaviour change. Bugs get a regression test that fails before the fix.

## Code style

- Python: `uv run ruff check` and `uv run ruff format` (line length 110). Type hints on public
  functions. Prefer small modules over new abstractions.
- TypeScript: `npm run typecheck`. Tailwind for styling; reusable classes live in
  `apps/web/app/globals.css` as `@utility` blocks.
- Errors: raise a `PersistoraError` subclass from `persistora_extract.errors` with a stable
  `code`; the API maps it to the documented error envelope.

## Adding a template

1. Create `src/persistora_extract/templates/<name>/v1.json` with `name`, `version`, `title`,
   `description`, classification `keywords`, a JSON Schema 2020-12 under `schema` (optional
   `x-persistora` hints per field: aliases, value kind, table columns) and cross-field `rules`
   (see `templates/invoice/v1.json`). A breaking change gets a new `v2.json`; the highest
   version is loaded.
2. Add a synthetic generator for the document type to `benchmarks/synthetic.py` so the template
   has ground truth.
3. `tests/unit/test_templates.py` validates every template automatically and extracts its
   samples; add focused tests for anything special.
4. Run the benchmark and include the new rows in your pull request description.

## Adding an AI provider

Providers live in `src/persistora_extract/providers.py`. A provider takes the document text,
the JSON Schema and returns JSON; grounding, normalisation and validation happen afterwards
for every provider. Requirements: requests go through `make_http_client` (so local-only mode
is enforced), keys are `SecretStr` and never logged, and tests use a mock transport.

## Commits and pull requests

- Small, focused commits with [Conventional Commit](https://www.conventionalcommits.org/)
  prefixes (`feat:`, `fix:`, `docs:`, `test:`, `build:`, `ci:`, `refactor:`).
- Update `CHANGELOG.md` under *Unreleased* for user-visible changes.
- CI must pass: lint, the test matrix (Linux, Windows, macOS), PostgreSQL, web e2e and the
  Docker smoke test.
- By contributing you agree that your contribution is licensed under the
  [Apache License 2.0](LICENSE).

## Reporting security issues

Please do not open a public issue. Follow [SECURITY.md](SECURITY.md).
