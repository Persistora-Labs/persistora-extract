"""Customer workflow check: what a bookkeeping firm does with Persistora Extract, over the REST API.

    python scripts/customer_workflow.py                     # start a server, restart it midway
    python scripts/customer_workflow.py --files 20          # every fictional invoice
    python scripts/customer_workflow.py --url http://127.0.0.1:8000 --api-key <key>   # no restart

Starts ``python -m persistora_extract.cli serve`` (default settings, so process isolation as
customers run it) on a new, empty data directory, then:

1. one invoice: upload, extract with the invoice template, values and evidence (page and box)
   match the truth, page preview, correct a value, approve, approved export (JSON and CSV);
2. a client and a batch under it: upload invoices and one unreadable file, wait, the unreadable
   file fails with a reason and fails again on retry, review queue order, correct every invoice
   to the truth (currency set to the client's currency where the invoice prints none, an
   account code entered) and approve it;
3. the same invoice re-sent in a second batch of the client is flagged as a likely duplicate,
   and a reviewer's decision is recorded;
4. the batch's approved CSV and accounting CSV, and their summaries (every excluded file with a
   reason), reconciled with benchmarks/reconcile.py: accepted rows, the duplicate left out,
   totals and currencies against the truth (``--save-exports DIR`` keeps the files);
5. a server restart on the same data: counts, approvals, both CSV exports (byte for byte), the
   single approved export and the original file are unchanged.

Prints PASS or FAIL per check and exits 1 if any check failed. Only the fictional invoices in
tests/fixtures/acceptance are used. The server gets a clean environment: no PERSISTORA_*
variable from this shell, and the data directory as working directory (so no .env is read).
The temporary data directory is removed after a passing run and kept (with the server logs)
after a failing one.

tests/integration/test_customer_workflow.py runs the same workflow in the fast test suite, on an
in-process app with thread isolation.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # benchmarks.reconcile, when run as a script
    sys.path.insert(0, str(ROOT))
from benchmarks import reconcile  # noqa: E402
from benchmarks.pilot import load_truth  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "acceptance"
TRUTH = json.loads((FIXTURES / "truth.json").read_text(encoding="utf-8"))

REVIEWER = "Dana Reviewer (workflow check)"
CURRENCY = "USD"  # the client's currency: entered where an invoice prints none
ACCOUNT_CODE = "6100"
LEDGER_NAME = "Larkspur Paper and Print Co."  # the single invoice's supplier as the firm's ledger names it
# truth.json key -> reviewed field
FIELDS = {
    "supplier": "vendor_name",
    "invoice_number": "invoice_number",
    "invoice_date": "invoice_date",
    "subtotal": "subtotal",
    "tax": "tax",
    "total_amount": "total_amount",
}
AMOUNTS = {"subtotal", "tax", "total_amount"}
# Review queue groups in the order the batch screen lists them.
QUEUE_ORDER = ["must_fix", "check", "failed", "ready", "processing", "approved"]
REVIEW_STATES = {"not_reviewed", "in_review", "approved", "changed_after_approval"}
# Batch invoices, most telling first: a missed tax, a classic layout (re-sent later as a
# duplicate), two taxes, the supplier-versus-customer layout, a layout without "Total" or currency.
PRIORITY = ["08", "02", "12", "06", "03", "14", "01", "11", "07", "16"]


class Abort(Exception):
    """A failed check that later steps depend on."""


def pick_invoices(count: int) -> list[dict[str, Any]]:
    """``count`` acceptance invoices, the most telling first, in upload (file name) order."""
    if not 1 <= count <= len(TRUTH["invoices"]):
        raise ValueError(f"--files must be between 1 and {len(TRUTH['invoices'])}")
    by_prefix = {inv["file"][:2]: inv for inv in TRUTH["invoices"]}
    order = [*PRIORITY, *sorted(p for p in by_prefix if p not in PRIORITY)]
    return sorted((by_prefix[p] for p in order[:count]), key=lambda inv: inv["file"])


def money(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    return Decimal(str(value))


def same(field: str, got: Any, want: Any) -> bool:
    if field in AMOUNTS:
        return got is not None and got != "" and money(got) == money(want)
    return got == want


def truth_value(field: str, want: Any) -> Any:
    """A truth value as a reviewer types it (amounts as plain text with two decimals)."""
    return f"{money(want):.2f}" if field in AMOUNTS else want


def queue_fits(item: dict[str, Any]) -> bool:
    """An invoice with a blocking issue is in must_fix; one with any issue or an unresolved
    likely duplicate is in must_fix or check, never ready."""
    if item["state"] not in REVIEW_STATES or item["state"] == "approved":
        return True
    issues = item["issue_counts"]
    if issues["blocking"]:
        return item["queue"] == "must_fix"
    if issues["warning"] or (item.get("duplicates") or {}).get("unresolved"):
        return item["queue"] in ("must_fix", "check")
    return True


def say(line: str) -> None:
    print(line, flush=True)


def read_csv(content: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))


class Workflow:
    """The customer workflow over any httpx-compatible client (a real server or a TestClient).

    ``restart`` stops the server and returns a client for a new one on the same data; None
    skips the restart step. With ``strict`` the first failed check raises AssertionError (for
    pytest); otherwise every check is printed and the run continues where it can.
    """

    def __init__(
        self,
        api: httpx.Client,
        *,
        restart: Callable[[], httpx.Client] | None = None,
        files: int = 6,
        client_name: str | None = None,
        batch_tag: str = "",
        strict: bool = False,
        timeout: float | None = None,
        out: Callable[[str], None] | None = None,
        save_exports: Path | None = None,
    ):
        self.api = api
        self.restart = restart
        self.invoices = pick_invoices(files)
        self.client_name = client_name or TRUTH["client"]
        self.batch_tag = batch_tag
        self.strict = strict
        self.timeout = timeout or 120 + 60 * (files + 4)
        self.out = out or say
        self.save_exports = save_exports
        self.results: list[tuple[str, bool, str]] = []

    # --- reporting ---------------------------------------------------------------------------

    def check(self, name: str, ok: Any, detail: Any = "") -> bool:
        ok = bool(ok)
        text = detail if isinstance(detail, str) else json.dumps(detail, default=str)
        self.results.append((name, ok, text))
        self.out(f"{'PASS' if ok else 'FAIL'} {name}" + (f" - {text}" if text else ""))
        if not ok and self.strict:
            raise AssertionError(f"{name}: {text}")
        return ok

    def require(self, name: str, ok: Any, detail: Any = "") -> None:
        if not self.check(name, ok, detail):
            raise Abort(name)

    @property
    def passed(self) -> bool:
        return bool(self.results) and all(ok for _, ok, _ in self.results)

    def summary(self) -> str:
        good = sum(1 for _, ok, _ in self.results if ok)
        return f"{good}/{len(self.results)} checks passed"

    # --- API helpers -------------------------------------------------------------------------

    def call(self, method: str, path: str, expect: int | tuple[int, ...] = 200, **kw: Any) -> httpx.Response:
        r = self.api.request(method, path, **kw)
        codes = (expect,) if isinstance(expect, int) else expect
        if r.status_code not in codes:
            self.require(f"{method} {path}", False, f"HTTP {r.status_code}: {r.text[:300]}")
        return r

    def get(self, path: str, **kw: Any) -> Any:
        return self.call("GET", path, **kw).json()

    def wait_extraction(self, extraction_id: str) -> dict[str, Any]:
        end = time.monotonic() + self.timeout
        while True:
            job = self.get(f"/v1/extractions/{extraction_id}")
            if job["status"] in ("succeeded", "failed", "cancelled"):
                return job
            if time.monotonic() > end:
                self.require("extraction finishes", False, f"still {job['status']} after {self.timeout:.0f}s")
            time.sleep(0.2)

    def wait_batch(self, batch_id: str) -> dict[str, Any]:
        end = time.monotonic() + self.timeout
        while True:
            batch = self.get(f"/v1/batches/{batch_id}")
            if not batch["counts"]["processing"]:
                return batch
            if time.monotonic() > end:
                self.require("batch finishes processing", False, batch["counts"])
            time.sleep(0.3)

    def review(self, extraction_id: str) -> dict[str, Any]:
        return self.get(f"/v1/extractions/{extraction_id}/review")

    def correct(self, extraction_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        r = self.call(
            "POST",
            f"/v1/extractions/{extraction_id}/review/corrections",
            json={"changes": changes, "reviewer": REVIEWER},
        )
        return r.json()

    def approve(self, extraction_id: str) -> httpx.Response:
        return self.api.post(
            f"/v1/extractions/{extraction_id}/review/approve",
            json={"reviewer": REVIEWER, "acknowledge_issues": True},
        )

    def upload_to_batch(self, batch_id: str, filename: str, source: str) -> dict[str, Any]:
        content = (FIXTURES / source).read_bytes()
        return self.call(
            "POST", f"/v1/batches/{batch_id}/files", 201, files={"file": (filename, content)}
        ).json()

    def export(self, path: str, **params: Any) -> bytes:
        return self.call("GET", path, params=params or None).content

    # --- the workflow ------------------------------------------------------------------------

    def run(self) -> bool:
        started = time.monotonic()
        try:
            self.single_invoice()
            self.batch()
            self.duplicate()
            self.exports()
            self.restart_and_compare()
        except Abort as exc:
            self.out(f"ABORT after failed check '{exc}': later steps depend on it")
        except AssertionError:
            raise
        except Exception as exc:  # report, do not hide, an unexpected error
            self.check("no unexpected error", False, f"{type(exc).__name__}: {exc}")
            self.out(traceback.format_exc())
        self.out(f"{self.summary()} in {time.monotonic() - started:.0f}s")
        return self.passed

    def single_invoice(self) -> None:
        inv = TRUTH["invoices"][0]
        content = (FIXTURES / inv["file"]).read_bytes()
        r = self.call("POST", "/v1/documents", 201, files={"file": (inv["file"], content)})
        doc = r.json()
        self.check("upload one invoice PDF", doc["file_type"] == "pdf", doc["id"])
        job = self.call(
            "POST", "/v1/extractions", 202, json={"document_id": doc["id"], "template": "invoice"}
        ).json()
        done = self.wait_extraction(job["id"])
        self.require(
            "extract with the invoice template",
            done["status"] == "succeeded",
            done["status"] if done["status"] == "succeeded" else done.get("error"),
        )
        eid = job["id"]
        result = self.get(f"/v1/extractions/{eid}/result")
        data = result["data"]
        wrong = {
            field: [data.get(field), inv[key]]
            for key, field in FIELDS.items()
            if not same(field, data.get(field), inv[key])
        }
        self.check("extracted values match the truth", not wrong, wrong or inv["file"])
        fields = {f["path"]: f for f in result["fields"]}
        no_evidence = [
            f
            for f in FIELDS.values()
            if not (
                (fields.get(f) or {}).get("evidence")
                and isinstance(fields[f]["evidence"].get("page"), int)
                and len(fields[f]["evidence"].get("bbox") or []) == 4
            )
        ]
        self.check(
            "evidence (page and box) on supplier, number, date and amounts",
            not no_evidence,
            f"missing on {no_evidence}" if no_evidence else "",
        )
        img = self.api.get(f"/v1/documents/{doc['id']}/pages/1/image")
        self.check(
            "page preview is a PNG",
            img.status_code == 200 and img.content[:8] == b"\x89PNG\r\n\x1a\n",
            f"HTTP {img.status_code}, {len(img.content)} bytes",
        )

        extracted_vendor = data.get("vendor_name")
        rv = self.correct(eid, {"vendor_name": LEDGER_NAME, "account_code": ACCOUNT_CODE})
        vendor = next(f for f in rv["fields"] if f["path"] == "vendor_name")
        logged = [
            ev for ev in rv["history"] if ev["kind"] == "correction" and ev.get("field") == "vendor_name"
        ]
        self.check(
            "correct a value (kept with its previous value in the history)",
            vendor["value"] == LEDGER_NAME
            and vendor["corrected"]
            and logged
            and logged[-1]["previous_value"] == extracted_vendor,
            {
                "value": vendor["value"],
                "logged": [[ev["previous_value"], ev["new_value"]] for ev in logged],
            },
        )
        r = self.approve(eid)
        self.require(
            "approve the invoice",
            r.status_code == 200 and r.json()["status"] == "approved",
            "" if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:300]}",
        )
        approved = json.loads(self.export(f"/v1/extractions/{eid}/review/export", format="json"))
        self.check(
            "approved JSON export holds the approved value and the original",
            approved["approved_values"]["vendor_name"] == LEDGER_NAME
            and approved["original_values"]["vendor_name"] == extracted_vendor
            and same("total_amount", approved["approved_values"]["total_amount"], inv["total_amount"]),
            approved["approved_values"],
        )
        rows = read_csv(self.export(f"/v1/extractions/{eid}/review/export", format="csv"))
        self.check(
            "approved CSV export holds the approved value",
            len(rows) == 1
            and rows[0]["vendor_name"] == LEDGER_NAME
            and "vendor_name" in rows[0]["corrected_fields"].split()
            and same("total_amount", rows[0]["total_amount"], inv["total_amount"]),
            rows,
        )
        self.single = {"document_id": doc["id"], "extraction_id": eid, "content": content}

    def batch(self) -> None:
        cli = self.call(
            "POST", "/v1/clients", 201, json={"name": self.client_name, "default_currency": CURRENCY}
        ).json()
        self.check("create a client", cli["name"] == self.client_name, cli["id"])
        self.client_id = cli["id"]
        b = self.call(
            "POST",
            "/v1/batches",
            201,
            json={"name": f"November 2026{self.batch_tag}", "client_id": cli["id"]},
        ).json()
        self.check("create a batch under the client", b["client_id"] == cli["id"], b["id"])
        self.batch_id = bid = b["id"]

        bad = TRUTH["invalid_file"]
        started = time.monotonic()
        for inv in self.invoices:
            self.upload_to_batch(bid, inv["file"], inv["file"])
        self.upload_to_batch(bid, bad, bad)
        self.check(
            f"upload {len(self.invoices)} invoices and an unreadable file to the batch",
            True,
            f"{len(self.invoices) + 1} files",
        )
        batch = self.wait_batch(bid)
        counts = batch["counts"]
        self.check(
            "batch finishes processing",
            counts["files"] == len(self.invoices) + 1 and counts["failed"] == 1,
            {**counts, "seconds": round(time.monotonic() - started, 1)},
        )

        failed = [it for it in batch["items"] if it["filename"] == bad]
        item = failed[0] if failed else {}
        error = item.get("error") or {}
        self.require(
            "the unreadable file is failed, with a reason",
            item.get("state") == "failed"
            and error.get("code")
            and error.get("message")
            and item.get("can_retry"),
            {"state": item.get("state"), "error": error},
        )
        before = item["extraction_id"]
        retried = self.call("POST", f"/v1/batches/{bid}/items/{item['id']}/retry").json()
        self.wait_batch(bid)
        again = self.get(f"/v1/batches/{bid}/items/{item['id']}")
        self.check(
            "retry the failed file: it fails again and keeps its reason",
            retried["extraction_id"] != before
            and again["state"] == "failed"
            and again["retries"] == 1
            and again["error"] == error,
            {"state": again["state"], "retries": again["retries"], "error": again["error"]},
        )

        batch = self.get(f"/v1/batches/{bid}")
        ranks = [QUEUE_ORDER.index(it["queue"]) for it in batch["items"]]
        misplaced = [it["filename"] for it in batch["items"] if not queue_fits(it)]
        self.check(
            "review queue lists must_fix and check before failed and ready",
            ranks == sorted(ranks) and not misplaced,
            {"order": [f"{it['queue']}:{it['filename']}" for it in batch["items"]], "misplaced": misplaced},
        )

        truth = {inv["file"]: inv for inv in self.invoices}
        self.extraction_of: dict[str, str] = {}
        self.no_currency: list[str] = []
        corrected: dict[str, int] = {}
        not_approved = []
        for it in batch["items"]:
            inv = truth.get(it["filename"])
            if inv is None:
                continue
            eid = it["extraction_id"]
            self.extraction_of[inv["file"]] = eid
            changes = self.to_truth(self.review(eid), inv)
            for field in changes:
                corrected[field] = corrected.get(field, 0) + 1
            r = self.approve(eid)
            if r.status_code != 200 or r.json()["status"] != "approved":
                not_approved.append([inv["file"], r.status_code, r.text[:200]])
                continue
            approval = r.json()["approval"]["values"]
            off = {f: approval.get(f) for k, f in FIELDS.items() if not same(f, approval.get(f), inv[k])}
            if off or (inv["file"] in self.no_currency and approval.get("currency") != CURRENCY):
                not_approved.append([inv["file"], "approved values differ from the truth", off])
        self.check(
            f"correct every invoice to the truth and approve it ({len(truth)})",
            not not_approved and len(self.extraction_of) == len(truth),
            not_approved or {"fields corrected": corrected, "currency entered": len(self.no_currency)},
        )
        counts = self.get(f"/v1/batches/{bid}")["counts"]
        self.check(
            "batch counts after review",
            counts["approved"] == len(truth) and counts["not_approved"] == 0 and counts["failed"] == 1,
            counts,
        )

    def to_truth(self, rv: dict[str, Any], inv: dict[str, Any]) -> dict[str, Any]:
        """Correct whatever differs from the truth, as a reviewer reading the invoice would; set
        the client's currency where the invoice shows none; enter the account code."""
        values = {f["path"]: f["value"] for f in rv["fields"]}
        changes = {
            field: truth_value(field, inv[key])
            for key, field in FIELDS.items()
            if not same(field, values.get(field), inv[key])
        }
        if not values.get("currency"):
            changes["currency"] = CURRENCY
            self.no_currency.append(inv["file"])
        if values.get("account_code") != ACCOUNT_CODE:
            changes["account_code"] = ACCOUNT_CODE
        if changes:
            self.correct(rv["extraction_id"], changes)
        return {k: v for k, v in changes.items() if k != "account_code"}

    def duplicate(self) -> None:
        original = next((inv for inv in self.invoices if inv["file"].startswith("02_")), self.invoices[0])
        b2 = self.call(
            "POST",
            "/v1/batches",
            201,
            json={"name": f"December 2026{self.batch_tag}", "client_id": self.client_id},
        ).json()
        self.second_batch_id = b2["id"]
        resent = "resent_" + original["file"]
        self.upload_to_batch(b2["id"], resent, original["file"])
        batch = self.wait_batch(b2["id"])
        item = batch["items"][0]
        eid = item["extraction_id"]
        rv = self.review(eid)
        values = {f["path"]: f["value"] for f in rv["fields"]}
        fix = {
            field: truth_value(field, original[key])
            for key, field in FIELDS.items()
            if field in ("vendor_name", "invoice_number")
            and not same(field, values.get(field), original[key])
        }
        if fix:  # a reviewer corrects what was misread; duplicates are matched on reviewed values
            self.correct(eid, fix)
        rv = self.review(eid)
        other = self.extraction_of[original["file"]]
        likely = [
            m for m in rv["duplicates"] if m["level"] == "likely" and m["other"]["extraction_id"] == other
        ]
        queue = self.get(f"/v1/batches/{b2['id']}")["items"][0]["queue"]
        flagged = bool(likely) and rv["duplicate_summary"]["unresolved"] >= 1 and queue == "check"
        self.require(
            "a re-sent invoice in the client's next batch is flagged as a likely duplicate",
            flagged,
            {
                "queue": queue,
                "summary": rv["duplicate_summary"],
                **({} if flagged else {"matches": rv["duplicates"]}),
            },
        )
        acct = self.get(f"/v1/batches/{self.batch_id}/export/summary", params={"profile": "accounting"})
        held = [e for e in acct["excluded"] if e["filename"] == original["file"]]
        self.check(
            "an unresolved likely duplicate holds the original out of the accounting export",
            held and held[0]["reason"],
            held,
        )
        rv = self.call(
            "POST",
            f"/v1/extractions/{eid}/review/duplicates",
            json={
                "other_extraction_id": other,
                "decision": "duplicate",
                "reason": "Re-sent by the supplier; already booked in November",
                "reviewer": REVIEWER,
            },
        ).json()
        decisions = [ev for ev in rv["history"] if ev["kind"] == "duplicate_decision"]
        marked = rv["duplicate_summary"]["marked_duplicate_of"] or {}
        self.check(
            "record the duplicate decision",
            rv["duplicate_summary"]["unresolved"] == 0
            and marked.get("extraction_id") == other
            and decisions
            and decisions[-1]["decision"] == "duplicate",
            {"summary": rv["duplicate_summary"], "decisions": [d.get("decision") for d in decisions]},
        )
        self.resent = resent
        self.resent_original = original["file"]

    def exports(self) -> None:
        bid = self.batch_id
        truth = {inv["file"]: inv for inv in self.invoices}
        bad = TRUTH["invalid_file"]
        content = self.export(f"/v1/batches/{bid}/export")
        rows = read_csv(content)
        wrong = [
            [row["document"], field, row[field]]
            for row in rows
            for key, field in FIELDS.items()
            if row["document"] not in truth or not same(field, row[field], truth[row["document"]][key])
        ]
        self.check(
            "approved batch CSV: one row per approved invoice, with the approved values",
            sorted(row["document"] for row in rows) == sorted(truth)
            and len({row["extraction_id"] for row in rows}) == len(rows)
            and not wrong,
            wrong or f"{len(rows)} rows",
        )
        summary = self.get(f"/v1/batches/{bid}/export/summary")
        self.check(
            "approved CSV summary lists the excluded file with a reason",
            [e["filename"] for e in summary["excluded"]] == [bad]
            and all(e.get("reason") for e in summary["excluded"]),
            summary["excluded"],
        )

        acontent = self.export(f"/v1/batches/{bid}/export", profile="accounting")
        arows = read_csv(acontent)
        by_doc = {row["source_document"]: row for row in arows}
        off = [
            [doc, row["total_amount"], row["currency"]]
            for doc, row in by_doc.items()
            if doc not in truth
            or not same("total_amount", row["total_amount"], truth[doc]["total_amount"])
            or row["currency"] != CURRENCY
            or row["account_code"] != ACCOUNT_CODE
        ]
        total = sum((money(row["total_amount"]) or Decimal(0) for row in arows), Decimal(0))
        want = sum(
            (money(truth[doc]["total_amount"]) or Decimal(0) for doc in by_doc if doc in truth), Decimal(0)
        )
        self.check(
            "accounting CSV: every approved invoice qualifies; totals equal the truth",
            sorted(by_doc) == sorted(truth) and len(arows) == len(truth) and not off and total == want,
            off or {"rows": len(arows), "total": str(total), "truth": str(want)},
        )
        self.check(
            "accounting CSV includes the invoices whose currency a reviewer entered",
            all(doc in by_doc for doc in self.no_currency),
            {"currency entered on": self.no_currency},
        )
        asummary = self.get(f"/v1/batches/{bid}/export/summary", params={"profile": "accounting"})
        listed = sorted(
            [*(e["filename"] for e in asummary["included"]), *(e["filename"] for e in asummary["excluded"])]
        )
        self.check(
            "accounting summary lists every excluded file with a reason",
            [e["filename"] for e in asummary["excluded"]] == [bad]
            and all(e.get("reason") for e in asummary["excluded"])
            and listed == sorted([*truth, bad]),
            asummary["excluded"],
        )
        second = self.get(
            f"/v1/batches/{self.second_batch_id}/export/summary", params={"profile": "accounting"}
        )
        self.check(
            "the duplicate is excluded from the second batch's accounting export, with the reason",
            [e["filename"] for e in second["excluded"]] == [self.resent]
            and "duplicate" in second["excluded"][0]["reason"].lower(),
            second["excluded"],
        )
        self.reconcile(content, summary, acontent, asummary, second)
        self.snapshot = self.take_snapshot(content, acontent)
        self.check(
            "original file downloads byte for byte",
            self.snapshot["original"] == self.single["content"],
            f"{len(self.snapshot['original'])} bytes",
        )

    def reconcile(
        self,
        content: bytes,
        summary: dict[str, Any],
        acontent: bytes,
        asummary: dict[str, Any],
        second: dict[str, Any],
    ) -> None:
        """The exports against the truth, as a firm would check them before an import."""
        everything = load_truth(FIXTURES / "truth.json")
        truth = {inv["file"]: everything[inv["file"]] for inv in self.invoices}
        duplicates = {self.resent: self.resent_original}
        for name, files, summaries, profile in (
            ("approved CSV", [("approved.csv", content)], [summary], "approved"),
            ("accounting CSV", [("accounting.csv", acontent)], [asummary, second], "accounting"),
        ):
            rec = reconcile.reconcile(
                files,
                truth,
                reconcile.Columns.for_profile(profile),
                summaries=summaries,
                duplicates=duplicates,
                default_currency=CURRENCY if profile == "accounting" else None,
            )
            failed = [c for c in rec["checks"] if not c["ok"]]
            self.check(
                f"reconcile the {name}: accepted rows, duplicate left out, totals and currencies",
                rec["passed"] and rec["accepted_rows"] == len(truth),
                failed or {"rows": rec["accepted_rows"], "totals": rec["totals"]},
            )
        if self.save_exports:
            d = self.save_exports
            d.mkdir(parents=True, exist_ok=True)
            (d / "approved.csv").write_bytes(content)
            (d / "accounting.csv").write_bytes(acontent)
            for fname, data in (
                ("approved-summary.json", summary),
                ("accounting-summary.json", asummary),
                ("second-batch-accounting-summary.json", second),
            ):
                (d / fname).write_text(json.dumps(data, indent=2), encoding="utf-8")
            self.out(
                f"exports saved in {d}; reconcile them again with: python -m benchmarks.reconcile "
                f"--truth tests/fixtures/acceptance/truth.json --csv {d / 'accounting.csv'} "
                f"--summary {d / 'accounting-summary.json'} --summary {d / 'second-batch-accounting-summary.json'} "
                f"--default-currency {CURRENCY} --duplicate {self.resent}={self.resent_original}"
            )

    def take_snapshot(self, content: bytes, acontent: bytes) -> dict[str, Any]:
        bid, eid = self.batch_id, self.single["extraction_id"]

        def items(batch: dict[str, Any]) -> list[tuple[Any, ...]]:
            return [(it["id"], it["extraction_id"], it["state"], it["queue"]) for it in batch["items"]]

        b1, b2 = self.get(f"/v1/batches/{bid}"), self.get(f"/v1/batches/{self.second_batch_id}")
        return {
            "counts": [b1["counts"], b2["counts"]],
            "items": [items(b1), items(b2)],
            "approvals": {e: self.review(e)["approval"] for e in [eid, *self.extraction_of.values()]},
            "csv": content,
            "accounting_csv": acontent,
            "single_json": self.export(f"/v1/extractions/{eid}/review/export", format="json"),
            "single_csv": self.export(f"/v1/extractions/{eid}/review/export", format="csv"),
            "original": self.call("GET", f"/v1/documents/{self.single['document_id']}/content").content,
        }

    def restart_and_compare(self) -> None:
        if self.restart is None:
            self.out("SKIP restart: the server was not started by this check (--url)")
            return
        before = self.snapshot
        self.api = self.restart()
        self.check("server restarts on the same data", self.api.get("/ready").status_code == 200)
        after = self.take_snapshot(
            self.export(f"/v1/batches/{self.batch_id}/export"),
            self.export(f"/v1/batches/{self.batch_id}/export", profile="accounting"),
        )
        self.check(
            "after restart: batch counts and items unchanged",
            after["counts"] == before["counts"] and after["items"] == before["items"],
            after["counts"],
        )
        self.check(
            "after restart: every approval unchanged",
            after["approvals"] == before["approvals"],
            f"{len(after['approvals'])} approvals",
        )
        self.check("after restart: approved batch CSV identical", after["csv"] == before["csv"])
        self.check(
            "after restart: accounting CSV identical", after["accounting_csv"] == before["accounting_csv"]
        )
        self.check(
            "after restart: single approved export identical (JSON and CSV)",
            after["single_json"] == before["single_json"] and after["single_csv"] == before["single_csv"],
        )
        self.check("after restart: original file download identical", after["original"] == before["original"])


