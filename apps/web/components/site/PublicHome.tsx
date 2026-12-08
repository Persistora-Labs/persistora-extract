import Link from "next/link";

import { CodeBlock } from "@/components/CodeBlock";
import { LINKS, RELEASE, SITE_URL } from "@/lib/site";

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
  "Duplicate warnings and a generic accounting CSV (no import into an accounting product verified yet)",
];

/**
 * The public home page. On the website (GitHub Pages) it is the whole site; a self-hosted server
 * shows it to visitors it does not let in (`hosted`), with a way to sign in. Either way the demo
 * is precomputed: it calls no API and uploads nothing.
 */
export function PublicHome({ hosted = false }: { hosted?: boolean }) {
  return (
    <div data-testid="public-home">
      {!hosted && <link rel="canonical" href={SITE_URL} />}
      <section className="site-container pt-10 pb-10 sm:pt-14 sm:pb-12" aria-labelledby="headline">
        <h1
          id="headline"
          className="max-w-3xl text-4xl font-semibold tracking-tight text-balance text-slate-950 sm:text-5xl sm:leading-[1.1]"
        >
          Invoice data you can trace back to the page.
        </h1>
        <p className="mt-5 max-w-2xl text-lg leading-relaxed text-slate-600">
          Persistora Extract turns invoices and receipts (PDFs, scans and photos) into validated JSON, and shows the page, text
          and box behind every value. It is open source and runs on your own machine, for bookkeepers who review supplier
          invoices and developers who build on the API.
        </p>
        <div className="mt-8 flex flex-wrap items-center gap-3">
          <a href="#demo" className="site-btn-primary" data-testid="cta-try-demo">
            Try a sample invoice
            <span aria-hidden>↓</span>
          </a>
          <a href="#run-locally" className="site-btn-secondary" data-testid="cta-run-locally">
            Run locally
          </a>
        </div>
        {hosted && (
          <p className="mt-5 text-sm text-slate-600" data-testid="hosted-sign-in">
            Uploads, clients, batches and review on this server are for its workspace users.{" "}
            <Link href="/sign-in/" className="site-focus rounded-sm font-medium text-indigo-700 underline underline-offset-2">
              Sign in with an API key
            </Link>
          </p>
        )}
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
        </div>
      </section>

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
              <p className="text-3xl font-semibold tracking-tight text-slate-950">56.0%</p>
              <h3 className="mt-1 font-semibold text-slate-950">F1 on real receipts</h3>
              <p className="mt-2 text-sm leading-relaxed">
                100 photographed Indonesian receipts (CORD v2 test split), default local pipeline, all scored fields; 68.6% on the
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
