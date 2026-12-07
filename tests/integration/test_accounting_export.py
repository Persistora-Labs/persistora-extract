"""The accounting workflow over the API: a client's batches, accounting fields, duplicate
warnings across batches, and the accounting CSV next to the unchanged default export."""

import csv
import io
import json
from pathlib import Path

from persistora_extract.config import Settings
from tests.conftest import fresh_test_database, load_fixture, make_client
from tests.integration.test_batch_export import check_against_schema
from tests.integration.test_batches import add, by_name, wait_batch

ACCEPTANCE = Path(__file__).resolve().parents[1] / "fixtures" / "acceptance"
LARKSPUR = "01_larkspur-print_LPP-2041.pdf"
HARBOR = "02_harborpine_HPS-2048.pdf"
KESTREL = "03_kestrel-eng_KE-2055.pdf"
BROKEN = "truncated.pdf"


def file(name: str) -> bytes:
    return (ACCEPTANCE / name).read_bytes()


def settings_for(tmp_path, **kw) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        database_url=fresh_test_database(),
        # One job thread: pdfium is not thread-safe, and two jobs rendering previews at once in
        # threads abort the process on Linux and macOS. The server's default isolation runs each
        # job in its own process.
        isolation="thread",
        worker_threads=1,
        poll_interval_seconds=0.05,
        rate_limit_per_minute=10_000,
        cors_origins="",
        _env_file=None,
        **kw,
    )


def correct(client, ext: str, changes: dict, reviewer: str = "Dana"):
    r = client.post(
        f"/v1/extractions/{ext}/review/corrections", json={"changes": changes, "reviewer": reviewer}
    )
    assert r.status_code == 200, r.text
    return r.json()


def approve(client, ext: str, reviewer: str = "Dana"):
    r = client.post(
        f"/v1/extractions/{ext}/review/approve", json={"reviewer": reviewer, "acknowledge_issues": True}
    )
    assert r.status_code == 200, r.text
    return r.json()


def rows(content: bytes) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
    return list(reader)


