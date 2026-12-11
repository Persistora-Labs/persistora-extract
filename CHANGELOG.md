# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/) (Python packages use the PEP 440 spelling, e.g.
`0.1.0a1` for `v0.1.0-alpha.1`).

## [Unreleased]

### Fixed

- **Stale pages after an upgrade.** The bundled web UI was sent without `Cache-Control`, so a
  browser that had seen the previous version could keep showing its pages for hours (the
  hosted home page stayed the 0.1.0b1 one after the rc.2 upgrade). Pages and other unhashed
  files are now sent with `no-cache` (revalidated with their ETag on every visit), and the
  content-hashed files under `_next/static/` are cached for a year (`immutable`).
- **`/#request-pilot` on a hosted server now scrolls to the pilot section.** The website's
  **Request a pilot** button landed at the top of the hosted home page, because that page appears
  only after the visitor's access check, after the browser has looked for the anchor.

## [0.1.0-rc.2] - 2026-12-10

Second release candidate: rc.1 plus the first-pilot kit, a batch fix, and documentation and
website corrections checked against the code. No database migration. Release notes:
[docs/releases/v0.1.0-rc.2.md](docs/releases/v0.1.0-rc.2.md).

### Added

- **First supervised pilot kit** (docs/pilot/first-pilot/): a draft outreach e-mail, a one-page
  onboarding guide for the firm's bookkeeper, a kickoff-call checklist (accounting product,
  region, plan, official bill-import template, authorized test company), a dedicated-workspace
  checklist (staff access, document intake, retention and deletion, support owner), the
  30-invoice scorecard and the go/no-go decision.
- `python -m benchmarks.scorecard`: compares a batch's approved export with the accounting
  product's report of the imported bills: bill counts; supplier, invoice number, currency, total
  and tax mismatches; missing, extra and duplicate bills; totals per currency; corrections; and
  manual against assisted hands-on time. The shareable output has counts only; per-bill details go
  to a separate private file.
- `scripts/pilot_rehearsal.py`: the first pilot batch end to end on 30 fictional invoices with a
  stand-in firm template and a stand-in import, scored with the scorecard.

### Fixed

- New batch: a firm with a single client gets that client preselected instead of "No client",
  which lost the client's currency and its duplicate checks. With several clients nothing is
  guessed.
- Website: the Team and Invitation pages no longer claim to be missing from the pinned release
  (both shipped in v0.1.0-rc.1); the site's browser test now checks them too.
- Website: the receipt benchmark shows the latest measured figures (56.3% over all scored fields,
  71.4% on the total; run of 2026-12-06), as the README already did, instead of an earlier run.
- Website samples: regenerated with the current pipeline. They named engine `0.1.0a1` and
  lacked the review reasons the engine now returns; the extracted values are unchanged.
  `scripts/build_site_sample.py --check` (run in CI) now also fails when the engine version of a
  committed sample differs from the package version.
- SDK: an error answer whose body is not this API's error object (a proxy's page, a JSON array
  or string, or a non-object `"error"`) raised `AttributeError`; it now raises
  `PersistoraAPIError` with code `http_error`, the status and the request id.
- Docker build context: `.dockerignore` now leaves out `deploy/` (a hosted deployment's
  Terraform state and variables, which hold secrets), the website export `apps/web/out-site` and
  a locally bundled UI in `src/persistora_extract/web`. None of them was copied into the image,
  but `docker compose up --build` sent them to the Docker daemon.

### Changed

- README: the latest release and roadmap (rc.1 shipped staff sign-in, roles, client access,
  export history and backup scripts, which the roadmap still listed as future work); GitHub
  releases are drafts, so no wheel is public yet; a pip-only install path without uv (checked
  in a clean virtual environment); runnable paths in the CLI and curl examples; the limitation
  "no user accounts or roles" replaced by what is attributed and when; documentation links to
  roles and access and the hosted deployment.
- Docs: `serve --workers` in CONFIGURATION.md, the full `/ready` answer in TROUBLESHOOTING.md,
  the rc.1 release notes say the tag exists, and the CORD report points at the latest run.
- Package classifier "Development Status :: 4 - Beta" (was Alpha).
- Makefile: `.PHONY` no longer names a `dev` target that does not exist; a comment in the
  acceptance Playwright config names the variable the script really sets (`PERSISTORA_PYTHON`).
- Versions 0.1.0rc2 / v0.1.0-rc.2 in the package, SDK, web app, lockfiles, Terraform default
  and deploy instructions.

