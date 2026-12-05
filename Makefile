.PHONY: install dev test test-fast lint format web web-e2e bench serve docker

install:            ## Install Python and web dependencies
	uv sync
	cd apps/web && npm ci

test:               ## Full Python test suite (includes OCR and slow tests)
	uv run pytest -q

test-fast:          ## Skip OCR and slow tests
	uv run pytest -q -m "not ocr and not slow"

lint:
	uv run ruff check src tests benchmarks scripts sdk examples
	uv run ruff format --check src tests benchmarks scripts sdk examples
	cd apps/web && npm run typecheck

format:
	uv run ruff check --fix src tests benchmarks scripts sdk examples
	uv run ruff format src tests benchmarks scripts sdk examples

web:                ## Build the web UI into apps/web/out
	cd apps/web && npm run build

web-e2e: web        ## Playwright end-to-end tests against the real server
	cd apps/web && PERSISTORA_PYTHON=$(CURDIR)/.venv/bin/python npx playwright test

serve: web          ## API + UI on http://127.0.0.1:8000
	uv run persistora-extract serve --web-dir apps/web/out

bench:
	uv run python -m benchmarks.run

docker:
	docker compose up -d --build
