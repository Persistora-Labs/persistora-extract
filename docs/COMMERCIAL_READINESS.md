# Commercial readiness

> **Read this first.** This is an engineering assessment of how close Persistora Extract is to
> a paid pilot with a bookkeeping firm. It is not a claim that the product is commercially
> ready. Every point below rests on a test, a benchmark or a check that was run; work that is
> planned or untested earns nothing. No customer has used the product yet.

Assessed on 2026-12-07 for the beta stabilisation (branch `fix/beta-stabilisation`, unreleased),
against `main` at `451b8d6` as the baseline.

## Score

| Area | Weight | Before | After | Evidence for the score after | Missing for full marks |
|---|---|---|---|---|---|
| Core extraction and validation | 20 | 11 | **13** | Amount, currency, date and two-digit-year misreads fixed, each with a regression test that fails on `451b8d6`. Doubtful values (ambiguous dates and separators, a currency code found only in running text, AI values not in the document) now go to review. Benchmarks unchanged and without regressions (below). | No real supplier invoice measured. Unfamiliar wording (`invoice/holdout`) scores 46.2%. Real receipts score 56.3%. Quality scores are not calibrated. |
| Review and evidence | 15 | 10 | **12** | Approval is atomic and versioned (`expected_version`, `409 review_changed`), with a forced-interleaving test. The review screen sends amounts exactly as typed: "91,56" is no longer saved as 9156 (browser test). Approved JSON download. Checks of corrected values are kept after a reload. | Line items are not reviewed. Reviewer names are typed in: no user accounts or roles. The PostgreSQL row lock is covered only by CI's PostgreSQL job, not by a concurrent test. |
| Batch processing and reliability | 15 | 11 | **12** | The customer workflow check passes 35/35 against a real server with a restart midway (`scripts/customer_workflow.py`). The same workflow runs in the fast suite. Progress survives network errors; a file over the limit stays listed with its reason; lists load past 100 items. | No load test beyond 20 files. No per-job memory cap on Windows. No e-mail or folder intake. |
| Accounting export | 15 | 8 | **10** | The approved CSV keeps every decimal (as the accounting CSV did). Formula injection after `;`, a tab or a line break is neutralised in every CSV export. No exponent notation. | **No export has been imported into any accounting product.** No product-specific format exists, and none can until a pilot firm shares its import template. |
| Security and privacy | 15 | 8 | **12** | 19 regression tests (`tests/integration/test_security_hardening.py`) plus a probe of a real server. Covered: API keys turn authentication on; Host allow-list against DNS rebinding; cross-origin write guard; streaming body limit; wrong-key limit; no proxies in local-only mode; redaction on every logger; `/metrics` behind auth; 50 MB ZIP limit; model-name check. Tenant isolation: 39 cross-tenant attempts all answered 404. | No independent security review. Regex patterns from user schemas can be slow. `/docs` loads assets from a CDN. No user accounts. The rate limiter is per process. |
| Installation and usability | 10 | 6 | **7** | `make web-e2e` works on Windows; new `make workflow` and `make acceptance` targets; Windows troubleshooting. Keyboard upload, plain error messages and a guard against leaving with unsaved work (browser tests). | Docker, PostgreSQL and the clean-install acceptance run only in CI, not on Windows. No installer for a firm's PC; setup needs Python or Docker. |
| Commercial | 10 | 2 | **2** | Unchanged: pilot runner, interview script and quickstart exist. | No firm interviewed or signed, no pilot batch scored, price unvalidated, no pilot agreement or data-processing terms. |
| **Total** | **100** | **56** | **68** | | |

Scoring rules: points only for behaviour that a test, benchmark or check ran and passed. The
"before" column was scored with the same rules during the audit, before any fix.

## Workflows verified end to end

| Step | REST API | Web UI | Evidence |
|---|---|---|---|
| Upload an invoice | ✓ | ✓ | workflow check; Playwright `playground`, `batch upload` |
| Extract | ✓ | ✓ | as above |
| Validate (schema and rules) | ✓ | ✓ | workflow check; Playwright playground (rules shown failed after a bad correction, also after a reload) |
| Inspect evidence (page, text, box) | ✓ | ✓ | workflow check; Playwright evidence panel |
| Correct a value (original kept, history logged) | ✓ | ✓ | workflow check; Playwright review spec |
| Approve | ✓ | ✓ | workflow check; Playwright review spec, including a refused approval after someone else's change |
| Export approved JSON and CSV | ✓ | ✓ | workflow check; Playwright review spec |
| Batch upload with progress | ✓ | ✓ | workflow check (7 files, one unreadable); Playwright batches spec |
| Monitor, failed file, retry | ✓ | ✓ | as above |
| Review queue (must-fix and check first) | ✓ | ✓ | workflow check (queue order); Playwright batches spec |
| Duplicates (warning, decision, held back from export) | ✓ | ✓ | workflow check; Playwright accounting spec (a repeated invoice) and batches spec |
| Export the batch (approved CSV and accounting CSV) | ✓ | ✓ | workflow check; Playwright accounting spec (accounting CSV) and batches spec |
| Restart, everything preserved | ✓ | n/a | workflow check restarts the server and compares every result, approval and the original files |

