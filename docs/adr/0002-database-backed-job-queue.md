# ADR 0002: The database is the job queue

- Status: accepted
- Date: 2026-12-05

## Context

Extractions take from milliseconds (native PDFs) to tens of seconds (OCR, model calls), so the
API must accept work asynchronously. Jobs must survive restarts, support cancellation,
retries and timeouts, and must not require extra infrastructure.

## Decision

Store jobs in the `extractions` table. Worker threads claim a job with an atomic conditional
`UPDATE` (status `queued` → `running`, attempts + 1), send heartbeats while it runs, and write
the result or error. Retryable errors requeue the job with exponential backoff via
`next_attempt_at`. A maintenance loop requeues jobs whose heartbeat stopped (worker crash) and
deletes expired documents (retention). SQLite is the default; PostgreSQL is supported for
multi-instance deployments.

## Consequences

- No Redis, RabbitMQ or Celery to install and operate. Jobs are visible with plain SQL.
- Throughput is bounded by worker threads per process and database write rate, which is far
  above what CPU-bound extraction can use on one machine.
- Polling adds up to `PERSISTORA_POLL_INTERVAL_SECONDS` (0.5 s) latency before a job starts.
- Tests cover atomic claiming, retries with backoff, exhausted retries, stale-job recovery,
  restart survival and cancellation (`tests/integration/test_worker.py`).

## Alternatives considered

- Celery + Redis: mature, but two more services and a second source of truth for job state.
- In-memory queue: loses jobs on restart.
