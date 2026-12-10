"""Score a pilot batch: approved export against the bills the accounting product imported.

    python -m benchmarks.scorecard --label "Firm 1, batch 1" \\
        --export D:/pilot/firm1/bills.csv --profile firm-bills --profiles-file D:/pilot/firm1/profiles.json \\
        --summary D:/pilot/firm1/bills-summary.json --approved D:/pilot/firm1/approved.csv \\
        --imported D:/pilot/firm1/imported-bills.csv \\
        --imported-columns "vendor_name=Contact,invoice_number=Reference,currency=Currency,total_amount=Total" \\
        --reconciliation D:/pilot/firm1/reconcile/reconciliation.json \\
        --timings D:/pilot/firm1/timings.csv --assisted-overhead-seconds 900 --manual-overhead-seconds 600 \\
        --expected 30 --out D:/pilot/firm1/scorecard

The pilot's question (docs/pilot/first-pilot/README.md): did one bookkeeper's approved batch arrive in the
test company as the same bills, without re-keying, and how much hands-on time did it take compared
with the firm's own way? Inputs are files the operator already has; nothing here talks to a server
or to an accounting product:

- ``--export``: the CSV that was imported (the batch's export with the firm's template profile,
  ``GET /v1/batches/{id}/export?profile=<name>``); ``--summary``: that export's summary
  (``.../export/summary?profile=<name>``), for what was left out and why.
- ``--imported``: the product's own report of the bills it imported (a bills or payables list for
  the import), saved as CSV; ``--imported-columns`` names its columns. Amounts like ``$1,201.36``
  or ``(12.00)`` are read as numbers. Without a currency column, ``--default-currency`` is used on
  both sides (a single-currency company).
- ``--approved``: the batch's approved CSV, for how many invoices needed a correction.
- ``--reconciliation``: ``benchmarks.reconcile --out`` for the export against the truth sheet.
- ``--timings``: the pilot timesheet (``benchmarks.pilot --timesheet``): ``assisted_seconds`` per
  invoice in Persistora Extract (opening it to approving it), ``manual_seconds`` for the invoices
  keyed the firm's usual way. ``--assisted-overhead-seconds`` is the batch's hands-on time outside
  single invoices (upload, export, import, fixing refused rows); ``--manual-overhead-seconds`` the
  same for the manual way (collecting, filing). Overheads are spread over the timed invoices.

Bills are matched on supplier and invoice number (case and spacing ignored); a bill not matched so
is matched on invoice number alone (then the supplier differs), then on supplier, currency and total
(then the number differs). Writes, under ``--out``:

- ``scorecard.json`` and ``SCORECARD.md``: counts, rates and seconds only, no supplier, number,
  file name or amount, so they can be shared once the firm approves;
- ``details.json``: which bills differ, with their values. It names suppliers and amounts: keep it
  with the pilot's private files, never in a repository.

Exits 0 when the import reconciles (every exported bill imported once, nothing extra, no field
different, totals per currency equal, at least ``--expected`` bills; and the reconciliation passed
if given), 1 when it does not or the import is pending, 2 on bad input. Amounts are read with a
decimal point; a report with decimal commas must be saved with points first.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from benchmarks.pilot import PilotError, load_approved, load_timings
from benchmarks.reconcile import Columns, _cell, read_rows

KEY_FIELDS = ("vendor_name", "invoice_number", "currency", "total_amount")
OPTIONAL_FIELDS = ("tax", "invoice_date")
IMPORTED_SOURCES = {*KEY_FIELDS, *OPTIONAL_FIELDS}


class Bill(dict):
    """One bill: vendor_name, invoice_number, currency, total_amount (Decimal), and maybe tax."""


def _norm(text: Any) -> str:
    return " ".join(str(text or "").casefold().split())


def parse_amount(text: Any) -> Decimal | None:
    """A report's amount as a number: currency signs, codes, spaces and thousands commas dropped."""
    raw = str(text or "").strip()
    if not raw:
        return None
    negative = raw.startswith("(") and raw.endswith(")")
    cleaned = re.sub(r"[^0-9.\-]", "", raw.replace(",", ""))
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise PilotError(f"{raw!r} is not an amount") from None
    return -value if negative else value


