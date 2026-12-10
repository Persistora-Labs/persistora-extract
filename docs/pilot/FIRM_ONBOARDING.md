# Firm onboarding: from your invitation to your first imported batch

For bookkeeping firms invited to the hosted Persistora Extract. The same guide is in the app at
**/guide/** (Bookkeeper guide), with the sample batch to download. About 30 minutes the first time.
Every invoice in the samples is fictional.

The app shows a **Getting started** checklist on **Batches** until these steps are done. The only
step that needs us is the owner's first invitation.

## 1. Set up your sign-in (the firm's owner)

Your Persistora contact sends the firm's owner a personal invitation link. Open it, check your name,
e-mail and role (**Owner**), choose a password of at least 12 characters, and you are signed in.
Next time, sign in at `<your workspace>/sign-in/` with your e-mail and password.

## 2. Invite a reviewer

Open **Team** (owners only). Enter your colleague's name and e-mail, pick a role and either every
client or only some, then **Create invitation link**. Copy the link and send it to that person
yourself (a direct message or a password-manager share): Persistora sends no e-mail, and the link
is shown once. Their status changes from *Invited* to *Signed up* once they choose a password.

| Role | Can | Approve | Export | Team |
|---|---|---|---|---|
| Owner | Everything an approver can, plus the Team page | yes | yes | yes |
| Approver | Upload, check and correct, approve, export and download, manage clients | yes | yes | no |
| Preparer | Upload, check the evidence, correct values, enter account and tax codes, decide possible duplicates | no | no | no |

Anyone can be limited to some clients: they then see nothing of the other clients, and no batch
without a client. Details: [ROLES_AND_ACCESS.md](../ROLES_AND_ACCESS.md).

## 3. Add a client

On **Clients**, add the client whose bills you process, with its accounting system (a note for your
team) and its usual currency.

## 4. Upload a batch

On **Batches**, pick the client, name the batch (`November bills`) and drop the invoices in: PDFs,
scans or photos, up to 25 MB and 100 pages each. Each file is read in the background; you can
leave the page. To try it first, download the **sample batch** from the guide (six fictional
invoices), unzip it and drop the PDFs in.

Tested batch size: see the guide's **Tested limits**. Larger months work as several batches of the
same client; duplicates are still found across them.

## 5. Check the evidence and correct

Open the batch and start at the top of the queue (*must fix* and *check* first). Click a value to
see where on the page it was read. Correct a misread value, or type one the invoice does not print
(in the sample, `08_larkspur-print_LPP-2042.pdf` prints its tax as "State levy (8%)", which is not
read: enter 55.68). The original is kept and every change is recorded under your name. Enter the
**account code** (and tax code) before approving: the generic accounting CSV leaves out a bill
without one, and adding it after approval withdraws the approval. Decide any possible duplicate
with a reason.

## 6. Approve (approvers and owners)

When the values match the document, **Approve invoice**. Changing a value later withdraws the
approval. A preparer sees *Your role cannot approve* and hands the batch to an approver.

## 7. Export (approvers and owners)

Under the batch, choose the format and **Download**. Only approved bills are in the file; every
invoice left out is listed with the reason. Each export is in **Export history** with who made
it; **Download again** gives the same file. You are warned before exporting the same bills twice.

## 8. Import into a test company and reconcile

Import the file into a **test company** first. Check that the number of bills, each total and each
currency match the export screen. No accounting product's import is verified yet: the export is
the **generic accounting CSV** ([columns](../exports/ACCOUNTING_CSV.md)), and we verify your product
with your import template during your pilot ([ACCOUNTING_IMPORT.md](ACCOUNTING_IMPORT.md)).

## If something goes wrong

| You see | What to do |
|---|---|
| "This invitation link has expired" or "is not valid" | A link works once, for 7 days. If you already chose a password, sign in. Otherwise ask your owner: on **Team** you show *Invitation expired*, and **New invitation link** makes a new one. The owner's own link comes from the Persistora contact. |
| "Your role (Preparer) cannot approve invoices" (or export, delete, manage clients) | Save your corrections and ask an approver, or ask your owner to change your role on **Team**. It applies at your next click. |
| A client or batch is missing, or "not found" | Your account is limited to some clients. Ask your owner to add the client on **Team**. |
| "Your access is limited to some clients" | Work inside a batch of one of your clients, or ask your owner for every client. |
| "Account code is required by this export and is empty" | Open the invoice, enter the account code, **Save corrections**, and approve it again. |
| "Your sign-in has ended" | Sign-ins last 12 hours. Sign in again; nothing saved is lost. Forgotten password: ask your owner for a new link. |
| A file shows **Failed** | The reason is next to it. **Retry** a temporary error; upload a readable copy of an unreadable or password-protected file. |
| "Some of these invoices were already exported" | If that earlier file was imported, do not import again: download it from **Export history**. |
| The owner has left or lost access | Ask the Persistora contact: the operator names a new owner. |

## Support and your data

- **A value was read wrong:** correct it first, so your export is right. Then send the batch name,
  the file name, the field and the right value to your support contact. Do not attach the invoice.
- **A copy of your data:** approvers and owners can download every export again and each invoice's
  approved values. For a complete copy, ask us; we send a download link on an agreed date.
- **Closing your account:** the owner asks in writing; we send a final copy if wanted, delete the
  workspace and confirm the date in writing. Backup copies expire within 30 days of that date.

Pricing: contact us. Pilots are agreed with each firm before they start.
