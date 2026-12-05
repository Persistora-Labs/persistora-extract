# Dependencies and licences

Persistora Extract is licensed under **Apache-2.0**. This page records the licence review of
everything the product ships with or installs. Reviewed on 2026-12-05 against the locked
versions in `uv.lock` and `apps/web/package-lock.json`.

How it was produced: `uv export --frozen --no-dev --extra postgres` for the Python runtime
closure, licence fields read from installed package metadata (`License-Expression`, `License`,
classifiers) and, for packages not installed locally, from the PyPI JSON API; `npm query .prod`
and `npm query .dev` for the web app. Licence metadata can be wrong or incomplete; the
"Notes" column records what we checked by hand. This is an engineering review, not legal advice.

## Summary

- **No GPL or AGPL code** in the Python runtime or the shipped web bundle.
- **PyMuPDF was deliberately not used** (AGPL-3.0 or commercial). PDF text and geometry come
  from pdfplumber/pdfminer.six (MIT) and rendering from pypdfium2/PDFium (Apache-2.0/BSD-3).
- **Weak copyleft** components, all used unmodified as separate libraries:
  - `psycopg` / `psycopg-binary` (**LGPL-3.0**) only in the optional `postgres` extra and in the
    Docker image. Dynamically loaded; users can replace it.
  - **FFmpeg (LGPL-2.1)** is bundled inside every `opencv-python-headless` wheel (pulled in by
    RapidOCR). Persistora Extract does not use video features. The licence text ships in the
    wheel's `LICENSE-3RD-PARTY.txt`.
  - `certifi` (MPL-2.0, CA bundle) and `tqdm` (MPL-2.0 AND MIT), file-level copyleft, unmodified.
- **OCR models**: RapidOCR ships PP-OCR ONNX models (`PP-OCRv6_det_small`, `PP-OCRv6_rec_small`,
  `ch_ppocr_mobile_v2.0_cls_mobile`) inside its wheel. They originate from the PaddleOCR project,
  which is Apache-2.0 licensed. No model is downloaded at runtime.
- **Web**: the static UI bundle contains code from `next`, `react` and `react-dom` (MIT).
  Build-time-only packages with non-permissive or unusual licences are not shipped (see below).

## Python runtime dependencies

Direct dependencies (from `pyproject.toml`) in bold.

