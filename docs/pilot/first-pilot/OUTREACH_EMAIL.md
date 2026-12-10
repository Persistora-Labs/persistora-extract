# Outreach e-mail to a bookkeeping firm (draft for the owner's review)

**Status: draft, not sent.** The owner sends it, from their own mailbox, to a firm they have
chosen. Fill in the bracketed parts; delete this header before sending. Do not attach the app's
sample invoices, and do not ask the firm to send invoices by e-mail.

---

**Subject:** A supervised 30-invoice pilot: supplier bills into your books without re-keying

Hi [first name],

I'm [owner name] at Persistora Labs. We make Persistora Extract, which reads supplier invoices,
shows where each value came from on the page, and turns the ones your team approves into a bill
import file for your accounting product.

I'm looking for one bookkeeping firm to run a short, supervised pilot with us:

- **One client, about 30 supplier invoices**, reviewed and approved by one of your bookkeepers in
  a private workspace that we set up for your firm only.
- The approved bills are **imported into a test company** in your accounting product, never your
  live books, and we reconcile them together: bill count, supplier, invoice number, currency and
  total.
- We time it against your usual way, so you see whether it actually saves time.
- About two hours of your bookkeeper's time over a week, plus a 30-minute kickoff call. [The pilot
  is free / costs … — owner to decide before sending.]

To be straight with you: this is a release candidate. It has been tested end to end on fictional
invoices, but it has not yet been imported into your accounting product; making that import work
with your own template is part of the pilot.

If you're interested, could you reply with:

1. Your accounting product and plan or edition (for example, the subscription level), and the
   country or region of the company file.
2. The **bill import template** downloaded from your own company file, blank (no client data).
3. Whether you can use an **authorized test company** (sandbox) in that product for the import,
   and who on your team would run the import there.
4. A good time for a 30-minute kickoff call in the next two weeks.

Please **don't send any invoices** by e-mail or through our website. If we go ahead, your
bookkeeper uploads them straight into your firm's private workspace after the kickoff call.

Thanks,
[owner name]
Persistora Labs · [pilot contact: role address or booking link]

---

## Notes for the owner (not part of the e-mail)

- The four questions match the kickoff checklist ([KICKOFF_CHECKLIST.md](KICKOFF_CHECKLIST.md)).
  A reply that says the product cannot import bills from a file ends the pilot at step 1
  ([ACCOUNTING_IMPORT.md](../ACCOUNTING_IMPORT.md#1-what-to-ask-the-firm-for)).
- If a firm sends invoices or client data by e-mail anyway: don't open or forward the
  attachments, delete them, say so in your reply, and point them to the workspace once it exists.
- Keep replies, templates and anything naming the firm with the pilot's private records, not in
  a repository, issue or chat log.
