# Bookkeeping quickstart: a client's monthly supplier invoices, from folder to accounting CSV

For a bookkeeping firm running Persistora Extract on its own computer or server. You upload a
client's invoices for the month, check and approve what was read, add the account code, and
download one CSV for the accounting system without typing the invoices in again. Everything
runs locally: no document leaves the machine, and nothing is sent to an AI service.

**In a hosted pilot?** You do not install anything. Open the address your Persistora contact
sent you in your invitation, choose a password, and you are signed in; later, choose **Open
your workspace** and sign in with your e-mail address and password. Your approvals and exports are
recorded under your name, and the batch page lists every export with who made it and when (with
a warning before the same bills are exported twice). Then follow steps 2 to 7 below in the browser.
Your uploads are stored and processed on that hosted server, not on your computer. How pilots
are set up: [PILOT_LAUNCH.md](PILOT_LAUNCH.md).

Status, stated plainly:

| | |
|---|---|
| **Built and tested** | Clients, monthly batches, review and approval, accounting fields, duplicate warnings across a client's batches, the generic accounting CSV with a preview. Automated tests and a browser test on fictional invoices cover the whole flow. |
| **Not verified** | Import into QuickBooks Online, Xero or any other product. The generic CSV is **not** any product's import format. A mapping for your system is a profile file, and it counts as compatible only after a real import has been checked (step 7). |
| **Not measured** | Accuracy and time saved on *your* invoices. Measure them on a pilot batch ([pilot benchmark](#measure-it-on-your-own-invoices)). |

## 1. Install

You need Python 3.11–3.13. From a release wheel (it includes the web app):

```bash
python -m venv persistora
persistora/bin/pip install persistora_extract-<version>-py3-none-any.whl     # Windows: persistora\Scripts\pip
mkdir persistora-data && cd persistora-data
../persistora/bin/persistora-extract serve                                     # Windows: ..\persistora\Scripts\persistora-extract serve
```

Open <http://localhost:8000>. Data (the database and the uploaded files) is kept in `./data`
inside the folder you started from, or in `PERSISTORA_DATA_DIR`. From a clone instead:
`uv sync`, build the web app (`cd apps/web && npm ci && npm run build`), then
`uv run persistora-extract serve --web-dir apps/web/out`. Docker: `docker compose up -d`.

The server listens on `127.0.0.1` only. Before others in the office use it, read
[privacy and access](#privacy-and-access).

## 2. Add the client

**Clients** → name (for example "Juniper Street Bakery"), optionally the accounting system
the client uses (a note for the team) and the currency its books are kept in → **Add client**.

The default currency matters: when an invoice does not print a currency, the review screen
offers the client's currency, and it is saved only if the reviewer chooses it.

## 3. Upload the month's invoices

On the client's page: **New batch for …** → a name for the period ("November 2026 bills") →
**Create batch**. Drop all the month's files on the batch at once (PDF, scans and photos).

Each file is read in the background; the list updates by itself. The batch screen then shows:

- **Counts:** files, approved, with issues, failed, and possible duplicates to resolve.
- **The queue, problems first:** *Must fix* (a required value is empty or invalid), *Check*
  (a value missing, a total that does not add up, a value the extractor doubted, or a possible
  duplicate), *Failed* (with the reason and a **Retry** button), *Ready to approve*, *Approved*.
- **Next to review** opens the first invoice that needs you. Leaving and coming back, or a
  restart of the server, returns you to where you were.

The same file uploaded twice to a batch is stored once.

## 4. Review and approve each invoice

The review screen shows the page next to the values.

- **Invoice fields**, read from the document: supplier, invoice number, invoice date, due
  date, currency, subtotal, tax, total. Click a value to see the box on the page it came from.
  Each value is labelled *from document*, *corrected* or *entered by reviewer*, and the
  extractor's original reading is shown under it and kept unchanged.
- **Supplier names are not checked by any rule.** Compare the supplier with the letterhead on
  every invoice; the screen reminds you. Tax with a rate in its label, or two tax lines, may be
  missed: the totals check (subtotal + tax = total) then fails and the invoice comes first.
- **Accounting:** account code, tax code and description. These are not on the invoice and
  are never filled in for you. Use the codes from the client's chart of accounts. The panel
  says whether the invoice is ready for the accounting CSV, and if not, why.
- Type your name under **Reviewer**, then **Save corrections** and **Approve invoice**.
  Validation runs again on what you entered. Every change is logged with the old value, the
  new value, your name and the time.
- **Changing anything after approval withdraws the approval**, the account code included:
  approve again.

The quality indicators are heuristics, not probabilities. A value that "passes checks" can
still be wrong: the checks catch inconsistent totals and malformed values, not a wrong name.

## 5. Resolve possible duplicates

Every invoice is compared with the client's other invoices, in this batch and in earlier
batches: same supplier and same invoice number (ignoring case, spaces, punctuation and leading
zeros) is a **likely duplicate**; matching numbers with the same total or date, or the same
supplier, total and date, is a **similar invoice**.

On the review screen, **Possible duplicates** shows both invoices side by side (supplier,
number, date, currency, total) and links to the other one. Decide after looking at both
documents:

- **Not a duplicate: both are genuine** (a second delivery with a reused number, say), or
- **This invoice is a duplicate of the other**: it stays in the batch but is left out of the
  accounting CSV.

Give a short reason. The decision, the reason, your name and the time are recorded; nothing is
deleted, and a later decision replaces it. An invoice with an undecided likely duplicate is not
exported to the accounting CSV.

This check is a safety net, not a guarantee: a duplicate whose number was misread, or sent by a
supplier under another name, is not found.

## 6. Export the accounting CSV

On the batch screen, in the **Export** box, choose **Generic accounting CSV**. Before the
download it shows:

- how many invoices the batch holds, how many are approved, how many will be exported;
- every file left out, **with all its reasons** (not approved yet, account code empty, a
  likely duplicate not resolved, marked as a duplicate, an amount with more decimals than the
  currency allows, failed to process);
- any cell written with a leading `'` so a spreadsheet does not run it as a formula;
- the columns, and the note that this is a generic format.

**Download generic CSV** gives one row per exported invoice: supplier, invoice number (as
text, leading zeros kept), dates as `YYYY-MM-DD`, currency, amounts with the currency's
decimals, account code, tax code, description, and the source file. Amounts are never rounded
or changed to fit. Line items are not exported. Details: [ACCOUNTING_CSV.md](../exports/ACCOUNTING_CSV.md).

The default **Approved invoices CSV** is still available in the same box and is unchanged.

Downloading twice gives the same rows twice: import each month's file once.

## 7. Check the import before relying on it

The generic CSV is not your accounting system's template. Before a firm relies on it:

1. Get the system's import template for bills (or a past import file) and its settings.
2. Map it in a profile file (`PERSISTORA_EXPORT_PROFILES_FILE`): your column names, date
   format and required fields. Example: [accounting-profile.example.json](../exports/accounting-profile.example.json).
   Restart the server; the profile appears in the export box.
3. Export a small reviewed batch, import it into a **test company or a copy of the books**, and
   compare several invoices with the documents: supplier, number, dates, amounts, tax, account.
4. Only then use it for real, and write down the date and what was checked.

Until that has been done with your system, treat every export as a file to check, not as
compatible.

## Privacy and access

- **Local by default.** Documents are processed on this machine with the built-in rules and
  local OCR. `PERSISTORA_LOCAL_ONLY=true` (the default) refuses any AI provider that is not on
  your own network. There is no telemetry.
- **Access.** With no API key configured, anyone who can reach the server can use it; it
  listens on `127.0.0.1` (this computer) by default. To share it on an office network, turn on
  keys first: `PERSISTORA_AUTH_ENABLED=true` and create a key with
  `persistora-extract keys create --tenant firm --name office` (printed once). Enter the key on the
  web app's sign-in page (**Open your workspace**) or under **Settings**.
- **Clients are not permissions.** Everyone with the firm's key sees all of the firm's clients.
  A separate key and tenant per client keeps clients fully apart (a different tenant cannot see
  or match anything of another), at the cost of switching keys in **Settings**.
- **Reviewer names are typed in**, not signed in: there are no user accounts or roles yet.
- `PERSISTORA_RETENTION_HOURS` deletes documents and results after a number of hours, if your
  policy requires it. More: [CONFIGURATION.md](../CONFIGURATION.md), [SECURITY.md](../../SECURITY.md).

## Backup and restore

There is no backup command. The supported method is a copy of the data while the server is
stopped:

- **Default (SQLite):** stop the server, copy the whole data directory (`./data` or
  `PERSISTORA_DATA_DIR`: the database `persistora.db` and the stored documents), start it again.
  To restore, stop the server, put the copy back in place of the data directory, and start the
  same or a newer version (the database is upgraded on start).
- **PostgreSQL** (`PERSISTORA_DATABASE_URL`): back up the database with your usual PostgreSQL
  tools (`pg_dump` / `pg_restore`) **and** copy the data directory, which holds the documents;
  take both while the server is stopped so they match.

Keep backups as private as the documents themselves. Test a restore once before you need it.

## Measure it on your own invoices

Accuracy figures in this repository come from synthetic invoices. To know how it does on a
client's invoices, run the private pilot benchmark on a batch you have permission to use, with
the values you entered for them:

```bash
python -m benchmarks.pilot --docs D:/pilot/nov --truth D:/pilot/nov-truth.csv \
  --out D:/pilot/results/nov --approved D:/pilot/nov-approved.csv --timings D:/pilot/timings.csv
```

It runs locally, refuses to write results inside a git repository, and reports per-field
accuracy, missing values, wrong values that passed validation, wrong totals that were not
flagged, extraction time per invoice, the correction rate (from the approved CSV) and manual
versus assisted time **as timed by the reviewer**. See [benchmarks/README.md](../../benchmarks/README.md#private-pilot-batches).
For a full pilot of 100–200 invoices, including the review timesheet and the CSV reconciliation
(`python -m benchmarks.reconcile`) before an import, follow [PILOT_BENCHMARK.md](PILOT_BENCHMARK.md).

## Known limitations

- Not verified with any accounting product's import (step 7).
- One row per invoice; no line items, no split across accounts or tax codes.
- No supplier list: the supplier name is exported as approved, not matched to the system's
  supplier records. Corrections are not remembered for the next invoice from the same supplier.
- No record of what was exported; the firm must not import the same file twice.
- Duplicate warnings are heuristic and limited to one client (or one batch without a client).
- No user accounts, roles or separate preparer and approver; reviewer names are typed in.
- Accuracy on real invoices is unmeasured until a pilot batch is scored. Supplier names and tax
  printed with its rate in the label are known weak spots of the extractor.
- One machine or server, run by the firm. No hosted service.
