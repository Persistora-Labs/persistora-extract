# Architecture decision records

| ADR | Decision |
|---|---|
| [0001](0001-modular-monolith.md) | A modular monolith in one Python package |
| [0002](0002-database-backed-job-queue.md) | The database is the job queue |
| [0003](0003-pdf-stack-without-agpl.md) | PDF stack without AGPL components |
| [0004](0004-local-ocr-rapidocr.md) | RapidOCR as the default local OCR engine |
| [0005](0005-deterministic-first-extraction.md) | Deterministic extraction first, models optional, every value grounded |
| [0006](0006-heuristic-quality-scores.md) | Quality scores are heuristic and labelled as such |
| [0007](0007-local-only-by-default.md) | Local-only network mode by default |
| [0008](0008-static-web-ui.md) | Web UI as a static Next.js export served by the API |
| [0009](0009-json-schema-contract.md) | JSON Schema is the extraction contract |
| [0010](0010-process-isolation.md) | Each job runs in an isolated child process |

New decisions: copy the structure (Context, Decision, Consequences, Alternatives), number
sequentially, and never rewrite an accepted ADR; supersede it with a new one.
