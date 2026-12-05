"""End-to-end API workflow: upload -> extract -> validate -> result -> export -> correct -> delete."""

import csv
import io
import json

import pytest

from tests.conftest import expected, load_fixture, upload, wait_done


def test_invoice_pdf_full_workflow(client):
    # 1. Upload
    r = upload(client, "invoice.pdf")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["file_type"] == "pdf" and doc["media_type"] == "application/pdf"
    assert r.headers["location"] == f"/v1/documents/{doc['id']}"
    assert len(doc["sha256"]) == 64

    # 2. Extract with the invoice template
    r = client.post("/v1/extractions", json={"document_id": doc["id"], "template": "invoice"})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["status"] in ("queued", "running") and job["mode"] == "deterministic"
    done = wait_done(client, job["id"])
    assert done["status"] == "succeeded", done
    assert done["summary"]["schema_valid"] is True
    assert done["summary"]["classification"] == "invoice"

    # 3. Validate values against ground truth
    result = client.get(f"/v1/extractions/{job['id']}/result").json()
    truth = expected("invoice.expected.json")
    for key, value in truth.items():
        assert result["data"][key] == value, key
    fields = {f["path"]: f for f in result["fields"]}
    total = fields["total_amount"]
    assert total["status"] == "extracted" and total["method"]
    assert total["evidence"]["page"] == 1 and len(total["evidence"]["bbox"]) == 4
    assert total["quality"]["kind"] == "heuristic"
    assert result["validation"]["schema_valid"] is True
    assert {r["status"] for r in result["validation"]["rules"]} <= {"passed", "skipped"}
    assert "heuristic" in result["quality_note"].lower()

    # 4. Page preview rendered by the worker
    img = client.get(f"/v1/documents/{doc['id']}/pages/1/image")
    assert img.status_code == 200 and img.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert (
        client.get(f"/v1/documents/{doc['id']}/pages/9/image").json()["error"]["code"] == "preview_not_ready"
    )
    assert client.get(f"/v1/documents/{doc['id']}").json()["preview_pages"] == 1

    # 5. Export JSON and CSV
    j = client.get(f"/v1/extractions/{job['id']}/export?format=json")
    assert j.status_code == 200 and "attachment" in j.headers["content-disposition"]
    exported = json.loads(j.content)
    assert exported["data"]["total_amount"] == truth["total_amount"]
    c = client.get(f"/v1/extractions/{job['id']}/export?format=csv")
    assert c.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(c.content.decode("utf-8-sig"))))
    by_field = {row["field"]: row for row in rows}
    assert by_field["total_amount"]["page"] == "1" and by_field["total_amount"]["corrected"] == "false"

    # 6. Manual correction keeps the original
    corrected = dict(result["data"], customer_name="Corrected Customer LLC")
    r = client.put(f"/v1/extractions/{job['id']}/corrections", json={"data": corrected})
    assert r.status_code == 200 and r.json()["validation"]["schema_valid"] is True
    again = client.get(f"/v1/extractions/{job['id']}/result").json()
    assert again["data"]["customer_name"] == truth["customer_name"]
    assert again["corrected_data"]["customer_name"] == "Corrected Customer LLC"
    rows = list(
        csv.DictReader(
            io.StringIO(
                client.get(f"/v1/extractions/{job['id']}/export?format=csv").content.decode("utf-8-sig")
            )
        )
    )
    assert {r["field"]: r for r in rows}["customer_name"]["corrected"] == "true"
    original = json.loads(
        client.get(f"/v1/extractions/{job['id']}/export?format=json&corrected=false").content
    )
    assert original["data"]["customer_name"] == truth["customer_name"]

    # 7. Original file download is sandboxed
    content = client.get(f"/v1/documents/{doc['id']}/content")
    assert content.content == load_fixture("invoice.pdf")
    assert "sandbox" in content.headers["content-security-policy"]

    # 8. Delete removes document, files and results
    assert client.delete(f"/v1/documents/{doc['id']}").status_code == 204
    assert client.get(f"/v1/documents/{doc['id']}").status_code == 404
    assert client.get(f"/v1/extractions/{job['id']}").status_code == 404
    assert client.get(f"/v1/documents/{doc['id']}/pages/1/image").status_code == 404


