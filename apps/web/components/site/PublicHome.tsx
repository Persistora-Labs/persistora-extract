"use client";

import Link from "next/link";
import { useEffect } from "react";

import { CodeBlock } from "@/components/CodeBlock";
import { usePilotContact, usePublicInfo } from "@/lib/pilot";
import { LINKS, RELEASE, SITE_URL, withBase } from "@/lib/site";

import { ReviewDemo } from "./ReviewDemo";
import { SampleDemo } from "./SampleDemo";

// Every claim on this page comes from the README, the release notes or the benchmark results in
// the repository; keep them in step. The install commands are pinned to RELEASE.
const DOCKER_QUICKSTART = `git clone --branch ${RELEASE} https://github.com/Persistora-Labs/persistora-extract
cd persistora-extract
docker compose up -d`;

const SOURCE_QUICKSTART = `uv sync
uv run persistora-extract extract tests/fixtures/invoice.pdf --template invoice --format data`;

const TRACE_STEPS = [
  ["Select a value", "Pick the total, or any other field or line-item cell."],
  ["See it on the page", "A box marks the exact spot in the original document."],
  ["Check the source text", "A close-up shows the text the value was read from, with its validation status."],
];

const FEATURES = [
  {
    title: "Evidence for every value",
    body: "Each value carries its page, the supporting text and a bounding box, so a reviewer can check it in seconds.",
  },
  {
    title: "Checked against your schema",
    body: "Nine templates or any JSON Schema, plus cross-field rules: totals add up, line items multiply out, due dates follow issue dates.",
  },
  {
    title: "Runs on your machine",
    body: "One container. Rules, layout analysis and bundled local OCR need no AI model, and local-only mode blocks outbound model calls by default.",
  },
  {
    title: "API, SDK, CLI and web UI",
    body: "One pipeline behind a REST API, a Python SDK, a command-line tool and a web UI. Apache-2.0.",
  },
];

const IN_RELEASE = [
  "PDF (text or scanned), PNG, JPEG, DOCX, XLSX, CSV, TXT and HTML",
  "Evidence, schema validation and cross-field rules for every value",
  "Corrections that keep the original values; JSON and CSV export",
  "Optional local or cloud AI models you configure (experimental, not benchmarked)",
];

const FOR_BOOKKEEPERS = [
  "Invoice review, correction and approval",
  "Monthly batches per client with a review queue",
  "Duplicate warnings and a generic CSV export (no import into an accounting product verified yet)",
];

/** A bookkeeper's review, step by step: what the hosted workspace does with a client's batch. */
const WORKFLOW = [
  ["Upload a client's batch", "Drop a month of supplier invoices (PDFs, scans, photos) into a batch for one client. A file that cannot be read is listed with the reason and can be retried."],
  ["Check against the source", "Every value links to its page, text and box. The review queue puts must-fix and check items first."],
  ["Fix the exceptions", "Correct a misread value or enter one the invoice does not print. The original is kept, every change is logged, and possible duplicates are flagged."],
  ["Approve the bill", "Approve per invoice, with the reviewer's name. Changing a value afterwards withdraws the approval."],
  ["Export for import", "Download the approved bills as a generic CSV. Only approved bills are included; anything left out is listed with the reason."],
];

const PILOT_STEPS = [
  "A private workspace for your firm on the hosted service: you invite your reviewers and choose who prepares, who approves and which clients each person sees.",
  "About 30 supplier invoices you are permitted to share, from one client, reviewed with us on hand.",
  "We map the export to your accounting product's bill import template and test the import in a test company, never in your live books.",
  "The pilot passes when the approved bills import without retyping and the bill count, amounts and currencies reconcile.",
];

const PILOT_NEEDS = [
  "Your accounting product and plan, and the country of the company file",
  "A blank bill import template from that product, or a file you imported before",
  "Permission to process about 30 invoices of one client",
  "Who reviews and approves bills at your firm",
];

const LINK = "site-focus rounded-sm font-medium text-indigo-700 underline underline-offset-2";

/**
 * The public home page. On the website (GitHub Pages) it is the whole site; a hosted server shows
 * it to visitors it does not let in (`hosted`), with the way into the workspace. It leads with the
 * bookkeeping workflow. The demos are precomputed and run in the browser: they call no workspace
 * API and upload nothing.
 */