## [0.1.0-rc.1] - 2026-12-10

First release candidate: Phases 1–3 for supervised pilots on a hosted deployment per firm. Draft
release notes: [docs/releases/v0.1.0-rc.1.md](docs/releases/v0.1.0-rc.1.md); operator steps:
[docs/pilot/OPERATOR_CHECKLIST.md](docs/pilot/OPERATOR_CHECKLIST.md).

### Added

- **Release rehearsal with the real artifacts.** `scripts/release_rehearsal.py` installs the
  supported release's wheel and the candidate wheel in separate virtual environments, upgrades a
  firm's data (users, invoices, approvals, exports), rolls back by restoring the pre-deploy
  backup (timed), shows that the release refuses to start on a migrated database, and rolls
  forward again. `clean_install_acceptance.py --wheel` tests a given wheel, such as the release
  workflow's artifact, instead of building one.
- **Phase 3: staff roles, client-level access, onboarding and release drills.**
  - Roles **owner**, **approver** and **preparer**, and access to every client or only some,
    enforced by the server on files, previews, batches, reviews, approvals, exports and export
    downloads (another client's data answers `404`; a missing permission
    `403 permission_denied` saying whom to ask; work outside any client
    `403 client_access_required`). API keys keep full access, except the team. See
    docs/ROLES_AND_ACCESS.md.
  - Owners manage the firm from a new **Team** page: invite with a role and clients (a one-time
    link), change role or clients (applies at the next request), new link for an expired
    invitation, disable; the last active owner is protected (`409 last_owner`). New
    `GET|POST /v1/staff`, `PATCH /v1/staff/{id}`, `POST /v1/staff/{id}/invitation`.
    `GET /v1/auth/me` adds `role`, `permissions`, `all_clients` and `clients`.
  - A **Getting started** checklist on Batches (`GET /v1/onboarding`), the public **Bookkeeper
    guide** (`/guide/`: steps from invitation to import, roles, verified import formats, tested
    limits, recovery from expired invitations and missing permissions, support, data copy,
    account closure, pricing "Contact us"), a downloadable fictional **sample batch**
    (`scripts/build_sample_batch.py`), and docs/pilot/FIRM_ONBOARDING.md and
    SUPPORT_AND_DATA.md. The website shows a **sample only** banner.
  - `PERSISTORA_SUPPORT_CONTACT`, shown on the guide and the home page (`support_contact` in
    `/v1/public-info`; falls back to the pilot contact).
  - CLI: `staff invite` requires `--role` and takes `--client`; new `staff set-role` and
    `staff set-clients`; `staff list` shows role and clients.
  - Migration 0007 (additive): existing staff become approvers for every client; nobody becomes
    owner until the operator runs `staff set-role <email> owner`; export records get the batch's
    client.
  - `scripts/beta_rehearsal.py`: `upgrade --release 47c90dd` (Phase 2 data with staff and export
    history), measured recovery times for `restart` and `restore`, and `load` (a timed batch of
    generated invoices); `--results` writes the measurements. Evidence and the release checklist:
    docs/pilot/RELEASE_CHECKLIST.md.

