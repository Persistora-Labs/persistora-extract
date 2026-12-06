"""Invoice review over the API: corrections with history, re-validation, approval, approved export."""

import csv
import io
import json

from sqlalchemy import func, select

from persistora_extract.config import Settings
from persistora_extract.db import ReviewEvent
from tests.conftest import make_client, upload, wait_done

# Fictional: 650.00 + "State levy (8%)" 52.00 = 702.00, a tax wording the engine does not read.
DEMO = "invoice_missed_tax.pdf"


def extract(client, name: str = DEMO, template: str = "invoice", headers: dict | None = None) -> str:
    doc = upload(client, name, headers=headers).json()
    job = client.post(
        "/v1/extractions", json={"document_id": doc["id"], "template": template}, headers=headers or {}
    ).json()
    assert wait_done(client, job["id"], headers=headers)["status"] == "succeeded"
    return job["id"]


def csv_rows(content: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8"))))


def test_acceptance_scenario_tax_missed_corrected_approved_exported(settings):
    with make_client(settings) as client:
        ext = extract(client)

        # The extractor misses the "State levy (8%)" line, so the totals rule fails.
        r = client.get(f"/v1/extractions/{ext}/review")
        assert r.status_code == 200, r.text
        rev = r.json()
        assert rev["status"] == "not_reviewed" and rev["can_export"] is False
        assert [f["path"] for f in rev["fields"]][:3] == ["tax", "subtotal", "total_amount"]
        tax = rev["fields"][0]
        assert tax["status"] == "missing" and tax["value"] is None and tax["evidence"] is None
        assert {"subtotal", "total_amount"} <= {
            f["path"] for f in rev["fields"] if f["status"] == "rule_failed"
        }
        assert {i.get("field") or i.get("rule") for i in rev["issues"]} == {"tax", "totals_reconcile"}
        assert all(i["severity"] == "warning" for i in rev["issues"])

        # Nothing is approved or exportable yet.
        r = client.post(f"/v1/extractions/{ext}/review/approve", json={"reviewer": "Dana"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "unresolved_issues"
        r = client.get(f"/v1/extractions/{ext}/review/export")
        assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"

        # The bookkeeper enters the tax from the page; validation runs again on the reviewed values.
        r = client.post(
            f"/v1/extractions/{ext}/review/corrections",
            json={"changes": {"tax": "52.00"}, "reviewer": "Dana"},
        )
        assert r.status_code == 200, r.text
        rev = r.json()
        assert rev["status"] == "in_review" and rev["issues"] == [] and rev["schema_valid"] is True
        tax = next(f for f in rev["fields"] if f["path"] == "tax")
        assert tax == tax | {"value": 52.0, "original_value": None, "corrected": True, "status": "valid"}
        assert {r["id"]: r["status"] for r in rev["rules"]}["totals_reconcile"] == "passed"
        [change] = rev["history"]
        assert change["kind"] == "correction" and change["field"] == "tax"
        assert change["previous_value"] is None and change["new_value"] == 52.0
        assert change["reviewer"] == "Dana" and change["created_at"]

        r = client.post(f"/v1/extractions/{ext}/review/approve", json={"reviewer": "Dana"})
        assert r.status_code == 200, r.text
        rev = r.json()
        assert rev["status"] == "approved" and rev["can_export"] is True
        assert rev["approval"]["reviewer"] == "Dana" and rev["approval"]["values"]["tax"] == 52.0

        r = client.get(f"/v1/extractions/{ext}/review/export?format=csv")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        assert f'filename="{ext}-approved.csv"' in r.headers["content-disposition"]
        [row] = csv_rows(r.content)
        assert row["tax"] == "52.00" and row["subtotal"] == "650.00" and row["total_amount"] == "702.00"
        assert row["vendor_name"] == "Larkspur Paper & Print Co." and row["invoice_number"] == "LPP-2041"
        assert row["invoice_date"] == "2026-11-03" and row["corrected_fields"] == "tax"
        assert row["approved_by"] == "Dana" and row["extraction_id"] == ext
        assert row["document"] == DEMO

        # The extractor's original result is unchanged and still retrievable.
        result = client.get(f"/v1/extractions/{ext}/result").json()
        assert result["data"]["tax"] is None and result["corrected_data"]["tax"] == 52.0
        raw = json.loads(client.get(f"/v1/extractions/{ext}/export?format=json&corrected=false").content)
        assert raw["data"]["tax"] is None and raw["corrected"] is False
        # The existing per-field CSV export keeps its format for existing callers.
        legacy = csv_rows(client.get(f"/v1/extractions/{ext}/export?format=csv").content)
        assert list(legacy[0]) == [
            "field",
            "value",
            "status",
            "page",
            "method",
            "validation",
            "quality_level",
            "quality_score",
            "grounded",
            "evidence_text",
            "corrected",
        ]
        assert {r["field"]: r["value"] for r in legacy}["tax"] == "52.0"

        audit = json.loads(client.get(f"/v1/extractions/{ext}/review/export?format=json").content)
        assert audit["approved_values"]["tax"] == 52.0 and audit["original_values"]["tax"] is None
        assert [h["kind"] for h in audit["history"]] == ["correction", "approval"]

    # The review survives a server restart (same database, new process state).
    with make_client(settings) as client:
        rev = client.get(f"/v1/extractions/{ext}/review").json()
        assert rev["status"] == "approved"
        assert next(f for f in rev["fields"] if f["path"] == "tax")["value"] == 52.0
        assert [h["kind"] for h in rev["history"]] == ["correction", "approval"]
        assert csv_rows(client.get(f"/v1/extractions/{ext}/review/export").content)[0]["tax"] == "52.00"


def test_a_tax_with_its_rate_in_the_label_is_read_with_evidence(client):
    # The same invoice with "8% Sales Tax": the amount is read, the rate is not.
    ext = extract(client, "invoice_review_demo.pdf")
    rev = client.get(f"/v1/extractions/{ext}/review").json()
    fields = {f["path"]: f for f in rev["fields"]}
    assert fields["tax"]["value"] == 52.0 and fields["tax"]["status"] == "valid"
    ev = fields["tax"]["evidence"]
    assert ev["page"] == 1 and len(ev["bbox"]) == 4 and "52.00" in ev["text"]
    assert fields["vendor_name"]["value"] == "Larkspur Paper & Print Co."
    # Every value read passes; due date and currency are not printed on this invoice, and the
    # accounting fields are for a reviewer to fill in: empty, with no issue raised.
    assert all(f["status"] in ("valid", "empty") for f in rev["fields"]) and rev["issues"] == []
    assert {f["path"] for f in rev["fields"] if f["status"] == "empty"} <= {
        "due_date",
        "currency",
        "account_code",
        "tax_code",
        "description",
    }


def test_changing_an_approved_value_requires_approval_again(client):
    ext = extract(client)
    client.post(f"/v1/extractions/{ext}/review/corrections", json={"changes": {"tax": 52}})
    assert client.post(f"/v1/extractions/{ext}/review/approve", json={"reviewer": "Dana"}).status_code == 200

    rev = client.post(
        f"/v1/extractions/{ext}/review/corrections",
        json={"changes": {"vendor_name": "Larkspur Paper and Print Co."}, "reviewer": "Sam"},
    ).json()
    assert rev["status"] == "changed_after_approval" and rev["can_export"] is False
    r = client.get(f"/v1/extractions/{ext}/review/export")
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"

    # Setting the value back is still a change: the approval stays withdrawn.
    client.post(
        f"/v1/extractions/{ext}/review/corrections",
        json={"changes": {"vendor_name": "Larkspur Paper & Print Co."}},
    )
    assert client.get(f"/v1/extractions/{ext}/review").json()["status"] == "changed_after_approval"

    rev = client.post(f"/v1/extractions/{ext}/review/approve", json={"reviewer": "Sam"}).json()
    assert rev["status"] == "approved" and rev["approval"]["reviewer"] == "Sam"
    [row] = csv_rows(client.get(f"/v1/extractions/{ext}/review/export").content)
    assert row["approved_by"] == "Sam" and row["corrected_fields"] == "tax"
    kinds = [h["kind"] for h in client.get(f"/v1/extractions/{ext}/review").json()["history"]]
    assert kinds == ["correction", "approval", "correction", "correction", "approval"]


def test_approving_twice_records_one_approval(client):
    ext = extract(client)
    client.post(f"/v1/extractions/{ext}/review/corrections", json={"changes": {"tax": 52}})
    for _ in range(2):
        assert (
            client.post(f"/v1/extractions/{ext}/review/approve", json={"reviewer": "Dana"}).status_code == 200
        )
    history = client.get(f"/v1/extractions/{ext}/review").json()["history"]
    assert [h["kind"] for h in history] == ["correction", "approval"]


def test_warnings_can_be_acknowledged_and_are_recorded(client):
    ext = extract(client)
    r = client.post(
        f"/v1/extractions/{ext}/review/approve", json={"reviewer": "Dana", "acknowledge_issues": True}
    )
    assert r.status_code == 200, r.text
    approval = r.json()["approval"]
    assert {i.get("field") or i.get("rule") for i in approval["acknowledged_issues"]} == {
        "tax",
        "totals_reconcile",
    }
    [row] = csv_rows(client.get(f"/v1/extractions/{ext}/review/export").content)
    assert row["tax"] == "" and row["corrected_fields"] == ""


def test_blocking_issues_prevent_approval(client):
    ext = extract(client)
    rev = client.post(
        f"/v1/extractions/{ext}/review/corrections", json={"changes": {"total_amount": None}}
    ).json()
    blocking = {"severity": "blocking", "field": "total_amount", "message": "Required, but empty."}
    assert blocking in rev["issues"]
    assert rev["fields"][0]["path"] == "total_amount" and rev["fields"][0]["status"] == "missing_required"
    r = client.post(
        f"/v1/extractions/{ext}/review/approve", json={"reviewer": "Dana", "acknowledge_issues": True}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "review_blocked"


def test_invalid_corrections_are_rejected_without_changes(client):
    ext = extract(client)
    url = f"/v1/extractions/{ext}/review/corrections"
    for changes, code, field in [
        ({"tax": "fifty"}, "invalid_value", "tax"),
        ({"tax": True}, "invalid_value", "tax"),
        ({"tax": "1,234.00"}, "invalid_value", "tax"),
        ({"invoice_date": "03/11/2026"}, "invalid_value", "invoice_date"),
        ({"invoice_date": "2026-02-30"}, "invalid_value", "invoice_date"),
        ({"vendor_name": 12}, "invalid_value", "vendor_name"),
    ]:
        r = client.post(url, json={"changes": changes})
        assert r.status_code == 422, (changes, r.text)
        assert r.json()["error"]["code"] == code and r.json()["error"]["details"]["field"] == field
    r = client.post(url, json={"changes": {"customer_name": "Someone else"}})
    assert r.status_code == 422 and "customer_name" in r.json()["error"]["message"]
    assert client.post(url, json={"changes": {}}).status_code == 422
    assert client.get(f"/v1/extractions/{ext}/review").json()["history"] == []


def test_unchanged_values_are_not_logged(client):
    ext = extract(client)
    rev = client.post(
        f"/v1/extractions/{ext}/review/corrections",
        json={"changes": {"subtotal": 650, "invoice_number": " LPP-2041 "}},
    ).json()
    assert rev["history"] == [] and rev["status"] == "not_reviewed"


def test_existing_corrections_endpoint_is_logged_and_withdraws_approval(client):
    ext = extract(client)
    client.post(f"/v1/extractions/{ext}/review/corrections", json={"changes": {"tax": 52}})
    client.post(f"/v1/extractions/{ext}/review/approve", json={"reviewer": "Dana"})
    data = client.get(f"/v1/extractions/{ext}/result").json()["corrected_data"]
    data["total_amount"] = 700.0
    data["customer_name"] = "Juniper St. Bakery"
    assert client.put(f"/v1/extractions/{ext}/corrections", json={"data": data}).status_code == 200
    rev = client.get(f"/v1/extractions/{ext}/review").json()
    assert rev["status"] == "changed_after_approval"
    logged = {
        h["field"]: h
        for h in rev["history"]
        if h["kind"] == "correction" and h["source"] == "corrections_api"
    }
    assert logged["total_amount"]["previous_value"] == 702.0 and logged["total_amount"]["new_value"] == 700.0
    assert "customer_name" in logged


def test_formula_injection_is_neutralised_in_the_approved_csv(client):
    ext = extract(client)
    client.post(
        f"/v1/extractions/{ext}/review/corrections",
        json={"changes": {"tax": 52, "vendor_name": '=HYPERLINK("http://example.invalid","x")'}},
    )
    client.post(f"/v1/extractions/{ext}/review/approve", json={"reviewer": "@Dana"})
    [row] = csv_rows(client.get(f"/v1/extractions/{ext}/review/export").content)
    assert row["vendor_name"].startswith("'=") and row["approved_by"] == "'@Dana"


def test_review_is_only_for_invoices(client):
    ext = extract(client, "purchase_order.pdf", template="purchase_order")
    r = client.get(f"/v1/extractions/{ext}/review")
    assert r.status_code == 409 and r.json()["error"]["code"] == "review_not_available"
    assert client.get("/v1/extractions/ext_missing/review").status_code == 404


def test_deleting_the_extraction_deletes_its_review(client):
    ext = extract(client)
    client.post(f"/v1/extractions/{ext}/review/corrections", json={"changes": {"tax": 52}})
    session = client.app.state.persistora.Session
    with session() as s:
        assert s.scalar(select(func.count()).select_from(ReviewEvent)) == 1
    assert client.delete(f"/v1/extractions/{ext}").status_code == 204
    with session() as s:
        assert s.scalar(select(func.count()).select_from(ReviewEvent)) == 0


def test_reviews_are_isolated_per_tenant(tmp_path):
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
        ext = extract(client, headers=acme)
        assert client.get(f"/v1/extractions/{ext}/review", headers=acme).status_code == 200
        for method, path, body in [
            ("get", "", None),
            ("post", "/corrections", {"changes": {"tax": 52}}),
            ("post", "/approve", {"reviewer": "x", "acknowledge_issues": True}),
            ("get", "/export", None),
        ]:
            r = client.request(method, f"/v1/extractions/{ext}/review{path}", json=body, headers=globex)
            assert r.status_code == 404, (path, r.text)
        assert client.get(f"/v1/extractions/{ext}/review", headers=acme).json()["history"] == []