export function PublicHome({ hosted = false }: { hosted?: boolean }) {
  const workspaceHref = hosted ? "/sign-in/" : LINKS.hostedSignIn;
  useScrollToHash();
  return (
    <div data-testid="public-home">
      {!hosted && <link rel="canonical" href={SITE_URL} />}
      <section className="site-container pt-10 pb-10 sm:pt-14 sm:pb-12" aria-labelledby="headline">
        <p className="site-eyebrow">For bookkeeping firms · supervised pilots</p>
        <h1
          id="headline"
          className="mt-2 max-w-3xl text-4xl font-semibold tracking-tight text-balance text-slate-950 sm:text-5xl sm:leading-[1.1]"
        >
          Supplier invoices to approved bills, checked against the source.
        </h1>
        <p className="mt-5 max-w-2xl text-lg leading-relaxed text-slate-600">
          Upload a client&apos;s batch of supplier invoices. Persistora Extract reads each one, flags what needs a look and links every
          value to the spot on the page it came from. Your team fixes the exceptions, approves the bills and exports them for your
          accounting system.
        </p>
        <div className="mt-8 flex flex-wrap items-center gap-3">
          <PilotButton testId="cta-request-pilot" />
          {hosted ? (
            <Link href={workspaceHref} className="site-btn-secondary" data-testid="cta-open-workspace">
              Open your workspace
            </Link>
          ) : (
            <a href={workspaceHref} className="site-btn-secondary" data-testid="cta-open-workspace">
              Open your workspace
            </a>
          )}
          <a href="#demo" className="site-focus rounded-sm px-2 py-2 text-sm font-medium text-indigo-700 underline underline-offset-2" data-testid="cta-try-demo">
            Try the sample invoice <span aria-hidden>↓</span>
          </a>
        </div>
        <p className="mt-3 text-sm text-slate-600" data-testid="workspace-hint">
          {hosted
            ? "Invited firms sign in with the e-mail and password they chose from their invitation link."
            : "Invited firms sign in on the hosted service with the e-mail and password they chose from their invitation link."}{" "}
          <a href={withBase("/guide/")} className={LINK} data-testid="hero-guide">
            Bookkeeper guide
          </a>
        </p>
        <UploadsNotice hosted={hosted} />
      </section>

      <section id="workflow" className="scroll-mt-28 border-t border-slate-200 py-12 sm:py-14" aria-labelledby="workflow-title">
        <div className="site-container">
          <h2 id="workflow-title" className="site-h2 max-w-2xl">
            How a batch goes from upload to your accounting system
          </h2>
          <ol className="mt-8 grid gap-6 sm:grid-cols-2 lg:grid-cols-5" data-testid="workflow-steps">
            {WORKFLOW.map(([title, body], i) => (
              <li key={title} className="border-t-2 border-indigo-600 pt-4">
                <span className="text-xs font-semibold text-indigo-700">Step {i + 1}</span>
                <span className="mt-1 block font-semibold text-slate-950">{title}</span>
                <span className="mt-2 block text-sm leading-relaxed text-slate-600">{body}</span>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section id="demo" className="scroll-mt-28 border-y border-slate-200 bg-slate-50 py-10 sm:py-14" aria-labelledby="demo-title">
        {/* id="sample": the demo's anchor before it was renamed, kept so old links still land here. */}
        <div id="sample" className="site-container scroll-mt-28">
          <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-4">
            <div className="max-w-xl">
              <p className="site-eyebrow">Interactive demo · sample data</p>
              <h2 id="demo-title" className="site-h2 mt-1">
                Trace a value back to its source
              </h2>
            </div>
            <ol className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-3 lg:max-w-2xl" data-testid="trace-steps">
              {TRACE_STEPS.map(([title, body], i) => (
                <li key={title} className="flex gap-2.5">
                  <span
                    aria-hidden
                    className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-indigo-600 text-xs font-semibold text-white"
                  >
                    {i + 1}
                  </span>
                  <span>
                    <span className="block font-semibold text-slate-900">{title}</span>
                    <span className="text-slate-600">{body}</span>
                  </span>
                </li>
              ))}
            </ol>
          </div>
          <div className="mt-6">
            <SampleDemo />
          </div>
          <div className="mt-12 max-w-2xl" id="review-demo">
            <h2 className="site-h2" id="review-demo-title">
              Then fix, approve and export the bill
            </h2>
            <p className="mt-2 leading-relaxed">
              The same invoice, as a reviewer finishes it: confirm the supplier the engine was unsure of, enter the currency the invoice
              does not print and the expense account, approve, and download the export. It runs in this browser; nothing is saved or sent.
            </p>
          </div>
          <div className="mt-5" aria-labelledby="review-demo-title" role="region">
            <ReviewDemo />
          </div>
        </div>
      </section>

      <section id="request-pilot" className="scroll-mt-28 py-14 sm:py-20" aria-labelledby="pilot-title">
        <div className="site-container grid grid-cols-1 gap-10 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
          <div className="min-w-0">
            <p className="site-eyebrow">Supervised pilot</p>
            <h2 id="pilot-title" className="site-h2 mt-1">
              Try it on one client&apos;s real invoices
            </h2>
            <ul className="mt-5 space-y-3">
              {PILOT_STEPS.map((item) => (
                <li key={item} className="flex gap-2.5">
                  <CheckIcon />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
            <div className="mt-7 flex flex-wrap items-center gap-3">
              <PilotButton testId="pilot-request" showMissing />
            </div>
          </div>
          <div className="min-w-0 rounded-xl border border-slate-200 bg-slate-50 p-6 text-sm">
            <h3 className="text-base font-semibold text-slate-950">What we will ask you for</h3>
            <ul className="mt-3 list-disc space-y-2 pl-5" data-testid="pilot-needs">
              {PILOT_NEEDS.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
            <p className="mt-4 text-slate-600">
              Please do not e-mail invoices. They are uploaded to your firm&apos;s own workspace once it exists. The export is a generic CSV
              until an import into your accounting product has been checked.{" "}
              <a href={LINKS.accountingImport} className={LINK}>
                How the import is verified
              </a>
            </p>
          </div>
        </div>
      </section>

      <FirstBatch />

      <section className="site-container py-14 sm:py-20" aria-labelledby="features-title">
        <h2 id="features-title" className="site-h2 max-w-2xl">
          Built for checking, not blind trust
        </h2>
        <dl className="mt-8 grid gap-x-8 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
          {FEATURES.map((f) => (
            <div key={f.title} className="border-t-2 border-indigo-600 pt-4">
              <dt className="font-semibold text-slate-950">{f.title}</dt>
              <dd className="mt-2 text-sm leading-relaxed text-slate-600">{f.body}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section id="run-locally" className="scroll-mt-28 border-t border-slate-200 py-14 sm:py-20" aria-labelledby="run-title">
        <div className="site-container grid grid-cols-1 gap-10 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
          <div className="min-w-0">
            <p className="site-eyebrow">Your documents stay on your machine</p>
            <h2 id="run-title" className="site-h2 mt-1">
              Run it locally
            </h2>
            <p className="mt-3 leading-relaxed">
              Docker starts the API and the web UI on one port. Then open{" "}
              <code className="rounded bg-slate-100 px-1 text-sm text-slate-800">http://localhost:8000</code>, open a sample, and
              try your own document in the Playground.
            </p>
            <CodeBlock code={DOCKER_QUICKSTART} label="Docker quickstart" caption="Terminal · Docker" className="mt-4" />
            <p className="mt-5 text-sm">
              Or from source, with Python 3.11 to 3.13 and{" "}
              <a href="https://docs.astral.sh/uv/" className="site-focus rounded-sm text-indigo-700 underline underline-offset-2">
                uv
              </a>
              , in the same clone:
            </p>
            <CodeBlock code={SOURCE_QUICKSTART} label="Run from source" caption="Terminal · from source" className="mt-2" />
            <div className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-3">
              <Link href="/quickstart/" className="site-btn-primary" data-testid="open-quickstart">
                Full quickstart
              </Link>
              <a href={LINKS.releaseNotes} className="site-focus rounded-sm text-sm font-medium text-indigo-700 underline underline-offset-2">
                {RELEASE} release notes
              </a>
            </div>
          </div>
          <div className="min-w-0 text-sm" data-testid="capabilities">
            <h3 className="text-base font-semibold text-slate-950">In release {RELEASE}</h3>
            <ul className="mt-3 space-y-2">
              {IN_RELEASE.map((item) => (
                <li key={item} className="flex gap-2.5">
                  <CheckIcon />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
            <h3 className="mt-7 text-base font-semibold text-slate-950">For bookkeeping firms</h3>
            <ul className="mt-3 space-y-2">
              {FOR_BOOKKEEPERS.map((item) => (
                <li key={item} className="flex gap-2.5">
                  <CheckIcon />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
            <p className="mt-4">
              <a href={LINKS.bookkeeping} className="site-focus rounded-sm font-medium text-indigo-700 underline underline-offset-2">
                Bookkeeping quickstart
              </a>
              {" · "}
              <a href={LINKS.changelog} className="site-focus rounded-sm font-medium text-indigo-700 underline underline-offset-2">
                Changelog
              </a>
            </p>
          </div>
        </div>
      </section>

      <section className="border-t border-slate-200 bg-slate-50 py-14 sm:py-20" aria-labelledby="accuracy-title">
        <div className="site-container">
          <h2 id="accuracy-title" className="site-h2">
            How accurate is it?
          </h2>
          <p className="mt-3 max-w-2xl leading-relaxed">
            Measured, with the method and the failures published. Quality scores in the output are heuristics, not calibrated
            probabilities, so review values before you use them.
          </p>
          <div className="mt-8 grid gap-6 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-6">
              <p className="text-3xl font-semibold tracking-tight text-slate-950">56.3%</p>
              <h3 className="mt-1 font-semibold text-slate-950">F1 on real receipts</h3>
              <p className="mt-2 text-sm leading-relaxed">
                100 photographed Indonesian receipts (CORD v2 test split), default local pipeline, all scored fields; 71.4% on the
                total. These figures apply to this receipt type only.
              </p>
              <a href={LINKS.benchmarksReceipts} className="site-focus mt-3 inline-block rounded-sm text-sm font-medium text-indigo-700 underline underline-offset-2">
                Method and failures
              </a>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-6">
              <p className="text-3xl font-semibold tracking-tight text-slate-950">Not yet measured</p>
              <h3 className="mt-1 font-semibold text-slate-950">Real supplier invoices</h3>
              <p className="mt-2 text-sm leading-relaxed">
                The invoice benchmarks use synthetic documents. On layouts with unfamiliar label wording the engine misses fields
                and leaves them empty rather than guessing.
              </p>
              <a href={LINKS.benchmarksSynthetic} className="site-focus mt-3 inline-block rounded-sm text-sm font-medium text-indigo-700 underline underline-offset-2">
                Synthetic benchmark
              </a>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}

function CheckIcon() {
  return (
    <svg aria-hidden viewBox="0 0 20 20" className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" fill="none" stroke="currentColor" strokeWidth="2.5">
      <path d="m4.5 10.5 3.5 3.5 7.5-8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/**
 * Scroll to the section named in the address (#request-pilot) once the page is on screen. A hosted
 * server renders this page only after it has asked the API who the visitor is, which is after the
 * browser looked for the anchor and gave up, so a link from the website would land at the top.
 */
function useScrollToHash() {
  useEffect(() => {
    let id = "";
    try {
      id = decodeURIComponent(window.location.hash.slice(1));
    } catch {
      return; // a malformed address: stay at the top
    }
    if (id) document.getElementById(id)?.scrollIntoView();
  }, []);
}

/** "Request a pilot": the operator's contact (PERSISTORA_PILOT_CONTACT); on the website, the hosted service's pilot section. */
const FIRST_BATCH = [
  ["Set up your sign-in", "Open the invitation link we send the firm's owner and choose a password."],
  ["Invite a reviewer", "On Team, invite colleagues as preparer or approver, for every client or some."],
  ["Add a client and upload", "Create the client, then drop a month of supplier invoices into a batch."],
  ["Check and correct", "Every value links to its spot on the page; fix the exceptions."],
  ["Approve", "Approvers approve each bill; changing a value withdraws the approval."],
  ["Export and import", "Download the approved bills and import them into a test company first."],
];

/** The customer path in six steps, the guide, the sample batch, verified formats and pricing. */
function FirstBatch() {
  return (
    <section id="first-batch" className="scroll-mt-28 border-t border-slate-200 py-14 sm:py-20" aria-labelledby="first-batch-title">
      <div className="site-container">
        <p className="site-eyebrow">Bookkeeper quickstart</p>
        <h2 id="first-batch-title" className="site-h2 mt-1 max-w-2xl">
          Your first batch, from invitation to import
        </h2>
        <ol className="mt-8 grid gap-6 sm:grid-cols-2 lg:grid-cols-3" data-testid="first-batch-steps">
          {FIRST_BATCH.map(([title, body], i) => (
            <li key={title} className="flex gap-3">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-indigo-700 text-sm font-semibold text-white">{i + 1}</span>
              <span>
                <span className="block font-semibold text-slate-950">{title}</span>
                <span className="mt-1 block text-sm text-slate-600">{body}</span>
              </span>
            </li>
          ))}
        </ol>
        <div className="mt-8 flex flex-wrap items-center gap-3">
          <a href={withBase("/guide/")} className="site-btn-primary" data-testid="open-guide">
            Read the bookkeeper guide
          </a>
          <a href={withBase("/samples/batch/sample-supplier-invoices.zip")} className="site-btn-secondary" download data-testid="home-sample-batch">
            Download a sample batch (6 fictional invoices)
          </a>
        </div>
        <dl className="mt-10 grid gap-6 text-sm sm:grid-cols-3" data-testid="first-batch-facts">
          <div>
            <dt className="font-semibold text-slate-950">Accounting import formats</dt>
            <dd className="mt-1 text-slate-600">
              Generic accounting CSV and our approved-invoices CSV. No accounting product&apos;s import is verified yet: we verify yours in a
              test company during your pilot.
            </dd>
          </div>
          <div>
            <dt className="font-semibold text-slate-950">Support</dt>
            <dd className="mt-1 text-slate-600">
              Report a wrong value, ask for a copy of your data or close your account:{" "}
              <a href={withBase("/guide/#support")} className={LINK}>
                how
              </a>
              .
            </dd>
          </div>
          <div>
            <dt className="font-semibold text-slate-950">Pricing</dt>
            <dd className="mt-1 text-slate-600" data-testid="pricing">
              Contact us. Pilots are agreed with each firm.
            </dd>
          </div>
        </dl>
      </div>
    </section>
  );
}

function PilotButton({ testId, showMissing = false }: { testId: string; showMissing?: boolean }) {
  const contact = usePilotContact();
  if (contact.state === "ready") {
    return (
      <a
        href={contact.href}
        className="site-btn-primary"
        data-testid={testId}
        {...(contact.external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
      >
        Request a pilot
      </a>
    );
  }
  if (contact.state === "none" && showMissing) {
    return (
      <p className="text-sm text-slate-600" data-testid={`${testId}-unavailable`}>
        Pilot requests are not open on this server yet.
      </p>
    );
  }
  return null;
}

/** Where real invoices go: the hosted service (stated with this server's own settings), never this page. */
function UploadsNotice({ hosted }: { hosted: boolean }) {
  const info = usePublicInfo();
  if (!hosted) {
    return (
      <p className="mt-6 max-w-2xl rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm leading-relaxed text-slate-700" data-testid="uploads-notice">
        <strong className="font-semibold text-slate-900">This page uses fictional sample data and uploads nothing.</strong> Invited firms upload
        real invoices to the hosted service at{" "}
        <a href={LINKS.hostedSignIn} className={LINK}>
          {new URL(LINKS.hostedSignIn).host}
        </a>
        , where they are stored and processed. Developers can also{" "}
        <a href="#run-locally" className={LINK}>
          run it on their own machine
        </a>
        .
      </p>
    );
  }
  const days = info && info.retention_hours > 0 ? Math.round((info.retention_hours / 24) * 10) / 10 : null;
  return (
    <p className="mt-6 max-w-2xl rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm leading-relaxed text-slate-700" data-testid="uploads-notice">
      <strong className="font-semibold text-slate-900">Real uploads go to this hosted service.</strong> When an invited firm uploads invoices in its
      workspace, the files are sent to this server, stored here and read here
      {info?.local_only ? " with local OCR; no cloud AI service sees them" : ""}. They are kept{" "}
      {days ? `for ${days} days, or until you delete them` : "until you delete them"}. Each firm&apos;s workspace is separate. The sample on this
      page is precomputed and uploads nothing.
    </p>
  );
}
