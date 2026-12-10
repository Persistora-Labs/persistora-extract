# Kickoff call checklist (30 minutes)

For the owner or operator, on a call with the firm's owner and the bookkeeper who will run the
batch. Write the answers into the pilot's private record (outside every repository). Every item
marked **gate** must have an answer before the firm uploads anything.

## 1. People (5 min)

- [ ] Firm owner (signs the permission, gets the owner invitation): name, e-mail.
- [ ] Bookkeeper who reviews and approves the 30 invoices: name, e-mail, role **approver**.
- [ ] Person who runs the import in the test company (may be the same bookkeeper).
- [ ] Our side: who supports the pilot (name, channel, hours, response time) and who stands in.

## 2. Accounting product (10 min)

- [ ] **gate** Product, and plan or edition / subscription level.
- [ ] **gate** Country or region of the company file (date format, tax model).
- [ ] **gate** Can this plan import bills from a file? If not, stop: record it and leave the
      options (another plan, an add-on, an API later) to the owner.
- [ ] **gate** The **official bill import template**, downloaded blank from their own company file,
      unchanged (CSV or XLSX). If they have imported bills before: one past import file with the
      amounts blanked.
- [ ] Import options they use: amounts tax-inclusive or tax-exclusive; tax rate or tax code names;
      how suppliers are matched (exact contact name, or created new).
- [ ] Their chart of accounts and tax codes for this client (export from the product), so the
      bookkeeper types codes the import accepts.
- [ ] Single or multi-currency company; the client's usual currency.

## 3. Test company (5 min)

- [ ] **gate** An **authorized test company** or sandbox in the same product and region exists,
      or the firm will create one. Never the live books.
- [ ] **gate** How the import is run there. Preferred: the firm's person runs it on the call while
      we watch. Alternative, only if the firm offers: a user for our operator **in the test
      company only**, created and later removed by the firm. We never receive or store the firm's
      accounting passwords; a login is typed by its owner, not by us.
- [ ] Which report of imported bills they can save as CSV (a bills or payables list), and its
      column names for supplier, reference or invoice number, currency, tax and total.

## 4. The invoices (5 min)

- [ ] **gate** Written permission: which client, which period, about 30 supplier invoices, the
      purpose (pilot and measurement), where they are processed (the firm's own pilot workspace),
      how long they are kept and the deletion date. Template: [PILOT_LAUNCH.md](../PILOT_LAUNCH.md#5-the-permissioned-invoice-benchmark).
- [ ] Anything to leave out or redact (bank details, personal data of individuals).
- [ ] **Intake:** the bookkeeper uploads the files into the workspace. No e-mail, chat, shared
      drive link, public demo or website form. Say it out loud.
- [ ] Truth sheet: will the firm confirm the correct values for the 30 invoices (supplier, number,
      date, currency, subtotal, tax, total)? Their accounting entries for the same invoices are fine.

## 5. Measuring time (3 min)

- [ ] **Manual baseline:** the bookkeeper times about 10 comparable invoices of the same client
      done the firm's usual way, from opening the invoice to the bill saved (stopwatch, per invoice),
      before using the product.
- [ ] **Assisted:** per invoice, opening it in the batch to approving it; plus the batch's hands-on
      time for upload, export, import and fixing refused rows.
- [ ] We send the blank timesheet (`file, assisted_seconds, manual_seconds, notes`).

## 6. Dates and the end (2 min)

- [ ] Workspace ready by: ______ · batch day: ______ · import and reconciliation call: ______
- [ ] Deletion date (documents, workspace and our copies): ______
- [ ] What the firm gets at the end: the scorecard (counts only), its export history, a final
      export if wanted, and a written deletion record.
- [ ] Success means: 30 bills approved, imported into the test company without re-keying, and the
      scorecard **reconciled** (no missing, extra, duplicate or different bills).
- [ ] Next step if it works: [owner states the offer, for example a paid pilot on more clients].

## After the call

- [ ] Send the permission text for signature, and the one-page guide
      ([ONBOARDING_ONE_PAGE.md](ONBOARDING_ONE_PAGE.md)) with the dates filled in.
- [ ] Map the template to a profile ([ACCOUNTING_IMPORT.md](../ACCOUNTING_IMPORT.md#2-map-the-template-to-a-profile))
      and set up the workspace ([WORKSPACE_SETUP.md](WORKSPACE_SETUP.md)).
