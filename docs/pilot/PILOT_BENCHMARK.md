# Benchmark 100–200 permissioned supplier invoices locally

How a pilot firm (or we, on the firm's machine) measures Persistora Extract on its own supplier
invoices, and checks the export it would import. Everything runs on one machine; no document,
value or result leaves it, and none goes into this repository.

**Status (v0.1.0-beta.2):** no real supplier invoice has been measured and no export has been
imported into an accounting product. Both are **pending** until a firm runs this procedure and
agrees to share the aggregate numbers. Every figure published so far is synthetic
(`benchmarks/results/LATEST.md`, `INVOICES.md`) or from public receipts (`CORD_RECEIPTS.md`).

## What you need

- Written permission from the firm to use the invoices for this measurement, with how long the
  files, truth sheet and results are kept and how they are deleted.
- 100–200 supplier invoices as received (PDF, scan or photo), from several suppliers and at least
  two months, in one folder **outside any git repository**, e.g. `D:/pilot/acme-2026-11/`.
  Leave out anything that is not a supplier invoice; note how many were left out and why.
- A local install of the release under test (`docker compose up -d`, or `uv sync` from the tag),
  started with default settings: deterministic engine, local-only, no AI provider.

## 1. Confirmed values (the truth sheet)

A bookkeeper types the correct values for every invoice **from the document**, not from the
extractor's output, into `D:/pilot/acme-2026-11-truth.csv`:

```csv
file,vendor_name,invoice_number,invoice_date,due_date,currency,subtotal,tax,total_amount
INV-0001.pdf,Harbor & Pine Supply Co.,HPS-2048,2026-11-04,2026-12-04,USD,1109.80,91.56,1201.36
```

Dates as `YYYY-MM-DD`, amounts as plain numbers. An empty cell means the invoice does not print
that value; a missing column is not scored. The runner refuses malformed rows before it starts.
Typing the truth from the extractor's output would hide its errors: do not.

## 2. Extraction accuracy

```bash
python -m benchmarks.pilot --docs D:/pilot/acme-2026-11 --truth D:/pilot/acme-2026-11-truth.csv \
  --out D:/pilot/results/acme-2026-11 --label "Acme, November 2026"
```

`REPORT.md` and `results.json` in `--out` give, per field: **exact-match rate** for vendor,
invoice number, currency, tax and total (character for character; amounts as numbers),
normalized accuracy, precision, recall, missing and spurious values, and **wrong values that
passed validation unflagged** (the errors a reviewer is not warned about), plus wrong totals
nothing flagged, failed files and extraction time per invoice.

## 3. Review time

Before the review, write a blank timesheet with one row per invoice:

```bash
python -m benchmarks.pilot --docs D:/pilot/acme-2026-11 --timesheet D:/pilot/acme-2026-11-timings.csv
```

The reviewer fills in, per invoice, `assisted_seconds` (from opening the invoice in the batch to
approving it) and, on a sample keyed the firm's usual way, `manual_seconds`. A stopwatch is
enough; leave a cell empty when it was not timed. The runner reports only what was measured and
computes a saving only over invoices timed both ways.

## 4. The workflow, through the product

1. Create the client (Clients → New client) with its currency.
2. Create a batch for the month and upload the folder (Batches → the batch → Add files).
3. Work the review queue: **must fix** first, then **check**. For each flagged value, open the
   evidence on the page, correct it from the document, enter the account code, approve.
4. Resolve every duplicate warning (a re-sent invoice is marked duplicate, not approved twice).
5. Download the **approved CSV** and the **accounting CSV** (the firm's profile, if it has one),
   and save each export summary:
   `GET /v1/batches/{id}/export/summary?profile=<name>` (the batch screen's export preview shows
   the same list of files left out, with reasons).

Then add the review to the report:

```bash
python -m benchmarks.pilot --docs D:/pilot/acme-2026-11 --truth D:/pilot/acme-2026-11-truth.csv \
  --out D:/pilot/results/acme-2026-11 --label "Acme, November 2026" \
  --approved D:/pilot/acme-2026-11-approved.csv --timings D:/pilot/acme-2026-11-timings.csv
```

It adds the correction rate, corrections per field and approved values that still differ from
the truth (these would reach the ledger).

## 5. CSV reconciliation

Before anything is imported, check the export against the truth:

```bash
python -m benchmarks.reconcile --truth D:/pilot/acme-2026-11-truth.csv \
  --csv D:/pilot/acme-2026-11-accounting.csv --summary D:/pilot/acme-2026-11-accounting-summary.json \
  --profile accounting --default-currency USD --out D:/pilot/results/acme-2026-11
```

It fails unless: the header is the profile's; every row is a confirmed invoice, exported once
(also across batches: pass every batch's CSV and summary, and each known re-sent copy as
`--duplicate NEW=ORIGINAL`); every invoice is exported or left out with a reason; every
exported value equals the confirmed one; and per currency the exported totals equal the
confirmed totals. A firm's own template is checked with `--profile <name> --profiles-file
<file>`, the same profile file the server uses.

The release check runs the same reconciliation on the fictional acceptance invoices:
`python scripts/customer_workflow.py --files 20 --save-exports D:/tmp/exports` (a real server,
batch upload, extraction, evidence, correction, approval, a re-sent duplicate, both exports and a
restart).

## 6. Accounting import (pending)

The reconciliation shows our file is right; it does not show the accounting system accepts it.
A real import still needs, from the firm:

- its actual bill import template (the CSV header and an example row the system accepts), mapped
  as an export profile and versioned with the pilot;
- an import of one reviewed batch into a test company or sandbox of their system (QuickBooks
  Online, Xero, …), with no value re-keyed;
- after the import, the system's own report of the imported bills: count, total, tax and currency
  per currency, compared with the reconciliation totals; every invoice left out listed with its
  reason;
- what the system did with suppliers it did not know, dates, tax codes and rounding.

Until that evidence exists, record "accounting import: not verified" in every report.

## Reporting

Report synthetic and real results **separately**, never averaged together:

| Results | Source | Status |
|---|---|---|
| Synthetic invoices | `benchmarks/results/LATEST.md`, `INVOICES.md` | Published |
| Real receipts (CORD v2) | `benchmarks/results/CORD_RECEIPTS.md` | Published |
| Real supplier invoices | This procedure, per firm | **Pending**: no pilot batch scored |
| Accounting import | Step 6, per firm | **Pending**: no import verified |

For a real batch, publish only aggregates the firm has approved: number of invoices, suppliers
and months; exact-match rate per key field with counts; wrong values that passed validation;
correction rate; median assisted and manual seconds with the number of invoices timed; whether
the reconciliation passed. Never publish file names, supplier names, amounts or `results.json`.

When the pilot ends, delete the documents, truth sheet, timesheet and results as agreed, and
record the deletion date.