| Package | Version | Licence | Notes |
|---|---|---|---|
| **fastapi** | 0.165.1 | MIT | |
| **uvicorn** | 0.55.0 | BSD-3-Clause | |
| **pydantic** | 2.14.4 | MIT | |
| **pydantic-settings** | 2.16.4 | MIT | |
| **sqlalchemy** | 2.1.10 | MIT | |
| **alembic** | 1.20.1 | MIT | |
| **python-multipart** | 0.0.34 | Apache-2.0 | |
| **httpx** | 0.29.0 | BSD-3-Clause | |
| **jsonschema** | 4.26.0 | MIT | |
| **pdfplumber** | 0.11.11 | MIT | |
| **pypdfium2** | 5.15.2 | Apache-2.0 / BSD-3-Clause | bundles PDFium (BSD-3-Clause, Apache-2.0 parts) |
| **pillow** | 13.0.0 | MIT-CMU | |
| **python-docx** | 1.2.0 | MIT | |
| **openpyxl** | 3.1.5 | MIT | |
| **typer** | 0.29.3 | MIT | |
| **defusedxml** | 0.7.1 | PSF-2.0 | makes openpyxl refuse XML entity declarations (XXE, entity expansion) |
| **prometheus-client** | 0.26.0 | Apache-2.0 AND BSD-2-Clause | |
| **rapidocr** | 3.10.0 | Apache-2.0 | bundles PP-OCR ONNX models (Apache-2.0 upstream) |
| **onnxruntime** | 1.32.0 | MIT | |
| **psycopg[binary]** (extra `postgres`) | 3.3.9 | LGPL-3.0-only | optional; see summary |
| annotated-doc | 0.0.7 | MIT | |
| annotated-types | 0.8.0 | MIT | |
| anyio | 4.16.0 | MIT | |
| attrs | 26.1.0 | MIT | |
| certifi | 2026.11.20 | MPL-2.0 | unmodified |
| cffi | 2.1.1 | MIT-0 | |
| charset-normalizer | 3.5.3 | MIT | |
| click | 8.5.1 | BSD-3-Clause | |
| colorama | 0.4.6 | BSD-3-Clause | Windows only |
| colorlog | 6.12.0 | MIT | |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | |
| et-xmlfile | 2.0.0 | MIT | |
| flatbuffers | 25.12.19 | Apache-2.0 | |
| h11 | 0.16.0 | MIT | |
| httpcore | 1.0.9 | BSD-3-Clause | |
| idna | 3.21 | BSD-3-Clause | |
| jsonschema-specifications | 2025.9.1 | MIT | |
| lxml | 6.2.1 | BSD-3-Clause | |
| mako | 1.4.3 | MIT | |
| markdown-it-py | 4.3.0 | MIT | |
| markupsafe | 3.0.4 | BSD-3-Clause | |
| mdurl | 0.1.2 | MIT | |
| numpy | 2.x | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | |
| omegaconf | 2.4.0 | BSD-3-Clause | |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | bundles FFmpeg (LGPL-2.1); see summary |
| opentelemetry-api | 1.46.1 | Apache-2.0 | |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | |
| pdfminer-six | 20260107 | MIT | |
| protobuf | 7.36.2 | BSD-3-Clause | |
| pyclipper | 1.4.0 | MIT | |
| pycparser | 3.12 | BSD-3-Clause | |
| pydantic-core | 2.50.5 | MIT | |
| pygments | 2.21.0 | BSD-2-Clause | |
| python-dotenv | 1.2.4 | BSD-3-Clause | |
| pyyaml | 6.0.4 | MIT | |
| referencing | 0.37.0 | MIT | |
| requests | 2.34.2 | Apache-2.0 | |
| rich | 15.0.0 | MIT | |
| rpds-py | 2026.9.1 | MIT | |
| shapely | 2.2.0 | BSD-3-Clause | |
| shellingham | 1.5.4 | ISC | |
| six | 1.17.0 | MIT | |
| starlette | 1.10.0 | BSD-3-Clause | |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | unmodified |
| typing-extensions | 4.16.0 | PSF-2.0 | |
| typing-inspection | 0.4.5 | MIT | |
| tzdata | 2026.6 | Apache-2.0 | Windows only |
| urllib3 | 2.8.0 | MIT | |

## Optional external tools

| Tool | Licence | How it is used |
|---|---|---|
| Tesseract OCR | Apache-2.0 | optional OCR engine, invoked as a separate executable if installed |
| Ollama | MIT | optional local model server, reached over HTTP |
| Model weights you choose (Ollama, OpenAI-compatible servers) | varies by model | your responsibility; check each model's licence before commercial use |
| PostgreSQL | PostgreSQL Licence | optional database server |

## Web UI (`apps/web`)

| Scope | Packages | Licences |
|---|---|---|
| Production closure (`npm query .prod`) | 26 | MIT 13, Apache-2.0 8, ISC 2, BSD-3-Clause 1, CC-BY-4.0 1, Apache-2.0 AND LGPL-3.0-or-later 1 |
| Development only (`npm query .dev`) | 42 | MIT 29, Apache-2.0 6, 0BSD 2, MPL-2.0 2, ISC 1, BSD-3-Clause 1, BlueOak-1.0.0 1 |

What actually ships is the static export in `apps/web/out`, which contains compiled code from
`next`, `react` and `react-dom` (all MIT). Packages flagged by the scan and why they are fine:

- `@img/sharp-*` (Apache-2.0 AND LGPL-3.0-or-later, libvips): optional image-optimisation
  dependency of Next.js, used at build time only; not part of the static export.
- `caniuse-lite` (CC-BY-4.0): browser-support data used at build time by Browserslist.
- `lightningcss` (MPL-2.0), `graceful-fs` (BlueOak-1.0.0): build tools, not shipped.
- `@playwright/test` (Apache-2.0): tests only.

## Container image

The Docker image is based on `python:3.12-slim-bookworm` (Debian). Debian packages in the base
image carry their own licences (including GPL for some system utilities), which is normal for
Linux container images and does not affect the licence of Persistora Extract's code. The image
adds `libgomp1` (GCC runtime library, GPL-3.0 with the GCC Runtime Library Exception).

## Keeping this current

Dependabot proposes updates weekly. When a dependency is added or a major version changes,
re-run the commands above and update this page in the same pull request. Reject new runtime
dependencies under GPL, AGPL, SSPL, BUSL or non-commercial licences.
