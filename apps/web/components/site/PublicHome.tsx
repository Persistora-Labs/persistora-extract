import Link from "next/link";

import { CodeBlock } from "@/components/CodeBlock";
import { LINKS } from "@/lib/site";

import { SampleDemo } from "./SampleDemo";
import { GitHubIcon } from "./SiteChrome";

// Every claim on this page comes from the README of the repository; keep them in step.
const DOCKER_QUICKSTART = `git clone https://github.com/Persistora-Labs/persistora-extract
cd persistora-extract
docker compose up -d`;

const SOURCE_QUICKSTART = `uv sync
uv run persistora-extract extract tests/fixtures/invoice.pdf --template invoice --format data`;

const FEATURES: { title: string; body: string; status: "Implemented" | "Experimental" }[] = [
  {
    title: "Evidence for every value",
    body: "Each value carries its page, the supporting text and a bounding box, plus a validation status and a quality level that is clearly labelled as a heuristic.",
    status: "Implemented",
  },
  {
    title: "Your schema, validated",
    body: "Templates for invoices, receipts, purchase orders and six more document types, or any JSON Schema. Cross-field rules check that totals add up, line items multiply out and due dates follow issue dates.",
    status: "Implemented",
  },
  {
    title: "Runs on your machine",
    body: "Self-hosted in one container. The default engine (rules, layout and bundled local OCR) needs no AI model, and local-only mode blocks every model request that would leave your machine or private network, unless you turn it off.",
    status: "Implemented",
  },
  {
    title: "API, SDK, CLI and web UI",
    body: "One pipeline behind a REST API, a Python SDK, a command line tool and a web UI. Open source under Apache-2.0.",
    status: "Implemented",
  },
  {
    title: "Optional AI models",
    body: "For harder layouts, a local model (Ollama or an OpenAI-compatible server) or your own OpenAI, Anthropic or Gemini key. Returned values are checked against the document. Not benchmarked yet.",
    status: "Experimental",
  },
];

const CAPABILITIES: { what: string; status: "Implemented" | "Experimental" | "Not yet" }[] = [
  { what: "Upload one document at a time: PDF (text or scanned), PNG, JPEG, DOCX, XLSX, CSV, TXT, HTML", status: "Implemented" },
  { what: "Evidence per value: page, supporting text and bounding box", status: "Implemented" },
  { what: "Corrections that keep the original values (PUT /v1/extractions/{id}/corrections)", status: "Implemented" },
  { what: "JSON and CSV export per document", status: "Implemented" },
  { what: "Extraction with a local or cloud AI model you configure", status: "Experimental" },
  { what: "Batch upload, review queue and approval workflow", status: "Not yet" },
  { what: "Exports to accounting systems", status: "Not yet" },
];

const STATUS_STYLE = {
  Implemented: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  Experimental: "bg-violet-50 text-violet-700 ring-violet-200",
  "Not yet": "bg-zinc-100 text-zinc-600 ring-zinc-200",
};

function StatusLabel({ status }: { status: keyof typeof STATUS_STYLE }) {
  return <span className={`pill shrink-0 ring-1 ${STATUS_STYLE[status]}`}>{status}</span>;
}

