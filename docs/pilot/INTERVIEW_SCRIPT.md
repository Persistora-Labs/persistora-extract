# Pilot interview script: bookkeeping firms

For the founder. About 45 minutes, on a video call with screen sharing. The goal is to learn
how invoices move through the firm today, collect a redacted sample batch and the import
format, find out who decides, and see whether a paid 30-day pilot makes sense. Do not demo
first: watch their workflow before showing anything.

Treat everything we believe as a hypothesis to test: that firms process supplier invoices in
batches for several clients, that this costs them meaningful time, and that $299 per month is
an acceptable price. Write down what they say and show, not what we hoped to hear.

## Before the call

- Ask for permission to take notes. Record only with explicit consent.
- Do not promise accuracy, time savings or compliance. Persistora Extract is alpha software;
  invoice accuracy on real documents has not been measured yet.
- Know what exists today (built and tested on fictional invoices): one workspace per client,
  monthly batches with many files at once, a review queue with problems first, evidence for
  each value, corrections, account code, tax code and description entered by the reviewer,
  approval by name, duplicate warnings across a client's months, and a **generic** accounting
  CSV with a preview of what is left out and why ([demo](BATCH_DEMO.md)).
- Know what does not: the CSV has **not** been imported into QuickBooks Online, Xero or any
  other product. A mapping to their system is built from the template they share and is
  compatible only after a real import has been checked with them. No line items, no supplier
  list, no user accounts. Accuracy and time saved on their invoices are unmeasured. Say so if
  asked.

## 1. Context (5 minutes)

1. How many clients do you do bookkeeping for? How many supplier invoices a month, roughly,
   across all of them? What is the busiest client?
2. Who on the team handles invoices? How many people, and what roles?
3. Which accounting systems do your clients use (QuickBooks Online, Xero, Sage, other)?

## 2. Show me the current workflow (15 minutes)

Ask them to share their screen and process two or three real invoices, the way they did last
week. Do not ask them to explain it in the abstract.

4. Where do invoices arrive (email, client portal, shared drive, paper)? How are they grouped
   into batches?
5. What do you type or check for each invoice? Which fields: supplier, invoice number, dates,
   amounts, tax, line items, account codes, tracking categories?
6. How do you catch mistakes: duplicates, wrong totals, wrong tax, wrong client?
7. How does the data get into the accounting system (manual entry, CSV import, Hubdoc, Dext,
   other tool)? If they already use a capture tool: what does it cost, and what still goes
   wrong with it?
8. How long does one invoice take, start to finish? Time one live if they agree.
9. What happens when something is wrong after posting? What did the last mistake cost?

## 3. Samples and the import format (10 minutes)

10. Could you share one redacted batch of 30 to 100 supplier invoices from one client, with
    the values you entered for them (an export from the accounting system is ideal)?
    - Redaction: bank account numbers, personal names of individuals, and anything the client
      has not agreed to share. Supplier names, dates and amounts are what we need to measure.
    - Get written permission from the firm, and from the client where needed, to use the batch
      for testing only. It is stored outside our source code repository, is never published,
      and is deleted at the end of the pilot or on request.
11. Could you share the import file format you use (a blank template, or a sample with fake
    values)? Which columns are required? Which date format, decimal separator and encoding
    does the import expect? Are account codes and tax codes required on each bill, and where
    do they come from (chart of accounts, supplier defaults)?
    - Without this template there is no import to verify: it is the first blocker for the
      pilot. Ask whether they can do a test import into a demo company or a copy of the books.
    - For the pilot benchmark, ask the reviewer to time a few invoices both ways: typed in by
      hand as today, and reviewed in Persistora Extract. Record seconds per invoice and file
      name (`file,manual_seconds,assisted_seconds`). Only measured times are reported
      (`benchmarks/pilot.py`); no saving is estimated.

## 4. Buyer and budget (5 minutes)

12. Who decides to buy a tool like this? Who else has to agree (partner, IT, the client)?
13. What do you pay today for capture or data entry tools, or for the staff time it takes?
14. Where must client documents be processed: your own computers, your own cloud account, or
    is a hosted service acceptable?

## 5. Paid 30-day pilot (10 minutes)

Describe the pilot plainly, then listen:

> For 30 days we process your real batches with you, on your own computer. You upload a
> client's invoices, check the values against the highlighted evidence, correct what is wrong,
> add the account codes, and export a file. In the first week we map that file to your
> accounting system's import template and check a test import together. We measure time per
> invoice and how many fields you had to correct, against today's process. We are testing a
> price of $299 per month for the firm.

15. What would the pilot have to show for you to keep paying after 30 days?
16. Is $299 per month high, low, or about right for that result? What would you compare it
    with?
17. Would you start a paid pilot? If not, what is the blocker?

## After the call

Record within 24 hours, in the pilot notes (outside this repository):

- invoices per month, clients, people, accounting systems, current tools and their cost;
- measured minutes per invoice, if timed;
- whether a sample batch and import format were promised, and the permission status;
- the accounting system, its import template status, and whether a test import is possible;
- the buyer, and the stated price reaction in their words;
- the next step and its date.
