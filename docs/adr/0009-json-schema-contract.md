# ADR 0009: JSON Schema is the extraction contract

- Status: accepted
- Date: 2026-12-05

## Context

Users need to describe the fields they want. Inventing a proprietary schema language would add
learning cost and lock-in.

## Decision

Templates and custom requests use **JSON Schema (2020-12)**. Extraction hints live in an
`x-persistora` extension keyword per property (aliases, value kind, table column mapping),
which standard validators ignore. Cross-field checks are a small declarative rules list
(`sum`, `array_sum`, `array_product`, `date_order`). Templates are versioned files
(`templates/<name>/v1.json`); results record the template version.

## Consequences

- Output validates with any JSON Schema validator; schemas can come from existing systems.
- Only a subset of JSON Schema affects extraction (types, formats, enums, arrays of objects);
  the rest is used for validation only.
- User schemas are checked before a job is queued (`check_user_schema`): valid Draft 2020-12,
  an object root, size, nesting depth and property-count limits, and only local `$ref`
  pointers, so a schema cannot make the server fetch remote documents.
