"""Reconcile exported CSV files against the invoices a bookkeeper confirmed.

    python -m benchmarks.reconcile --truth tests/fixtures/acceptance/truth.json \\
        --csv nov-accounting.csv --summary nov-accounting-summary.json \\
        --csv dec-accounting.csv --summary dec-accounting-summary.json \\
        --profile accounting --default-currency USD \\
        --duplicate resent_02_harborpine_HPS-2048.pdf=02_harborpine_HPS-2048.pdf

The question it answers before a file goes into an accounting system: does the export hold
exactly the invoices that should be booked, once each, with the confirmed amounts? It checks:

- the header is the export profile's header, in order (``accounting``, ``approved`` or a profile
  from ``--profiles-file``, the same file the server reads: PERSISTORA_EXPORT_PROFILES_FILE);
- every row is a known invoice, and no invoice is in the files twice (by document, and by
  supplier plus invoice number, so a re-sent copy under another file name counts as twice);
- a file known to be a duplicate (``--duplicate NEW=ORIGINAL``) is not exported, and the export
  summary lists it as left out for a duplicate reason;
- every invoice the summaries list (``GET /v1/batches/{id}/export/summary``) is either exported or
  left out with a reason; without summaries, every invoice in the truth file must be exported;
- per row: supplier, invoice number, dates (in the profile's date format), currency (the truth's,
  or ``--default-currency`` where the invoice prints none), subtotal, tax and total equal the truth
  (amounts compared as decimals, never rounded);
- per currency: the sum of the exported totals equals the sum of the confirmed totals.

Prints the checks and exits 1 if any failed; ``--out`` also writes ``reconciliation.json``. The
truth file is the pilot runner's (benchmarks/pilot.py: CSV or JSON, ``supplier`` accepted for
vendor_name). Nothing here talks to a server: export the files first (the batch screen's
downloads, or the API).

This is a check on our own files. It does not show that an accounting product imports them:
that needs the firm's own import template as a profile and a real import (docs/pilot/PILOT_BENCHMARK.md).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from benchmarks.pilot import AMOUNTS, DATES, PilotError, load_truth
from persistora_extract import review
from persistora_extract.accounting import APPROVED_PROFILE, DATE_FORMATS, Profile, load_profiles

COMPARED = (
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "tax",
    "total_amount",
)
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


class Columns:
    """Where each value is in a file of one export profile: {source: header}."""

    def __init__(
        self, name: str, header: list[str], sources: dict[str, str], date_format: str = "YYYY-MM-DD"
    ):
        self.name = name
        self.header = header
        self.sources = sources
        self.date_format = date_format

    @classmethod
    def for_profile(cls, name: str, profiles_file: Path | None = None) -> Columns:
        if name == APPROVED_PROFILE:
            fields = review.approved_csv_fields("invoice")
            header = review.approved_csv_header(fields)
            return cls(name, header, {h: h for h in header})
        profiles = load_profiles(profiles_file)
        if name not in profiles:
            raise PilotError(
                f"unknown export profile {name!r}; known: {', '.join([APPROVED_PROFILE, *profiles])}"
            )
        p: Profile = profiles[name]
        return cls(name, p.header, {c.source: c.header for c in p.columns if c.source}, p.date_format)


def _cell(text: str | None) -> str:
    """The value behind a cell: the leading ' written against formula injection is not part of it."""
    text = text or ""
    if text.startswith("'") and text[1:2] in _FORMULA_START:
        return text[1:]
    return text


def _decimal(text: str) -> Decimal | None:
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _iso_date(text: str, fmt: str) -> str | None:
    if not text:
        return None
    try:
        return datetime.strptime(text, DATE_FORMATS[fmt]).date().isoformat()
    except ValueError:
        return None


def _key(vendor: Any, number: Any) -> tuple[str, str] | None:
    if not number:
        return None
    norm = lambda v: " ".join(str(v or "").casefold().split())  # noqa: E731
    return norm(vendor), norm(number)


