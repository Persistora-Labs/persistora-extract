# ADR 0004: RapidOCR as the default local OCR engine

- Status: accepted
- Date: 2026-12-05

## Context

Scanned PDFs and photos must work out of the box, offline, on CPU, without a system package
install, and with a permissive licence.

## Decision

Use **RapidOCR** (Apache-2.0) with its bundled PP-OCR ONNX models on **onnxruntime** (MIT) as
the default engine. Keep **Tesseract** (Apache-2.0) as an optional engine for users who already
have it or need its language packs. OCR runs automatically for pages without a text layer
(`ocr=auto`), can be forced or disabled per request.

## Consequences

- `pip install` / the Docker image contain everything; no model download at runtime.
- OCR costs about 4.4 s per page (p50) and about 560 MB peak memory on the benchmark machine
  (CPU only). It dominates processing time for scans.
- Word boxes and confidences from OCR feed the same layout and evidence code as native PDFs.
- Handwriting and many non-Latin scripts are not tuned for this alpha.

## Alternatives considered

- Tesseract only: needs a system binary and language data installed separately.
- PaddleOCR runtime: heavier dependency (PaddlePaddle); the same models run via RapidOCR.
- VLM-based OCR models: GPU-hungry, and several popular ones have restrictive weight licences.
