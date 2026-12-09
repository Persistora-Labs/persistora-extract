# Accounting CSV

A batch export for loading approved supplier invoices into an accounting system: one row per
approved invoice, with the values the reviewer approved **and** the account code, tax code and
description the reviewer typed in. It sits next to the default
[approved invoices CSV](APPROVED_INVOICES_CSV.md), which does not change.

| Download | Endpoint | In the app |
|---|---|---|
| Preview | `GET /v1/batches/{id}/export/summary?profile=accounting` | Batch screen → export box → choose **Generic accounting CSV** |
| File | `GET /v1/batches/{id}/export?profile=accounting` | Same box → **Download generic CSV** (named **Download accounting CSV** only for a profile with a recorded `verified_import`) |
| Profiles | `GET /v1/export-profiles` | The list in the export box |

## Compatibility: what is and is not claimed

- The built-in profile `accounting` is a **generic** CSV. It is **not** the import format of
  QuickBooks Online, Xero or any other product, and it has **not** been imported into any of
  them. Every profile in the API answers `"verified_import": false` until its profile file
  records a checked import (`verified_import`, below).
- A firm's own import template is mapped with a **profile file** (below). A mapping is
  compatible only after a real import of an exported file into the firm's system (a test
  company or a copy) has been checked invoice by invoice. Until a pilot firm has shared its
  template and such an import has passed, **no customer import format exists in this
  repository**: that is the open blocker for calling the export "accounting-ready" for any
  product.
- One row per invoice. Line items, account splits across lines and tax per line are not
  exported, and nothing is invented to fill them.

## The generic profile

Header, exactly:

```
supplier_name,invoice_number,invoice_date,due_date,currency,subtotal,tax_amount,total_amount,account_code,tax_code,description,source_document,extraction_id
```

| Column | From | Format |
|---|---|---|
| `supplier_name` | vendor name, as approved | text |
| `invoice_number` | as approved | text, written as it is: leading zeros kept (`000123`) |
| `invoice_date`, `due_date` | as approved | `YYYY-MM-DD`; `due_date` empty when the invoice has none |
| `currency` | as approved | ISO 4217 code (`USD`) |
| `subtotal`, `tax_amount`, `total_amount` | as approved | plain number, `.` decimal point, no thousands separator, the currency's decimals (2 for USD and EUR, 0 for JPY, 3 for KWD) |
| `account_code`, `tax_code`, `description` | typed by the reviewer | text; never filled in automatically |
| `source_document` | the uploaded file name | text |
| `extraction_id` | the extraction | `ext_` + 24 hex; links to the original values and the review history |

**Required** (an invoice without them is left out, with the reason): supplier, invoice
number, invoice date, currency, total and account code.

## What is exported, and what is left out

An invoice is exported when all of these hold, and otherwise listed in the preview with
**every** reason, not only the first:

1. It is **approved**, and nothing changed since (an edit after approval, including the
   account code, withdraws the approval).
2. The approved values include every required field and each value fits the format: a date
   is a date, the currency is a three-letter code, an amount has no more decimals than the
   currency allows.