export function PublicHome() {
  return (
    <div className="text-zinc-700">
      <section className="pt-10 pb-8 sm:pt-14" aria-labelledby="headline">
        <p className="pill bg-indigo-50 text-indigo-700 ring-1 ring-indigo-100">Open source · self-hosted · alpha</p>
        <h1 id="headline" className="mt-4 max-w-4xl text-4xl font-semibold tracking-tight text-zinc-950 sm:text-5xl lg:text-[3.4rem] lg:leading-[1.1]">
          Turn invoices and receipts into structured data you can verify.
        </h1>
        <p className="mt-5 max-w-2xl text-lg text-zinc-600">
          Persistora Extract reads PDFs, scans and photos and returns validated JSON that matches your schema, with the page, the
          supporting text and the bounding box behind every value. It runs on your own machine, and by default nothing leaves it.
        </p>
        <div className="mt-7 flex flex-wrap items-center gap-3">
          <a href="#sample" className="site-btn-primary" data-testid="cta-try-sample">
            Try a sample
            <span aria-hidden>→</span>
          </a>
          <a href="#run-locally" className="site-btn-secondary" data-testid="cta-run-locally">
            Run locally
          </a>
          <a href={LINKS.repo} className="inline-flex items-center gap-2 px-3 py-2.5 text-sm font-medium text-zinc-700 hover:text-zinc-950">
            <GitHubIcon />
            View on GitHub
          </a>
        </div>
      </section>

      <section id="sample" className="scroll-mt-28 rounded-2xl border border-zinc-200 bg-zinc-50/70 p-4 sm:p-6" aria-labelledby="sample-title">
        <div className="mb-4 max-w-3xl">
          <h2 id="sample-title" className="text-2xl font-semibold tracking-tight text-zinc-950">
            Try a sample
          </h2>
          <p className="mt-1 text-zinc-600">
            Select the total, or any other value, and see exactly where it came from in the original document.
          </p>
        </div>
        <SampleDemo />
      </section>

      <section className="py-14" aria-labelledby="features-title">
        <h2 id="features-title" className="text-2xl font-semibold tracking-tight text-zinc-950">
          What you get
        </h2>
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f) => (
            <div key={f.title} className="rounded-xl border border-zinc-200 bg-white p-5">
              <div className="flex items-start justify-between gap-3">
                <h3 className="font-semibold text-zinc-950">{f.title}</h3>
                <StatusLabel status={f.status} />
              </div>
              <p className="mt-2 text-sm leading-relaxed">{f.body}</p>
            </div>
          ))}
        </div>
      </section>

      <section id="run-locally" className="scroll-mt-28 border-t border-zinc-100 py-14" aria-labelledby="run-title">
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <div className="min-w-0">
            <h2 id="run-title" className="text-2xl font-semibold tracking-tight text-zinc-950">
              Run it locally
            </h2>
            <p className="mt-2">
              To process your own files, run Persistora Extract on your machine. Docker starts the API and the web UI on one port.
              Then open <code className="rounded bg-zinc-100 px-1 text-sm">http://localhost:8000</code>, click a sample, and try your
              own document in the Playground.
            </p>
            <CodeBlock code={DOCKER_QUICKSTART} label="Docker quickstart" className="mt-4" />
            <p className="mt-4 text-sm">
              From source instead (Python 3.11 to 3.13 and{" "}
              <a href="https://docs.astral.sh/uv/" className="text-indigo-700 underline underline-offset-2">
                uv
              </a>
              ):
            </p>
            <CodeBlock code={SOURCE_QUICKSTART} label="Run from source" className="mt-2" />
            <p className="mt-3 text-xs text-zinc-500">
              The packages are not on PyPI yet. Configuration: copy <code>.env.example</code> to <code>.env</code>.
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <Link href="/quickstart/" className="site-btn-primary" data-testid="open-quickstart">
                Full quickstart
              </Link>
              <a href={LINKS.readme} className="site-btn-secondary">
                README
              </a>
            </div>
          </div>
          <div>
            <h3 className="text-lg font-semibold text-zinc-950">What works today</h3>
            <ul className="mt-3 divide-y divide-zinc-100 rounded-xl border border-zinc-200 bg-white text-sm" data-testid="capabilities">
              {CAPABILITIES.map((c) => (
                <li key={c.what} className="flex items-start justify-between gap-3 px-4 py-2.5">
                  <span>{c.what}</span>
                  <StatusLabel status={c.status} />
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section className="border-t border-zinc-100 py-14" aria-labelledby="accuracy-title">
        <h2 id="accuracy-title" className="text-2xl font-semibold tracking-tight text-zinc-950">
          How accurate is it?
        </h2>
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          <div className="rounded-xl border border-zinc-200 bg-white p-5">
            <h3 className="font-semibold text-zinc-950">Real receipts</h3>
            <p className="mt-2 text-sm leading-relaxed">
              On 100 photographed Indonesian receipts (the public CORD v2 test split), the default local pipeline scores an F1 of
              56.0% over all scored fields, and 68.6% on the total. These figures apply to this receipt type only.
            </p>
            <a href={LINKS.benchmarksReceipts} className="mt-3 inline-block text-sm font-medium text-indigo-700 underline underline-offset-2">
              Method and failures: CORD_RECEIPTS.md
            </a>
          </div>
          <div className="rounded-xl border border-zinc-200 bg-white p-5">
            <h3 className="font-semibold text-zinc-950">Invoices</h3>
            <p className="mt-2 text-sm leading-relaxed">
              No real invoices have been measured yet. The other benchmarks use synthetic documents generated by the same team that
              wrote the rules, and the engine misses many fields on layouts with unfamiliar label wording, where it leaves them empty
              rather than guessing.
            </p>
            <a href={LINKS.benchmarksSynthetic} className="mt-3 inline-block text-sm font-medium text-indigo-700 underline underline-offset-2">
              Synthetic benchmark: LATEST.md
            </a>
          </div>
        </div>
        <p className="mt-4 text-sm">
          Quality scores are heuristics, not calibrated probabilities. All results:{" "}
          <a href={LINKS.benchmarks} className="text-indigo-700 underline underline-offset-2">
            benchmarks/results
          </a>
          .
        </p>
      </section>

      <section className="border-t border-zinc-100 pt-14" aria-labelledby="links-title">
        <h2 id="links-title" className="text-2xl font-semibold tracking-tight text-zinc-950">
          Learn more
        </h2>
        <div className="mt-6 grid gap-4 sm:grid-cols-3">
          {[
            { href: LINKS.repo, title: "Repository", body: "Source code, issues and releases on GitHub." },
            { href: LINKS.docs, title: "Documentation", body: "Architecture, REST API, configuration, security and troubleshooting." },
            { href: LINKS.benchmarks, title: "Benchmark results", body: "Methods, numbers and known failures, including the real-receipt run." },
          ].map((l) => (
            <a
              key={l.title}
              href={l.href}
              className="group rounded-xl border border-zinc-200 bg-white p-5 transition hover:border-indigo-300 hover:shadow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600"
            >
              <span className="font-semibold text-zinc-950 group-hover:text-indigo-700">
                {l.title} <span aria-hidden>→</span>
              </span>
              <span className="mt-1 block text-sm">{l.body}</span>
            </a>
          ))}
        </div>
      </section>
    </div>
  );
}