def parse_columns(spec: str) -> dict[str, str]:
    """``vendor_name=Contact,invoice_number=Reference,...`` as {source: header}."""
    out: dict[str, str] = {}
    for part in [p for p in spec.split(",") if p.strip()]:
        if "=" not in part:
            raise PilotError(f"--imported-columns: {part!r} is not SOURCE=HEADER")
        source, header = (s.strip() for s in part.split("=", 1))
        if source not in IMPORTED_SOURCES:
            raise PilotError(f"--imported-columns: unknown source {source!r}; use {sorted(IMPORTED_SOURCES)}")
        out[source] = header
    missing = {"vendor_name", "invoice_number", "total_amount"} - set(out)
    if missing:
        raise PilotError(f"--imported-columns: needs {', '.join(sorted(missing))}")
    return out


def _bill(get: Any, default_currency: str | None, where: str) -> Bill:
    b = Bill(
        vendor_name=get("vendor_name").strip(),
        invoice_number=get("invoice_number").strip(),
        currency=(get("currency").strip().upper() or default_currency or ""),
    )
    try:
        b["total_amount"] = parse_amount(get("total_amount"))
        if get("tax", None) is not None:
            b["tax"] = parse_amount(get("tax"))
    except PilotError as exc:
        raise PilotError(f"{where}: {exc}") from None
    return b


def exported_bills(content: bytes, columns: Columns, default_currency: str | None) -> list[Bill]:
    header, rows = read_rows(content)
    if header != columns.header:
        raise PilotError(f"the export's header is not the '{columns.name}' profile's: {header}")
    for need in ("vendor_name", "invoice_number", "total_amount"):
        if need not in columns.sources:
            raise PilotError(f"the '{columns.name}' profile has no {need} column to match bills on")
    out = []
    for i, r in enumerate(rows):

        def get(field: str, missing: Any = "", r: dict[str, str] = r) -> Any:
            col = columns.sources.get(field)
            return missing if col is None else _cell(r.get(col))

        b = _bill(get, default_currency, f"export line {i + 2}")
        b["document"] = get("document", None)
        out.append(b)
    return out


def imported_bills(content: bytes, cols: dict[str, str], default_currency: str | None) -> list[Bill]:
    header, rows = read_rows(content)
    absent = [h for h in cols.values() if h not in header]
    if absent:
        raise PilotError(f"the imported report has no column {', '.join(absent)}; its columns: {header}")
    out = []
    for i, r in enumerate(rows):
        if not any((v or "").strip() for v in r.values()):
            continue

        def get(field: str, missing: Any = "", r: dict[str, str] = r) -> Any:
            col = cols.get(field)
            return missing if col is None else (r.get(col) or "")

        out.append(_bill(get, default_currency, f"imported report line {i + 2}"))
    return out


def compare(exported: list[Bill], imported: list[Bill]) -> dict[str, Any]:
    """Match the two lists and say what differs; see the module docstring for the matching."""
    key = lambda b: (_norm(b["vendor_name"]), _norm(b["invoice_number"]))  # noqa: E731
    dup_exported = [k for k, n in Counter(key(b) for b in exported).items() if n > 1]
    pool: dict[tuple[str, str], list[int]] = defaultdict(list)
    for j, b in enumerate(imported):
        pool[key(b)].append(j)
    used: set[int] = set()
    pairs: list[tuple[int, int, str]] = []  # (export index, imported index, how matched)
    pending = []
    for i, b in enumerate(exported):
        free = [j for j in pool.get(key(b), []) if j not in used]
        if free:
            used.add(free[0])
            pairs.append((i, free[0], "supplier and number"))
        else:
            pending.append(i)

    def take(i: int, test: Any, how: str) -> bool:
        free = [j for j, b in enumerate(imported) if j not in used and test(b)]
        if len(free) == 1:
            used.add(free[0])
            pairs.append((i, free[0], how))
            return True
        return False

    still = []
    for i in pending:
        e = exported[i]
        number = _norm(e["invoice_number"])
        if not take(i, lambda b, n=number: _norm(b["invoice_number"]) == n, "number only"):
            still.append(i)
    missing = []
    for i in still:
        e = exported[i]
        if not take(
            i,
            lambda b, e=e: (
                _norm(b["vendor_name"]) == _norm(e["vendor_name"])
                and b["currency"] == e["currency"]
                and b["total_amount"] == e["total_amount"]
            ),
            "supplier and total",
        ):
            missing.append(i)

    # Imported rows left over: a second copy of a matched bill is a duplicate; the rest are extra.
    matched_keys = {key(exported[i]) for i, _, _ in pairs}
    leftover = [j for j in range(len(imported)) if j not in used]
    duplicates = [j for j in leftover if key(imported[j]) in matched_keys]
    extra = [j for j in leftover if j not in duplicates]

    mismatches: dict[str, list[dict[str, Any]]] = {f: [] for f in (*KEY_FIELDS, "tax")}
    for i, j, _ in pairs:
        e, m = exported[i], imported[j]
        for field in (*KEY_FIELDS, "tax"):
            if field == "tax" and ("tax" not in e or "tax" not in m):
                continue
            a, b = e.get(field), m.get(field)
            same = _norm(a) == _norm(b) if field in ("vendor_name", "invoice_number") else a == b
            if not same:
                mismatches[field].append(
                    {"document": e.get("document"), "exported": str(a), "imported": str(b)}
                )

    totals: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {"exported": Decimal(0), "imported": Decimal(0)}
    )
    for b in exported:
        totals[b["currency"] or "(none)"]["exported"] += b["total_amount"] or Decimal(0)
    for b in imported:
        totals[b["currency"] or "(none)"]["imported"] += b["total_amount"] or Decimal(0)
    return {
        "matched": len(pairs),
        "matched_by": dict(Counter(how for _, _, how in pairs)),
        "missing": [exported[i] for i in missing],
        "extra": [imported[j] for j in extra],
        "duplicate_imported": [imported[j] for j in duplicates],
        "duplicate_exported": len(dup_exported),
        "mismatches": mismatches,
        "totals": totals,
    }