def test_client_batches_duplicates_and_accounting_export(tmp_path):
    settings = settings_for(tmp_path)
    with make_client(settings) as client:
        cl = client.post(
            "/v1/clients", json={"name": "Juniper Street Bakery", "default_currency": "USD"}
        ).json()
        october = client.post("/v1/batches", json={"name": "October", "client_id": cl["id"]}).json()
        november = client.post("/v1/batches", json={"name": "November", "client_id": cl["id"]}).json()

        add(client, october["id"], LARKSPUR, file(LARKSPUR))
        for name in (LARKSPUR, HARBOR, KESTREL):  # Larkspur LPP-2041 arrives again in November
            assert add(client, november["id"], name, file(name)).status_code == 201
        assert add(client, november["id"], BROKEN, load_fixture(BROKEN)).status_code == 201
        wait_batch(client, october["id"])
        b = wait_batch(client, november["id"])
        items = by_name(b)
        assert b["counts"]["duplicates"] == 1 and b["counts"]["failed"] == 1

        # The repeated invoice is flagged on both sides and is never "ready" while unresolved.
        lark = items[LARKSPUR]
        assert lark["duplicates"] == {
            "likely": 1,
            "possible": 0,
            "unresolved": 1,
            "marked_duplicate_of": None,
        }
        assert lark["queue"] == "check"
        # Before approval the preview already names the duplicate, not only the missing approval.
        early = client.get(f"/v1/batches/{november['id']}/export/summary?profile=accounting").json()
        assert {e["filename"]: e["reasons"] for e in early["excluded"]}[LARKSPUR] == [
            "not approved yet",
            "1 likely duplicate not resolved: decide on the review screen",
        ]
        o = client.get(f"/v1/batches/{october['id']}").json()
        assert o["items"][0]["duplicates"]["unresolved"] == 1

        ext = {name: items[name]["extraction_id"] for name in (LARKSPUR, HARBOR, KESTREL)}
        rev = client.get(f"/v1/extractions/{ext[LARKSPUR]}/review").json()
        assert rev["client"]["default_currency"] == "USD" and rev["batch"]["name"] == "November"
        [match] = rev["duplicates"]
        assert (
            match["level"] == "likely" and match["other"]["batch_name"] == "October" and not match["resolved"]
        )
        assert {s["field"]: s["same"] for s in match["signals"]}["total_amount"] is True
        assert rev["accounting"]["ready"] is False
        assert any("likely duplicate" in p for p in rev["accounting"]["problems"])
        assert "Account code is required by this export and is empty" in rev["accounting"]["problems"]

        # Fields: the eight read from the document plus the three a reviewer enters.
        fields = {f["path"]: f for f in rev["fields"]}
        assert set(fields) == {
            "vendor_name",
            "invoice_number",
            "invoice_date",
            "due_date",
            "currency",
            "subtotal",
            "tax",
            "total_amount",
            "account_code",
            "tax_code",
            "description",
        }
        assert (
            fields["account_code"]["origin"] == "entered"
            and fields["account_code"]["value_source"] == "empty"
        )
        assert (
            fields["vendor_name"]["value_source"] == "extracted"
            and fields["vendor_name"]["evidence"]["page"] == 1
        )

        # Invalid values are refused with the field named.
        for bad in (
            {"currency": "dollars"},
            {"due_date": "01/12/2026"},
            {"account_code": "x" * 101},
            {"tax": "1,000"},
        ):
            r = client.post(f"/v1/extractions/{ext[KESTREL]}/review/corrections", json={"changes": bad})
            assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_value", bad
            assert r.json()["error"]["details"]["field"] == next(iter(bad))
        r = client.post(f"/v1/extractions/{ext[KESTREL]}/review/corrections", json={"changes": {"iban": "x"}})
        assert r.status_code == 422

        # Enter the accounting fields; the history records old and new value, reviewer and time.
        rev = correct(
            client,
            ext[KESTREL],
            {"account_code": "6200", "description": "Engineering, Nov", "currency": "usd"},
        )
        fields = {f["path"]: f for f in rev["fields"]}
        assert (
            fields["account_code"]["value"] == "6200" and fields["account_code"]["value_source"] == "entered"
        )
        assert fields["currency"]["value"] == "USD"
        last = rev["history"][-1]
        assert last["kind"] == "correction" and last["reviewer"] == "Dana" and last["created_at"]
        assert {(h["field"], h["previous_value"], h["new_value"]) for h in rev["history"]} >= {
            ("account_code", None, "6200"),
            ("description", None, "Engineering, Nov"),
        }
        assert rev["accounting"]["ready"] is True
        approve(client, ext[KESTREL])

        # Editing an entered field after approval withdraws the approval; the original stays.
        rev = correct(client, ext[KESTREL], {"account_code": "6210"}, reviewer="Sam")
        assert rev["status"] == "changed_after_approval"
        r = client.get(f"/v1/extractions/{ext[KESTREL]}/result").json()
        assert "account_code" not in (r["data"] or {}) and r["corrected_data"].get("account_code") is None
        approve(client, ext[KESTREL], reviewer="Sam")

        # Harbor is approved without an account code: approved, but not accounting-ready.
        approve(client, ext[HARBOR])

        # Larkspur: resolve the duplicate. Only a current match can be decided.
        r = client.post(
            f"/v1/extractions/{ext[LARKSPUR]}/review/duplicates",
            json={
                "other_extraction_id": ext[HARBOR],
                "decision": "duplicate",
                "reason": "x",
                "reviewer": "Dana",
            },
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_a_duplicate_match"
        r = client.post(
            f"/v1/extractions/{ext[LARKSPUR]}/review/duplicates",
            json={
                "other_extraction_id": match["other"]["extraction_id"],
                "decision": "maybe",
                "reason": "x",
                "reviewer": "D",
            },
        )
        assert r.status_code == 422
        r = client.post(
            f"/v1/extractions/{ext[LARKSPUR]}/review/duplicates",
            json={
                "other_extraction_id": match["other"]["extraction_id"],
                "decision": "duplicate",
                "reason": "The client sent October's invoice again",
                "reviewer": "Dana",
            },
        )
        assert r.status_code == 200, r.text
        rev = r.json()
        assert rev["duplicate_summary"]["marked_duplicate_of"]["batch_name"] == "October"
        assert rev["duplicates"][0]["resolved"] is True
        decision = rev["history"][-1]
        assert decision["kind"] == "duplicate_decision" and decision["decision"] == "duplicate"
        assert (
            decision["reason"] == "The client sent October's invoice again" and decision["reviewer"] == "Dana"
        )
        correct(client, ext[LARKSPUR], {"account_code": "6100"})
        approve(client, ext[LARKSPUR])
        # Nothing is deleted: both files and both extractions are still there.
        assert client.get(f"/v1/extractions/{match['other']['extraction_id']}").status_code == 200
        assert client.get(f"/v1/batches/{november['id']}").json()["counts"]["duplicates"] == 0

        # The preview: counts, reasons, profile and columns.
        summary = client.get(f"/v1/batches/{november['id']}/export/summary?profile=accounting").json()
        assert summary["counts"] == {"total": 4, "approved": 3, "exportable": 1, "excluded": 3}
        assert summary["profile"]["name"] == "accounting" and summary["profile"]["verified_import"] is False
        assert "not the import format of QuickBooks Online, Xero" in summary["profile"]["compatibility_note"]
        assert summary["columns"][:3] == ["supplier_name", "invoice_number", "invoice_date"]
        excluded = {e["filename"]: e["reasons"] for e in summary["excluded"]}
        assert excluded[HARBOR] == ["Account code is required by this export and is empty"]
        assert excluded[LARKSPUR] == [
            "marked by a reviewer as a duplicate of 01_larkspur-print_LPP-2041.pdf in October"
        ]
        assert excluded[BROKEN] == ["failed to process"]
        assert [i["filename"] for i in summary["included"]] == [KESTREL]

        r = client.get(f"/v1/batches/{november['id']}/export?profile=accounting")
        assert r.status_code == 200 and r.headers["Export-Profile"] == "accounting"
        assert r.headers["Batch-Export-Rows"] == "1" and r.headers["Batch-Export-Excluded"] == "3"
        [row] = rows(r.content)
        assert row["supplier_name"] == "Kestrel Engineering Ltd" and row["invoice_number"] == "KE-2055"
        assert (
            row["account_code"] == "6210"
            and row["currency"] == "USD"
            and row["description"] == "Engineering, Nov"
        )
        assert (row["subtotal"], row["tax_amount"], row["total_amount"]) == ("987.20", "197.44", "1184.64")
        assert row["source_document"] == KESTREL and row["extraction_id"] == ext[KESTREL]

        # The default export is unchanged: its published columns, every approved invoice.
        r = client.get(f"/v1/batches/{november['id']}/export")
        records = check_against_schema(r.content)
        assert sorted(x["document"] for x in records) == sorted([LARKSPUR, HARBOR, KESTREL])
        assert client.get(f"/v1/batches/{november['id']}/export/summary").json()["rows"] == 3
        assert client.get(f"/v1/batches/{november['id']}/export?profile=approved").content == r.content

        assert client.get(f"/v1/batches/{november['id']}/export?profile=quickbooks").status_code == 422
        r = client.get(f"/v1/batches/{october['id']}/export?profile=accounting")
        assert r.status_code == 409 and r.json()["error"]["code"] == "nothing_exportable"

    # After a restart the decision, the approvals and the export are the same.
    with make_client(settings) as client:
        again = client.get(f"/v1/batches/{november['id']}/export/summary?profile=accounting").json()
        assert again["counts"] == summary["counts"] and again["excluded"] == summary["excluded"]
        o = client.get(f"/v1/batches/{october['id']}").json()
        assert o["items"][0]["duplicates"]["unresolved"] == 0  # resolved from the other side


def test_escaping_precision_and_leading_zeros(tmp_path):
    with make_client(settings_for(tmp_path)) as client:
        b = client.post("/v1/batches", json={"name": "Escaping"}).json()
        item = add(client, b["id"], "invoice.pdf").json()
        wait_batch(client, b["id"])
        ext = item["extraction_id"]
        correct(
            client,
            ext,
            {
                "vendor_name": '=HYPERLINK("http://x")',
                "invoice_number": "000123",
                "invoice_date": "2026-11-03",
                "currency": "KWD",
                "subtotal": "1.234",
                "tax": "0.1",
                "total_amount": "1.334",
                "account_code": "+6100",
                "description": 'Café "Zürich", Küche\nzweite Zeile',
            },
        )
        approve(client, ext)
        summary = client.get(f"/v1/batches/{b['id']}/export/summary?profile=accounting").json()
        assert summary["counts"]["exportable"] == 1
        assert {(m["column"]) for m in summary["modified_cells"]} == {"supplier_name", "account_code"}
        content = client.get(f"/v1/batches/{b['id']}/export?profile=accounting").content
        assert not content.startswith(b"\xef\xbb\xbf")
        [row] = rows(content)
        assert row["supplier_name"] == '\'=HYPERLINK("http://x")' and row["account_code"] == "'+6100"
        assert row["invoice_number"] == "000123"
        assert (row["subtotal"], row["tax_amount"], row["total_amount"]) == ("1.234", "0.100", "1.334")
        assert row["description"] == 'Café "Zürich", Küche\nzweite Zeile'

        # The same amounts in a currency without decimals are not rounded: the invoice is left out.
        correct(client, ext, {"currency": "JPY"})
        approve(client, ext)
        summary = client.get(f"/v1/batches/{b['id']}/export/summary?profile=accounting").json()
        [ex] = summary["excluded"]
        assert any(r.startswith("Subtotal 1.234 has 3 decimals; this export allows 0") for r in ex["reasons"])
        assert client.get(f"/v1/batches/{b['id']}/export?profile=accounting").status_code == 409
        # The default export keeps every decimal (at least two), as the accounting CSV does.
        assert (
            check_against_schema(client.get(f"/v1/batches/{b['id']}/export").content)[0]["invoice_number"]
            == "000123"
        )


def test_an_approval_from_before_the_accounting_fields_must_be_renewed(tmp_path):
    with make_client(settings_for(tmp_path)) as client:
        b = client.post("/v1/batches", json={"name": "Old approval"}).json()
        item = add(client, b["id"], "invoice.pdf").json()
        wait_batch(client, b["id"])
        ext = item["extraction_id"]
        correct(client, ext, {"currency": "USD", "account_code": "6100"})
        approve(client, ext)
        # Rewrite the approval as the previous version stored it: the six published fields only.
        from persistora_extract.db import ReviewEvent

        Session = client.app.state.persistora.Session
        with Session() as s:
            ev = s.query(ReviewEvent).filter_by(extraction_id=ext, kind="approval").one()
            values = {
                k: ev.new_value["values"][k]
                for k in ("vendor_name", "invoice_number", "invoice_date", "subtotal", "tax", "total_amount")
            }
            ev.new_value = {"values": values, "acknowledged_issues": []}
            s.commit()
        assert client.get(f"/v1/batches/{b['id']}/export").status_code == 200  # default export unaffected
        [ex] = client.get(f"/v1/batches/{b['id']}/export/summary?profile=accounting").json()["excluded"]
        assert any("was not part of the review when this invoice was approved" in r for r in ex["reasons"])


def test_a_profile_file_maps_the_columns(tmp_path):
    path = tmp_path / "profiles.json"
    path.write_text(
        json.dumps(
            {
                "profiles": [
                    {
                        "name": "firm_bills",
                        "label": "Firm bills (pilot template)",
                        "columns": [
                            {"header": "*Supplier", "source": "vendor_name"},
                            {"header": "*Bill No", "source": "invoice_number"},
                            {"header": "*Bill Date", "source": "invoice_date"},
                            {"header": "*Amount", "source": "total_amount"},
                            {"header": "*Account", "source": "account_code"},
                            {"header": "Client", "source": "client_name"},
                            {"header": "Status", "value": "Draft"},
                        ],
                        "required": [
                            "vendor_name",
                            "invoice_number",
                            "invoice_date",
                            "total_amount",
                            "account_code",
                        ],
                        "date_format": "DD/MM/YYYY",
                        "amount_decimals": 2,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with make_client(settings_for(tmp_path, export_profiles_file=path)) as client:
        names = [p["name"] for p in client.get("/v1/export-profiles").json()["data"]]
        assert names == ["approved", "accounting", "firm_bills"]
        cl = client.post("/v1/clients", json={"name": "Juniper Street Bakery"}).json()
        b = client.post("/v1/batches", json={"name": "Nov", "client_id": cl["id"]}).json()
        item = add(client, b["id"], "invoice.pdf").json()
        wait_batch(client, b["id"])
        correct(client, item["extraction_id"], {"account_code": "400", "invoice_date": "2026-11-03"})
        approve(client, item["extraction_id"])
        r = client.get(f"/v1/batches/{b['id']}/export?profile=firm_bills")
        assert r.status_code == 200, r.text
        [row] = rows(r.content)
        assert list(row) == ["*Supplier", "*Bill No", "*Bill Date", "*Amount", "*Account", "Client", "Status"]
        assert row["*Bill Date"] == "03/11/2026" and row["*Account"] == "400"
        assert row["Client"] == "Juniper Street Bakery" and row["Status"] == "Draft"
        rev = client.get(f"/v1/extractions/{item['extraction_id']}/review?profile=firm_bills").json()
        assert rev["accounting"]["profile"] == "firm_bills" and rev["accounting"]["ready"] is True
        assert client.get(f"/v1/extractions/{item['extraction_id']}/review?profile=nope").status_code == 422


def test_a_broken_profile_file_stops_the_server(tmp_path):
    import pytest

    from persistora_extract.accounting import ProfileError

    path = tmp_path / "profiles.json"
    path.write_text(
        '{"profiles": [{"name": "x", "columns": [{"header": "A", "source": "iban"}]}]}', encoding="utf-8"
    )
    with pytest.raises(ProfileError, match="unknown source"):
        make_client(settings_for(tmp_path, export_profiles_file=path))
