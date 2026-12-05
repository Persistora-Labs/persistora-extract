"""Extract with the Python SDK, check validation, correct a value and export.

    pip install ./sdk/python            # or: uv sync (installs the SDK in the workspace)
    python examples/python_sdk.py path/to/invoice.pdf

Environment: PERSISTORA_URL (default http://localhost:8000), PERSISTORA_API_KEY if auth is on.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from persistora_extract_sdk import ExtractionFailed, PersistoraClient

HERE = Path(__file__).parent


def main(path: str) -> None:
    base = os.environ.get("PERSISTORA_URL", "http://localhost:8000")
    with PersistoraClient(base, api_key=os.environ.get("PERSISTORA_API_KEY")) as client:
        # 1. A built-in template, in one call (upload, queue, wait, fetch).
        try:
            result = client.extract_file(path, template="invoice")
        except ExtractionFailed as exc:
            sys.exit(f"extraction failed: {exc}")
        print(json.dumps(result["data"], indent=2))

        summary = result["validation"]["summary"]
        print(
            f"\n{summary['fields_extracted']}/{summary['fields_total']} fields, schema valid: "
            f"{result['validation']['schema_valid']}"
        )
        for rule in result["validation"]["rules"]:
            print(f"  rule {rule['id']}: {rule['status']}")

        # 2. Fields that need a human look: missing, invalid, ungrounded or low quality.
        for field in result["fields"]:
            if (
                field["status"] != "extracted"
                or field["validation"]["status"] != "valid"
                or field.get("grounded") is False
                or field["quality"]["level"] == "low"
            ):
                print(f"  review {field['path']}: {field['status']}, quality {field['quality']['level']}")

        # 3. A custom JSON Schema saved once and reused by ID.
        schema = json.loads((HERE / "schemas" / "invoice_minimal.json").read_text(encoding="utf-8"))
        saved = client.create_schema("Invoice (minimal)", schema)
        doc = client.upload(path)
        job = client.extract(doc["id"], schema_id=saved["id"])
        client.wait(job["id"])
        custom = client.result(job["id"])
        print("\ncustom schema:", json.dumps(custom["data"]))

        # 4. Correct a value (validated server-side; the original result is kept) and export.
        corrected = dict(custom["data"], customer="Corrected Customer LLC")
        client.correct(job["id"], corrected)
        csv_bytes = client.export(job["id"], format="csv")
        print(csv_bytes.decode("utf-8").splitlines()[0])

        # 5. Clean up: deleting the document deletes its extractions and previews.
        client.delete_document(doc["id"])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python examples/python_sdk.py FILE")
    main(sys.argv[1])