def left_out(summary: dict[str, Any] | None) -> dict[str, int]:
    """Why files of the batch are not in the export, counted by kind (no file names)."""
    kinds: Counter[str] = Counter()
    for e in (summary or {}).get("excluded") or []:
        reason = (e.get("reason") or "").casefold()
        if e.get("state") == "failed":
            kinds["failed to read"] += 1
        elif "duplicate" in reason:
            kinds["duplicate"] += 1
        elif "approv" in reason:
            kinds["not approved"] += 1
        else:
            kinds["does not meet the template"] += 1
    return dict(kinds)


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def time_score(
    timings: dict[str, dict[str, float | None]] | None, assisted_overhead: float, manual_overhead: float
) -> dict[str, Any]:
    if not timings:
        return {"measured": False}
    assisted = [t["assisted"] for t in timings.values() if t["assisted"] is not None]
    manual = [t["manual"] for t in timings.values() if t["manual"] is not None]
    a_share = assisted_overhead / len(assisted) if assisted else 0.0
    m_share = manual_overhead / len(manual) if manual else 0.0
    a = _median([v + a_share for v in assisted])
    m = _median([v + m_share for v in manual])
    both = [t for t in timings.values() if t["assisted"] is not None and t["manual"] is not None]
    return {
        "measured": bool(assisted or manual),
        "assisted_invoices_timed": len(assisted),
        "manual_invoices_timed": len(manual),
        "timed_both_ways": len(both),
        "assisted_overhead_seconds": assisted_overhead,
        "manual_overhead_seconds": manual_overhead,
        "median_assisted_seconds": a,
        "median_manual_seconds": m,
        "reduction": round(1 - a / m, 3) if a is not None and m else None,
        "assisted_batch_minutes": round((sum(assisted) + assisted_overhead) / 60, 1) if assisted else None,
    }


