"""The batch export: one CSV row per approved invoice, checked against the published schema."""

import csv
import io
import json
import re
from datetime import date, datetime
from pathlib import Path

from persistora_extract.config import Settings
from tests.conftest import make_client
from tests.integration.test_batches import add, by_name, wait_batch

SCHEMA_FILE = Path(__file__).resolve().parents[2] / "docs" / "exports" / "approved-invoices.schema.json"
MISSED = "invoice_missed_tax.pdf"  # "State levy (8%)" 52.00 is missed; entered by the reviewer
DEMO = "invoice_review_demo.pdf"  # the same invoice with "8% Sales Tax": read in full
CLEAN = "invoice.pdf"  # another fictional supplier; left unapproved
BROKEN = "truncated.pdf"  # accepted as a PDF, cannot be read


def check_against_schema(content: bytes) -> list[dict[str, str]]:
    """Validate an export against docs/exports/approved-invoices.schema.json (the subset of
    Frictionless Table Schema it uses: types, patterns, required, unique, dialect)."""
    resource = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    schema, dialect = resource["schema"], resource["dialect"]
    text = content.decode(resource["encoding"])
    assert not text.startswith("﻿"), "no byte order mark"
    assert "\r" not in text and text.endswith(dialect["lineTerminator"])
    rows = list(csv.reader(io.StringIO(text), delimiter=dialect["delimiter"], quotechar=dialect["quoteChar"]))
    names = [f["name"] for f in schema["fields"]]
    assert rows[0] == names, "header is exactly the published columns, in order"
    records = [dict(zip(names, r, strict=True)) for r in rows[1:]]
    for f in schema["fields"]:
        c = f.get("constraints", {})
        values = [r[f["name"]] for r in records]
        if c.get("unique"):
            assert len(set(values)) == len(values), f"{f['name']} is unique"
        for v in values:
            if v in schema["missingValues"]:
                assert not c.get("required"), f"{f['name']} is required"
                continue
            if "pattern" in c:
                assert re.fullmatch(c["pattern"], v), (f["name"], v)
            if f["type"] == "date":
                date.fromisoformat(v)
            elif f["type"] == "datetime":
                assert datetime.fromisoformat(v).utcoffset() is not None, v
            elif f["type"] == "number":
                float(v)
    return records


def review_and_approve(client, extraction_id: str, changes: dict | None = None, reviewer: str = "Dana"):
    if changes:
        r = client.post(
            f"/v1/extractions/{extraction_id}/review/corrections",
            json={"changes": changes, "reviewer": reviewer},
        )
        assert r.status_code == 200, r.text
    r = client.post(f"/v1/extractions/{extraction_id}/review/approve", json={"reviewer": reviewer})
    assert r.status_code == 200, r.text


