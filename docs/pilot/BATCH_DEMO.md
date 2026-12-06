# Six-minute batch demo, from a clean install

For the founder, on a screen-share with a bookkeeper. It shows a month of one client's supplier
invoices going from a folder to an accounting CSV: problems first, a missed tax fixed, a
restart in the middle, a file that cannot be read, account codes, an invoice sent again the
next month, and an export that says what it leaves out and why. Use only the fictional
invoices below, never a customer's document. For the firm's own setup, hand over the
[bookkeeping quickstart](BOOKKEEPING_QUICKSTART.md).

The same flow runs unattended as the clean-install acceptance test
(`python scripts/clean_install_acceptance.py`, see the end of this page).

## Before the call (10 minutes, once)

1. Install from the wheel into a new environment, exactly as a firm would:

   ```bash
   cd apps/web && npm ci && npm run build && cd ../..
   python scripts/bundle_web.py          # put the web UI into the package
   uv build --wheel                      # dist/persistora_extract-<version>-py3-none-any.whl
   uv venv ~/persistora-demo
   uv pip install --python ~/persistora-demo/bin/python dist/persistora_extract-*.whl
   ~/persistora-demo/bin/persistora-extract serve
   # Windows: ~\persistora-demo\Scripts\python.exe and ~\persistora-demo\Scripts\persistora-extract
   ```

   Open <http://localhost:8000>. The data lives in `./data` in the folder you started the
   server from (or `PERSISTORA_DATA_DIR`); start from an empty one for the demo.
2. Copy the 21 files in [`tests/fixtures/acceptance/`](../../tests/fixtures/acceptance/) to a
   folder on your desktop: 20 invoices from 10 made-up suppliers to Juniper Street Bakery, and
   `scan_2026-11-28.pdf`, which is cut off and cannot be read. `truth.json` has the values to
   approve. None of the businesses are real.
3. Note three of them: `08_larkspur-print_LPP-2042.pdf` prints its tax as "State levy (8%)",
   a wording the engine does not know; `12_mapleridge-hw_MRH-2104.pdf` has GST and PST on two
   lines; `06_ashgrove-electric_AEC-2083.pdf` puts the client's name first and largest on the
   page.

## The demo

| Time | Do | Say |
|---|---|---|
| 0:00 | **Clients** → "Juniper Street Bakery", currency `USD` → **Add client** → batch "November 2026" → **Create batch**. | "One workspace per client, one batch per month. It runs on this machine; nothing is sent anywhere." |
| 0:20 | Drop all 21 files on the batch. | "Twenty invoices and one bad scan. Each one is read as it arrives." |
| 1:00 | Point at the counts and the queue. | "Problems come first: two invoices whose totals don't add up, then the file that failed. Eighteen are ready to approve." |
| 1:20 | **Next to review** → the Larkspur invoice. | "Tax wasn't found: the supplier calls it a state levy. The totals check fails without it, so this can't slip through." |
| 1:50 | Enter `55.68` in **Tax**, your name under **Reviewer**, **Save corrections**. Under **Accounting**, account code `5100`; **Save corrections**, **Approve invoice**. | "The checks run again. The change is logged with my name; the tool's own reading is kept. The account code comes from you, never from the tool." |
| 2:20 | Stop the server (Ctrl+C) and start it again. Reload. | "Everything is on the server. A restart loses nothing." |
| 2:40 | **← back to the batch**. | "It comes back to the invoice I was on." |
| 2:50 | **Next to review** → Maple Ridge: tax shows GST only. Enter `124.32` (GST + PST), save, approve. | "Two taxes: it took one and the totals check caught it. I enter their sum." |
| 3:20 | **Next invoice** → Ashgrove. | "The client's name is the biggest text on this page, but the supplier is the letterhead, and that's what it picked." Approve. |
| 3:40 | Approve a few more with **Next invoice**. Leave Maple Ridge MRH-2105 unapproved. | "Clean invoices are one click each, after a look at the values and where they came from." |
| 4:10 | Back to the batch → **Retry** on the bad scan. | "Retrying one file doesn't touch the others. This one is truly unreadable, so it stays failed." |
| 4:30 | Back to the client → batch "December 2026" → drop `01_larkspur-print_LPP-2041.pdf` again. | "The client sent November's invoice again. It is flagged against the November copy, even though it is another batch." |
| 4:50 | Open it → **Possible duplicates**: both invoices side by side → "This invoice is a duplicate", reason "already booked in November" → **Record decision**. | "I decide, with a reason; nothing is deleted. It won't go into the accounting file." |
| 5:20 | November's batch → export box → **Generic accounting CSV**. | "Before I download, it says what's in and what's left out, with every reason: not approved, no account code, the bad scan." |
| 5:40 | **Download accounting CSV** → open it. | "One row per invoice: supplier, number, dates, currency, amounts, your account code. It's a generic layout; we map it to your system's import template and check a real import together before you rely on it." |
| 6:00 | Stop sharing. | "What does your accounting system import, and can you share a past month's invoices so we measure on yours?" Continue with the [pilot interview script](INTERVIEW_SCRIPT.md). |

## Say only what is true

- Both CSVs are **our formats** ([approved](../exports/APPROVED_INVOICES_CSV.md),
  [accounting](../exports/ACCOUNTING_CSV.md)). Neither has been imported into QuickBooks
  Online, Xero or any other product; a mapping will be built from the pilot firm's own import
  template (a profile file) and checked with a real import.
- Duplicate warnings compare supplier and invoice number within one client. They are a safety
  net, not a guarantee: a misread number is missed.
- Accuracy numbers come from invoices generated by others (FATURA) and by us
  ([INVOICES.md](../../benchmarks/results/INVOICES.md)). Accuracy on the firm's own invoices is
  **unknown until measured** on a batch they share.
- The missed tax and the two-tax invoice were chosen to show the safety net. Wrong names are not
  caught by any rule: the reviewer has to look at the supplier on every invoice.
- Reviewer names are typed in. There are **no user accounts or roles** yet.
- Make no promise about time saved. Ask the firm to time their current process instead.

## Still missing before a pilot firm relies on it

- **No verified import.** The accounting CSV is generic; the firm's template must be mapped and
  a real import checked. No customer template has been received yet.
- **Not reviewed or exported:** PO number and line items (a bill split across accounts).
- **No supplier matching** against the firm's supplier list, and no memory of corrections per
  supplier.
- **No record of what was exported**: downloading twice gives the same rows twice; the firm
  must not import the same file twice.
- **No user accounts or roles**; clients organise work but are not permissions. Someone has to
  run the app for the firm.

## The unattended version

```bash
python scripts/clean_install_acceptance.py --report acceptance.json
```

Builds the wheel with the UI, installs it into a new virtual environment, checks that the
installed package (not the checkout) is what runs, and drives the flow above in a browser with
Playwright (`apps/web/acceptance/batch.acceptance.spec.ts`), restarting the server twice. It
creates the client, enters an account code on every approved invoice, and asserts the exact
rows of both CSVs against `truth.json`: 19 approved invoices, the corrected taxes, no row for
the unapproved invoice or the bad scan, no invoice twice, the repeated invoice in December
flagged and decided as a duplicate, and the original extraction and correction history
unchanged.
