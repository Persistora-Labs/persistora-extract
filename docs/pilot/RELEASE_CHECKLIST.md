# Release checklist: v0.1.0-rc.1 (Phases 1–3)

Two statuses, kept apart. **Engineering** is verified by tests and rehearsals on fictional
invoices, locally. **Customer** is verified only by a real firm's measured result; nothing here
is filled from estimates. Status words: **verified** (evidence below), **pending** (no evidence
yet), **blocked** (waits on something outside the repository).

Measured on 2026-12-09 on the `feat/phase3-release` working tree, then again on the release
candidate's own wheel (§ Release candidate rehearsal). The operator's deploy steps are in
[OPERATOR_CHECKLIST.md](OPERATOR_CHECKLIST.md); the draft release notes in
[docs/releases/v0.1.0-rc.1.md](../releases/v0.1.0-rc.1.md).

## Engineering

| Item | Status | Evidence |
|---|---|---|
| Onboarding: invitation → staff setup → upload → evidence → correction → approval → export → re-download, using the guide | verified (local) | `apps/web/e2e/team-roles.spec.ts` in clean browsers (new firm per run); manual run in a clean browser (§ Release acceptance) |
| Expired invitation and missing-permission recovery | verified (local) | Same spec: an expired link is recovered by the owner's **New invitation link**; preparer sees no approve/export controls and the API answers `403 permission_denied` |
| Roles and client-level access enforced server-side (files, previews, batches, reviews, approvals, exports, downloads) | verified (local) | `tests/integration/test_roles_and_access.py` (18 tests: two firms, two clients in one firm, owner/approver/preparer, limited and every-client accounts, API keys) |
| API-key integrations unchanged | verified (local) | Same tests; API keys keep every client, cannot manage staff |
| Upgrade from the current supported release (v0.1.0-beta.1) | verified (local) | `beta_rehearsal.py upgrade` |
| Upgrade from the Phase 2 build (47c90dd) with staff and export history | verified (local) | `beta_rehearsal.py upgrade --release 47c90dd` |
| Worker restart during a batch, recovery time measured | verified (local) | `beta_rehearsal.py restart` |
| Backup restore from the encrypted off-host copy, recovery time measured | verified (local) | `beta_rehearsal.py restore` |
| Load test at 2× the largest pilot batch, initial limit set | verified (local) | `beta_rehearsal.py load --files 200` |
| Release artifact: the candidate wheel installs clean, upgrades v0.1.0-beta.1 data, and rolls back by restoring the pre-deploy backup | verified (local) | `scripts/release_rehearsal.py` and `clean_install_acceptance.py --wheel` on the same wheel (§ Release candidate rehearsal) |
| Customer's first batch on the candidate, guide only, with a failed-file retry and export history across refresh and restart | verified (local) | § Release candidate rehearsal |
| Clean install from the wheel | verified (local) | `scripts/clean_install_acceptance.py` (§ Clean install; pip fallback added for machines without uv) |
| PostgreSQL | pending | CI only; every run here used SQLite |
| Hosted server on this release | **blocked** | https://extract.persistoralab.com still runs 0.1.0b1 (`/sign-in/`, `/invite/`, `/v1/public-info` answer 404). Needs a release tag and `update.sh` by the owner (migrations 0006 and 0007), then `staff set-role <email> owner` |
| Restore drill on Lightsail | pending | Only rehearsed locally (HOSTED_BETA.md §5) |
| Support contact and commitments | pending | `PERSISTORA_SUPPORT_CONTACT` unset; the guide's response and data-copy wording and the 30-day backup expiry need the owner's confirmation ([SUPPORT_AND_DATA.md](SUPPORT_AND_DATA.md)) |

## Customer

