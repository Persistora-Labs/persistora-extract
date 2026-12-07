"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";

import { FieldEditor } from "@/components/FieldEditor";
import { JobStatus } from "@/components/JobStatus";
import { ResultViewer } from "@/components/ResultViewer";
import { ErrorBox, Notice, PageHeader, Reconnecting } from "@/components/ui";
import { api, errorText, newIdempotencyKey, type CreateExtraction } from "@/lib/api";
import { formatBytes, useAsync, useExtraction } from "@/lib/hooks";
import { newField, problems, toJsonSchema, type FieldDef } from "@/lib/schemaBuilder";
import type { DocumentInfo } from "@/lib/types";

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.docx,.xlsx,.csv,.txt,.html,.htm";

type Target = "template" | "saved" | "custom";
type Engine = "deterministic" | "local_ai" | "cloud_ai";

function Playground() {
  const params = useSearchParams();
  const router = useRouter();
  const settings = useAsync(() => api.settings(), []);
  const templates = useAsync(() => api.templates(), []);
  const schemas = useAsync(() => api.schemas(), []);

  const [doc, setDoc] = useState<DocumentInfo | null>(null);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [target, setTarget] = useState<Target>(params.get("schema_id") ? "saved" : "template");
  const [template, setTemplate] = useState(params.get("template") ?? "invoice");
  const [schemaId, setSchemaId] = useState(params.get("schema_id") ?? "");
  const [fields, setFields] = useState<FieldDef[]>([
    newField({ name: "invoice_number" }),
    newField({ name: "total_amount", type: "number" }),
  ]);
  const [engine, setEngine] = useState<Engine>("deterministic");
  const [provider, setProvider] = useState("");
  const [model, setModel] = useState("");
  const [ocr, setOcr] = useState<"auto" | "force" | "off">("auto");
  const [jobId, setJobId] = useState<string | null>(params.get("extraction"));
  const [starting, setStarting] = useState(false);
  const job = useExtraction(jobId);

  const providers = useMemo(
    () => (settings.data?.providers ?? []).filter((p) => (engine === "cloud_ai" ? p.kind === "cloud" : p.kind === "local")),
    [settings.data, engine],
  );
  useEffect(() => {
    if (engine === "deterministic") return setProvider("");
    const first = providers.find((p) => p.available) ?? providers[0];
    setProvider(first?.name ?? "");
  }, [engine, providers]);

  const maxMb = settings.data?.limits.max_upload_mb;

  async function handleFile(file: File) {
    setError(null);
    setJobId(null);
    if (maxMb && file.size > maxMb * 1024 * 1024) {
      setError(`The file is ${formatBytes(file.size)}; the server limit is ${maxMb} MB.`);
      return;
    }
    setUploading(true);
    try {
      setDoc(await api.upload(file));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setUploading(false);
    }
  }

  const customProblems = target === "custom" ? problems(fields) : [];
  const selectedProvider = providers.find((p) => p.name === provider);
  const engineBlocked =
    engine !== "deterministic" && (!selectedProvider || !selectedProvider.available)
      ? selectedProvider?.blocked_reason === "local_only_mode"
        ? "The server runs in local-only mode, so cloud providers are disabled. An operator can change this with PERSISTORA_LOCAL_ONLY=false."
        : "No configured provider for this engine. Configure one on the server (see Settings)."
      : null;

  async function start() {
    if (!doc) return;
    setStarting(true);
    setError(null);
    const req: CreateExtraction = { document_id: doc.id, ocr };
    if (target === "template") req.template = template;
    else if (target === "saved") req.schema_id = schemaId;
    else req.schema = toJsonSchema(fields);
    if (engine !== "deterministic") {
      req.provider = provider;
      req.mode = engine;
      if (model.trim()) req.model = model.trim();
    }
    try {
      const e = await api.createExtraction(req, newIdempotencyKey());
      setJobId(e.id);
      router.replace(`/playground/?extraction=${e.id}`, { scroll: false });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setStarting(false);
    }
  }

  function reset() {
    setDoc(null);
    setJobId(null);
    router.replace("/playground/", { scroll: false });
  }

  return (
    <div>
      <PageHeader title="Playground">
        {(doc || jobId) && (
          <button className="btn-secondary" onClick={reset}>
            New document
          </button>
        )}
      </PageHeader>

      {!jobId || !job.result ? (
        <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
          <section className="card p-5">
            <h2 className="mb-3 font-semibold text-slate-800">1. Document</h2>
            {!doc ? (
              // A label around a focusable (visually hidden) file input: Tab reaches it, Enter or
              // Space opens the file chooser, and a click anywhere on the area does too.
              <label
                onDragOver={(e) => (e.preventDefault(), setDragOver(true))}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOver(false);
                  const f = e.dataTransfer.files[0];
                  if (f) handleFile(f);
                }}
                className={`relative grid cursor-pointer place-items-center rounded-xl border-2 border-dashed px-6 py-12 text-center transition focus-within:border-brand-500 focus-within:ring-2 focus-within:ring-brand-500 ${
                  dragOver ? "border-brand-500 bg-brand-50" : "border-slate-300 hover:border-slate-400"
                }`}
                data-testid="dropzone"
              >
                <span className="block">
                  <span className="block font-medium text-slate-800">{uploading ? "Uploading…" : "Drop a document here or click to choose"}</span>
                  <span className="mt-1 block text-sm text-slate-500">PDF, PNG, JPEG, DOCX, XLSX, CSV, TXT or HTML{maxMb ? ` · up to ${maxMb} MB` : ""}</span>
                  <span className="mt-3 block text-xs text-slate-400">
                    The file is stored on this server only. It is not sent anywhere else unless you pick a cloud engine.
                  </span>
                </span>
                <input
                  type="file"
                  accept={ACCEPT}
                  className="sr-only"
                  data-testid="file-input"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    e.target.value = "";
                    if (f) handleFile(f);
                  }}
                />
              </label>
            ) : (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm" data-testid="uploaded-doc">
                <div className="font-medium text-slate-900">{doc.filename}</div>
                <div className="mt-1 text-slate-600">
                  {doc.file_type.toUpperCase()} · {formatBytes(doc.size_bytes)} · <span className="font-mono text-xs">{doc.id}</span>
                </div>
                <button className="mt-3 text-sm text-brand-700 hover:underline" onClick={reset}>
                  Choose a different file
                </button>
              </div>
            )}
          </section>

          <section className="card space-y-4 p-5">
            <h2 className="font-semibold text-slate-800">2. What to extract</h2>
            <div className="flex gap-1 rounded-lg bg-slate-100 p-1 text-sm" role="tablist">
              {(["template", "saved", "custom"] as Target[]).map((t) => (
                <button
                  key={t}
                  role="tab"
                  aria-selected={target === t}
                  className={`flex-1 rounded-md px-3 py-1.5 ${target === t ? "bg-white font-medium shadow-sm" : "text-slate-600"}`}
                  onClick={() => setTarget(t)}
                >
                  {{ template: "Template", saved: "Saved schema", custom: "Custom fields" }[t]}
                </button>
              ))}
            </div>
            {target === "template" && (
              <select className="input" value={template} onChange={(e) => setTemplate(e.target.value)} aria-label="Template">
                {(templates.data ?? []).map((t) => (
                  <option key={t.name} value={t.name}>
                    {t.title} (v{t.version})
                  </option>
                ))}
              </select>
            )}
            {target === "saved" &&
              ((schemas.data ?? []).length ? (
                <select className="input" value={schemaId} onChange={(e) => setSchemaId(e.target.value)} aria-label="Saved schema">
                  <option value="">Choose…</option>
                  {schemas.data!.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              ) : (
                <Notice>
                  No saved schemas yet. Create one in the <a className="underline" href="/schemas/">schema builder</a>.
                </Notice>
              ))}
            {target === "custom" && (
              <div>
                <FieldEditor fields={fields} onChange={setFields} compact />
                {customProblems.length > 0 && <p className="mt-2 text-xs text-red-700">{customProblems[0]}</p>}
              </div>
            )}

            <h2 className="pt-2 font-semibold text-slate-800">3. Engine</h2>
            <div className="grid gap-2 sm:grid-cols-3">
              {(
                [
                  ["deterministic", "Deterministic", "Rules + layout. Fast, private, no AI."],
                  ["local_ai", "Local AI", "A model on your own server (Ollama or OpenAI-compatible)."],
                  ["cloud_ai", "Cloud AI", "Your own provider key. The document leaves this server."],
                ] as [Engine, string, string][]
              ).map(([value, label, hint]) => (
                <label
                  key={value}
                  className={`cursor-pointer rounded-lg border p-3 text-sm ${engine === value ? "border-brand-500 bg-brand-50" : "border-slate-200"}`}
                >
                  <input type="radio" name="engine" className="sr-only" checked={engine === value} onChange={() => setEngine(value)} />
                  <div className="font-medium text-slate-900">{label}</div>
                  <div className="mt-0.5 text-xs text-slate-600">{hint}</div>
                </label>
              ))}
            </div>
            {engine !== "deterministic" && (
              <div className="grid gap-2 sm:grid-cols-2">
                <select className="input" value={provider} onChange={(e) => setProvider(e.target.value)} aria-label="Provider">
                  {providers.map((p) => (
                    <option key={p.name} value={p.name} disabled={!p.available}>
                      {p.name}
                      {p.available ? ` · ${p.model ?? "default model"}` : p.configured ? " · blocked" : " · not configured"}
                    </option>
                  ))}
                </select>
                <input className="input" placeholder="Model override (optional)" aria-label="Model override (optional)" value={model} onChange={(e) => setModel(e.target.value)} />
              </div>
            )}
            {engineBlocked && <Notice tone="warn">{engineBlocked}</Notice>}
            {engine === "cloud_ai" && !engineBlocked && (
              <Notice tone="warn">The document text will be sent to {provider}. Only use cloud AI for documents you may share with that provider.</Notice>
            )}
            <div className="flex items-center gap-3">
              <label className="text-sm text-slate-700">
                OCR{" "}
                <select className="input ml-1 inline-block w-auto py-1" value={ocr} onChange={(e) => setOcr(e.target.value as typeof ocr)}>
                  <option value="auto">auto</option>
                  <option value="force">force</option>
                  <option value="off">off</option>
                </select>
              </label>
              <button
                className="btn-primary ml-auto"
                data-testid="start-extraction"
                disabled={
                  !doc || starting || !!engineBlocked || customProblems.length > 0 || (target === "saved" && !schemaId) || job.extraction?.status === "running"
                }
                onClick={start}
              >
                {starting ? "Starting…" : "Extract"}
              </button>
            </div>
            <ErrorBox>{error}</ErrorBox>
          </section>
        </div>
      ) : null}

      {jobId && (
        <div className="mt-4 space-y-4">
          {job.extraction && <JobStatus extraction={job.extraction} onCancelled={job.reload} />}
          <Reconnecting show={job.reconnecting} />
          <ErrorBox>{job.error}</ErrorBox>
          {job.result && <ResultViewer result={job.result} onChange={job.setResult} onDeleted={reset} />}
        </div>
      )}
    </div>
  );
}

export default function PlaygroundPage() {
  return (
    <Suspense>
      <Playground />
    </Suspense>
  );
}