3. It has **no unresolved likely duplicate** and was not marked by a reviewer as a duplicate
   of another invoice (see [duplicate warnings](../API.md#duplicate-invoices)).
4. It was approved with this version's review fields. An approval stored before due date,
   currency and the accounting fields were reviewed must be renewed.

Values are never changed to make them fit. An amount with more decimals than the profile
allows (`1.234` in JPY) is **not rounded**: the invoice is left out with the reason. Failed and
still-processing files are listed too. If nothing can be exported, the file endpoint answers
`409 nothing_exportable`.

## File format

- UTF-8, comma separated, `\n` line endings, quoted only when needed (a comma, quote, line
  break, `;` or tab in the value), quotes doubled. No byte order mark unless the profile sets
  `"bom": true`.
- **Formula protection:** text that starts with `=`, `+`, `-`, `@`, a tab or a carriage return
  is written with a leading `'` so a spreadsheet shows it instead of running it, and so is every
  part of the text after a `;`, a tab or a line break that starts with `=`, `+`, `-` or `@`
  (`ACME; =1+1` is written `"ACME; '=1+1"`): a spreadsheet that splits cells on `;` would
  otherwise run it. Negative amounts stay numbers. Every such cell
  is listed in the preview (`modified_cells`), so nothing is altered silently. An account code
  `+6100` is written `'+6100`; if the target system needs the `+`, fix the code instead.

## Preview

`GET /v1/batches/{id}/export/summary?profile=accounting`:

```json
{
  "object": "batch_export_summary",
  "profile": {"name": "accounting", "label": "Generic accounting CSV", "required": ["vendor_name", "..."], "verified_import": false, "compatibility_note": "..."},
  "counts": {"total": 4, "approved": 3, "exportable": 1, "excluded": 3},
  "rows": 1,
  "columns": ["supplier_name", "invoice_number", "..."],
  "included": [{"item_id": "bit_...", "filename": "03_kestrel-eng_KE-2055.pdf", "extraction_id": "ext_..."}],
  "excluded": [
    {"item_id": "bit_...", "filename": "02_harborpine_HPS-2048.pdf", "state": "approved",
     "reason": "Account code is required by this export and is empty",
     "reasons": ["Account code is required by this export and is empty"]}
  ],
  "modified_cells": []
}
```

The batch screen shows the same: counts, each file left out with its reasons, the cells
written with a leading `'`, the columns and the compatibility note.

## Your own mapping: a profile file

Set `PERSISTORA_EXPORT_PROFILES_FILE` to a JSON file and restart the server. Its profiles
appear next to the built-in one. A file that does not parse, or defines an invalid profile,
stops the server at start with the reason, rather than exporting with a broken mapping.

Example: [`accounting-profile.example.json`](accounting-profile.example.json). It is an
**illustration** of the mechanism with made-up column names; it is not any product's template.

```json
{
  "profiles": [
    {
      "name": "firm-bills",
      "label": "Bills import (our template)",
      "description": "Columns from the import template the firm shared.",
      "columns": [
        {"header": "Supplier", "source": "vendor_name"},
        {"header": "Bill No", "source": "invoice_number"},
        {"header": "Bill Date", "source": "invoice_date"},
        {"header": "Due Date", "source": "due_date"},
        {"header": "Account", "source": "account_code"},
        {"header": "Memo", "source": "description"},
        {"header": "Amount", "source": "total_amount"},
        {"header": "Tax Code", "source": "tax_code"},
        {"header": "Currency", "source": "currency"},
        {"header": "Status", "value": "Draft"}
      ],
      "required": ["vendor_name", "invoice_number", "invoice_date", "total_amount", "account_code"],
      "date_format": "DD/MM/YYYY",
      "amount_decimals": "currency",
      "bom": false,
      "compatibility_note": "Mapped from the firm's template on 2026-12-06; not yet checked with an import."
    }
  ]
}
```

| Key | Meaning |
|---|---|
| `name` | 1–40 characters: lowercase letters, digits, `_`, `-`. Used as `?profile=`. `accounting` and `approved` are taken. |
| `label`, `description`, `compatibility_note` | Shown in the app and the API. Say what has and has not been checked. |
| `columns` | In order. Each has a `header` and either a `source` or a constant `value`. |
| `source` | One of `vendor_name`, `invoice_number`, `invoice_date`, `due_date`, `currency`, `subtotal`, `tax`, `total_amount`, `account_code`, `tax_code`, `description`, `document`, `extraction_id`, `approved_by`, `approved_at`, `batch_name`, `client_name`. |
| `required` | Invoice values that must not be empty, from the first eleven sources. |
| `date_format` | `YYYY-MM-DD` (default), `DD/MM/YYYY`, `MM/DD/YYYY`, `DD.MM.YYYY` or `YYYYMMDD`. |
| `amount_decimals` | `"currency"` (default: the ISO 4217 minor unit) or a fixed number from 0 to 4. Never rounds. |
| `bom` | `true` writes a UTF-8 byte order mark, for spreadsheet programs that need one. |
| `verified_import` | Absent or `null` until an exported file was imported into the target system and reconciled; then `{"date": "YYYY-MM-DD", "system": "product, plan, region", "note": "what was checked"}`. A bare `true` is refused. Until it is set, the app labels the download **Download generic CSV** and says the import is not verified; the API answers `"verified_import": false`. |

## Before a firm relies on an export

1. Get the firm's import template (a blank file or a past import) and their import settings.
2. Write a profile for it. Keep the compatibility note honest.
3. Export a small reviewed batch, import it into a **test company or a copy**, and compare a
   few invoices with the documents: supplier, dates, amounts, tax and account.
4. Only then call that profile compatible with that firm's system: add `verified_import` (date,
   system, what was checked) to the profile file and restart. The full procedure, with the
   reconciliation and what to ask the firm for, is in
   [pilot/ACCOUNTING_IMPORT.md](../pilot/ACCOUNTING_IMPORT.md).