| Item | Status | Evidence needed |
|---|---|---|
| A new firm completes its first reconciled import using only the docs | **pending** | The firm's import into a test company reconciles (bill count, totals, currencies), with the operator interventions logged. No firm invited yet |
| An accounting product's import verified | **pending** | A firm's import template and a checked test-company import ([ACCOUNTING_IMPORT.md](ACCOUNTING_IMPORT.md)). The guide says "None verified yet" |
| Two paid pilot firms renew | **pending** | Signed renewals. No paid pilot yet; pricing is "Contact us" |

## Launch decision (2026-12-09)

**Engineering readiness: GO** for tagging `v0.1.0-rc.1` and deploying it to the hosted pilot
server, under the conditions below. Evidence: CI green on every job for the Phase 3 commit (PR
#26); `pytest -m "not ocr"` 648 passed (slow tests included); app browser tests 34 passed, 2 skipped; website browser tests 20 passed, 2 skipped (desktop and mobile); ruff and `tsc` clean; the candidate wheel's clean install, upgrade from
v0.1.0-beta.1 and timed rollback (§ Release candidate rehearsal); restart, encrypted-backup
restore and 200-file load rehearsals (§ Measurements); the first customer batch in a clean
browser from the guide alone. Conditions: the Release workflow passes on the tag; the operator
follows [OPERATOR_CHECKLIST.md](OPERATOR_CHECKLIST.md), including the one-time `update.sh`
install and `staff set-role`, and its smoke checks pass; a restore drill on the Lightsail server
follows within the first week.

**Customer launch readiness: NO-GO.** Nothing here comes from a customer:

| Gate | Status |
|---|---|
| Verified accounting import | **pending**: no firm template, test company or reconciled import |
| Pilot results (a firm's first batch, its review time, accuracy on its invoices) | **pending**: no firm invited |
| Two paid pilot firms renew | **pending**: no paid pilot |

## Remaining blockers

| Blocker | Owner | Action to close it |
|---|---|---|
| Phase 3 not on `main` | Repository owner | Review and squash-merge PR #26, then the release-candidate branch's PR |
| No release tag or artifact | Repository owner | Tag `v0.1.0-rc.1` on `main` right after merging the release-candidate PR (GitHub Pages then shows `git clone --branch v0.1.0-rc.1`, which fails until the tag exists); check the Release workflow's draft (wheel, sdist, notes) before publishing it |
| Hosted server on 0.1.0b1 (sign-in, invitations, guide all 404) | Operator | [OPERATOR_CHECKLIST.md](OPERATOR_CHECKLIST.md): install the new `update.sh`, `update.sh v0.1.0-rc.1`, `staff set-role`, smoke checks |
| Docker image not built outside CI; no Lightsail restore drill | Operator | The deploy above builds the image on the server; then `restore.sh <latest backup>` into a test instance (HOSTED_BETA.md §5) and record the time |
| GitHub Pages: `/guide/` 404, Open your workspace → hosted `/sign-in/` 404 | Repository owner / operator | Fixed by the merge (Pages publishes `main`) and the hosted deploy; re-check both links |
| Support contact and commitments unconfirmed | Owner | Set `PERSISTORA_SUPPORT_CONTACT`; confirm the response and data-copy wording and the 30-day backup expiry ([SUPPORT_AND_DATA.md](SUPPORT_AND_DATA.md)) |
| Tested limits measured on a laptop, digital PDFs only | Operator | `beta_rehearsal.py load --files 200` on the hosted plan, plus scanned invoices once Tesseract is in the image; update `TESTED_LIMITS` |
| PostgreSQL tested only in CI | Engineering | Only if a firm needs PostgreSQL; pilots run SQLite |
| No verified accounting import | Owner with a pilot firm | Get the firm's blank bill-import template and a test company; map, import and reconcile the CSV ([ACCOUNTING_IMPORT.md](ACCOUNTING_IMPORT.md)) |
| No pilot firm or results | Owner | Invite the first firm; log its first batch, interventions and review time ([FIRM_ONBOARDING.md](FIRM_ONBOARDING.md)) |
| No renewals | Owner | Two paid pilot firms renew |

## Measurements

Test machine: Windows 11, Intel Core i7-8550U (4 cores, 8 threads), 16 GB RAM, Python 3.12,
SQLite, process isolation, no OCR engine installed (Tesseract absent: digital PDFs only). The
hosted plan is Lightsail `medium_3_0` (2 vCPU, 4 GB); these numbers are not measured there.

### Upgrade

| From | Checks (all passed) |
|---|---|
| v0.1.0-beta.1 (4 invoices, 1 approval by typed name, a CSV export) | migrated to 0007; documents, approvals, review events and batches unchanged; `opscheck verify` passes; the old approval reads as a typed name; the old export is byte for byte the same; staff sign-in and export history work on the upgraded data |
| 47c90dd, Phase 2 (plus a staff account, its approval and export) | as above, and: the account signs in with its password; it is an **approver for every client**; its export re-downloads byte for byte and the record has `client_id`; its approval stays attributed to it; nobody is owner until `staff set-role … owner`, after which the team list opens; history continues (4 records) |

### Restart during a batch

8 files, 1 worker thread, server killed (no clean shutdown) with 7 files queued or running.

| Measure | Before this release | Now |
|---|---|---|
| Server ready after restart | 3.6 s | 3.4 s |
| Whole batch done after restart | 455 s | **125 s** |
| Jobs lost or failed | 0 (the interrupted one retried: attempts 2) | 0 (same) |

The interrupted job waited for the stale-job cutoff (1.5 job timeouts = 450 s). Running jobs
heartbeat every second, so the cutoff is now 2 minutes in process isolation; thread mode keeps
the old window ([worker.py](../../src/persistora_extract/worker.py), `STALE_AFTER_SECONDS`).

### Backup restore

Live instance: owner and a preparer limited to one client, 4 invoices, 3 approvals, 1 export;
stopped, archived, encrypted with `offsite.sh` to a stand-in off-host directory, the local archive
deleted, then decrypted with the private key, checksum-checked, extracted and started fresh.

| Measure | Result |
|---|---|
| Off-host copy → restored instance ready | **3.7 s** (a small data set; scales with the archive) |
| Counts (documents, approvals, review events, batches, staff, exports, export files) | equal to the backup's inventory |
| Roles and client access | survived (the preparer still sees only its client) |
| Approvals | attributed to the signed-in account |
| Export history and file | who, when, which invoices; downloads byte for byte |
| Repeat-export warning | still answers `409 already_exported` to another caller |

### Load: the initial tested limit

No pilot batch has been measured. Pilot firms are asked for batches of 30 to 100 invoices
([INTERVIEW_SCRIPT.md](INTERVIEW_SCRIPT.md)); 2× the largest is **200 files** in one batch.

| | |
|---|---|
| File mix | 200 one-page digital PDFs (476 KB): 4 layouts (classic, band, client-first, two taxes) × 10 fictional suppliers, generated by `generate_acceptance_invoices.py`'s layouts; 4 cut-off PDFs planted (every 50th) |
| Worker | 2 threads (default), process isolation |
| Upload, all 200 files | 3.1 s (per file p50 0.02 s, p95 0.03 s, max 0.08 s) |
| Processing per file | p50 2.65 s, p95 3.29 s, max 4.13 s |
| Upload → result (queue wait included) | p50 127 s, p95 254 s, max 270 s |
| First upload → every file done | **273 s** (43.9 files per minute) |
| Batch page while processing | p50 0.22 s, p95 0.51 s, max 0.88 s |
| Peak server memory (process and job children) | 326 MB |
| Failures | 4: exactly the 4 cut-off PDFs; none of the 196 good files |
| Approve all 196 (API, one by one) | 17.1 s (p95 0.14 s each) |
| One export of all 196 | 0.34 s; 196 rows, header plus one line per bill |
| After the load | `/ready` healthy |

**Initial tested limit: 200 invoices per batch** (digital PDFs), shown on the guide
(`TESTED_LIMITS` in `apps/web/lib/site.ts`). Not measured: scanned or photographed invoices
(OCR is slower), multi-page invoices, the hosted 2-vCPU server, PostgreSQL, and several firms
uploading at once. Re-run on the hosted server before quoting the limit to a firm:
`python scripts/beta_rehearsal.py load --files 200 --results load.json`.

## Clean install

`python scripts/clean_install_acceptance.py --python <system Python 3.12>` on the test machine
(no uv, so the new pip path): the web UI bundled, the wheel built (`persistora_extract-0.1.0b1`,
987 KB) and installed with its dependencies from the index into a new virtual environment, the
console script and package imported from that environment only, then
`apps/web/acceptance/batch.acceptance.spec.ts` against it with an empty data directory:
**passed** (20 invoices and a bad file, reviewed across a server restart, exported once each).
Build 15.5 s, install 143.6 s, acceptance 70.3 s, 231 s in all. The Docker image is still built
and tested only in CI.

## Release acceptance (clean browser, customer docs only)

Run on 2026-12-09 in the app's built-in browser (Chromium), against a fresh local server with
sign-in on, an empty data directory, `PERSISTORA_SUPPORT_CONTACT` and `PERSISTORA_PUBLIC_URL`
set, following only `/guide/`. Fictional firm *firm-delta*, client *Juniper Street Bakery*, the
guide's sample batch. The owner and the approver used separate browser storage (two origins of
the same server).

| Step (guide) | Result |
|---|---|
| Read the guide signed out | Steps, roles, "None verified yet", limits, support contact (`support@example.test`), "Contact us" pricing |
| 1. Owner's invitation | **Operator step** (by design): `staff invite --role owner`. The link shows name, e-mail and *Owner*; password set; lands on Batches with the checklist (1 of 6 done) |
| 2. Invite a reviewer | Team page: approver for every client; the link is shown once with how to send it |
| 3. Add a client | Done; the checklist ticks it |
| 4. Upload | Sample zip unzipped (the customer's step), 6 PDFs added to the client's batch; all read in about 20 s. The built-in browser cannot drive a native file picker, so the files were handed to the page's file input by script (the Playwright spec uses a real file input) |
| 5. Evidence and correction | Evidence boxes per value; LPP-2042 flagged "tax not found" and "subtotal + tax ≠ total"; 55.68 entered and saved; the rule passes |
| Approver signs up | Own link, *Approver*; sees the batch, no Team link; name and role in the header |
| 6. Approve | LPP-2042 and HPS-2048 approved under "Ari Approver"; the other four left unapproved |
| 7. Export (generic accounting CSV) | First attempt: **0 exportable**, "Account code is required by this export and is empty" on both. Account codes entered, which withdrew the approvals ("Changed after approval"), approved again; then 2 exportable, 4 left out (not approved) |
| Export contents | Exactly the two approved bills: HPS-2048 1,109.80 + 91.56 = 1,201.36 USD; LPP-2042 696.00 + 55.68 = 751.68 USD (the correction); account codes 5200 and 6100. No unapproved invoice |
| Re-download | **Download again** and two further downloads: byte for byte the same; still one export record (Ari, verified, client set), download count rising |
| Owner's checklist afterwards | All six steps done; the checklist hides itself |

Interventions and findings, fixed or documented:

- *Operator:* the owner's first invitation only (documented in the guide, FIRM_ONBOARDING.md and
  HOSTED_BETA.md §2). No other step needed the operator.
- *Fixed (docs):* the guide did not say that the generic accounting CSV needs an account code
  **before** approval; a first-time user approves, exports nothing and has to approve again. The
  guide's step 5, its "If something goes wrong" list and FIRM_ONBOARDING.md now say so.
- *Fixed:* the guide read "sign in at this site/sign-in/" on the hosted app; it links to Sign in.
- *Fixed:* the checklist's help link pointed at GitHub; it opens the in-app guide.
- *Open (minor):* for an account with every client, the new-batch form defaults to "No client"
  even when the firm has clients; the guide says to pick the client. *Fixed after the RC for a
  firm with one client (the pilot's case): docs/pilot/first-pilot/README.md.*
- *Open (cosmetic, existing):* signed-out pages log two `401` responses in the browser console:
  the app asks `/v1/settings` to tell "signed out" from "offline".

## Release candidate rehearsal (v0.1.0-rc.1)

Run on 2026-12-09, on the test machine above.

### Baseline

| | |
|---|---|
| Supported release | `v0.1.0-beta.1` (tag on e21ddf1). Its GitHub release is still a **draft**, so its wheel was never public; the hosted server runs it (`/health` → `0.1.0b1`) |
| Phase 1 | a8d90b6, merged (#24) |
| Phase 2 | 47c90dd, merged (#25); `origin/main` |
| Phase 3 | 9ed798e + 7ce22fe (CI fix: the slow opscheck test expected revision 0006; Typer's coloured usage text; the PostgreSQL worker test reset its database). PR #26: every CI job passes (tests on Linux 3.11–3.13, macOS, Windows; PostgreSQL; web; clean-install acceptance; Docker; website; CodeQL) |
| Candidate | branch `release/v0.1.0-rc.1` on 7ce22fe: versions `0.1.0rc1` / `v0.1.0-rc.1`, these docs, the release rehearsal script, `clean_install_acceptance.py --wheel` |
| Live sites (read-only) | Hosted: `/`, `/health`, `/ready` 200; `/sign-in/`, `/guide/`, `/invite/`, `/v1/public-info` 404 (Phases 1–3 not deployed). GitHub Pages: home and quickstart 200, all 38 links and assets on them answer 200 except the hosted `/sign-in/` (404 until the hosted upgrade); `/guide/` 404 (published from `main`, which does not have Phase 3 yet) |

### The artifact

The wheel built the way `release.yml` builds it (web UI built and bundled, then the wheel from
the source tree; `pip wheel` here, `uv build` in the workflow), from the candidate branch:
`persistora_extract-0.1.0rc1-py3-none-any.whl`, sha256
`12598476ddd0a59b8d79c9379a518cb098bd995a856eedea120667244bb45894` (987,333 bytes).
An earlier build before the last text fix (`f7eb6421…`) passed the same two rehearsals. The Docker image the Lightsail
deploy builds was not built here (no Docker on this machine); CI builds and smoke-tests it on
every push (`docker` job: read-only root filesystem, no capabilities, non-root).

### Clean install of that wheel

`python scripts/clean_install_acceptance.py --wheel <wheel> --python <system Python 3.12>`: new
virtual environment, dependencies from the index, the acceptance spec against an empty data
directory: **passed**. Install 132.2 s, acceptance 106.5 s, 240.9 s in all.

### Upgrade from v0.1.0-beta.1 and rollback

`python scripts/release_rehearsal.py --wheel <wheel> --python <system Python 3.12>`: each
version from its own installed wheel in its own virtual environment (the release's wheel built
from its tag, sha256 `03081e45…`). All checks passed:

| Step | Result |
|---|---|
| Release's data | a client, a batch of 5 invoices, 3 approved by typed name, a CSV exported (API key) |
| Pre-deploy backup | data directory archived while stopped, as `update.sh` does |
| Upgrade | schema 0005 → 0007, ready in 4.2 s; documents 5, approvals 3, review events 3, batches 1, clients 1: unchanged; the old CSV byte for byte the same; old approvals read as typed names; the owner named by `staff invite --role owner` signs up, invites a reviewer, approves (verified) and exports; history has both exports |
| Rollback | the candidate stopped, the backup restored, the release started: **3.6 s** from the stop to `/ready`; schema back at 0005; the release's CSV byte for byte; counts equal the pre-deploy inventory; the approval made after the upgrade is gone (expected: the runbook says work after the backup is lost) |
| Release on the migrated database, no restore | the release **refuses to start** (exit 1), so a forgotten restore fails loudly instead of serving a database it does not understand |
| Roll forward again | the candidate migrates the restored data again and serves the same CSV |
| Manual steps | none beyond the commands; on a server, `update.sh` prints the restore command (exit 2) |

### The customer's first batch (clean browser, guide only)

A fresh local server with sign-in on (empty data directory), fictional firm *firm-echo*, client
*Harbor Lane Dental*, two browser origins with empty storage (owner and reviewer).

| Step | Result |
|---|---|
| Home page → workspace | Home → **Open your workspace** → sign-in page explaining invitations; the owner's link (operator's CLI step) → password → Batches with the 6-step checklist; header shows `API v0.1.0rc1` |
| Invite a reviewer | Team page: *Ravi Reviewer*, approver, every client; link shown once. Accepted in the second origin; no Team link for him |
| Upload | The guide's sample zip unzipped, 6 PDFs plus a deliberately cut-off PDF added to the client's batch: 6 read, the cut-off one **failed** ("The PDF is malformed and could not be opened") |
| Failed-file retry | **Retry**: processed again, failed again with the same reason, "retried 1×"; no other file touched; the export lists it as "failed to process" |
| Correct from evidence | LPP-2042: the source shows "State levy (8%) 55.68"; tax entered, "subtotal + tax = total" passes; approved by the owner |
| Approve | The reviewer approved LPP-2041, HPS-2048 and KE-2055; BWC-2062 and AEC-2083 left unapproved |
| Export (generic accounting CSV) | First 0 exportable: account codes empty, and KE-2055 has no currency. Following the guide's *If something goes wrong* entry: codes entered, the client's default currency (USD) accepted for KE-2055, approvals withdrawn by the change and given again. Then 4 exportable, 3 left out (2 not approved, 1 failed) |
| CSV contents | Exactly the 4 approved bills, all USD, each equal to the sample's answer key (`tests/fixtures/acceptance/truth.json`): LPP-2041 470.80 + 38.84 = 509.64 (6100); HPS-2048 1,109.80 + 91.56 = 1,201.36 (5200); KE-2055 987.20 + 197.44 = 1,184.64 (6400); LPP-2042 696.00 + 55.68 = 751.68 (6100); 3,647.32 in all. Each row carries the latest approval |
| Re-download | byte for byte the same; sha256 equals the export record's |
| Refresh and restart | after a page refresh, and after stopping and starting the server: still 1 export record, same sha256, download count rising, the reviewer still signed in; the owner sees the same history |

Found and fixed: the workspace home's *Approve* step now says to enter the account code first
(the guide already did; the home page did not, and a first-time user approves, exports nothing
and approves again). Fixed in the docs: the Lightsail README and `update.sh` named a
`v0.1.0-beta.2` tag that does not exist for the one-time `update.sh` install.

**Accounting import: pending.** The CSV above is validated only against fictional truth. A
verified import needs (1) a pilot firm's blank bill-import template for its accounting product,
(2) a test company or sandbox of that product, with access for the operator, and (3) the import
of this CSV mapped to the template, reconciled bill by bill (count, totals per currency, account
codes) as [ACCOUNTING_IMPORT.md](ACCOUNTING_IMPORT.md) describes. None of the three exists yet.

## How to reproduce

```bash
python scripts/beta_rehearsal.py upgrade --results upgrade-beta1.json
python scripts/beta_rehearsal.py upgrade --release 47c90dd --results upgrade-phase2.json
python scripts/beta_rehearsal.py restart --results restart.json
python scripts/beta_rehearsal.py restore --results restore.json      # needs bash, gpg, tar
python scripts/beta_rehearsal.py load --files 200 --results load.json
python scripts/clean_install_acceptance.py --report clean-install.json
python scripts/clean_install_acceptance.py --wheel dist/persistora_extract-0.1.0rc1-py3-none-any.whl
python scripts/release_rehearsal.py --wheel dist/persistora_extract-0.1.0rc1-py3-none-any.whl --results release.json
cd apps/web && npx playwright test e2e/team-roles.spec.ts
```