def read_rows(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    return list(reader.fieldnames or []), list(reader)


def reconcile(
    files: list[tuple[str, bytes]],
    truth: dict[str, dict[str, Any]],
    columns: Columns,
    *,
    summaries: list[dict[str, Any]] | None = None,
    duplicates: dict[str, str] | None = None,
    default_currency: str | None = None,
) -> dict[str, Any]:
    """Check exported CSV ``files`` (name, bytes) against ``truth``; returns the report."""
    duplicates = duplicates or {}
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: Any = None) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    doc_col = columns.sources.get("document")
    num_col = columns.sources.get("invoice_number")
    rows: list[tuple[str, dict[str, str]]] = []
    for fname, content in files:
        header, body = read_rows(content)
        check(
            f"{fname}: header is the '{columns.name}' profile's",
            header == columns.header,
            None if header == columns.header else {"got": header, "want": columns.header},
        )
        rows += [(fname, r) for r in body]

    # Which truth invoice each row is.
    by_number = {
        str(t.get("invoice_number", "")).casefold(): f for f, t in truth.items() if t.get("invoice_number")
    }
    matched: list[tuple[str, str, dict[str, str]]] = []  # (document, file, row)
    unknown = []
    for fname, r in rows:
        doc = _cell(r.get(doc_col)) if doc_col else None
        if doc is None and num_col:
            doc = by_number.get(_cell(r.get(num_col)).casefold())
        if doc in duplicates:
            matched.append((doc, fname, r))
        elif doc is None or doc not in truth:
            unknown.append(
                {"file": fname, "document": doc, "invoice_number": _cell(r.get(num_col)) if num_col else None}
            )
        else:
            matched.append((doc, fname, r))
    check("every exported row is a confirmed invoice", not unknown, unknown or None)

    exported_dups = [
        {"document": d, "duplicate_of": duplicates[d], "file": f} for d, f, _ in matched if d in duplicates
    ]
    check("no known duplicate is exported", not exported_dups, exported_dups or None)
    accepted = [(d, f, r) for d, f, r in matched if d not in duplicates]

    seen: dict[str, int] = defaultdict(int)
    keys: dict[tuple[str, str], list[str]] = defaultdict(list)
    for d, _, r in accepted:
        seen[d] += 1
        t = truth[d]
        vendor = (
            _cell(r.get(columns.sources["vendor_name"]))
            if "vendor_name" in columns.sources
            else t.get("vendor_name")
        )
        number = _cell(r.get(num_col)) if num_col else t.get("invoice_number")
        k = _key(vendor, number)
        if k:
            keys[k].append(d)
    twice = sorted(d for d, n in seen.items() if n > 1)
    double = [v for v in keys.values() if len(v) > 1]
    check(
        "no invoice is exported twice (same document, or same supplier and invoice number)",
        not twice and not double,
        {"documents": twice, "same_invoice": double} if twice or double else None,
    )

    # Completeness: what the summaries say was in the batches, or else the whole truth file.
    listed: set[str] = set()
    excluded: dict[str, str] = {}
    for s in summaries or []:
        listed.update(i.get("filename") for i in s.get("included") or [])
        for e in s.get("excluded") or []:
            listed.add(e.get("filename"))
            excluded[e.get("filename")] = e.get("reason") or ""
    scope = (listed & set(truth)) if summaries else set(truth)
    exported_docs = {d for d, _, _ in accepted}
    left_out = sorted(scope - exported_docs)
    no_reason = [d for d in left_out if not excluded.get(d)]
    check(
        "every invoice in the batches is exported or left out with a reason",
        not no_reason,
        {"without_reason": no_reason} if no_reason else None,
    )
    for new, original in sorted(duplicates.items()):
        if summaries and new in listed:
            reason = excluded.get(new, "")
            check(
                f"duplicate {new} is left out for a duplicate reason",
                "duplicate" in reason.casefold(),
                reason or "not in the excluded list",
            )
        check(
            f"the original of {new} ({original}) is exported",
            original in exported_docs or original not in scope,
            None,
        )

    # Values per row.
    wrong = []
    totals: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {"exported": Decimal(0), "confirmed": Decimal(0)}
    )
    for d, _, r in accepted:
        t = truth[d]
        for field in COMPARED:
            col = columns.sources.get(field)
            if col is None:
                continue
            got = _cell(r.get(col))
            want = t.get(field)
            if field == "currency" and want is None:
                want = default_currency
            if field not in t and not (field == "currency" and default_currency):
                continue
            if field in AMOUNTS:
                ok = (_decimal(got) is None and want is None) or (
                    want is not None and _decimal(got) == Decimal(str(want))
                )
            elif field in DATES:
                ok = _iso_date(got, columns.date_format) == want
            elif field == "currency":
                ok = (got.upper() or None) == (want.upper() if want else None)
            else:
                ok = (got or None) == want
            if not ok:
                wrong.append({"document": d, "field": field, "exported": got, "confirmed": want})
        cur_col = columns.sources.get("currency")
        currency = (_cell(r.get(cur_col)).upper() if cur_col else "") or (
            t.get("currency") or default_currency or "(no currency column)"
        )
        tot_col = columns.sources.get("total_amount")
        got_total = _decimal(_cell(r.get(tot_col))) if tot_col else None
        totals[currency]["exported"] += got_total or Decimal(0)
        if t.get("total_amount") is not None:
            totals[currency]["confirmed"] += Decimal(str(t["total_amount"]))
    check("every exported value equals the confirmed value", not wrong, wrong[:50] or None)
    if "currency" in columns.sources:
        bad = [
            {"document": d, "currency": _cell(r.get(columns.sources["currency"]))}
            for d, _, r in accepted
            if len(_cell(r.get(columns.sources["currency"]))) != 3
        ]
        check("every exported row has a three-letter currency", not bad, bad or None)
    if "total_amount" in columns.sources:
        off = {
            c: {k: str(v) for k, v in t.items()} for c, t in totals.items() if t["exported"] != t["confirmed"]
        }
        check("per currency, exported totals equal confirmed totals", not off, off or None)

    return {
        "profile": columns.name,
        "files": [f for f, _ in files],
        "rows": len(rows),
        "accepted_rows": len(accepted),
        "left_out": {d: excluded.get(d, "") for d in left_out},
        "totals": {c: {k: str(v) for k, v in t.items()} for c, t in sorted(totals.items())},
        "checks": checks,
        "passed": all(c["ok"] for c in checks),
    }


