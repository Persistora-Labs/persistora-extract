# ADR 0010: Each job runs in an isolated child process

- Status: accepted
- Date: 2026-12-05

## Context

Parsers and OCR are native code processing untrusted input. A malformed PDF can hang, exhaust
memory or crash the interpreter. Thread-based timeouts cannot stop a stuck C extension.

## Decision

By default (`PERSISTORA_ISOLATION=process`) the worker spawns a fresh child process per job
(`multiprocessing` with `spawn`), passes the bytes and settings, receives progress and the
result over a pipe, and kills the child on timeout or cancellation. On Linux and macOS the
child's address space is limited (`PERSISTORA_JOB_MEMORY_LIMIT_MB`, default 4096). Thread mode
remains available for constrained environments and tests.

## Consequences

- A crash or hang affects one job, never the API process.
- Spawning a child and importing the pipeline took about 1.0 s per job on the benchmark
  machine (Windows, measured with `multiprocessing` spawn), plus OCR model load when OCR runs.
  That dominates for small native PDFs; a warm process pool is a possible optimisation.
- Tests cover running in the child and killing it on timeout.
