# Approved invoices CSV

The file a bookkeeper downloads after review: **one row per approved invoice**, with the values
the reviewer approved (corrections included). It is the same file for one invoice and for a
whole batch, so one import mapping covers both.

| Download | Endpoint | In the app |
|---|---|---|
| One invoice | `GET /v1/extractions/{id}/review/export` | Review screen → **Download approved CSV** |
| A batch | `GET /v1/batches/{id}/export` | Batch screen → **Download approved CSV** |

The machine-readable definition is
[`approved-invoices.schema.json`](approved-invoices.schema.json) (a
[Frictionless](https://specs.frictionlessdata.io/tabular-data-resource/) tabular data
resource). The test `tests/integration/test_batch_export.py` checks every export against it.

**Compatibility:** these columns are ours. The file has **not** been imported into QuickBooks
Online, Xero or any other accounting product, and no such compatibility is claimed. A mapping to
a product's bill import will be built from a pilot firm's own import template and checked with
a real import before it is described as compatible.

This file is unchanged by the accounting workflow: the same eleven columns, and due date,
currency and the reviewer's account code, tax code and description are **not** added to it.
They are in the [accounting CSV](ACCOUNTING_CSV.md), a separate batch export
(`?profile=accounting`) with its own column mapping, which also leaves out invoices with an
unresolved duplicate warning. Invoices approved before this version still export here as they
did.

## Format

- UTF-8 without a byte order mark, comma separated, `\n` line endings, fields quoted with `"`
  only when needed (a comma, quote, line break, `;` or tab in the value), quotes doubled. A `;`
  or a tab is quoted too, so a spreadsheet that splits on it keeps the cell whole.
- First row is the header, exactly:

  ```
  vendor_name,invoice_number,invoice_date,subtotal,tax,total_amount,corrected_fields,approved_by,approved_at,document,extraction_id
  ```

- Empty means "no value" (the reviewer left the field empty, or acknowledged that it is
  missing). Nothing is guessed or filled in.

## Columns

| Column | Type | Format | Notes |
|---|---|---|---|
| `vendor_name` | text | | The supplier (the business that issued the invoice). |
| `invoice_number` | text | | As printed. |
| `invoice_date` | date | `YYYY-MM-DD` | |
| `subtotal` | number | `-?[0-9]+\.[0-9]{2,}` | Before tax. Every decimal the approved amount has and at least two: `650.00`, `10.005`, `1.2345`; never rounded, and the same digits the accounting CSV writes. No thousands separator or currency symbol. |
| `tax` | number | same | Total tax **amount**, not the rate. Several taxes (GST and PST, say) are entered as their total. |
| `total_amount` | number | same | Amount due. |
| `corrected_fields` | text | names separated by spaces | Columns whose approved value differs from what the extractor read, e.g. `tax vendor_name`. |
| `approved_by` | text | | Reviewer name as typed. There are no user accounts yet, so this is not authenticated. |
| `approved_at` | date-time | ISO 8601 with offset | When the invoice was approved, in UTC. |
| `document` | text | | File name as uploaded. |
| `extraction_id` | text | `ext_` + 24 hex | Unique per row. Links to the original values and the review history (`GET /v1/extractions/{id}/review`). |

Text that starts with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading `'`, so a
spreadsheet shows it instead of running it as a formula. So does every part of the text that
follows a `;`, a tab or a line break and starts with `=`, `+`, `-` or `@` (after spaces), since a
spreadsheet that splits cells there would read that part as a cell of its own:
`ACME; =1+1` is written `"ACME; '=1+1"`. A negative amount stays a number.

A reviewer can enter at most four decimals: a correction such as `12.34567` is refused
(`422 invalid_value`), never rounded.

## What a batch export includes

- Every file in the batch whose invoice is **approved** now, in upload order.
- Not included: invoices not yet approved, invoices changed after approval (approve them again),
  files that failed to process or were refused at upload, and files still processing.
  `GET /v1/batches/{id}/export/summary` and the batch screen say how many of each, by name,
  before the download.
- No duplicates: a file added twice to a batch is stored once, and a retried file replaces its
  failed extraction instead of adding a row.
- A batch with no approved invoice has nothing to export: the endpoint answers
  `409 nothing_approved`.
- A possible duplicate across batches does not remove an approved invoice from this file; the
  accounting CSV is the export that holds them back until a reviewer decides.

## Example

```csv
vendor_name,invoice_number,invoice_date,subtotal,tax,total_amount,corrected_fields,approved_by,approved_at,document,extraction_id
Larkspur Paper & Print Co.,LPP-2041,2026-11-03,650.00,52.00,702.00,tax,Dana (bookkeeper),2026-12-05T14:03:11.402113+00:00,invoice_missed_tax.pdf,ext_3f9c2a7b1d4e5f6a7b8c9d0e
```

All names are fictional.
