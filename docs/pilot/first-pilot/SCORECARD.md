# Scorecard: the 30-invoice batch

One scorecard per batch. `python -m benchmarks.scorecard` fills it from files the operator already
has; nothing is estimated. Only the aggregate (`SCORECARD.md`, `scorecard.json`) may be shared, and
only once the firm approves; `details.json` names suppliers and amounts and stays in the pilot's
private folder.

## What it records

| Measure | How it is counted |
|---|---|
| Bill counts | files in the batch, approved, exported, imported (the product's own report) |
| Left out of the export | per reason: not approved, duplicate, failed to read, does not meet the template |
| Supplier, invoice number, currency, total mismatches | approved export against the imported bills, bill by bill; case and spacing ignored for names and numbers, amounts compared as numbers |
| Missing bills | exported but not in the import report |
| Extra bills | in the import report but not exported |
| Duplicate bills | the same supplier and number twice in the import, or in the export |
| Totals per currency | sum of exported totals equals sum of imported totals |
| Export against the truth | `benchmarks.reconcile` against the values the firm confirmed |
| Corrections | invoices and fields a bookkeeper changed before approving (the approved CSV) |
| Hands-on time | median seconds per invoice, the firm's manual way and in Persistora Extract, batch overhead shared over the timed invoices, and the reduction |

**Result** is *reconciled* only when every exported bill was imported once, nothing extra came in,
no field differs, totals per currency are equal, the export reconciled with the truth, and at least
30 bills matched.

## Steps

All paths in the pilot's private folder (`<pilot>`), outside every repository.

```bash
# Before the batch: the blank timesheet (one row per invoice file).
python -m benchmarks.pilot --docs <pilot>/invoices --timesheet <pilot>/timings.csv

# After the export: the batch's files, from the batch screen or the API.
#   <pilot>/bills.csv            GET /v1/batches/{id}/export?profile=<firm profile>
#   <pilot>/bills-summary.json   GET /v1/batches/{id}/export/summary?profile=<firm profile>
#   <pilot>/approved.csv         GET /v1/batches/{id}/export
python -m benchmarks.reconcile --truth <pilot>/truth.csv --csv <pilot>/bills.csv \
  --summary <pilot>/bills-summary.json --profile <firm profile> --profiles-file <pilot>/profiles.json \
  --default-currency <client currency> --out <pilot>/reconcile

# After the import: the product's report of the imported bills, saved as CSV.
python -m benchmarks.scorecard --label "<firm>, batch 1" \
  --export <pilot>/bills.csv --profile <firm profile> --profiles-file <pilot>/profiles.json \
  --summary <pilot>/bills-summary.json --approved <pilot>/approved.csv \
  --imported <pilot>/imported-bills.csv \
  --imported-columns "vendor_name=<supplier column>,invoice_number=<reference column>,currency=<currency column>,total_amount=<total column>" \
  --reconciliation <pilot>/reconcile/reconciliation.json \
  --timings <pilot>/timings.csv --assisted-overhead-seconds <upload+export+import seconds> \
  --manual-overhead-seconds <manual batch overhead seconds> \
  --expected 30 --out <pilot>/scorecard
```

Map `--imported-columns` from the report's real headers (add `tax=<tax column>` if it has one).
Without a currency column (a single-currency company), pass `--default-currency`. Amounts such as
`$1,201.36` are read as numbers; save a report with decimal commas with points first.

## Results

| Run | Bills exported / imported | Supplier / number / currency / total mismatches | Missing / extra / duplicate | Totals per currency | Corrections | Manual s / assisted s per invoice | Result |
|---|---|---|---|---|---|---|---|
| Rehearsal 2026-12-09: fictional invoices, local server, **stand-in import** ([README](README.md#rehearsal-2026-12-09)) | 30 / 30 | 0 / 0 / 0 / 0 | 0 / 0 / 0 | equal (1 currency) | 3 invoices, 3 fields (tax); currency entered on 16 | not measured (scripted) | reconciled, **not an accounting import** |
| First firm, batch 1 | pending | pending | pending | pending | pending | pending | **pending** |

Fill the firm's row only from its measured scorecard, with the firm's approval.