- **Phase 2 hosted beta: named staff accounts, attribution and export history.**
  - Invite-only staff accounts: `persistora-extract staff invite|reinvite|list|disable|enable`
    prints a one-time invitation link (token after `#`, so it never reaches access logs); the
    person chooses a password (12+ characters, scrypt-hashed) at `/invite/` and signs in with
    e-mail and password at `/sign-in/`. New `POST /v1/auth/sign-in`, `/invitation`,
    `/accept-invite`, `/sign-out` and `GET /v1/auth/me`. The session token is sent like an API key,
    so every endpoint works the same; API keys keep working for the SDK and scripts.
    `PERSISTORA_STAFF_SESSION_HOURS` (12) and `PERSISTORA_PUBLIC_URL` (for links).
  - Approvals, corrections and duplicate decisions by a signed-in account are recorded under its
    name, whatever name is sent (`reviewer_verified: true`, `actor`). API-key callers must still
    name the reviewer, shown as a typed name. Earlier records stay readable as typed names.
  - Export history: `POST /v1/batches/{id}/exports` records who exported which approved invoices
    (and which approval of each), when, with the file's checksum; `GET /v1/exports`,
    `GET /v1/exports/{id}` and `/download` (the exact file again). Exporting invoices an earlier
    export of the batch held is refused with `409 already_exported` (who and when) unless
    `allow_repeat`; retries and refreshes do not add records. `GET .../export` is recorded too.
    Export files are removed with the batch and after the retention period; records stay. The
    batch page shows the history, the warning and **Download again**.
  - Operations: `offsite.sh` (encrypted off-host copy to an operator's public key),
    `restore.sh ARCHIVE.gpg`, `healthcheck.sh` (worker, queue age, stuck jobs, disk, backup and
    off-host copy age; optional dead man's switch ping), `daily-backup.sh` and `install-ops.sh`
    (systemd timers). `opscheck.py verify` also checks staff accounts, export records and kept
    export files. Runbook: docs/pilot/HOSTED_BETA.md.
  - `scripts/beta_rehearsal.py upgrade|restart|restore`: v0.1.0-beta.1 data opened by this
    version, jobs finishing after the server is killed mid-batch, and a backup restored from an
    encrypted off-host copy into a fresh instance with approvals and export history intact.
  - Migration 0006 (additive): `staff_accounts`, `staff_sessions`, `export_records`, and
    `review_events.actor_type` / `actor_id`.
  - `python -m benchmarks.gate --plan <json>`: the Phase 2 customer gate from measured timesheets
    (batch overhead shared over each batch's invoices), reconciliation reports and the operator's
    import confirmation; it reports **pending** while anything is missing.

- **Phase 1 pilot onboarding.**
  - The hosted home page and the GitHub Pages site lead with the bookkeeping workflow (upload a
    client's batch, check against the source, fix exceptions, approve, export), with
    **Request a pilot**, **Open your workspace** and a note saying where real uploads go (the
    hosted service; the website uploads nothing). The title is now "Supplier invoices to approved
    bills, checked against the source".
  - `PERSISTORA_PILOT_CONTACT` (an e-mail address or `https://` URL) sets where **Request a
    pilot** points; unset, the button is hidden. New `GET /v1/public-info` (no key needed)
    returns it with `auth_enabled`, `retention_hours` and `local_only`. The website links to the
    hosted home page's pilot section, so the contact is set in one place. Terraform variables
    `pilot_contact` and `retention_hours` set both at a new instance's first boot.
  - A second interactive demo on the sample invoice: confirm the doubtful supplier, enter the
    missing currency and the account code, approve with a reviewer name, and download the
    generic CSV. An edit after approval withdraws it; an unapproved bill is left out.
  - Sign-in speaks of the **workspace access key** the firm was sent, and says what to do
    without one: ask your contact, request a pilot, or create a key on your own server. A
    workspace page opened without a key names the page and returns to it after sign-in. A
    signed-in user on a server with keys gets a workspace home page with the five steps.
  - The batch export names a profile without a recorded import **Download generic CSV** and says
    the import is not verified. A profile file can record a checked import with
    `verified_import: {date, system, note}`; only then is it named an accounting CSV.
  - [docs/pilot/PILOT_LAUNCH.md](docs/pilot/PILOT_LAUNCH.md): a dedicated pilot deployment from
    the Lightsail Terraform (its own workspace), keys per reviewer and how to share them,
    retention and deletion, the permissioned benchmark, and a launch checklist.
    [docs/pilot/ACCOUNTING_IMPORT.md](docs/pilot/ACCOUNTING_IMPORT.md): what to ask the firm
    for, the template mapping worksheet, reconciliation and the test-company import.
  - ROADMAP.md records the Phase 1–3 gates.
  - `e2e/pilot-workflow.spec.ts` runs the pilot workflow in a clean browser on a server with keys
    on, and checks that another firm's key reaches none of its batches, reviews, documents,
    page previews or exports.
- `DELETE /v1/batches/{id}` deletes a batch with every file uploaded to it (documents,
  extractions, reviews, approvals); files still processing are stopped. `DELETE /v1/clients/{id}`
  deletes a client without batches and answers `409 client_has_batches` otherwise. The web UI
  has **Delete batch** and **Delete client** buttons, each asking for confirmation.
- **Public sample for signed-out visitors.** A hosted instance with authentication on now shows
  signed-out visitors the precomputed sample-only home page: "Invoice data you can trace back to
  the page", a fictional invoice with its extracted fields, clickable source highlights and a
  field marked as needing review. It no longer shows 401 errors. Real uploads and workspace pages
  stay behind the API key, now entered on a new `/sign-in/` page. The workspace API is unchanged,
  and no key is built into the frontend.
- **Pilot measurement.**
  - `benchmarks/pilot.py` reports exact-match rates for vendor, invoice number, currency, tax and
    total.
  - `--timesheet` writes a review-time sheet to fill in per invoice.
  - `benchmarks/reconcile.py` checks an exported CSV against the truth sheet: accepted rows,
    duplicates left out, every value, currencies, per-currency totals. It works with any export
    profile, and `scripts/customer_workflow.py` now runs it on both exports.
  - Procedure for 100–200 permissioned invoices: [docs/pilot/PILOT_BENCHMARK.md](docs/pilot/PILOT_BENCHMARK.md).
- **Safer Lightsail deploys** ([deploy/aws-lightsail/README.md](deploy/aws-lightsail/README.md)).
  - `update.sh` reports success only after a bounded `/ready` check and a sample extraction
    (a fictional invoice, a disposable key, both removed afterwards).
  - It keeps the previous image and takes a consistent backup before switching.
  - It rolls back automatically when no migration ran. After a migration it stops the app with
    the restore command instead of starting the old image.
  - New `backup.sh`, `restore.sh` (test instance or live, verified with `opscheck.py verify`) and
    `opscheck.py status` for stalled jobs and low disk.

### Fixed

- The Lightsail README and `update.sh` named a `v0.1.0-beta.2` tag that does not exist for the
  one-time install of the new `update.sh`; they name `v0.1.0-rc.1`.
- The workspace home's *Approve* step says to enter the account code first: the generic
  accounting CSV leaves out a bill without one, and adding it later withdraws the approval.
- A job interrupted by a crash or restart is requeued after 2 minutes without a heartbeat
  (process isolation, the default; it was 1.5 job timeouts, 7.5 minutes by default). Measured:
  a batch interrupted mid-way finished 125 s after the restart instead of 455 s.
- The invitation page reads a new link opened in the same tab (only the part after `#` changed).

### Changed

- The web app navigation separates the workspace (Clients, Batches, Jobs, Settings) from tools
  and, when signed out, shows only the public pages.
- `/ready` now fails when any job thread is dead or stalled. It used to pass while only the
  maintenance thread was alive. `checks.worker_threads` shows the thread health.

- A batch file whose document was deleted is now in its own `removed` queue group and counted in
  `counts.removed`, no longer in `counts.failed`: it no longer looks like a processing failure.

## [0.1.0-beta.1] - 2026-12-07

First beta, for supervised pilots with bookkeeping firms. Release notes:
[docs/releases/v0.1.0-beta.1.md](docs/releases/v0.1.0-beta.1.md).

### Added

- **Safe approval** (beta stabilisation). Every review response has `version`, the number of
  review events; `POST .../review/approve` accepts an optional `expected_version` and answers
  `409 review_changed` (`details.current_version`) when the invoice changed since the reviewer
  read it. Approval is atomic on SQLite and PostgreSQL: it records the values current when it
  commits, never stale ones.
- **Customer workflow check**: `scripts/customer_workflow.py` (`make workflow`) runs the whole
  bookkeeping workflow against a real server (upload, extract, review, correct, approve,
  export, batch, retry, duplicates, accounting CSV) and restarts the server midway to check
  that everything is kept. The same workflow runs in the fast test suite
  (`tests/integration/test_customer_workflow.py`). `make acceptance` runs the clean-install
  acceptance; `make web-e2e` now works on Windows.
- New settings `PERSISTORA_ALLOWED_HOSTS` and `PERSISTORA_AUTH_FAILURES_PER_MINUTE` (see
  Security below).
- **Web**: a **Download approved JSON** button on the review screen (once approved); the old
  JSON button is now labelled as the extractor's original values. The review screen sends
  `expected_version` and explains a refused approval when someone else changed the invoice.
  The app asks before leaving with unsaved corrections or uploads still running, and keeps
  the last data on screen with a "Reconnecting…" note when the connection drops.
- `GET /v1/extractions/{id}/result` adds `corrected_validation` (schema and rule checks of the
  corrected values) when corrections are stored; batch items list the `currency` next to the
  total. Both additive.

- **Accounting workflow for bookkeeping firms** (local, no accounting API). Guide:
  `docs/pilot/BOOKKEEPING_QUICKSTART.md`.
  - **Clients**: one workspace per client of the firm (`/v1/clients`; **Clients** page), with an
    optional accounting system note and default currency. Batches can belong to a client
    (`client_id`; existing batches keep working without one and can be moved under a client).
    Clients organise work; tenants (API keys) remain the access boundary.
  - **Review of due date and currency**, and three **accounting fields a reviewer enters**:
    account code, tax code, description. Each value is labelled as extracted, corrected or
    entered; accounting fields are never filled in automatically. The client's default currency
    is offered when an invoice shows none, and saved only if the reviewer chooses it. Editing
    any of them after approval withdraws the approval.
  - **Duplicate invoice warnings** across all batches of a client: same supplier and invoice
    number after normalisation (case, spacing, punctuation, legal forms, leading zeros) is a
    likely duplicate; matching number with the same total or date, or supplier, total and
    date, is a possible one. The review screen shows both invoices' values side by side and
    links to the other; a reviewer records "duplicate" or "not a duplicate" with a reason
    (`POST /v1/extractions/{id}/review/duplicates`). Nothing is deleted. Unresolved likely
    duplicates go to the batch's check queue. Never compared across tenants.
  - **Accounting CSV export**: `GET /v1/batches/{id}/export?profile=accounting` and its preview
    (`.../export/summary?profile=accounting`): counts, every file left out with all its reasons
    (not approved, a required value empty, a value that does not fit, an unresolved or confirmed
    duplicate), cells protected against spreadsheet formulas, the columns. A **generic** format,
    not QuickBooks Online's, Xero's or any other product's, and verified with no import. Column
    mappings for a firm's own template: `PERSISTORA_EXPORT_PROFILES_FILE`
    (`docs/exports/ACCOUNTING_CSV.md`). Invoice numbers keep leading zeros; amounts use the
    currency's decimals and are never rounded (an amount that does not fit is left out with the
    reason). `GET /v1/export-profiles` lists the formats.
  - **Web**: Clients page; client picker, progress bar and duplicate counts on the batch page;
    on the review screen the new fields, value-source labels, an Accounting panel with export
    readiness, and the duplicates panel; a format picker with the preview in the export box.
  - **Private pilot benchmark** (`python -m benchmarks.pilot`): scores a firm's permissioned
    batch against the values it confirmed, locally and deterministically, and refuses to write
    results inside a git work tree. Per-field accuracy and F1, missing values, wrong values
    that passed validation, unflagged wrong totals, time per invoice, the correction rate from
    the approved CSV, and manual versus assisted time only as timed by the reviewer. No pilot
    batch has been scored yet.
  - Database migration `0004_clients` (SQLite and PostgreSQL): a `clients` table, an optional
    `batches.client_id`, and `extractions.entered_data` for the accounting fields. Existing data
    is kept; applied automatically at start or with `persistora-extract db upgrade`. Migration
    `0005_review_event_kind` widens `review_events.kind` to 32 characters for duplicate decisions.
- **Invoice batches** (#15). A batch holds one client's invoices for a period: many files at
  once, a review queue with problems first (must fix, check, failed, ready, approved), resume
  where the reviewer left off after a refresh or restart, retry of one failed file, and one
  approved-invoices CSV per batch with every file left out listed first
  (`/v1/batches`, `docs/exports/APPROVED_INVOICES_CSV.md`). Clean-install acceptance:
  `python scripts/clean_install_acceptance.py` installs the wheel in a new environment and
  drives a 20-invoice batch in a browser across server restarts.
- **Supplier and tax on unseen layouts** (#15): tax read when its label carries a rate, two tax
  lines raised for review, the supplier taken from the letterhead rather than the first line,
  and a "check" status with reasons when the extractor doubts a value. On FATURA's 25 held-out
  layouts, field F1 rose from 89.2% to 97.8% (`benchmarks/results/INVOICES.md`).
- **Invoice review and approval** in the web UI and API. A **Review invoice** button on an
  invoice result opens a review screen: vendor, invoice number, invoice date, subtotal, tax and
  total with missing and failing fields first, the page with each value's evidence box, and
  validation re-run on the reviewed values. Corrections are stored apart from the extractor's
  result, with the field, previous value, new value, reviewer name and time. An invoice is
  approved by name; changing an approved value requires approval again. **Download approved
  CSV** exports one row per approved invoice. The existing exports are unchanged. Endpoints:
  `/v1/extractions/{id}/review` (see `docs/API.md`). Demo: `docs/pilot/REVIEW_DEMO.md`.
- **Real-document benchmark** on 100 photographed receipts from the public CORD v2 test split
  (CC BY 4.0): `uv run --group bench python -m benchmarks.cord`. It scores totals, tax and line
  items, checks where the evidence points, and compares two runs receipt by receipt. Report:
  `benchmarks/results/CORD_RECEIPTS.md`. The dataset is downloaded at a pinned revision and
  never committed.
- **Invoice baseline** on 1,250 generated invoices from 50 layouts, FATURA's test split (CC BY
  4.0; third-party synthetic, not real invoices): `uv run python -m benchmarks.fatura`. Field
  F1 is 90.5%, vendor name 57.8% and tax 0.0%. It also counts wrong values that passed
  validation (297 of 323, all names; no wrong total). Report: `benchmarks/results/INVOICES.md`.
- **Commercial roadmap** for a first paying bookkeeping firm (`ROADMAP.md`), with a founder
  interview script for paid 30-day pilots (`docs/pilot/INTERVIEW_SCRIPT.md`).

### Changed

Default changes in the beta stabilisation, approved by the maintainer:

- **Setting `PERSISTORA_API_KEYS` turns authentication on.** Before, keys were ignored unless
  `PERSISTORA_AUTH_ENABLED=true` was also set. An explicit `PERSISTORA_AUTH_ENABLED=false`
  still keeps it off, with a warning at startup.
- **Host allow-list**: the server answers only to `PERSISTORA_ALLOWED_HOSTS` (default
  `localhost,127.0.0.1,[::1]`); other `Host` headers get `400 invalid_host`. Reaching the
  server by a LAN address, a hostname or a reverse-proxy name now needs that name added.
  `/health` and `/ready` answer any host.
- **ZIP expansion limit** for DOCX and XLSX lowered from 200 MB to 50 MB
  (`PERSISTORA_MAX_ZIP_UNCOMPRESSED_MB`).
- **The approved CSV keeps every decimal** of an amount, at least two (`10.005` stays
  `10.005`); before, amounts were rounded to two decimals. The accounting CSV already did this.
- **CSV cells containing `;` or a tab are quoted**, and any part of a cell after `;`, a tab or
  a line break that starts with `= + - @` gets a leading `'`, in every CSV export. Negative
  amounts stay numbers.

Other changes:

- Review corrections with more than four decimals answer `422 invalid_value` instead of being
  rounded silently.
- Two-digit years are read within 80 years before and 20 years after today ("99" is 1999).
- `/metrics` needs an API key when authentication is on.
- CORS preflight allows `PATCH`.

- The invoice review now covers eight document fields (due date and currency added) plus the
  three accounting fields. The single-invoice and batch **approved CSV keep their published
  eleven columns**; the new fields appear only in the accounting CSV. Review responses, batch
  items and batch counts gain fields (`origin`, `value_source`, `duplicates`, `client`,
  `accounting`); none was removed or renamed.
- An approval stored before this version stays valid for the approved CSV; for the accounting
  CSV it must be renewed, since due date, currency and the accounting fields were not part of
  it (the preview says so).

### Fixed

- **Batch view during processing.** An invoice whose extraction finished while
  `GET /v1/batches/{id}` was being answered could show as processed with no duplicate check
  (`duplicates: null`), so as ready though it had a likely duplicate. It now shows as still
  processing until the next read.
- **Audit fixes (API).** `PUT /v1/extractions/{id}/corrections` refuses `NaN` and infinite
  numbers with `422`; before, they were stored and every later result, review and batch view of
  the invoice answered `500`. Concurrent requests with one `Idempotency-Key` on
  `POST /v1/extractions` now replay the one extraction (`200`) instead of answering `500`.
  A blank reviewer name, duplicate-decision reason or batch name is refused (`422`) instead of
  being stored empty. A reviewed amount with more significant digits than can be stored exactly
  (`99999999999999.99`) is refused instead of being saved slightly changed. Sample documents get
  `expires_at` when retention is on. Retrying a batch file whose document was deleted says so.
  `GET /v1/extractions/{id}` adds `document` (filename and file type), as the list already did.
- **Audit fixes (web UI).** On the review screen, text typed in another box while a save runs is
  kept instead of cleared, and a date that is not `YYYY-MM-DD` stays visible as text instead of
  showing an empty date box. The Jobs page no longer drops rows added with "Load more" while a
  job runs. The results page is titled with the file name. Field names and line-item cells in a
  result open their evidence from the keyboard; "Correct values" asks before leaving with unsaved
  changes. Unlabelled controls got labels; a page preview that failed no longer marks later
  pages as unavailable; spaces typed in a schema field name become `_` instead of vanishing.
- **Public website.** The home page leads with the interactive demo ("Try the demo", "Run
  locally"), the install commands are pinned to the release (`v0.1.0-beta.1`), and features that are on
  `main` but not released are labelled as such. Each page has its own title, description and
  canonical URL, with a social preview image; app-only notice pages name the page, say whether it
  is released, and are not indexed. Mobile menu closes with Escape; code blocks keep the copy
  button clear of long lines and scroll from the keyboard; unknown pages get a styled 404.
- **Amounts misread.** `0.1234` was read as 123, `2.5000` as 2500, `10.005 KWD` as 10005, and
  `1 234.56` as 1. Four decimals, space thousands separators and three-decimal currencies
  (KWD, BHD, OMR, JOD, TND, IQD, LYD) are now read exactly; a longer run of digits is not
  taken as an amount.
- **Currency taken from any three-letter word.** "Please see CAD drawings" made a euro invoice
  Canadian dollars. A code now counts only next to an amount or after a currency or total
  label; a code found only in running text is kept with status `check` for a person to confirm.
- **Doubtful values went unflagged.** Dates readable as day/month or month/day, amounts whose
  separator could mean thousands or decimals, and AI values not found in the document now get
  a review reason. Grounding matches short values on whole words ("usd" no longer matches
  inside "plusdisposal").
- **Approval race.** A correction saved while an approval was being recorded could leave the
  older values approved.
- **Duplicate warnings** treated invoice numbers that match only once separators are removed
  ("2025-11-5" and "2025-1-15") as likely duplicates.
- The per-document CSV export wrote large or small amounts in exponent form.
- `test_samples_endpoint` failed when a built web UI was present locally.
- **Web: amounts typed as "91,56" were saved as 9156.** Amount boxes now send the text exactly
  as typed and the server's refusal appears under the field; nothing is saved.
- **Web**: upload by keyboard (batch and Playground); a file over the size limit stays in the
  batch upload list as "not added" with the reason instead of vanishing; client, batch and
  schema lists load every page, not only the first 100; refused values are named in error
  messages; ids are sent as one encoded path segment; amounts are shown with thousands
  separators, 2–4 decimals and the currency code; the batch view reloads after a batch is
  put under a client; polling no longer stops after one failed request; after a correction the
  results page shows the checks of the corrected values, also after a reload.
- **Public website: `/batches/` and `/clients/` opened directly ran the app.** They called
  `/v1/…` at the site's origin and showed "404 Not Found" instead of the notice that these
  pages need a self-hosted server. Both now show the notice, also in the exported HTML. The
  website's browser test reads the app's pages from `apps/web/app/`, so a page added later
  without the notice fails it.

- Receipts in zero-decimal currencies such as Indonesian rupiah: item rows with whole amounts
  ("25.000", "16,500") are now read, "Rp" amounts parse and give currency IDR, and a totals
  line with an amount ends the item block even when no item row was read before it. On the
  CORD test split, overall F1 rose from 19.8% to 56.0%. Totals and payment lines can still be
  returned as items when the totals label is misread (see the report).

### Security

- **DNS rebinding and cross-site requests**: Host allow-list (above), and `POST`, `PUT`,
  `PATCH` and `DELETE` requests whose `Origin` is another site get `403 cross_origin_blocked`.
  Requests without `Origin` (curl, SDK, scripts) are unaffected.
- **Upload size limit enforced while the body streams in**: a chunked upload without
  `Content-Length` was spooled in full before the limit applied; it is now cut off with
  `413 file_too_large`, before authentication and parsing.
- **Wrong API keys are rate-limited** per client address (`PERSISTORA_AUTH_FAILURES_PER_MINUTE`,
  default 10); after that even a correct key gets `429` until the budget refills.
- **No proxy in local-only mode**: provider requests ignore `HTTP_PROXY`, `HTTPS_PROXY`,
  `ALL_PROXY` and the Windows system proxy while `PERSISTORA_LOCAL_ONLY=true`, so document text
  cannot leave through a proxy the local-only check never sees. Cloud mode keeps proxy support.
- **Log redaction covers every logger**, including uvicorn's access log and tracebacks, not
  only the root logger.
- **Model names** for providers that put them in the URL (Gemini) are validated.
- DOCX and XLSX text limits stop reading at the limit instead of building the whole document
  first. Short bootstrap API keys and keys-with-auth-off log a warning.

## [0.1.0-alpha.1] - 2026-12-05

First public alpha. Everything below is implemented and covered by automated tests; see
`docs/REPORT.md` for the test and benchmark runs behind this release.

### Added

- **Document parsing** for native PDF, scanned PDF, PNG, JPEG, DOCX, XLSX, CSV/TSV, TXT and HTML:
  text per page with line and word geometry (PDF and images), tables, key-value pairs, metadata,
  page previews and keyword-based document classification. File type is detected from content.
- **Local OCR** with RapidOCR (ONNX, CPU; Apache-2.0) by default, Tesseract as an optional
  engine, automatic per-page OCR for pages without a text layer.
- **Schema-driven extraction** from built-in templates or any JSON Schema (2020-12 subset), in
  three modes: `deterministic` (rules and layout, no AI), `local_ai` (Ollama or any
  OpenAI-compatible local server) and `cloud_ai` (OpenAI, Anthropic, Gemini; bring your own key).
- **Per-field results**: value, status, method, evidence (page, text, bounding box), validation
  messages and a *heuristic* quality score that is labelled as not calibrated. AI results are
  grounded against the document text; values that cannot be found are flagged, never silently
  kept as verified.
- **Validation**: JSON Schema validation, type normalisation (dates, amounts with US/EU
  separators, currencies) and cross-field rules (sums, line-item math, date order).
- **Nine templates**: invoice, receipt and purchase order (P0); bank statement, resume,
  contract, utility bill, shipping document and insurance document (P1).
- **REST API** (FastAPI, OpenAPI at `/docs`): documents, asynchronous extraction jobs with
  cancellation, results, manual corrections, JSON/CSV export, templates, saved schemas,
  settings, providers and bundled samples. Request IDs, idempotency keys, cursor pagination,
  per-client and per-tenant rate limits, a structured error envelope, `/health`, `/ready` and `/metrics`.
- **Durable job worker** backed by the database (SQLite or PostgreSQL) with heartbeats, automatic
  retries with backoff, stale-job recovery, timeouts, process isolation and data retention.
- **Optional API-key authentication** with per-key tenant isolation (`persistora-extract keys`).
- **Web UI** (Next.js static export served by the API): landing page with a live demo on bundled
  samples, playground with evidence highlighting on page previews, corrections and export,
  schema builder, template gallery, job history, results page, settings and quickstart.
- **CLI** (`persistora-extract parse|extract|serve|templates|keys|db`) and a **Python SDK**
  (`persistora-extract-sdk`, synchronous client).
- **Security controls**: upload size, page, pixel, text and ZIP-expansion limits; local-only
  network guard for AI providers; secrets redaction; filename sanitisation; CSV formula
  injection protection; security headers.
- **Benchmarks**: synthetic dataset generator for all templates and a benchmark runner with
  field, table, latency, throughput and memory metrics. Results in `benchmarks/results/`.
- **Deployment**: Docker image (non-root, read-only root filesystem), Docker Compose with
  optional PostgreSQL and Ollama profiles, `.env.example`, Makefile.
- **CI**: lint, tests on Linux/Windows/macOS and Python 3.11–3.13, PostgreSQL, Playwright
  end-to-end tests and a Docker smoke test.

### Known limitations

- Accuracy figures come from a synthetic dataset written by the same team as the rules; no
  public real-world benchmark has been run yet. The deterministic engine misses many fields on
  layouts with unfamiliar label wording (see the `invoice/holdout` benchmark row).
- Local and cloud AI modes are tested against recorded provider responses, not live models, in
  CI. They were not benchmarked for this release.
- Handwriting, rotated scans beyond small angles, multi-column scientific papers, charts and
  formulas are out of scope for this alpha.
- See [SECURITY.md](SECURITY.md) and `docs/security/THREAT_MODEL.md` for security limitations.

[Unreleased]: https://github.com/Persistora-Labs/persistora-extract/compare/v0.1.0-rc.2...HEAD
[0.1.0-rc.2]: https://github.com/Persistora-Labs/persistora-extract/compare/v0.1.0-rc.1...v0.1.0-rc.2
[0.1.0-rc.1]: https://github.com/Persistora-Labs/persistora-extract/compare/v0.1.0-beta.1...v0.1.0-rc.1
[0.1.0-beta.1]: https://github.com/Persistora-Labs/persistora-extract/compare/v0.1.0-alpha.1...v0.1.0-beta.1
[0.1.0-alpha.1]: https://github.com/Persistora-Labs/persistora-extract/releases/tag/v0.1.0-alpha.1
