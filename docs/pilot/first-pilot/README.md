# The first supervised customer pilot

**Goal:** one bookkeeper reviews and approves 30 supplier invoices, imports the bills into a test
company, and reconciles the results without re-keying. This is the Phase 1 customer gate
([ROADMAP.md](../../../ROADMAP.md#production-readiness-phase-gates)).

**Status (2026-12-09): rehearsed on fictional invoices; no firm invited; no real import verified.**

| Document | For |
|---|---|
| [OUTREACH_EMAIL.md](OUTREACH_EMAIL.md) | Draft first e-mail to a firm, for the owner's review |
| [KICKOFF_CHECKLIST.md](KICKOFF_CHECKLIST.md) | The 30-minute kickoff call: product, region, plan, template, test company, permission, timing |
| [WORKSPACE_SETUP.md](WORKSPACE_SETUP.md) | Dedicated workspace: staff access, document intake, retention and deletion, support owner |
| [ONBOARDING_ONE_PAGE.md](ONBOARDING_ONE_PAGE.md) | The firm's bookkeeper: the whole pilot on one page |
| [SCORECARD.md](SCORECARD.md) | The 30-invoice scorecard: what it counts, the commands, results |

## The candidate

| | |
|---|---|
| Version | **v0.1.0-rc.1** (Python package `0.1.0rc1`); notes [docs/releases/v0.1.0-rc.1.md](../../releases/v0.1.0-rc.1.md) |
| Deployable artifact | The tag `v0.1.0-rc.1`: the Release workflow builds the wheel and sdist from it, and the Lightsail server builds its Docker image from it with `update.sh v0.1.0-rc.1` ([OPERATOR_CHECKLIST.md](../OPERATOR_CHECKLIST.md)). Tagged on `main` (4177a30) on 2026-12-10; the Release workflow's draft (wheel, sdist, notes) is for the owner to check before publishing |
| On `main` | Phases 1–3 (#24, #25, #26) and the release candidate (#28). PR #27 had been merged into `feat/phase3-release` after #26 was already squash-merged, so `main` missed the candidate (still `0.1.0b1`) until #28 re-landed it unchanged |
| Hosted server (read-only check, 2026-12-09) | `extract.persistoralab.com` answers `/health` → `0.1.0b1`; `/sign-in/`, `/guide/`, `/invite/`, `/v1/public-info` → 404 |
| Public website (read-only check) | GitHub Pages now publishes Phase 3 from `main`: `/guide/` 200, but its **Open your workspace** links go to the hosted `/sign-in/`, which answers 404 until the hosted server is upgraded; the hosted home page has no pilot section yet |

Blockers before a firm can be invited, all outside this repository's code:

1. ~~Merge the release candidate into `main` and tag `v0.1.0-rc.1`~~: done 2026-12-10 (#28, tag on
   4177a30). Left: check the Release workflow's draft before publishing it. *Owner.*
2. A dedicated pilot server for the firm, on the tag ([WORKSPACE_SETUP.md](WORKSPACE_SETUP.md)),
   and the shared hosted server upgraded so the website's links work
   ([OPERATOR_CHECKLIST.md](../OPERATOR_CHECKLIST.md)). Costs money and touches DNS: *owner's approval.*
3. Support owner, contact and commitments confirmed ([WORKSPACE_SETUP.md §5](WORKSPACE_SETUP.md#5-who-owns-pilot-support)). *Owner.*
4. A restore drill on the pilot server (HOSTED_BETA.md §5). *Operator.*

## The pilot, step by step

1. **Outreach** (owner): send the e-mail. Its four questions are the inputs below.
2. **Kickoff** (owner and firm): the checklist; get the template, the test company plan, written
   permission for 30 invoices, the timing method and the dates.
3. **Mapping** (operator): the template becomes a profile file
   ([ACCOUNTING_IMPORT.md §2](../ACCOUNTING_IMPORT.md#2-map-the-template-to-a-profile)); check it with
   `pilot_rehearsal.py`-style fictional rows before the firm's batch.
4. **Workspace** (operator): the checklist; the owner and the bookkeeper sign in.
5. **Baseline** (firm): about 10 comparable invoices timed the usual way.
6. **Batch** (firm's bookkeeper): upload, check, correct, code, approve, export, timed per invoice.
7. **Reconcile the file** (operator): `benchmarks.reconcile` against the firm's confirmed values.
8. **Import** (firm, in the test company, watched): import the file, re-key nothing, save the
   product's report of the imported bills.
9. **Scorecard** (operator): `benchmarks.scorecard`; review it with the firm; share only the
   aggregate they approve. Five bills checked by hand against their documents.
10. **Record** (operator): if the scorecard says *reconciled*, write the private verification
    record and add `verified_import` to that firm's profile
    ([ACCOUNTING_IMPORT.md §5](../ACCOUNTING_IMPORT.md#5-record-the-verification)). Then the
    deletion steps on the agreed date.

## The inputs still needed (all from the first firm)

| # | Input | Used in step |
|---|---|---|
| 1 | Accounting product and plan or edition, and the country or region of the company file | 2, 3 |
| 2 | The official bill import template, downloaded blank from the firm's company file | 3 |
| 3 | Import options: tax-inclusive or exclusive amounts, tax code names, supplier matching; the client's chart of accounts and tax codes | 3, 6 |
| 4 | An authorized test company in that product, and the person who runs the import there | 8 |
| 5 | Written permission for about 30 supplier invoices of one client, with the deletion date | 4, 6 |
| 6 | The firm's confirmed values for those invoices (truth sheet) | 7 |
| 7 | Manual baseline timings for about 10 comparable invoices | 5, 9 |
| 8 | The product's report of the imported bills, as CSV, with its column names | 9 |

## Rehearsal 2026-12-09

The firm and its accounting sandbox are pending, so the workflow was run on fictional invoices,
locally, with every outside input replaced by a labelled stand-in:
`python scripts/pilot_rehearsal.py --out <folder outside the repository>`.

| | |
|---|---|
| Release under test | this branch: v0.1.0-rc.1 plus the fix below; SQLite, process isolation, Windows 11 laptop, no OCR engine |
| Batch | 30 fictional supplier invoices of one client (the 20 acceptance invoices with their known traps, plus 10 more in the same layouts), and a re-sent copy of one of them under another file name: 31 files |
| Bookkeeper | one owner account, signed in with a staff session (not an API key) |
| Firm template | **stand-in**: a made-up 12-column bill template (DD/MM/YYYY, net, tax, gross, account, tax code, currency), loaded with `PERSISTORA_EXPORT_PROFILES_FILE`; not any product's |
| Accounting import | **stand-in**: a small ledger that reads the file as a bill import would (header, required cells, dates, net + tax = gross, one bill per supplier and number) and writes its own bills report with other column names and formatted amounts. Not an accounting product |
| Hands-on time | **not measured**: the review was scripted. Needs a person and the firm's baseline |

Results (every check passed):

| Check | Result |
|---|---|
| Files read | 31 of 31, none failed, 36–41 s from the first upload to all read over two runs (scripted upload, 2 worker threads) |
| Review queue after reading | 5 *check*, 26 *ready* |
| Corrections before approval | 3 invoices, 3 fields (tax: the "State levy" wording and the two two-tax invoices); the client's currency entered on 16 invoices that print none |
| Duplicate | the re-sent copy flagged as a likely duplicate of its original, decided as a duplicate, left out of the export with that reason |
| Approved / exported | 30 / 30, with account and tax codes; the export recorded under the owner's name; a second export of the same 30 is warned about first |
| Export against the truth sheet | `benchmarks.reconcile` passed: header, every row once, every value, totals |
| Stand-in import | 30 of 30 rows accepted, none refused |
| Scorecard | **reconciled**: 30 matched on supplier and number; 0 missing, extra or duplicate; 0 supplier, invoice number, currency, total or tax mismatches; totals equal (1 currency) |
| Scorecard self-check | a planted wrong total, a dropped bill and a doubled bill in the report are each caught |

### Found and fixed

- **The release candidate was not on `main`** (above): re-landed unchanged as this branch's first
  commit.
- **New batch defaulted to "No client" for a firm with one client.** The RC acceptance noted it as
  minor; in a pilot it costs the client's currency shortcut (16 of these 30 invoices print no
  currency) and the client's duplicate checks across months, and the batch is easy to create
  before noticing. The form now preselects the client when the firm has exactly one; with several
  it still guesses nothing. Covered in `e2e/team-roles.spec.ts`.

No other workflow issue reproduced. Not covered by this rehearsal: a real accounting product's
import, real or scanned invoices, the hosted server, people's hands-on time.

## Decision (2026-12-09)

| Question | Answer |
|---|---|
| Ready to invite the first firm? | **Not yet.** The product side of the workflow passes on fictional invoices, and the pilot kit is ready for review. The release candidate is now on `main` and tagged; the firm cannot be invited until a dedicated pilot server runs it (blockers 2–4); today a firm following the website reaches a 404 sign-in page |
| Real import verified? | **No.** No firm, template, test company or import exists yet; the rehearsal's import is a stand-in |
| Do the results support offering a paid pilot? | **Not yet.** Nothing measured comes from a customer: no import, no real-invoice accuracy, no time saved. A first supervised pilot (owner's choice of free or paid) is what produces that evidence; a paid offer should follow a reconciled first batch with the time comparison |

**Next action for the owner:** approve the dedicated pilot server for the first firm, on the tag
`v0.1.0-rc.1` (merged and tagged 2026-12-10). Exact inputs needed: approval of about USD 24 a month and a DNS name `<firm>.pilot.persistoralab.com`, the support
contact address, and the name of the first firm to receive the outreach e-mail.
