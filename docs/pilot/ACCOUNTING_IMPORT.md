# Accounting import: mapping, reconciliation and verification

How a pilot firm's approved bills get from Persistora Extract into its accounting system, and
how we prove it worked. This is the **customer acceptance gate** of Phase 1
([ROADMAP.md](../../ROADMAP.md#production-readiness-phase-gates)): the firm imports the approved
bills into a **test company** without retyping, and the bill count, amounts and currencies
reconcile.

**Status:** no firm has sent an import template and no export has been imported into any
accounting product. The export is therefore labelled **generic CSV** in the app, the API answers
`"verified_import": false`, and no product-specific mapping ships in this repository. The generic
CSV itself is validated on fictional invoices (below).

## 1. What to ask the firm for

Ask for all of it before the pilot starts; the first item decides whether a file import is
possible at all.

| # | Item | Why |
|---|---|---|
| 1 | **Accounting product, plan or edition, and the country of the company file** (for example "Xero Standard, Australia" or "QuickBooks Online Plus, US") | Whether the plan can import bills from a file, the date format, and the tax model |
| 2 | **The bill import template, downloaded from their own company file**, unchanged (CSV or XLSX); if they have imported bills before, one past import file with the amounts blanked | The exact headers, their order, which are required, and the date and number formats the product accepts |
| 3 | The import options they use: amounts tax-inclusive or tax-exclusive, the default tax rate or tax code names, how suppliers are matched (by exact contact name or created new) | Decides whether we export the subtotal or the total per line, and which `tax_code` values a reviewer types |
| 4 | Their chart of accounts (codes and names) and tax rate names, exported from the product | So reviewers type account and tax codes the import accepts |
| 5 | A **test company or sandbox** in the same product and region, and a person at the firm who will run the import there | We never import into live books and never hold the firm's accounting credentials |
| 6 | Written permission for about 30 invoices of one client ([PILOT_LAUNCH.md](PILOT_LAUNCH.md#5-the-permissioned-invoice-benchmark)) | The reconciliation compares against values the firm confirmed |

If the plan cannot import bills from a file, stop and record it: the Phase 1 gate cannot pass
with that product, and the options (another plan, an import add-on, an API integration later)
are a decision for the owner, not a mapping task.

## 2. Map the template to a profile

The app maps an export to a template with a **profile file** (`PERSISTORA_EXPORT_PROFILES_FILE`,
format in [exports/ACCOUNTING_CSV.md](../exports/ACCOUNTING_CSV.md#your-own-mapping-a-profile-file)).
Fill in this worksheet from the firm's template, one row per template column, in the
template's order:

| Template header (exactly as in their file) | Required by the product? | Our source (`source`) or a constant (`value`) | Format or rule from their template |
|---|---|---|---|
| e.g. supplier / contact name | | `vendor_name` | must match an existing supplier name? |
| e.g. bill or reference number | | `invoice_number` | leading zeros kept |
| e.g. bill date | | `invoice_date` | `date_format` |
| e.g. due date | | `due_date` | required? then add `due_date` to `required` |
| e.g. account | | `account_code` | typed by the reviewer from their chart |
| e.g. tax code or tax type | | `tax_code` | typed by the reviewer from their tax rates |
| e.g. line amount | | `subtotal` (tax-exclusive) or `total_amount` (tax-inclusive) | `amount_decimals` |
| e.g. quantity | | `value: "1"` | one line per bill |
| e.g. currency | | `currency` | only if the company is multi-currency |
| e.g. description | | `description` | |

Sources available: `vendor_name`, `invoice_number`, `invoice_date`, `due_date`, `currency`,
`subtotal`, `tax`, `total_amount`, `account_code`, `tax_code`, `description`, `document`,
`extraction_id`, `approved_by`, `approved_at`, `batch_name`, `client_name`.

Known limits to check against the template before promising anything:

- **One row per bill.** Line items, splits across accounts and tax per line are not exported.
  A template that needs a row per line gets one line per bill (quantity 1, the bill's amount).
- **Line-level products.** Some products' bill templates are line-based (quantity, unit amount,
  account and tax per line) and require a due date. Map from the template the firm downloaded,
  not from memory of a product's documentation; product templates change.
- **Suppliers.** Products usually match a supplier by its exact name. A name the reviewer
  approved that differs from the contact in the company file may create a new contact or fail.
  Note what the test import did.
- **Tax.** The export never computes tax. The reviewer types the tax code; whether the line
  amount is tax-inclusive is a template option to match.

Write the profile with an honest `compatibility_note` ("mapped from the firm's template on
<date>; not yet checked with an import") and **no** `verified_import`. Keep the filled-in
profile file with the pilot's private records, not in this repository: it names the firm's
accounts. Load it on the pilot server (`PERSISTORA_EXPORT_PROFILES_FILE`), restart, and check
that the export box lists it.

## 3. Reconcile the file before anything is imported

With the pilot's truth sheet (the values the firm confirmed, see
[PILOT_BENCHMARK.md](PILOT_BENCHMARK.md#1-confirmed-values-the-truth-sheet)), download the
batch's export and its summary (`GET /v1/batches/{id}/export?profile=<name>` and
`.../export/summary?profile=<name>`), then:

```bash
python -m benchmarks.reconcile --truth <pilot-dir>/truth.csv \
  --csv <pilot-dir>/export.csv --summary <pilot-dir>/export-summary.json \
  --profile <name> --profiles-file <pilot-dir>/profiles.json --default-currency USD \
  --out <pilot-dir>/reconcile
```

It fails unless the header is the profile's, every exported row is a confirmed invoice exported
once, every invoice is either exported or left out with a reason, every exported value equals
the confirmed one, and per currency the exported totals equal the confirmed totals. Only
approved bills are exported; unapproved, failed and duplicate files are listed as left out.

Keep `<pilot-dir>` outside every git repository (for example `D:/pilot/<firm>/`).

## 4. Import into the test company and compare

The firm's person runs the import in the **test company**, with the options from step 1:

1. Import the reconciled file. Re-key nothing; if a row is refused, record the product's
   message, fix the mapping or the review, and export again.
2. From the product, run a report of the imported bills (for example a bills or payables list
   for the import date) and record: number of bills, total and tax per currency.
3. Compare with the reconciliation (`<pilot-dir>/reconcile`): counts equal, totals and tax per
   currency equal to the cent, every left-out invoice explained. Check five bills by hand
   against their documents: supplier, number, dates, amount, tax, account.
4. Record what the product did with unknown suppliers, dates, rounding and tax codes.

The gate passes when all four steps pass on at least 30 permissioned invoices.

## 5. Record the verification

Write a short private record: date, product, plan and region, file names and SHA-256 of the
imported file, counts and totals from both sides, the five hand checks, who ran it. Then, and
only then, add to the profile:

```json
"verified_import": {
  "date": "2027-01-15",
  "system": "<product> <plan> (<country>), test company",
  "note": "30 bills imported without re-keying; count, totals and tax per currency reconciled"
}
```

The app then names the download **Download accounting CSV** for that profile (it stays
**Download generic CSV** for every other one), and the API answers `"verified_import": true`
with the record. The verification covers that firm's product, plan, region and template; a
second firm on another product starts again at step 1.

## Validation on fictional invoices (done)

The generic CSV and the reconciliation run on the 20 fictional acceptance invoices
(`tests/fixtures/acceptance`) in `scripts/customer_workflow.py`: a real server, batch upload, an
unreadable file and its retry, extraction with evidence, correction, approval, a re-sent
duplicate held back, both exports reconciled with `benchmarks/reconcile.py`, and a restart with
byte-identical exports. Its result for this change is in the pull request description. This
proves the file is internally right; it says nothing about any product's import.
