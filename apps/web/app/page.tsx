"use client";

import Link from "next/link";
import { useState } from "react";

import { JobStatus } from "@/components/JobStatus";
import { ResultViewer } from "@/components/ResultViewer";
import { ErrorBox } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useAsync, useExtraction } from "@/lib/hooks";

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
  ["Open source", "Apache-2.0. Permissively licensed dependencies; no AGPL components in the core."],
];

export default function Home() {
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
        <p className="pill mx-auto bg-brand-50 text-brand-700">Open source · self-hosted · alpha</p>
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
          <a href="https://github.com/Persistora-Labs/persistora-extract" className="btn-secondary px-5 py-2.5">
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

      <section className="card mb-4 p-6">
        <h2 className="text-lg font-semibold text-slate-900">What this alpha is, and is not</h2>
        <ul className="mt-3 grid gap-2 text-sm text-slate-700 md:grid-cols-2">
          <li>✓ Native and scanned PDF, PNG and JPEG; DOCX, XLSX, CSV, TXT and HTML.</li>
          <li>✓ Templates for invoices, receipts, purchase orders and six more document types.</li>
          <li>✓ Accuracy is measured on synthetic documents only; real-world accuracy will be lower on unseen layouts.</li>
          <li>✓ Quality scores are heuristics, not calibrated probabilities.</li>
          <li>✗ No handwriting recognition, no multi-language OCR tuning yet.</li>
          <li>✗ No compliance certification (SOC 2, HIPAA, …). Self-hosting keeps data under your control; compliance is your deployment&apos;s responsibility.</li>
        </ul>
        <p className="mt-3 text-sm text-slate-600">
          Benchmark method and numbers: <code>benchmarks/results/LATEST.md</code> in the repository.
        </p>
      </section>
    </div>
  );
}
