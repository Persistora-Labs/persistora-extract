# ADR 0001: A modular monolith in one Python package

- Status: accepted
- Date: 2026-12-05

## Context

The product must be easy to self-host ("one command"), cheap to run on a single CPU server and
simple for contributors to understand. Document extraction is CPU-bound and bursty; the
expected first deployments handle thousands, not millions, of pages per day.

## Decision

Build one Python package (`persistora_extract`) that contains the API, the job worker, the
pipeline and the CLI, with clear module boundaries (`api`, `worker`, `pipeline`, `parsers`,
`extraction`, `security`, `storage`, `db`). One process serves the API, runs worker threads
and serves the static web UI. The SDK is a separate small package with only an HTTP client.

## Consequences

- One container, one port, one configuration surface. `docker compose up` is the whole setup.
- Modules communicate through plain function calls and Pydantic models, so a module can be
  moved into its own service later without changing its interface (for example a worker-only
  deployment with `PERSISTORA_WORKER_ENABLED=false` on API replicas is already possible).
- Scaling beyond one machine needs PostgreSQL and shared storage (see ADR 0002).

## Alternatives considered

- Separate API, worker and OCR services with a message broker: more moving parts, more
  failure modes and more to operate, for no benefit at the expected scale.
