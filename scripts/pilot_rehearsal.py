"""Rehearse the first pilot batch end to end on fictional invoices: 30 bills, one bookkeeper.

    python scripts/pilot_rehearsal.py --out D:/tmp/pilot-rehearsal [--keep]

What the first firm will do (docs/pilot/first-pilot/README.md), with every outside input replaced by a
stand-in that is labelled as one:

1. 30 fictional supplier invoices for one client: the 20 acceptance invoices
   (tests/fixtures/acceptance, with their known traps: a tax wording the engine misses, the
   client's address printed first, two taxes, no currency) and 10 more in the same layouts, plus
   a re-sent copy of one of them under another file name. A truth sheet with the values a
   bookkeeper would confirm.
2. A local server with sign-in on and a **stand-in firm template** loaded as an export profile
   (made-up headers, DD/MM/YYYY, net, tax and gross columns; not any accounting product's).
3. One bookkeeper, the firm's owner, signed in with a staff account: adds the client, uploads the
   batch, corrects every value that differs from the truth, enters the account and tax codes,
   marks the re-sent copy as a duplicate, approves the 30 bills and exports them with the template.
4. The export is reconciled against the truth sheet (benchmarks/reconcile.py).
5. A **stand-in import**: a small ledger that reads the file the way a bill import does (header,
   required cells, dates, amounts, net + tax = gross, one bill per supplier and number) and writes
   its own bills report, with other column names and formatted amounts.
6. The scorecard (benchmarks/scorecard.py) compares the approved export with that report.

Nothing here proves an accounting product accepts the file: the import and the hands-on times
are the firm's to measure. Every file is written under ``--out`` (default: a temporary folder);
only the aggregate result is meant for the repository. Exits 1 if any check failed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import beta_rehearsal as br  # noqa: E402
import generate_acceptance_invoices as gen  # noqa: E402

from benchmarks import reconcile, scorecard  # noqa: E402
from benchmarks.pilot import load_approved, load_truth  # noqa: E402

ACCEPTANCE = ROOT / "tests" / "fixtures" / "acceptance"
CURRENCY = "USD"
CLIENT = "Juniper Street Bakery"
OWNER = ("owner@firm-rehearsal.example", "Olive Owner")
PROFILE = "standin-bills"
# A made-up bill import template: not the headers of any accounting product.
PROFILES = {
    "profiles": [
        {
            "name": PROFILE,
            "label": "Stand-in firm template (rehearsal)",
            "description": "Fictional template for the pilot rehearsal; not any accounting product's.",
            "columns": [
                {"header": "Supplier", "source": "vendor_name"},
                {"header": "Bill Ref", "source": "invoice_number"},
                {"header": "Bill Date", "source": "invoice_date"},
                {"header": "Due", "source": "due_date"},
                {"header": "Account", "source": "account_code"},
                {"header": "Tax Code", "source": "tax_code"},
                {"header": "Net", "source": "subtotal"},
                {"header": "Tax", "source": "tax"},
                {"header": "Gross", "source": "total_amount"},
                {"header": "Currency", "source": "currency"},
                {"header": "Memo", "source": "description"},
                {"header": "Source File", "source": "document"},
            ],
            "required": [
                "vendor_name",
                "invoice_number",
                "invoice_date",
                "subtotal",
                "tax",
                "total_amount",
                "account_code",
                "tax_code",
                "currency",
            ],
            "date_format": "DD/MM/YYYY",
            "amount_decimals": "currency",
            "bom": False,
            "compatibility_note": "Rehearsal stand-in; not checked with any accounting product.",
        }
    ]
}
# A made-up chart of accounts, one code per supplier.
ACCOUNTS = ["6100", "5200", "6400", "6150", "6200", "6300", "6250", "6450", "6500", "6350"]
FIELDS = {  # truth column -> reviewed field
    "vendor_name": "vendor_name",
    "invoice_number": "invoice_number",
    "invoice_date": "invoice_date",
    "subtotal": "subtotal",
    "tax": "tax",
    "total_amount": "total_amount",
}
AMOUNTS = {"subtotal", "tax", "total_amount"}
IMPORTED_COLUMNS = (
    "vendor_name=Contact,invoice_number=Reference,currency=Currency,tax=Tax amount,total_amount=Bill total"
)

FAILURES: list[str] = []


def check(name: str, ok: Any, detail: Any = "") -> bool:
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f": {detail}" if detail != "" else ""), flush=True)
    if not ok:
        FAILURES.append(name)
    return bool(ok)


# --- the batch ---------------------------------------------------------------------------------


def build_batch() -> tuple[dict[str, bytes], list[dict[str, Any]], tuple[str, str]]:
    """(files in upload order, truth rows for the 30 bills, (re-sent copy, its original))."""
    files: dict[str, bytes] = {}
    truth: list[dict[str, Any]] = []
    known = json.loads((ACCEPTANCE / "truth.json").read_text(encoding="utf-8"))
    for inv in known["invoices"]:
        files[inv["file"]] = (ACCEPTANCE / inv["file"]).read_bytes()
        truth.append(
            {
                "file": inv["file"],
                "vendor_name": inv["supplier"],
                "invoice_number": inv["invoice_number"],
                "invoice_date": inv["invoice_date"],
                "currency": CURRENCY,
                "subtotal": inv["subtotal"],
                "tax": inv["tax"],
                "total_amount": inv["total_amount"],
            }
        )
    plan = [  # (supplier, layout, rate, label) for the 10 more
        (0, "classic", 0.0825, "Sales Tax (8.25%)"),
        (1, "band", 0.20, "VAT 20%"),
        (2, "classic", 0.0825, "Sales Tax (8.25%)"),
        (3, "client_first", 0.08, "Sales Tax (8%)"),
        (4, "two_taxes", 0.0, ""),
        (5, "classic", 0.0825, "Sales Tax (8.25%)"),
        (6, "band", 0.20, "VAT 20%"),
        (7, "classic", 0.0, "Tax"),
        (8, "client_first", 0.0825, "Tax (8.25%)"),
        (9, "band", 0.20, "VAT 20%"),
    ]
    for k, (si, layout, rate, label) in enumerate(plan):
        s = gen.SUPPLIERS[si]
        number = f"{s.prefix}-{3100 + k}"
        day = 2 + (k * 5) % 26
        pdf, subtotal, tax = gen.LAYOUTS[layout](s, number, day, gen._items(40 + k), rate, label)
        name = f"{21 + k:02d}_{s.domain}_{number}.pdf"
        files[name] = pdf
        truth.append(
            {
                "file": name,
                "vendor_name": s.name,
                "invoice_number": number,
                "invoice_date": f"2026-11-{day:02d}",
                "currency": CURRENCY,
                "subtotal": subtotal,
                "tax": tax,
                "total_amount": round(subtotal + tax, 2),
            }
        )
    original = truth[1]["file"]
    resent = "resent_" + original
    files[resent] = files[original] + b"\n% re-sent by the supplier\n"  # same invoice, other bytes
    return files, truth, (resent, original)


def write_truth(path: Path, truth: list[dict[str, Any]]) -> None:
    cols = [
        "file",
        "vendor_name",
        "invoice_number",
        "invoice_date",
        "currency",
        "subtotal",
        "tax",
        "total_amount",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(truth)


# --- the bookkeeper ------------------------------------------------------------------------------


def same(field: str, got: Any, want: Any) -> bool:
    if field in AMOUNTS:
        return got is not None and want is not None and Decimal(str(got)) == Decimal(str(want))
    return (got or None) == (want or None)


def wanted(field: str, value: Any) -> Any:
    return f"{Decimal(str(value)):.2f}" if field in AMOUNTS else value


def review_batch(
    api: httpx.Client, batch: dict[str, Any], truth: dict[str, dict[str, Any]], resent: str, original: str
) -> dict[str, Any]:
    """Correct, code, resolve the duplicate and approve, as the bookkeeper would."""
    by_name = {it["filename"]: it for it in batch["items"]}
    suppliers = sorted({t["vendor_name"] for t in truth.values()})
    corrected: Counter[str] = Counter()
    currency_entered = 0
    problems = []
    for name, t in truth.items():
        eid = by_name[name]["extraction_id"]
        rv = api.get(f"/v1/extractions/{eid}/review").json()
        values = {f["path"]: f["value"] for f in rv["fields"]}
        changes = {f: wanted(f, t[k]) for k, f in FIELDS.items() if not same(f, values.get(f), t[k])}
        corrected.update(changes.keys())
        if (values.get("currency") or "") != CURRENCY:
            changes["currency"] = CURRENCY
            currency_entered += 1
        changes["account_code"] = ACCOUNTS[suppliers.index(t["vendor_name"]) % len(ACCOUNTS)]
        changes["tax_code"] = "TAX" if Decimal(str(t["tax"])) else "NOTAX"
        r = api.post(f"/v1/extractions/{eid}/review/corrections", json={"changes": changes})
        if r.status_code != 200:
            problems.append([name, "correct", r.status_code, r.text[:200]])
    # The re-sent copy: flagged as a likely duplicate of the original, decided as a duplicate.
    new_eid, old_eid = by_name[resent]["extraction_id"], by_name[original]["extraction_id"]
    rv = api.get(f"/v1/extractions/{new_eid}/review").json()
    likely = [
        m for m in rv["duplicates"] if m["level"] == "likely" and m["other"]["extraction_id"] == old_eid
    ]
    check(
        "the re-sent copy is flagged as a likely duplicate of the original", likely, rv["duplicate_summary"]
    )
    r = api.post(
        f"/v1/extractions/{new_eid}/review/duplicates",
        json={"other_extraction_id": old_eid, "decision": "duplicate", "reason": "Re-sent by the supplier"},
    )
    check(
        "record the duplicate decision",
        r.status_code == 200 and r.json()["duplicate_summary"]["unresolved"] == 0,
    )
    approved = 0
    for name in truth:
        eid = by_name[name]["extraction_id"]
        r = api.post(f"/v1/extractions/{eid}/review/approve", json={"acknowledge_issues": True})
        if r.status_code == 200 and r.json()["status"] == "approved":
            approved += 1
        else:
            problems.append([name, "approve", r.status_code, r.text[:200]])
    check(
        f"correct, code and approve all {len(truth)} bills",
        not problems and approved == len(truth),
        problems or approved,
    )
    return {
        "fields_corrected": dict(sorted(corrected.items())),
        "invoices_corrected": None,
        "currency_entered": currency_entered,
        "approved": approved,
    }


# --- the stand-in import ---------------------------------------------------------------------


def standin_import(content: bytes) -> tuple[list[dict[str, str]], list[str]]:
    """Read the export as a bill import would; returns (bills report rows, refused rows)."""
    profile = PROFILES["profiles"][0]
    header = [c["header"] for c in profile["columns"]]
    required = {c["header"] for c in profile["columns"] if c.get("source") in profile["required"]}
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
    if reader.fieldnames != header:
        return [], [f"header refused: {reader.fieldnames}"]
    ledger: dict[tuple[str, str], dict[str, str]] = {}
    refused = []
    for i, row in enumerate(reader, start=2):
        empty = sorted(h for h in required if not (row.get(h) or "").strip())
        if empty:
            refused.append(f"line {i}: required {', '.join(empty)} empty")
            continue
        try:
            date = datetime.strptime(row["Bill Date"], "%d/%m/%Y").date()
            net, tax, gross = (Decimal(row[h]) for h in ("Net", "Tax", "Gross"))
        except ValueError as exc:
            refused.append(f"line {i}: {exc}")
            continue
        if net + tax != gross:
            refused.append(f"line {i}: net + tax is not gross")
            continue
        key = (row["Supplier"].casefold(), row["Bill Ref"].casefold())
        if key in ledger:
            refused.append(f"line {i}: bill already exists for this supplier and reference")
            continue
        ledger[key] = {
            "Contact": row["Supplier"],
            "Reference": row["Bill Ref"],
            "Date": date.strftime("%d %b %Y"),
            "Currency": row["Currency"],
            "Account": row["Account"],
            "Tax amount": f"{tax:,.2f}",
            "Bill total": f"{gross:,.2f}",
            "Status": "Draft",
        }
    return list(ledger.values()), refused


def report_csv(rows: list[dict[str, str]]) -> bytes:
    out = io.StringIO()
    cols = ["Contact", "Reference", "Date", "Currency", "Account", "Tax amount", "Bill total", "Status"]
    w = csv.DictWriter(out, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return out.getvalue().encode("utf-8")


# --- the run -----------------------------------------------------------------------------------


def rehearse(work: Path) -> dict[str, Any]:
    files, truth_rows, (resent, original) = build_batch()
    truth_path = work / "truth.csv"
    write_truth(truth_path, truth_rows)
    profiles_path = work / "profiles.json"
    profiles_path.write_text(json.dumps(PROFILES, indent=2), encoding="utf-8")
    check("30 fictional bills and a re-sent copy prepared", len(truth_rows) == 30 and len(files) == 31)

    server = br.Server(
        work / "data",
        "operator-rehearsal-key-0123456789abcdef",
        PERSISTORA_EXPORT_PROFILES_FILE=str(profiles_path),
    )
    started = server.start()
    timing: dict[str, float] = {"server_ready": round(started, 1)}
    try:
        args = [
            "staff",
            "invite",
            "--tenant",
            "firm-a",
            "--email",
            OWNER[0],
            "--name",
            OWNER[1],
            "--role",
            "owner",
        ]
        link = server.cli(*args).strip()
        token = link.split("#token=", 1)[1]
        r = httpx.post(server.url + "/v1/auth/accept-invite", json={"token": token, "password": br.PASSWORD})
        check("the owner accepts the invitation and is signed in", r.status_code == 200, r.status_code)
        api = server.client(r.json()["token"])

        offered = api.get("/v1/export-profiles").json()["data"]
        mine = [p for p in offered if p.get("name") == PROFILE]
        check(
            "the template profile is offered, as generic (not a verified import)",
            mine and not mine[0].get("verified_import"),
            [p.get("name") for p in offered],
        )

        cli = api.post("/v1/clients", json={"name": CLIENT, "default_currency": CURRENCY})
        check("add the client with its currency", cli.status_code == 201, cli.status_code)
        b = api.post(
            "/v1/batches", json={"name": "November 2026 bills", "client_id": cli.json()["id"]}
        ).json()
        t0 = time.monotonic()
        for name, content in files.items():
            r = api.post(f"/v1/batches/{b['id']}/files", files={"file": (name, content)})
            if r.status_code != 201:
                check(f"upload {name}", False, r.text[:200])
        timing["upload_seconds"] = round(time.monotonic() - t0, 1)
        batch = br.wait_batch(api, b["id"])
        timing["upload_to_all_read_seconds"] = round(time.monotonic() - t0, 1)
        check(
            "all 31 files read, none failed",
            batch["counts"]["files"] == 31 and not batch["counts"]["failed"],
            batch["counts"],
        )
        queue = Counter(it["queue"] for it in batch["items"])

        truth = {t["file"]: t for t in truth_rows}
        t0 = time.monotonic()
        reviewed = review_batch(api, batch, truth, resent, original)
        timing["scripted_review_seconds"] = round(time.monotonic() - t0, 1)
        counts = api.get(f"/v1/batches/{b['id']}").json()["counts"]
        check("batch counts after review: 30 approved", counts["approved"] == 30, counts)

        summary = api.get(f"/v1/batches/{b['id']}/export/summary", params={"profile": PROFILE}).json()
        check(
            "the export preview: 30 bills, the re-sent copy left out as a duplicate",
            len(summary["included"]) == 30
            and [e["filename"] for e in summary["excluded"]] == [resent]
            and "duplicate" in summary["excluded"][0]["reason"].casefold(),
            summary["excluded"],
        )
        export = api.get(f"/v1/batches/{b['id']}/export", params={"profile": PROFILE})
        check("export with the template", export.status_code == 200, export.status_code)
        approved_csv = api.get(f"/v1/batches/{b['id']}/export").content
        records = api.get("/v1/exports", params={"batch_id": b["id"]}).json()["data"]
        mine = [x for x in records if x["profile"] == PROFILE]
        check(
            "the export is in the history under the owner's name, with 30 rows",
            len(mine) == 1 and OWNER[1] in json.dumps(mine[0]["exported_by"]) and mine[0]["rows"] == 30,
            [(x["profile"], x["rows"], x["exported_by"]) for x in records],
        )
        again = api.get(f"/v1/batches/{b['id']}/export/summary", params={"profile": PROFILE}).json()
        check(
            "exporting the same bills again is warned about before it happens",
            len(again.get("already_exported") or []) == 30,
            len(again.get("already_exported") or []),
        )
    finally:
        server.stop()

    (work / "export.csv").write_bytes(export.content)
    (work / "export-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (work / "approved.csv").write_bytes(approved_csv)

    rec = reconcile.reconcile(
        [("export.csv", export.content)],
        load_truth(truth_path),
        reconcile.Columns.for_profile(PROFILE, profiles_path),
        summaries=[summary],
        duplicates={resent: original},
        default_currency=CURRENCY,
    )
    (work / "reconcile").mkdir(exist_ok=True)
    (work / "reconcile" / "reconciliation.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    check(
        "the export reconciles with the truth sheet", rec["passed"], [c for c in rec["checks"] if not c["ok"]]
    )

    ledger, refused = standin_import(export.content)
    (work / "imported-bills.csv").write_bytes(report_csv(ledger))
    check("stand-in import: every row accepted", not refused and len(ledger) == 30, refused or len(ledger))

    columns = reconcile.Columns.for_profile(PROFILE, profiles_path)
    card, details = scorecard.score(
        scorecard.exported_bills(export.content, columns, None),
        scorecard.imported_bills(report_csv(ledger), scorecard.parse_columns(IMPORTED_COLUMNS), None),
        summary=summary,
        approved=load_approved(work / "approved.csv"),
        reconciliation=rec,
        expected=30,
        label="Rehearsal: fictional invoices, stand-in import",
    )
    (work / "scorecard").mkdir(exist_ok=True)
    (work / "scorecard" / "scorecard.json").write_text(json.dumps(card, indent=2), encoding="utf-8")
    (work / "scorecard" / "SCORECARD.md").write_text(scorecard.markdown(card), encoding="utf-8")
    (work / "scorecard" / "details.json").write_text(
        json.dumps(details, indent=2, default=str), encoding="utf-8"
    )
    check(
        "scorecard: reconciled, 30 bills, nothing missing, extra, duplicated or different",
        card["result"] == "reconciled",
        card["import"],
    )

    # The scorecard's own check: the same import with a planted error is caught.
    broken = [dict(r) for r in ledger]
    broken[3]["Bill total"] = "1.00"
    broken.append(dict(broken[0]))
    del broken[1]
    bad, _ = scorecard.score(
        scorecard.exported_bills(export.content, columns, None),
        scorecard.imported_bills(report_csv(broken), scorecard.parse_columns(IMPORTED_COLUMNS), None),
        expected=30,
    )
    imp = bad["import"]
    check(
        "scorecard catches a planted wrong total, a missing and a duplicated bill",
        bad["result"] == "not reconciled"
        and imp["mismatches"]["total_amount"] == 1
        and imp["missing_from_import"] == 1
        and imp["duplicate_in_import"] == 1,
        imp,
    )
    reviewed["invoices_corrected"] = (
        card["corrections"]["invoices_corrected"] if card["corrections"] else None
    )
    return {
        "scorecard": card,
        "review": reviewed,
        "queue_after_reading": dict(queue),
        "timing_seconds_scripted": timing,
        "export_sha256": hashlib.sha256(export.content).hexdigest(),
        "standin_import_refused": len(refused),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, help="folder for every file of the run (default: a temporary one)")
    ap.add_argument("--keep", action="store_true", help="keep the temporary folder")
    ap.add_argument("--results", type=Path, help="also write the aggregate result as JSON here")
    a = ap.parse_args(argv)
    work = a.out or Path(tempfile.mkdtemp(prefix="pilot-rehearsal-"))
    work.mkdir(parents=True, exist_ok=True)
    print(f"work folder: {work}")
    result = rehearse(work)
    result["failures"] = FAILURES
    print(json.dumps(result, indent=2))
    if a.results:
        a.results.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    if not FAILURES and a.out is None and not a.keep:
        shutil.rmtree(work, ignore_errors=True)
    print("RESULT: " + ("PASS" if not FAILURES else f"FAIL ({len(FAILURES)}): {FAILURES}"))
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
