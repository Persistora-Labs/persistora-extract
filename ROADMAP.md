# Roadmap

This roadmap states intent, not commitments or dates. Priorities change with feedback: open an
issue or a discussion if something here matters to you, or if something important is missing.

## Where we are: v0.1.0-beta.1

The five foundation milestones and the bookkeeping beta are done (details in [CHANGELOG.md](CHANGELOG.md)):

| Milestone | Scope | Status |
|---|---|---|
| 1. Foundation | market research, repository, architecture and ADRs, CI, core document processing | done |
| 2. Working extraction | PDF and image parsing, local OCR, invoice schema, deterministic extraction, model adapters, validation, JSON/CSV export | done |
| 3. Product experience | REST API, job execution, web playground, document preview, CLI, Python SDK | done |
| 4. Production-oriented quality | security controls, automated tests, benchmarks, Docker, documentation, dependency and licence review | done |
| 5. Public alpha | end-to-end validation, bug fixes, README and screenshots, release notes, v0.1.0-alpha.1 | done |
| 6. Bookkeeping beta | invoice review and approval, batches, clients, duplicate warnings, accounting CSV, beta stabilisation, v0.1.0-beta.1 | done |

## Production-readiness phase gates

The current plan. Each phase ends only when its gate is met, measured with a real firm, not
estimated. A phase's engineering work may be built before its gate; it is not done until the gate
passes.

| Phase | Gate (exit criterion) | Engineering in the phase |
|---|---|---|
| **Phase 1** | One invited firm processes 30 permissioned invoices and imports the approved bills into a test company without retyping. Bill counts, amounts, and currencies reconcile. | Hosted home page that leads with the bookkeeping workflow, with **Request a pilot** and a way into the workspace; a sample demo of evidence, correction, approval and export; workspace access by key explained for bookkeepers; the export labelled **generic CSV** until an import is verified; a dedicated pilot deployment, secure key sharing, retention and deletion, and the permissioned benchmark documented ([PILOT_LAUNCH.md](docs/pilot/PILOT_LAUNCH.md), [ACCOUNTING_IMPORT.md](docs/pilot/ACCOUNTING_IMPORT.md)). |
| **Phase 2** | Two firms complete two reconciled batches each. Target at least 30% less hands-on time. | Named accounts, reviewer attribution, export history, monitoring, and a verified backup restore ([HOSTED_BETA.md](docs/pilot/HOSTED_BETA.md)). |
| **Phase 3** | A firm onboards using the docs, invites a reviewer, and imports its first batch. Target two pilot renewals. | Staff roles, client-level permissions, tested batch limits, pricing, and support ([RELEASE_CHECKLIST.md](docs/pilot/RELEASE_CHECKLIST.md)). |