def score(
    exported: list[Bill],
    imported: list[Bill] | None,
    *,
    summary: dict[str, Any] | None = None,
    approved: dict[str, dict[str, Any]] | None = None,
    reconciliation: dict[str, Any] | None = None,
    timings: dict[str, dict[str, float | None]] | None = None,
    assisted_overhead: float = 0.0,
    manual_overhead: float = 0.0,
    expected: int | None = None,
    label: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(aggregate scorecard, private details)."""
    batch_files = len(summary.get("included") or []) + len(summary.get("excluded") or []) if summary else None
    card: dict[str, Any] = {
        "label": label,
        "bills": {
            "expected": expected,
            "files_in_batch": batch_files,
            "approved": len(approved) if approved is not None else None,
            "exported": len(exported),
            "imported": len(imported) if imported is not None else None,
            "left_out_of_export": left_out(summary),
        },
        "corrections": None,
        "reconciliation_passed": reconciliation.get("passed") if reconciliation is not None else None,
        "import": None,
        "time": time_score(timings, assisted_overhead, manual_overhead),
    }
    if approved is not None:
        fields = Counter(f for a in approved.values() for f in a["corrected"])
        card["corrections"] = {
            "invoices_corrected": sum(1 for a in approved.values() if a["corrected"]),
            "fields_corrected": sum(fields.values()),
            "by_field": dict(sorted(fields.items())),
        }
    details: dict[str, Any] = {"label": label}
    if imported is not None:
        c = compare(exported, imported)
        mism = {f: len(v) for f, v in c["mismatches"].items()}
        totals_equal = all(t["exported"] == t["imported"] for t in c["totals"].values())
        card["import"] = {
            "matched": c["matched"],
            "matched_by": c["matched_by"],
            "missing_from_import": len(c["missing"]),
            "extra_in_import": len(c["extra"]),
            "duplicate_in_import": len(c["duplicate_imported"]),
            "duplicate_in_export": c["duplicate_exported"],
            "mismatches": mism,
            "currencies": len(c["totals"]),
            "totals_equal_per_currency": totals_equal,
        }
        reconciled = (
            not c["missing"]
            and not c["extra"]
            and not c["duplicate_imported"]
            and not c["duplicate_exported"]
            and not any(mism.values())
            and totals_equal
            and len(imported) == len(exported)
        )
        card["import"]["reconciled"] = reconciled
        details |= {
            "missing_from_import": c["missing"],
            "extra_in_import": c["extra"],
            "duplicate_in_import": c["duplicate_imported"],
            "mismatches": {f: v for f, v in c["mismatches"].items() if v},
            "totals": {k: {s: str(v) for s, v in t.items()} for k, t in c["totals"].items()},
        }
    card["result"] = verdict(card)
    return card, details


def verdict(card: dict[str, Any]) -> str:
    imp = card["import"]
    if card["reconciliation_passed"] is False or (imp is not None and not imp["reconciled"]):
        return "not reconciled"
    if imp is None:
        return "import pending"
    expected = card["bills"]["expected"]
    if expected is not None and imp["matched"] < expected:
        return "reconciled, fewer bills than expected"
    return "reconciled"


def _v(x: Any) -> str:
    return "not measured" if x is None else str(x)


def markdown(card: dict[str, Any]) -> str:
    b, imp, t = card["bills"], card["import"], card["time"]
    lines = [
        f"# Pilot batch scorecard{': ' + card['label'] if card['label'] else ''}",
        "",
        f"**Result: {card['result']}.** Counts only: no supplier, invoice number, file name or amount.",
        "",
        "| Bills | Count |",
        "|---|---|",
        f"| Expected | {_v(b['expected'])} |",
        f"| Files in the batch | {_v(b['files_in_batch'])} |",
        f"| Approved | {_v(b['approved'])} |",
        f"| Exported | {b['exported']} |",
        f"| Imported (product's report) | {_v(b['imported'])} |",
    ]
    for kind, n in sorted(b["left_out_of_export"].items()):
        lines.append(f"| Left out of the export: {kind} | {n} |")
    lines += ["", "| Import against the approved export | Count |", "|---|---|"]
    if imp is None:
        lines.append("| Import | **pending**: no report of imported bills |")
    else:
        lines += [
            f"| Bills matched | {imp['matched']} ({', '.join(f'{k}: {v}' for k, v in sorted(imp['matched_by'].items())) or '-'}) |",
            f"| Missing from the import | {imp['missing_from_import']} |",
            f"| In the import but not in the export | {imp['extra_in_import']} |",
            f"| Duplicate bills in the import | {imp['duplicate_in_import']} |",
            f"| Duplicate bills in the export | {imp['duplicate_in_export']} |",
            f"| Supplier mismatches | {imp['mismatches']['vendor_name']} |",
            f"| Invoice number mismatches | {imp['mismatches']['invoice_number']} |",
            f"| Currency mismatches | {imp['mismatches']['currency']} |",
            f"| Total mismatches | {imp['mismatches']['total_amount']} |",
            f"| Tax mismatches (when both sides have tax) | {imp['mismatches']['tax']} |",
            f"| Totals equal per currency ({imp['currencies']} currencies) | {'yes' if imp['totals_equal_per_currency'] else 'no'} |",
        ]
    lines += [
        "",
        f"Export against the truth sheet (`benchmarks.reconcile`): {_v(card['reconciliation_passed']).replace('True', 'passed').replace('False', 'failed')}.",
    ]
    if card["corrections"]:
        c = card["corrections"]
        by = ", ".join(f"{k} {v}" for k, v in c["by_field"].items()) or "none"
        lines.append(
            f"Corrections before approval: {c['invoices_corrected']} invoices, {c['fields_corrected']} fields ({by})."
        )
    lines += ["", "| Hands-on time | Manual (firm's way) | Persistora Extract |", "|---|---|---|"]
    if not t["measured"]:
        lines.append("| Median seconds per invoice | not measured | not measured |")
    else:
        lines += [
            f"| Invoices timed | {t['manual_invoices_timed']} | {t['assisted_invoices_timed']} |",
            f"| Batch overhead, seconds | {t['manual_overhead_seconds']:g} | {t['assisted_overhead_seconds']:g} |",
            f"| Median seconds per invoice (overhead shared) | {_v(t['median_manual_seconds'])} | {_v(t['median_assisted_seconds'])} |",
        ]
        red = t["reduction"]
        lines.append("")
        lines.append(
            "Reduction in median hands-on time: "
            + ("not measured (both ways need timings)" if red is None else f"{red:.0%}")
            + f"; {t['timed_both_ways']} invoices timed both ways."
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m benchmarks.scorecard", description=__doc__.split("\n\n")[1])
    ap.add_argument("--export", type=Path, required=True, help="the CSV that was imported")
    ap.add_argument("--profile", default="accounting", help="its export profile (default: accounting)")
    ap.add_argument("--profiles-file", type=Path, help="custom profiles, as PERSISTORA_EXPORT_PROFILES_FILE")
    ap.add_argument("--summary", type=Path, help="the export's summary JSON")
    ap.add_argument("--approved", type=Path, help="the batch's approved CSV (corrections)")
    ap.add_argument("--imported", type=Path, help="the product's report of the imported bills, as CSV")
    ap.add_argument("--imported-columns", default="", help="SOURCE=HEADER,... for --imported")
    ap.add_argument("--default-currency", help="currency where a side has no currency column")
    ap.add_argument("--reconciliation", type=Path, help="benchmarks.reconcile's reconciliation.json")
    ap.add_argument("--timings", type=Path, help="the pilot timesheet (assisted and manual seconds)")
    ap.add_argument("--assisted-overhead-seconds", type=float, default=0.0)
    ap.add_argument("--manual-overhead-seconds", type=float, default=0.0)
    ap.add_argument("--expected", type=int, help="bills the batch should produce (e.g. 30)")
    ap.add_argument("--label", default="")
    ap.add_argument("--out", type=Path, help="write scorecard.json, SCORECARD.md and details.json here")
    a = ap.parse_args(argv)
    try:
        if a.imported and not a.imported_columns:
            raise PilotError("--imported needs --imported-columns")
        default = a.default_currency.upper() if a.default_currency else None
        columns = Columns.for_profile(a.profile, a.profiles_file)
        exported = exported_bills(a.export.read_bytes(), columns, default)
        imported = (
            imported_bills(a.imported.read_bytes(), parse_columns(a.imported_columns), default)
            if a.imported
            else None
        )
        card, details = score(
            exported,
            imported,
            summary=json.loads(a.summary.read_text(encoding="utf-8")) if a.summary else None,
            approved=load_approved(a.approved) if a.approved else None,
            reconciliation=json.loads(a.reconciliation.read_text(encoding="utf-8"))
            if a.reconciliation
            else None,
            timings=load_timings(a.timings) if a.timings else None,
            assisted_overhead=a.assisted_overhead_seconds,
            manual_overhead=a.manual_overhead_seconds,
            expected=a.expected,
            label=a.label,
        )
    except (OSError, ValueError, PilotError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    md = markdown(card)
    print(md)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "scorecard.json").write_text(
            json.dumps(card, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        (a.out / "SCORECARD.md").write_text(md, encoding="utf-8", newline="\n")
        (a.out / "details.json").write_text(
            json.dumps(details, indent=2, default=str) + "\n", encoding="utf-8", newline="\n"
        )
    return 0 if card["result"] == "reconciled" else 1


if __name__ == "__main__":
    sys.exit(main())
