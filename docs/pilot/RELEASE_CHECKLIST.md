# Phase 3 release checklist

Two statuses, kept apart. **Engineering** is verified by tests and rehearsals on fictional
invoices, locally. **Customer** is verified only by a real firm's measured result; nothing here
is filled from estimates. Status words: **verified** (evidence below), **pending** (no evidence
yet), **blocked** (waits on something outside the repository).

Measured on 2026-12-09 on the `feat/phase3-release` working tree.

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
  even when the firm has clients; the guide says to pick the client.
- *Open (cosmetic, existing):* signed-out pages log two `401` responses in the browser console:
  the app asks `/v1/settings` to tell "signed out" from "offline".

## How to reproduce

```bash
python scripts/beta_rehearsal.py upgrade --results upgrade-beta1.json
python scripts/beta_rehearsal.py upgrade --release 47c90dd --results upgrade-phase2.json
python scripts/beta_rehearsal.py restart --results restart.json
python scripts/beta_rehearsal.py restore --results restore.json      # needs bash, gpg, tar
python scripts/beta_rehearsal.py load --files 200 --results load.json
python scripts/clean_install_acceptance.py --report clean-install.json
cd apps/web && npx playwright test e2e/team-roles.spec.ts
```