**Where Phase 1 stands:** the engineering is built and tested on fictional invoices (a browser
test runs access, client, batch, upload, failed-file retry, evidence, correction, approval and
export on a server with keys on, and checks that a second firm's key reaches none of it). The
gate is **not met**: no firm has been invited, no permissioned invoice processed and no import
template received. The real accounting import is the customer acceptance gate.

**The first supervised pilot:** the kit (outreach, kickoff, workspace, one-page guide, scorecard)
and a rehearsal of the 30-invoice batch on fictional invoices with a stand-in import are in
[docs/pilot/first-pilot/](docs/pilot/first-pilot/README.md). No firm invited and no real import
verified yet.

**Where Phase 2 stands:** engineering built and tested on fictional invoices; customer acceptance
**pending**.

- *Engineering (local):* invite-only staff accounts (e-mail and password, sessions sent like API
  keys, which keep working for scripts), approvals, corrections and exports attributed to the
  signed-in account, export history with a warning before the same bills are exported again and an
  exact re-download, firm isolation tested with two firms and three staff accounts, health checks
  (worker, queue age, disk, backup and off-host copy age), daily encrypted off-host backups, and
  rehearsals of the upgrade from v0.1.0-beta.1, job recovery after a crash and a restore into a
  fresh instance (`scripts/beta_rehearsal.py`). Not yet done on a real hosted deployment: no
  dedicated firm server has been provisioned, and the timers and a restore drill have not run on
  Lightsail.
- *Customer (pending):* two firms each complete two reconciled batches, with median hands-on time
  at least 30% below their manual baseline (measured as in HOSTED_BETA.md §7; decided with
  `python -m benchmarks.gate`). Not measured. The real accounting import (Phase 1's customer gate)
  is also still pending: no firm template or test-company import has been received.

**Where Phase 3 stands:** engineering built and verified locally on fictional invoices; customer
acceptance **pending**. Statuses and measurements: [RELEASE_CHECKLIST.md](docs/pilot/RELEASE_CHECKLIST.md).

- *Engineering (local):* owner, approver and preparer roles and client-level access enforced by
  the server on every file, preview, batch, review, approval, export and export download
  ([ROLES_AND_ACCESS.md](docs/ROLES_AND_ACCESS.md)); a Team page, a getting-started checklist,
  the public bookkeeper guide with a sample batch, support, data-copy and closure procedures,
  and "Contact us" pricing. Tested with two firms, two clients in one firm and every role, in
  API tests and in clean browsers following the guide. Rehearsed: upgrade from v0.1.0-beta.1 and
  from the Phase 2 build, a server killed mid-batch, a restore from an encrypted off-host copy,
  and a timed 200-invoice batch (twice the largest batch asked of pilot firms; no pilot volume
  is measured yet). Not done on a real hosted deployment: the hosted server still runs
  0.1.0b1, so Phases 1–3 are not live there, and no Lightsail restore drill has run.
- *Customer (pending):* a new firm completes its first reconciled import using only the docs,
  and two paid pilot firms renew. No firm has been invited, and no accounting product's import is
  verified.

**Release candidate v0.1.0-rc.1 (tagged 2026-12-10; release draft not yet published):** the candidate wheel installs clean,
upgrades v0.1.0-beta.1 data with users, invoices, approvals and exports, and rolls back by
restoring the pre-deploy backup in seconds; a first batch run in a clean browser from the guide
alone exports exactly the approved bills. Engineering: go for tagging and a supervised hosted
pilot once the operator deploys it. Customer launch: no-go until an import is verified and a
firm completes a batch. Decision and blockers: [RELEASE_CHECKLIST.md](docs/pilot/RELEASE_CHECKLIST.md).

**Release candidate v0.1.0-rc.2 (tagged 2026-12-10; release draft not yet published):** rc.1 plus the
first-pilot kit and scorecard, the single-client preselection fix, and documentation and website
corrections ([release notes](docs/releases/v0.1.0-rc.2.md)). No database migration. The
customer-launch decision above is unchanged.

## Beta readiness: what is tested, and what is not

Status after the beta stabilisation (released in v0.1.0-beta.1). The evidence and the score are in
[docs/COMMERCIAL_READINESS.md](docs/COMMERCIAL_READINESS.md).

| Status | Scope |
|---|---|
| **Implemented and tested** (automated tests on fictional invoices; the customer workflow check passes against a real server, restart included) | Upload (PDF, scans, photos, office files) with content-based type checks and limits; deterministic extraction with local OCR; evidence (page, text, box) per value; validation rules; review, correction, accounting fields and approval with a version check; approved JSON and CSV; batches with progress, failed files, retry and resume after a restart; review queue; clients; duplicate warnings and decisions; accounting CSV with a preview of what is left out; local-only default; tenant isolation by API key; Host allow-list and cross-origin write guard; streaming upload limit; failed-key limit |
| **Implemented, not fully tested** | PostgreSQL (CI only; the approval row lock was exercised on SQLite only); the Docker image and clean-install acceptance (CI only, not on Windows); `local_ai` and `cloud_ai` modes (no live benchmark); batches of scanned invoices at volume (the 200-file load test used digital PDFs; no OCR engine on the test machine); several reviewers on one invoice at once (covered by the version check, not by a multi-user test); the per-job memory limit (none on Windows) |
| **Planned** | An import format for a specific accounting product (waits for a pilot firm's template and a checked import); supplier memory; e-mail or folder intake; confidence calibration; a real-invoice benchmark |
| **Customer-validated** | Nothing yet. No bookkeeping firm has run a batch, no real invoice has been measured and no export has been imported into an accounting product. |

## Commercial roadmap: the first paying bookkeeping firm

**Hypothesis, not yet validated:** the first buyer is a bookkeeping firm that processes batches
of supplier invoices for several clients. The first revenue target is 11 firms at a proposed
$299 per month, about $3,300 in monthly revenue. Demand, price and time savings are
unconfirmed until firms confirm them in interviews and paid pilots. The $299 firm offer is a
separate hypothesis from the usage tiers in [docs/BUSINESS_MODEL.md](docs/BUSINESS_MODEL.md).
The founder runs interviews and sales ([pilot interview script](docs/pilot/INTERVIEW_SCRIPT.md)).

### The firm's journey today

Status words: **built** (implemented and covered by automated tests on fictional invoices),
**not verified** (no customer or accounting product has confirmed it), **missing**.

| Step | Works today (built) | Gap for a bookkeeping firm |
|---|---|---|
| Client workspaces | One workspace per client of the firm, with its batches, a default currency and a note of its accounting system. Staff can be limited to some clients (enforced by the server). | API keys still see every client (they are integration credentials). |
| Upload a month | A batch per client and period; many files at once (PDF, scans, photos), read in the background with local OCR; progress, failed files with the reason and a retry; resume after a refresh or restart. | No e-mail or folder intake; files are dropped in by hand. |
| Inspect evidence | Every value links to its page, text and box. Rules check that totals add up, line math and date order. The queue puts must-fix and check items first. | Quality scores are heuristic, not calibrated. |
| Correct fields | Supplier, invoice number, invoice date, due date, currency, subtotal, tax and total, labelled as extracted, corrected or entered; the original is kept; every change is logged with the reviewer and time; validation runs again. | Line items are not reviewed. Corrections are not reused for the next invoice from the same supplier. |
| Accounting fields | Account code, tax code and description, entered by the reviewer only, with readiness for the export on the review screen. | No chart of accounts or supplier list to pick from; codes are typed. |
| Duplicates | Warnings across all of a client's batches (supplier and number normalised; total and date as signals); decision and reason recorded; nothing deleted; unresolved ones held back from the accounting export. | Heuristic: a duplicate with a misread number or another supplier name is missed. |
| Approve | Per invoice, by the signed-in account and time. Changing an approved value, or an account code, requires approval again. Preparers correct; approvers and owners approve and export. | API-key approvals still carry a typed name. |
| Export for accounting | The approved-invoices CSV (unchanged), and a generic accounting CSV with a preview of what is left out and why; custom column mappings by profile file; export history with who exported what and an exact re-download. | **Not verified** with any accounting product's import. No customer import template has been received, so no product-specific mapping exists. |
| Accuracy | Real invoices: **not measured**. On FATURA's 25 held-out generated layouts, field F1 is 97.8%. A private runner scores permissioned pilot batches locally. | No pilot batch has been scored; time savings are unmeasured. See the [report](benchmarks/results/INVOICES.md). |

### Earlier commercial phases

The plan before the production-readiness phase gates above, kept for its sales actions and
history. Where the two differ, the phase gates above apply.

Each phase ends only when its exit criterion is met. Numbers in exit criteria are measured,
not estimated.

| Phase | Customer outcome | Engineering deliverable | Founder sales action | Exit criterion |
|---|---|---|---|---|
| **0. Evidence** (now) | Firms see what the product does on their own invoices, measured honestly. | Reproducible invoice baseline on a licensed public set: FATURA, third-party synthetic ([report](benchmarks/results/INVOICES.md)). A private runner that scores permissioned pilot batches against the firm's own accounting export, with documents and results kept outside git. | Run the [interview script](docs/pilot/INTERVIEW_SCRIPT.md) with 10 or more firms. Ask each for a redacted batch and its import format. | 3 firms have shared a permissioned batch of at least 30 invoices with the values they entered and their import format, and the baseline is measured on each batch. |
| **1. One batch, end to end** | A bookkeeper takes one client's batch from upload to a file the accounting system imports, checking only the flagged fields. | Batch upload. A review queue ordered by risk (missing required fields, failed rules, low quality). Approve or reject per invoice, recording who and when. Batch export in the import format the pilots use (QuickBooks Online or Xero bills). One workspace per client. | Sign 3 paid 30-day pilots at the proposed $299 per month, or record each price objection. Agree on success measures before the start. | In at least 2 pilot firms, an exported batch imports into the accounting system without re-keying. Minutes per invoice and the share of corrected fields are measured against the firm's current process. |
| **2. Fewer corrections** | Fewer fields to fix, and wrong values are flagged before posting. | Fix the top failure classes found on pilot development batches, scored on held-out batches. Supplier memory that reuses corrections per supplier. Duplicate-invoice warnings. Benchmark the local AI mode on the same batches. | Convert pilots to paying customers. Ask for referrals. Collect before-and-after times. | At least 3 firms pay after their pilot. On held-out pilot batches, no wrong total passes validation unflagged, and the corrected-field rate is below the phase 1 rate. |
| **3. Repeatable for 11 firms** | A firm onboards itself and runs monthly batches without the founder's help. | A supported way to run it for firms: a hosted pilot environment or a self-host package, decided by the owner (no paid infrastructure without the owner's authorisation). Staff sign-in, usage reporting, backups. Billing only once authorised. | Sell to 11 firms at the price the pilots validated. Publish a case study with the firm's permission. | 11 firms paying, and the first 3 retained for 3 consecutive months. |

Where the phases stand: the **phase 0** private runner is built (`benchmarks/pilot.py`); its
exit criterion (three permissioned batches scored) is not met. The **phase 1** engineering
deliverable is built and tested on fictional invoices (clients, batch upload, review queue,
approval, accounting fields, accounting CSV with preview), except the import format the pilots
use: it waits for a pilot firm's template and a checked import. Duplicate warnings from
**phase 2** are built. No exit criterion is met yet: none can be without pilot firms.

The community items below that serve these phases are, in order: review queue (5), batch
processing (7), real-world evaluation (1), deterministic coverage learned from corrections (3)
and the live local-model benchmark (2).

## Next: v0.2 (community edition)

Accuracy and evidence first, then integrations.

1. **Real-world evaluation.** Benchmark on public datasets whose licences allow it and publish
   the results, good or bad. Done for photographed receipts: CORD v2 (CC BY 4.0), see
   [benchmarks/results/CORD_RECEIPTS.md](benchmarks/results/CORD_RECEIPTS.md). Invoices from
   another team's generator: FATURA (CC BY 4.0), see
   [benchmarks/results/INVOICES.md](benchmarks/results/INVOICES.md). Still open: a real
   invoice set with clear terms. Checked and not usable: DocILE (access request, research use
   only), SROIE (terms not confirmed at the source), RealKIE invoices (labels CC BY-NC), the
   VRDU forms (no licence stated), MIDD (CC BY, but only OCR text is published, no images).
   Permissioned pilot batches (commercial roadmap, phase 0) are the most direct route. FUNSD
   (forms) also remains.
2. **Live local-model benchmark.** Measure `local_ai` with Ollama models on the synthetic and
   public sets, including latency and memory on CPU-only machines.
3. **Better deterministic coverage** of unfamiliar label wording (the `invoice/holdout` gap),
   learned from user corrections (opt-in, stored locally).
4. **Confidence calibration.** Fit quality scores on labelled data so they can be read as
   probabilities, and keep labelling them heuristic until then.
5. **Review queue** in the web UI: fields below a threshold or failing rules go to a review list;
   corrections become an audit trail. *Built for invoices* (batch check queue, review history);
   other templates remain.
6. **Webhooks** for job completion (signed payloads, retries).
7. **Batch processing**: upload many documents, one schema, CSV/JSONL output. *Built for
   invoices* (batches with progress, retry and CSV export); JSONL and other templates remain.
8. **S3-compatible storage** backend (MinIO, AWS S3, Cloudflare R2) next to the local file system.
9. **Integrations**: MCP server (extraction as a tool for AI assistants), LangChain and
   LlamaIndex document loaders, an n8n node.
10. **More formats**: TIFF (multi-page), WebP, PPTX, EML/MSG with attachments.

## Later

- Handwriting and low-quality scan improvements (evaluate PaddleOCR and VLM-based OCR models
  with compatible licences).
- Table structure recognition for complex tables (merged cells, multi-page tables).
- Multi-document workflows (match purchase order, invoice and delivery note).
- JavaScript/TypeScript SDK.
- Helm chart for Kubernetes users (the default stays a single container).

## Managed services (exploratory)

The open-source core stays fully usable on its own. We are exploring optional paid services
for teams that do not want to run it themselves: managed hosting, a hosted extraction API,
team collaboration and review workflows, managed model inference and support. Nothing is
offered for sale yet; see [docs/BUSINESS_MODEL.md](docs/BUSINESS_MODEL.md) for the reasoning
and open questions.

## Not planned

- Training proprietary models for the community edition.
- Features that require sending documents to a third party without explicit configuration.
- Making any Persistora database product a required dependency.
