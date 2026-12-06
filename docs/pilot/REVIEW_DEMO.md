# Five-minute review demo

For the founder, on a screen-share with a bookkeeper. It shows one invoice going from upload to
an approved CSV, including a value the extractor missed. Use only the fictional invoice below
in a demo, never a customer's document.

## Before the call

1. Start the app on your machine: `docker compose up -d` from a clone of the repository, then
   open <http://localhost:8000>. Without Docker: `uv sync`, build the UI once
   (`cd apps/web && npm ci && npm run build`), then
   `uv run persistora-extract serve --web-dir apps/web/out`.
2. Save the fictional invoice
   [`tests/fixtures/invoice_missed_tax.pdf`](../../tests/fixtures/invoice_missed_tax.pdf) to
   your desktop. Larkspur Paper & Print Co. bills Juniper Street Bakery: subtotal 650.00, "State
   levy (8%)" 52.00, total 702.00. Neither business is real.
3. Open the PDF once so you can show the tax line if asked.

## The demo

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the PDF. | "A supplier invoice: 650 plus 8% tax, 702 total." |
| 0:30 | **Playground** → drop the PDF → Template **Invoice** → **Extract**. | "It runs on this machine. Nothing is sent anywhere." |
| 1:00 | Click **Review invoice**. | "Problems come first. Tax wasn't found, and the totals don't add up without it: 650 against 702." |
| 1:30 | Click **Total**, then **Tax**. | "Every value points to where it was read on the page. Tax has no box, so I read it off the page myself." |
| 2:15 | Type your name under **Reviewer**, enter `52.00` in **Tax**, **Save corrections**. | "The checks run again: no open issues now. The change is logged with my name and the time." |
| 3:00 | **Approve invoice**. | "Approved by me, with a timestamp." |
| 3:15 | Reload the page. | "It's stored on the server, not in the browser." |
| 3:30 | **Download approved CSV** and open it. | "One row per invoice with the approved values. Tax 52.00, and it says tax was corrected." |
| 4:00 | Point at **Extractor returned: nothing** under Tax and at **Review history**. Optional: change the vendor and save. | "A second person sees what the tool read and what we changed. Change anything after approval and it has to be approved again before it can be exported." |
| 4:30 | Stop sharing. | "How do you check invoices today, and what file does your accounting system import?" Continue with the [pilot interview script](INTERVIEW_SCRIPT.md). |

## Say only what is true

- This demo shows **one invoice**. For a client's whole month (a batch with a review queue and
  one CSV), use the [batch demo](BATCH_DEMO.md).
- The CSV columns are ours. It is **not yet in the QuickBooks Online or Xero import format**;
  that mapping will be built from the first pilot firm's import template.
- The tax was missed on purpose for this demo: "State levy" is a tax wording the engine does not
  know. Common wordings with a rate in the label ("Sales Tax (8%)", "8% Sales Tax", "GST(9%):")
  are read; [`invoice_review_demo.pdf`](../../tests/fixtures/invoice_review_demo.pdf) is the same
  invoice with "8% Sales Tax". Accuracy on the firm's own invoices is **unknown until measured**
  on a batch they share.
- The reviewer name is typed in. There are **no user accounts or roles** yet.
- Make no promise about time saved. Ask the firm to time their current process instead.

## Before a pilot firm can use this on a batch

See [BATCH_DEMO.md](BATCH_DEMO.md#still-missing-before-a-pilot-firm-relies-on-it) for what is
still missing.