# --- a real server ---------------------------------------------------------------------------


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """``persistora-extract serve`` in a child process with default settings on ``data_dir``."""

    def __init__(self, python: str, data_dir: Path):
        self.python = python
        self.data_dir = data_dir
        self.proc: subprocess.Popen[bytes] | None = None
        self.starts = 0
        self.url = ""

    def start(self, timeout: float = 180) -> str:
        self.starts += 1
        port = free_port()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PERSISTORA_")}
        env.update(PERSISTORA_DATA_DIR=str(self.data_dir), PYTHONIOENCODING="utf-8")
        log = self.data_dir / f"server-{self.starts}.log"
        with log.open("ab") as out:
            self.proc = subprocess.Popen(
                [
                    self.python,
                    "-m",
                    "persistora_extract.cli",
                    "serve",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=self.data_dir,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        self.url = f"http://127.0.0.1:{port}"
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                raise SystemExit(f"the server exited with {self.proc.returncode}; log: {log}\n{tail(log)}")
            try:
                if httpx.get(self.url + "/ready", timeout=2).status_code == 200:
                    return self.url
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        self.stop()
        raise SystemExit(f"the server was not ready after {timeout:.0f}s; log: {log}\n{tail(log)}")

    def stop(self) -> None:
        if self.proc is None or self.proc.poll() is not None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(30)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(30)


def tail(path: Path, lines: int = 30) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python scripts/customer_workflow.py",
        description=__doc__.split("\n\n")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--python", default=sys.executable, help="interpreter that runs the server (default: this one)"
    )
    ap.add_argument("--url", help="use this running server instead of starting one (no restart step)")
    ap.add_argument("--api-key", help="API key for --url when authentication is on")
    ap.add_argument(
        "--files",
        type=int,
        default=6,
        help=f"invoices in the batch, 1 to {len(TRUTH['invoices'])} (default 6)",
    )
    ap.add_argument(
        "--data-dir", type=Path, help="empty data directory for the server (default: a new temp dir)"
    )
    ap.add_argument(
        "--keep", action="store_true", help="keep the temporary data directory after a passing run"
    )
    ap.add_argument(
        "--save-exports",
        type=Path,
        help="write the batch exports and their summaries here, for benchmarks/reconcile.py",
    )
    args = ap.parse_args(argv)
    try:
        pick_invoices(args.files)
    except ValueError as exc:
        ap.error(str(exc))
    headers = {"Authorization": f"Bearer {args.api_key}"} if args.api_key else {}

    if args.url:
        stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        print(f"server: {args.url} (already running; nothing is deleted afterwards)")
        with httpx.Client(base_url=args.url, headers=headers, timeout=120) as api:
            wf = Workflow(
                api,
                files=args.files,
                client_name=f"{TRUTH['client']} (workflow check {stamp})",
                batch_tag=f" ({stamp})",
                save_exports=args.save_exports,
            )
            print_server(api)
            ok = wf.run()
        print("RESULT:", "PASS" if ok else "FAIL")
        return 0 if ok else 1

    temporary = args.data_dir is None
    data_dir = Path(tempfile.mkdtemp(prefix="persistora-workflow-")) if temporary else args.data_dir.resolve()
    if data_dir == ROOT or ROOT in data_dir.parents:
        ap.error(f"--data-dir must be outside the repository ({ROOT})")
    if not temporary:
        if data_dir.exists() and any(data_dir.iterdir()):
            ap.error(f"--data-dir must be empty or not exist yet: {data_dir}")
        data_dir.mkdir(parents=True, exist_ok=True)
    server = Server(args.python, data_dir)
    clients: list[httpx.Client] = []

    def connect(url: str) -> httpx.Client:
        api = httpx.Client(base_url=url, headers=headers, timeout=120)
        clients.append(api)
        return api

    def restart() -> httpx.Client:
        clients[-1].close()
        server.stop()
        print(f"restart: server stopped; starting it again on {data_dir}", flush=True)
        return connect(server.start())

    ok = False
    try:
        print(f"data dir: {data_dir}")
        print(f"server: {args.python} -m persistora_extract.cli serve", flush=True)
        api = connect(server.start())
        print_server(api)
        ok = Workflow(api, restart=restart, files=args.files, save_exports=args.save_exports).run()
    finally:
        for api in clients:
            api.close()
        server.stop()
    print("RESULT:", "PASS" if ok else "FAIL")
    if ok and temporary and not args.keep:
        shutil.rmtree(data_dir, ignore_errors=True)
    else:
        print(f"data and server logs kept in {data_dir}")
    return 0 if ok else 1


def print_server(api: httpx.Client) -> None:
    r = api.get("/v1/settings")
    if r.status_code == 200:
        s = r.json()
        print(f"server version {s.get('version')}, isolation {s.get('isolation')}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
