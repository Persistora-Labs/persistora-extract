.PHONY: install dev test test-fast lint format web web-e2e bench serve docker workflow acceptance

# The project virtual environment's interpreter (uv sync creates .venv).
ifeq ($(OS),Windows_NT)
VENV_PYTHON := $(CURDIR)/.venv/Scripts/python.exe
else
VENV_PYTHON := $(CURDIR)/.venv/bin/python
endif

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

web-e2e: export PERSISTORA_PYTHON := $(VENV_PYTHON)
web-e2e: web        ## Playwright end-to-end tests against the real server
	cd apps/web && npx playwright test

serve: web          ## API + UI on http://127.0.0.1:8000
	uv run persistora-extract serve --web-dir apps/web/out

bench:
	uv run python -m benchmarks.run

docker:
	docker compose up -d --build

workflow:           ## Customer workflow against a real server with a restart (ARGS="--files 20")
	uv run python scripts/customer_workflow.py $(ARGS)

acceptance:         ## Clean-install acceptance: wheel in a new venv, Playwright batch test (needs uv, Node)
	uv run python scripts/clean_install_acceptance.py $(ARGS)
