"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useState } from "react";

import { JobStatus } from "@/components/JobStatus";
import { ResultViewer } from "@/components/ResultViewer";
import { ErrorBox, Reconnecting } from "@/components/ui";
import { useAccess } from "@/lib/access";
import { api, errorText } from "@/lib/api";
import { useAsync, useExtraction } from "@/lib/hooks";
import { PUBLIC_SITE } from "@/lib/site";

// Loaded on demand so the self-hosted app never downloads the website's page and sample data.
const PublicHome = dynamic(() => import("@/components/site/PublicHome").then((m) => m.PublicHome));

const SAMPLE_LABELS: Record<string, string> = {
  "invoice-classic": "Invoice · native PDF",
  "invoice-eu": "Invoice · EU formats",
  "invoice-scanned": "Invoice · scanned photo (OCR)",
  "purchase_order-standard": "Purchase order · PDF",
  "receipt-scanned": "Receipt · scanned (OCR)",
};

const STEPS = [
  ["Upload", "Content-based type detection, size and page limits, decompression-bomb checks."],
  ["Parse + OCR", "Text with word positions from PDFs; bundled local OCR for scans and photos."],
  ["Extract", "Templates or your JSON Schema. Deterministic rules, a local model, or your own cloud key."],
  ["Validate", "JSON Schema plus cross-field rules (totals add up, dates in order). Values are never silently changed."],
  ["Review + export", "Every value links to its page, text and box. Correct, then export JSON or CSV."],
];

const FEATURES = [
  ["Runs on your infrastructure", "One container or `pip install`. Documents stay on your server; local-only mode blocks outbound AI calls by default."],
  ["Evidence for every value", "Page number, supporting text and bounding box, so reviewers can check a value in seconds."],
  ["Honest quality signals", "Per-field heuristic quality from method, OCR confidence, grounding and validation. Labelled as heuristic, not as calibrated confidence."],
  ["Schema-driven", "Nine versioned templates, or any JSON Schema with aliases and cross-field rules."],
  ["API, SDK and CLI", "REST API with idempotency keys, pagination and async jobs; Python SDK; a CLI for batch scripts."],
  ["Open source", "Apache-2.0. No GPL or AGPL code in the core; every dependency licence is reviewed and documented."],
];

const REPO = "https://github.com/Persistora-Labs/persistora-extract";

const INTEGRATION: { label: string; code: string }[] = [
  {
    label: "Python SDK",
    code: `from persistora_extract_sdk import PersistoraClient

with PersistoraClient("http://localhost:8000") as client:
    result = client.extract_file("invoice.pdf", template="invoice")
    print(result["data"]["total_amount"])`,
  },
  {
    label: "REST API",
    code: `curl -F file=@invoice.pdf http://localhost:8000/v1/documents
curl -H 'Content-Type: application/json' \\
  -d '{"document_id": "<id>", "template": "invoice"}' \\
  http://localhost:8000/v1/extractions
curl http://localhost:8000/v1/extractions/<job>/result`,
  },
  {
    label: "CLI",
    code: `# from a clone of the repository (PyPI package not published yet)
pip install .
persistora-extract extract invoice.pdf --template invoice --format data`,
  },
];

// Facts only: deployment and pricing as published by each vendor (docs/MARKET_RESEARCH.md, accessed 2026-12-05).
const COMPARISON: { row: string; ours: string; cloud: string; hosted: string; oss: string }[] = [
  {
    row: "Where documents are processed",
    ours: "Your machine or server, by default",
    cloud: "Provider cloud (Azure also offers containers, with approval and a commitment)",
    hosted: "Vendor cloud; VPC or on-prem on enterprise contracts",
    oss: "Your machine",
  },
  {
    row: "Output",
    ours: "Your schema as validated JSON, with evidence per field",
    cloud: "Text, layout and prebuilt document models",
    hosted: "Parsed documents and schema extraction",
    oss: "Parsed text, layout and tables; extraction into your schema is up to you",
  },
  {
    row: "Works with no AI model",
    ours: "Yes: rules, layout and local OCR",
    cloud: "Not applicable (managed models)",
    hosted: "No",
    oss: "Yes (parsing)",
  },
  {
    row: "Maturity",
    ours: "Beta. Measured on synthetic documents and one set of real receipts",
    cloud: "Production services",
    hosted: "Production services",
    oss: "Established projects with large communities",
  },
  {
    row: "Published price",
    ours: "Free (Apache-2.0); you pay for your own compute and any model key you add",
    cloud: "From about $1.50 per 1,000 pages for OCR; prebuilt extraction about $10 per 1,000 pages",
    hosted: "Per page or credit, with free allowances",
    oss: "Free (check each licence and model weights licence)",
  },
];