def text_report(report: dict[str, Any]) -> str:
    lines = [f"Reconciliation of {', '.join(report['files'])} (profile '{report['profile']}')"]
    lines.append(
        f"rows {report['rows']}, accepted {report['accepted_rows']}, left out {len(report['left_out'])}"
    )
    for c, t in report["totals"].items():
        lines.append(f"total {c}: exported {t['exported']}, confirmed {t['confirmed']}")
    for d, reason in report["left_out"].items():
        lines.append(f"left out: {d}: {reason or '(no reason)'}")
    for c in report["checks"]:
        detail = "" if c["detail"] is None else f" - {json.dumps(c['detail'], default=str)[:400]}"
        lines.append(f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}{detail}")
    lines.append("RESULT: " + ("PASS" if report["passed"] else "FAIL"))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m benchmarks.reconcile", description=__doc__.split("\n\n")[1])
    ap.add_argument(
        "--truth", type=Path, required=True, help="confirmed values, CSV or JSON (as for benchmarks.pilot)"
    )
    ap.add_argument(
        "--csv", type=Path, action="append", required=True, help="an exported CSV; repeat for several batches"
    )
    ap.add_argument(
        "--summary", type=Path, action="append", default=[], help="the export summary JSON of a batch; repeat"
    )
    ap.add_argument(
        "--profile",
        default="accounting",
        help="export profile of the files: accounting (default), approved, or a custom name",
    )
    ap.add_argument(
        "--profiles-file", type=Path, help="custom export profiles, as PERSISTORA_EXPORT_PROFILES_FILE"
    )
    ap.add_argument("--default-currency", help="the client's currency, for invoices whose truth has none")
    ap.add_argument(
        "--duplicate",
        action="append",
        default=[],
        metavar="NEW=ORIGINAL",
        help="a file known to duplicate another",
    )
    ap.add_argument("--out", type=Path, help="also write reconciliation.json here")
    a = ap.parse_args(argv)
    dups = {}
    for item in a.duplicate:
        if "=" not in item:
            ap.error(f"--duplicate {item!r}: expected NEW=ORIGINAL")
        new, original = item.split("=", 1)
        dups[new.strip()] = original.strip()
    report = reconcile(
        [(p.name, p.read_bytes()) for p in a.csv],
        load_truth(a.truth),
        Columns.for_profile(a.profile, a.profiles_file),
        summaries=[json.loads(p.read_text(encoding="utf-8")) for p in a.summary],
        duplicates=dups,
        default_currency=a.default_currency.upper() if a.default_currency else None,
    )
    print(text_report(report))
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "reconciliation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
