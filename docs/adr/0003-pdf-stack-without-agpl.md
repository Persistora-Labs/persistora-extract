# ADR 0003: PDF stack without AGPL components

- Status: accepted
- Date: 2026-12-05

## Context

The project is Apache-2.0 and should stay usable inside commercial products without copyleft
obligations. PyMuPDF is fast and capable but licensed AGPL-3.0 (or commercial). Several
popular OCR/layout model weights carry non-commercial or revenue-threshold licences (see
`docs/MARKET_RESEARCH.md`).

## Decision

- Text, characters and geometry: **pdfplumber / pdfminer.six** (MIT).
- Page rendering for OCR and previews: **pypdfium2** (PDFium; Apache-2.0 / BSD-3-Clause).
- No dependency under GPL, AGPL, SSPL, BUSL or non-commercial licences in the runtime. The
  review is recorded in `docs/DEPENDENCIES.md` and repeated when dependencies change.

## Consequences

- Parsing native PDFs is slower than with PyMuPDF, but measured latency is still about 30 ms
  per single-page document (benchmarks/results/LATEST.md).
- Weak-copyleft components that are used unmodified (LGPL psycopg as an optional extra, FFmpeg
  inside the OpenCV wheel, MPL certifi/tqdm) are documented.