export default function Home() {
  // The public website has no API: it shows a precomputed sample instead of running one.
  return PUBLIC_SITE ? <PublicHome /> : <AppHome />;
}

/**
 * The self-hosted app's home page. A visitor the server does not let in (authentication on, no
 * valid API key in this browser) gets the public home page with the precomputed sample: it calls
 * no workspace endpoint and offers no upload. Everyone else gets the workspace home page.
 */
function AppHome() {
  const { access, settings } = useAccess();
  if (access === "checking") return null;
  if (access === "signed_out") return <PublicHome hosted />;
  // A server that requires keys is a hosted or shared workspace: a signed-in bookkeeper starts
  // from the workflow. A local install without authentication keeps the developer home page.
  if (access === "workspace" && settings?.auth_enabled) return <WorkspaceHome />;
  return <SelfHostedHome />;
}

const WORKSPACE_STEPS: { title: string; body: string; href: string; action: string }[] = [
  { title: "Add the client", body: "One client per company you keep books for, with its default currency.", href: "/clients/", action: "Clients" },
  {
    title: "Upload a batch",
    body: "A batch per client and period. Drop in the month's supplier invoices; failed files show the reason and a retry.",
    href: "/batches/",
    action: "Batches",
  },
  {
    title: "Review from the queue",
    body: "Open the batch: must-fix and check items come first. Each value links to its spot on the page; fix what is wrong.",
    href: "/batches/",
    action: "Open a batch",
  },
  { title: "Approve", body: "Enter the account code first, then approve each invoice with your name. A change after approval withdraws it.", href: "/batches/", action: "Open a batch" },
  {
    title: "Export",
    body: "In the batch, download the generic CSV of approved bills. Anything left out is listed with the reason.",
    href: "/batches/",
    action: "Open a batch",
  },
];

/** The home page of a signed-in user on a server that requires API keys (the hosted service). */
function WorkspaceHome() {
  return (
    <div className="py-10" data-testid="workspace-home">
      <h1 className="text-3xl font-semibold tracking-tight text-slate-900">Your workspace</h1>
      <p className="mt-2 max-w-2xl text-slate-600">
        From a client&apos;s supplier invoices to approved bills, in five steps. Everything you upload here is stored and processed on this
        server, separately from every other firm.
      </p>
      <div className="mt-5 flex flex-wrap gap-3">
        <Link href="/batches/" className="btn-primary px-5 py-2.5" data-testid="workspace-open-batches">
          Open batches
        </Link>
        <Link href="/clients/" className="btn-secondary px-5 py-2.5">
          Clients
        </Link>
      </div>
      <ol className="mt-8 grid gap-3 md:grid-cols-5" data-testid="workspace-steps">
        {WORKSPACE_STEPS.map((s, i) => (
          <li key={s.title} className="card flex flex-col p-4">
            <div className="text-xs font-semibold text-brand-600">Step {i + 1}</div>
            <div className="mt-1 font-medium text-slate-900">{s.title}</div>
            <p className="mt-1 flex-1 text-sm text-slate-600">{s.body}</p>
            <Link href={s.href} className="mt-3 text-sm text-brand-700 underline">
              {s.action}
            </Link>
          </li>
        ))}
      </ol>
      <p className="mt-6 text-sm text-slate-600">
        The export is a generic CSV until an import into your accounting product has been checked with your firm&apos;s template. The developer
        tools (playground, templates, API) are in the menu.
      </p>
    </div>
  );
}