`scripts/customer_workflow.py` ran against a real server (process isolation, default
settings): **35/35 checks passed**. Playwright (Edge, the full suite against the complete
branch): **25 passed**, 2 skipped (the opt-in screenshot specs), 0 failed; the fast test suite: 553 passed, 0 failed.

## Benchmarks

Run on one laptop (8 logical CPUs, no GPU), before (`451b8d6`) and after (this branch). Same
data and settings for both runs. Latency differences reflect machine load, not the code.

| Set | Kind | Documents | Field F1 before | Field F1 after | Changed documents |
|---|---|---|---|---|---|
| Real supplier invoices | real | 0 | not measured | not measured | |
| CORD v2 receipts, test split | **real** (photographed receipts, CC BY 4.0) | 100 | 56.3% | 56.3% | 0 gained, 0 regressed |
| FATURA invoices, test split | third-party synthetic (generated by another team, CC BY 4.0) | 1,250 | 98.6% | 98.6% | 0 fixed, 0 regressed in every field |
| FATURA, 25 held-out layouts | third-party synthetic | 625 | 97.8% | 97.8% | |
| Our invoices and receipts, native PDF | first-party synthetic | 20 | 95.9% | 95.9% | |
| Our invoices, unfamiliar wording | first-party synthetic | 2 | 46.2% | 46.2% | |
| Our documents, scanned (OCR) | first-party synthetic | 8 | 100% | 100% | |

The fixes in this round target inputs these sets do not contain (four-decimal and
three-decimal amounts, space thousands separators, currency codes in running text, ambiguous
dates). They are measured by the regression tests, not by these benchmarks. On FATURA, the
number of correct values flagged for review did not change (25 of 575 tax values, all on
invoices with several tax lines), so the new review reasons add no noise there. Wrong-value
and hallucination rates on our synthetic set stayed at 0%.

## Security findings

Resolved in this round (each with a regression test):

| Finding | Severity | Fix |
|---|---|---|
| API keys did not turn authentication on; any Host header was accepted, so a web page could read every invoice through DNS rebinding | P1 | Keys turn auth on; Host allow-list (default localhost); cross-origin writes refused |
| A chunked upload bypassed the size limit before authentication | P1 | Body counted while it streams; 413 at the limit |
| CSV formula after `;` (`X;=1+1`) ran in spreadsheets using `;` as separator | P1 | Every segment neutralised, cell quoted |
| A system proxy received document text in local-only mode | P1 | Proxies ignored in local-only mode |
| No limit on wrong API keys | P2 | Per-address budget, then 429 |
| `/metrics` public with auth on | P2 | Needs a key |
| Log redaction only on the root logger | P2 | Redacted at record creation, every logger |
| Gemini model name could change the request URL | P2 | Validated |
| Office ZIP could expand to 200 MB | P2 | 50 MB |

Residual risks (documented in [docs/security/THREAT_MODEL.md](security/THREAT_MODEL.md)):
- no independent security audit;
- slow regular expressions from user-supplied schema patterns;
- `/docs` loads its assets from a CDN;
- no per-job memory cap on Windows;
- the wrong-key budget is per client address, so behind a shared proxy one client can briefly block others;
- no user accounts or roles;
- no encryption at rest beyond the disk's own.

## Known limitations

- Accuracy on a firm's own invoices is unknown until a pilot batch is measured
  (`benchmarks/pilot.py` scores one locally).
- An invoice that prints no currency is left out of the accounting CSV until a reviewer sets
  one. The client's default currency is offered, never applied automatically.
- The results page shows checks of corrected values. The extractor's own checks stay in
  `validation`.
- Backups are a copy of the data directory with the server stopped; there is no backup
  command.

## Release blockers for a paid pilot

1. **Accounting import not verified.** At least one export must be imported into the pilot
   firm's accounting product without re-keying. This needs the firm's import template.
2. **No measurement on real invoices.** Score a permissioned pilot batch before quoting
   accuracy to a firm.
3. **CI must pass on this branch**, including the Docker image, PostgreSQL and the clean-install
   acceptance, none of which can run on the development PC: see the checks on the pull request for this branch.
4. **Pilot terms.** A written pilot agreement covering data handling: documents stay on the
   firm's machine, retention, deletion on exit. Founder task, not code.

Not blockers for a supervised pilot, but needed before selling to firms that onboard
themselves:
- staff sign-in with preparer and approver roles;
- a packaged installer;
- supplier memory;
- an import format per accounting product;
- calibrated quality scores.

## Remaining commercial requirements

- Interviews and signed pilots (see [ROADMAP.md](../ROADMAP.md), phases 0–1).
- A validated price. The $299 per month firm offer is a hypothesis.
- Pilot agreement and data-processing terms.
- Support process: who answers, how fast, how a firm reports a wrong value.
- Billing is out of scope until the owner authorises it.

## Verdict

**Ready for a founder-supervised pilot, not for self-serve sales.** That means one to three
firms, each running the product on its own machine, with the founder setting it up and
checking the first exports against the firm's accounting import. Accounting import
(blocker 1) and real-invoice accuracy (blocker 2) can only be closed inside such a pilot. Until
a firm has imported an export and its batch has been measured, no accuracy or time-saving
figure should be quoted to a customer.