def test_batch_export_holds_approved_invoices_once_each(settings):
    with make_client(settings) as client:
        bid = client.post("/v1/batches", json={"name": "Juniper Street Bakery, November"}).json()["id"]
        for name in (MISSED, DEMO, CLEAN, BROKEN):
            assert add(client, bid, name).status_code == 201
        items = by_name(wait_batch(client, bid))

        # Nothing approved yet: nothing to export, and the summary says why for each file.
        r = client.get(f"/v1/batches/{bid}/export")
        assert r.status_code == 409 and r.json()["error"]["code"] == "nothing_approved"
        summary = client.get(f"/v1/batches/{bid}/export/summary").json()
        assert summary["rows"] == 0 and len(summary["excluded"]) == 4

        review_and_approve(client, items[MISSED]["extraction_id"], {"tax": "52.00"})
        review_and_approve(client, items[DEMO]["extraction_id"], reviewer="Sam")

        summary = client.get(f"/v1/batches/{bid}/export/summary").json()
        assert summary["rows"] == 2
        assert [i["filename"] for i in summary["included"]] == [MISSED, DEMO]
        assert {e["filename"]: e["reason"] for e in summary["excluded"]} == {
            CLEAN: "not approved yet",
            BROKEN: "failed to process",
        }

        r = client.get(f"/v1/batches/{bid}/export")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("text/csv")
        assert r.headers["Batch-Export-Rows"] == "2" and r.headers["Batch-Export-Excluded"] == "2"
        assert f'filename="{bid}-approved.csv"' in r.headers["content-disposition"]
        rows = check_against_schema(r.content)
        assert [row["document"] for row in rows] == [MISSED, DEMO]
        missed, demo = rows
        assert (
            missed["tax"] == "52.00"
            and missed["corrected_fields"] == "tax"
            and missed["approved_by"] == "Dana"
        )
        assert demo["tax"] == "52.00" and demo["corrected_fields"] == "" and demo["approved_by"] == "Sam"
        for row in rows:
            assert row["vendor_name"] == "Larkspur Paper & Print Co."
            assert (row["subtotal"], row["total_amount"], row["invoice_date"]) == (
                "650.00",
                "702.00",
                "2026-11-03",
            )
        first = r.content

        # The single-invoice export is unchanged and holds the same row.
        single = client.get(f"/v1/extractions/{items[MISSED]['extraction_id']}/review/export")
        assert single.status_code == 200
        assert check_against_schema(single.content) == [missed]

        # Retrying the failed file reprocesses only that file and adds no row.
        assert client.post(f"/v1/batches/{bid}/items/{items[BROKEN]['id']}/retry").status_code == 200
        after = by_name(wait_batch(client, bid))
        assert after[BROKEN]["retries"] == 1 and after[BROKEN]["state"] == "failed"
        assert {n: i["extraction_id"] for n, i in after.items() if n != BROKEN} == {
            n: i["extraction_id"] for n, i in items.items() if n != BROKEN
        }
        assert client.get(f"/v1/batches/{bid}/export").content == first

        # A value changed after approval leaves the export until it is approved again.
        r = client.post(
            f"/v1/extractions/{items[DEMO]['extraction_id']}/review/corrections",
            json={"changes": {"invoice_number": "LPP-2041-A"}, "reviewer": "Sam"},
        )
        assert r.status_code == 200, r.text
        summary = client.get(f"/v1/batches/{bid}/export/summary").json()
        assert summary["rows"] == 1
        assert {e["filename"]: e["reason"] for e in summary["excluded"]}[DEMO] == (
            "changed after approval: approve it again"
        )
        review_and_approve(client, items[DEMO]["extraction_id"], reviewer="Sam")
        rows = check_against_schema(client.get(f"/v1/batches/{bid}/export").content)
        assert [r["invoice_number"] for r in rows] == ["LPP-2041", "LPP-2041-A"]
        assert rows[1]["corrected_fields"] == "invoice_number"

        # The original extraction is untouched by review and export.
        original = client.get(
            f"/v1/extractions/{items[MISSED]['extraction_id']}/export?format=json&corrected=false"
        ).json()
        assert original["data"]["tax"] is None


def test_batch_export_is_per_tenant(tmp_path):
    s = Settings(
        data_dir=tmp_path,
        auth_enabled=True,
        api_keys="acme:key-acme-123456,globex:key-globex-123456",
        isolation="thread",
        rate_limit_per_minute=10_000,
        cors_origins="",
        _env_file=None,
    )
    acme = {"Authorization": "Bearer key-acme-123456"}
    globex = {"Authorization": "Bearer key-globex-123456"}
    with make_client(s) as client:
        bid = client.post("/v1/batches", json={"name": "Acme November"}, headers=acme).json()["id"]
        assert add(client, bid, DEMO, headers=acme).status_code == 201
        items = by_name(wait_batch(client, bid, headers=acme))
        ext = items[DEMO]["extraction_id"]
        assert (
            client.post(
                f"/v1/extractions/{ext}/review/approve", json={"reviewer": "A"}, headers=acme
            ).status_code
            == 200
        )
        assert client.get(f"/v1/batches/{bid}/export", headers=acme).status_code == 200
        for path in ("/export", "/export/summary"):
            assert client.get(f"/v1/batches/{bid}{path}", headers=globex).status_code == 404