function SelfHostedHome() {
  const samples = useAsync(() => api.samples(), []);
  const [running, setRunning] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const job = useExtraction(jobId);

  async function runSample(name: string, template: string) {
    setError(null);
    setRunning(name);
    setJobId(null);
    try {
      const doc = await api.createSample(name);
      const ext = await api.createExtraction({ document_id: doc.id, template });
      setJobId(ext.id);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setRunning(null);
    }
  }

  return (
    <div>
      <section className="pt-14 pb-10 text-center">
        <p className="pill mx-auto bg-brand-50 text-brand-700">Open source · self-hosted · beta</p>
        <h1 className="mx-auto mt-4 max-w-3xl text-4xl font-semibold tracking-tight text-slate-900 sm:text-5xl">
          Any document. Structured data. Your infrastructure.
        </h1>
        <p className="mx-auto mt-4 max-w-2xl text-lg text-slate-600">
          Turn PDFs, scans and business documents into validated JSON, with evidence for every value. Run it locally, with your own models
          or your own cloud keys.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <Link href="/playground/" className="btn-primary px-5 py-2.5">
            Open the playground
          </Link>
          <Link href="/quickstart/" className="btn-secondary px-5 py-2.5">
            Quickstart
          </Link>
          <a href={REPO} className="btn-secondary px-5 py-2.5">
            GitHub
          </a>
        </div>
      </section>

      <section className="card p-5" aria-labelledby="demo">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 id="demo" className="text-lg font-semibold text-slate-900">
              Try it on a sample
            </h2>
            <p className="text-sm text-slate-600">
              Fictional documents bundled with the server. This runs the real pipeline on this server; nothing is pre-computed.
            </p>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-2" data-testid="samples">
          {(samples.data ?? []).map((s) => (
            <button
              key={s.name}
              className="btn-secondary"
              disabled={!!running || job.extraction?.status === "running" || job.extraction?.status === "queued"}
              onClick={() => runSample(s.name, s.template)}
              data-testid={`sample-${s.name}`}
            >
              {running === s.name ? "Uploading…" : (SAMPLE_LABELS[s.name] ?? s.name)}
            </button>
          ))}
          {samples.error && <ErrorBox>Cannot reach the API: {samples.error}</ErrorBox>}
        </div>
        <Reconnecting show={job.reconnecting} />
        <ErrorBox>{error ?? job.error}</ErrorBox>
        {job.extraction && (
          <div className="mt-4 space-y-4">
            <JobStatus extraction={job.extraction} />
            {job.result && <ResultViewer result={job.result} onChange={job.setResult} onDeleted={() => setJobId(null)} />}
          </div>
        )}
      </section>

      <section className="py-12">
        <h2 className="text-center text-2xl font-semibold text-slate-900">How it works</h2>
        <ol className="mt-6 grid gap-3 md:grid-cols-5">
          {STEPS.map(([t, d], i) => (
            <li key={t} className="card p-4">
              <div className="text-xs font-semibold text-brand-600">Step {i + 1}</div>
              <div className="mt-1 font-medium text-slate-900">{t}</div>
              <p className="mt-1 text-sm text-slate-600">{d}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="pb-12">
        <div className="grid gap-3 md:grid-cols-3">
          {FEATURES.map(([t, d]) => (
            <div key={t} className="card p-5">
              <h3 className="font-medium text-slate-900">{t}</h3>
              <p className="mt-1 text-sm text-slate-600">{d}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="pb-12" aria-labelledby="integrate">
        <h2 id="integrate" className="text-center text-2xl font-semibold text-slate-900">
          Integrate in a few lines
        </h2>
        <p className="mx-auto mt-2 max-w-2xl text-center text-sm text-slate-600">
          The same pipeline behind the REST API, the Python SDK and the CLI.{" "}
          <Link href="/quickstart/" className="text-brand-700 underline">
            Full quickstart
          </Link>{" "}
          · interactive API reference at <a href="/docs" className="text-brand-700 underline">/docs</a>
        </p>
        <div className="mx-auto mt-6 grid max-w-4xl gap-3" data-testid="integration-examples">
          {INTEGRATION.map((ex) => (
            <div key={ex.label} className="card min-w-0 p-4">
              <h3 className="text-sm font-medium text-slate-900">{ex.label}</h3>
              <pre className="code mt-2 text-xs">{ex.code}</pre>
            </div>
          ))}
        </div>
      </section>

      <section className="pb-12" aria-labelledby="compare">
        <h2 id="compare" className="text-center text-2xl font-semibold text-slate-900">
          How it compares
        </h2>
        <p className="mx-auto mt-2 max-w-3xl text-center text-sm text-slate-600">
          An honest picture. If you need the best accuracy on varied real-world documents today and may send documents to a cloud
          provider, a mature cloud service is likely the better choice. Persistora Extract is for teams that need documents to stay on
          their own infrastructure, with output they can verify.
        </p>
        <div className="card mt-6 overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-sm" data-testid="comparison">
            <thead className="bg-slate-50 text-xs text-slate-600">
              <tr>
                <th className="p-3 font-medium"></th>
                <th className="p-3 font-semibold text-slate-900">Persistora Extract</th>
                <th className="p-3 font-medium">Cloud document APIs (AWS Textract, Azure Document Intelligence, Google Document AI)</th>
                <th className="p-3 font-medium">Hosted parsing APIs (e.g. Reducto, LlamaParse, Extend)</th>
                <th className="p-3 font-medium">Open-source parsers (e.g. Docling, Unstructured, Marker)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 align-top">
              {COMPARISON.map((c) => (
                <tr key={c.row}>
                  <th className="p-3 text-xs font-medium text-slate-600">{c.row}</th>
                  <td className="p-3 text-slate-900">{c.ours}</td>
                  <td className="p-3 text-slate-700">{c.cloud}</td>
                  <td className="p-3 text-slate-700">{c.hosted}</td>
                  <td className="p-3 text-slate-700">{c.oss}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-slate-500">
          Deployment options and prices as published by each vendor, reviewed 2026-12-05 (sources in docs/MARKET_RESEARCH.md). Prices
          change; check the vendor before deciding.
        </p>
      </section>

      <section className="mb-12 grid gap-3 md:grid-cols-2" aria-labelledby="roadmap">
        <div className="card p-6">
          <h2 id="roadmap" className="text-lg font-semibold text-slate-900">
            Community roadmap
          </h2>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-700">
            <li>Benchmarks on more licensed public datasets (real invoices next), and on local models</li>
            <li>Accounting import checked against a pilot firm&apos;s own template (QuickBooks Online or Xero bills)</li>
            <li>Webhooks and S3-compatible storage</li>
            <li>Integrations: MCP server, LangChain and LlamaIndex loaders, n8n node</li>
            <li>More formats: multi-page TIFF, WebP, PPTX, email</li>
          </ul>
          <a href={`${REPO}/blob/main/ROADMAP.md`} className="mt-3 inline-block text-sm text-brand-700 underline">
            Full roadmap
          </a>
        </div>
        <div className="card p-6">
          <h2 className="text-lg font-semibold text-slate-900">Managed services (exploratory)</h2>
          <p className="mt-3 text-sm text-slate-700">
            The open-source edition is complete on its own and stays free. For teams that would rather not run it, we are exploring
            managed hosting, a hosted extraction API, team review workflows and support. Nothing is for sale yet.
          </p>
          <a href={`${REPO}/discussions`} className="mt-3 inline-block text-sm text-brand-700 underline">
            Tell us what you need
          </a>
        </div>
      </section>

      <section className="card mb-4 p-6">
        <h2 className="text-lg font-semibold text-slate-900">What this beta is, and is not</h2>
        <ul className="mt-3 grid gap-2 text-sm text-slate-700 md:grid-cols-2">
          <li>✓ Native and scanned PDF, PNG and JPEG; DOCX, XLSX, CSV, TXT and HTML.</li>
          <li>✓ Templates for invoices, receipts, purchase orders and six more document types.</li>
          <li>✓ Batches per client with a review queue, duplicate warnings, approval and approved or accounting CSV export.</li>
          <li>✓ Accuracy is measured on synthetic documents and on one public set of real receipts (CORD v2, overall F1 56%); expect lower accuracy on unseen layouts.</li>
          <li>✓ Quality scores are heuristics, not calibrated probabilities.</li>
          <li>✗ No handwriting recognition, no multi-language OCR tuning yet.</li>
          <li>✗ No compliance certification (SOC 2, HIPAA, …). Self-hosting keeps data under your control; compliance is your deployment&apos;s responsibility.</li>
        </ul>
        <p className="mt-3 text-sm text-slate-600">
          Benchmark method and numbers:{" "}
          <a href={`${REPO}/blob/main/benchmarks/results/LATEST.md`} className="text-brand-700 underline">
            benchmarks/results/LATEST.md
          </a>{" "}
          (synthetic) and{" "}
          <a href={`${REPO}/blob/main/benchmarks/results/CORD_RECEIPTS.md`} className="text-brand-700 underline">
            CORD_RECEIPTS.md
          </a>{" "}
          (real receipts). Dependency licences:{" "}
          <a href={`${REPO}/blob/main/docs/DEPENDENCIES.md`} className="text-brand-700 underline">
            docs/DEPENDENCIES.md
          </a>
          .
        </p>
      </section>
    </div>
  );
}