@pytest.mark.parametrize(
    "fixture,template,checks",
    [
        ("invoice.docx", "invoice", {"invoice_number": "CS-2041"}),
        ("invoice.txt", "invoice", {"invoice_number": "MG-3301"}),
        ("invoice.html", "invoice", {"invoice_number": "HB-77"}),
        ("purchase_order.pdf", "purchase_order", {}),
    ],
)
def test_other_formats(client, fixture, template, checks):
    doc = upload(client, fixture).json()
    job = client.post("/v1/extractions", json={"document_id": doc["id"], "template": template}).json()
    done = wait_done(client, job["id"])
    assert done["status"] == "succeeded", done
    data = client.get(f"/v1/extractions/{job['id']}/result").json()["data"]
    for k, v in checks.items():
        assert data[k] == v
    if fixture.endswith((".docx", ".txt", ".html")):
        # No fabricated geometry for flow formats.
        fields = client.get(f"/v1/extractions/{job['id']}/result").json()["fields"]
        assert all(f["evidence"] is None or f["evidence"]["bbox"] is None for f in fields)


def test_custom_schema_and_saved_schema(client):
    schema = {
        "type": "object",
        "properties": {
            "invoice_number": {"type": "string"},
            "grand_total": {"type": "number", "x-persistora": {"aliases": ["total", "amount due"]}},
            "missing_thing": {"type": "string", "description": "Not in the document"},
        },
        "required": ["invoice_number"],
    }
    doc = upload(client, "invoice.pdf").json()
    job = client.post("/v1/extractions", json={"document_id": doc["id"], "schema": schema}).json()
    assert wait_done(client, job["id"])["status"] == "succeeded"
    res = client.get(f"/v1/extractions/{job['id']}/result").json()
    truth = expected("invoice.expected.json")
    assert res["data"]["invoice_number"] == truth["invoice_number"]
    assert res["data"]["grand_total"] == truth["total_amount"]
    assert res["data"]["missing_thing"] is None  # never invented
    assert {f["path"]: f for f in res["fields"]}["missing_thing"]["status"] == "missing"

    saved = client.post("/v1/schemas", json={"name": "My invoice", "schema": schema, "rules": []})
    assert saved.status_code == 201, saved.text
    sid = saved.json()["id"]
    assert saved.json()["schema"] == schema
    assert client.get("/v1/schemas").json()["data"][0]["id"] == sid
    job2 = client.post("/v1/extractions", json={"document_id": doc["id"], "schema_id": sid}).json()
    assert wait_done(client, job2["id"])["status"] == "succeeded"
    both = client.post("/v1/extractions", json={"document_id": doc["id"], "schema_id": sid, "schema": schema})
    assert both.status_code == 422
    assert client.delete(f"/v1/schemas/{sid}").status_code == 204
    assert client.get(f"/v1/schemas/{sid}").status_code == 404


@pytest.mark.ocr
def test_scanned_image_workflow(client):
    doc = upload(client, "invoice_scanned.png").json()
    assert doc["file_type"] == "png"
    job = client.post("/v1/extractions", json={"document_id": doc["id"], "template": "invoice"}).json()
    done = wait_done(client, job["id"], timeout=180)
    assert done["status"] == "succeeded", done
    res = client.get(f"/v1/extractions/{job['id']}/result").json()
    assert res["document"]["ocr_used"] is True
    truth = expected("invoice.expected.json")
    assert res["data"]["invoice_number"] == truth["invoice_number"]
    assert res["data"]["total_amount"] == truth["total_amount"]
    total = {f["path"]: f for f in res["fields"]}["total_amount"]
    assert "ocr" in json.dumps(total["quality"]["signals"]).lower()


def test_samples_endpoint(client):
    samples = client.get("/v1/samples").json()["data"]
    names = {s["name"] for s in samples}
    assert "invoice-classic" in names
    doc = client.post("/v1/samples/invoice-classic")
    assert doc.status_code == 201 and doc.json()["file_type"] == "pdf"
    assert client.post("/v1/samples/../../etc").status_code == 404
    assert client.post("/v1/samples/nope").status_code == 404


def test_templates_and_settings(client):
    t = client.get("/v1/templates").json()["data"]
    assert {"invoice", "receipt", "purchase_order"} <= {x["name"] for x in t}
    inv = client.get("/v1/templates/invoice").json()
    assert inv["schema"]["properties"]["total_amount"]["type"] == "number"
    assert client.get("/v1/templates/nope").json()["error"]["code"] == "not_found"
    s = client.get("/v1/settings").json()
    assert s["local_only"] is True and "providers" in s
    blob = json.dumps(s)
    assert "api_key" not in blob.replace("api_key_configured", "")
