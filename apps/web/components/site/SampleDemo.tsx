"use client";

import { useId, useMemo, useState } from "react";

import { DocumentPreview } from "@/components/DocumentPreview";
import { EvidencePanel } from "@/components/ResultViewer";
import { QualityPill } from "@/components/ui";
import { formatValue, humanize } from "@/lib/hooks";
import { LINKS, withBase } from "@/lib/site";
import type { FieldResult, JsonSchema } from "@/lib/types";

import { SAMPLES, type Sample } from "./samples";

const HINT_FIELD = "total_amount";

function pageImage(sampleId: string, page: number): string {
  return withBase(`/samples/${sampleId}/page-${page}.png`);
}

function domId(prefix: string, path: string): string {
  return `${prefix}-${path.replace(/[^A-Za-z0-9_-]/g, "_")}`;
}

/**
 * Why a reviewer should check this value, as the review screen flags it: the extractor's own
 * doubts, a failed check, or a low heuristic quality score on a value that passed validation.
 */
function reviewReason(f: FieldResult): string | null {
  if (f.status !== "extracted") return null;
  const status = f.validation?.status;
  if (status === "invalid" || status === "rule_failed") return "A validation check failed on this value.";
  if (f.quality?.level === "low") {
    return `The heuristic quality score is low (${f.quality.score.toFixed(2)}, ${f.quality.signals.join(", ")}). In the workspace, the review screen marks this field "low quality: check" and a reviewer confirms or corrects it against the page before approving.`;
  }
  return null;
}

function typeOf(s: JsonSchema | undefined): string {
  const t = s?.type;
  if (Array.isArray(t)) return t.find((x) => x !== "null") ?? "string";
  return t ?? "string";
}

/**
 * The interactive, precomputed sample on the public website: the original document with
 * evidence boxes next to the extracted fields. Selecting a field highlights its box on the page,
 * shows a close-up of that spot and the supporting text the value was read from.
 */
export function SampleDemo() {
  const [sampleId, setSampleId] = useState(SAMPLES[0].id);
  const [selected, setSelected] = useState<string | null>(null);
  const uid = useId();
  const sample = SAMPLES.find((s) => s.id === sampleId) ?? SAMPLES[0];
  const r = sample.result;
  const v = r.validation;

  const byPath = useMemo(() => Object.fromEntries(r.fields.map((f) => [f.path, f])), [r.fields]);
  const scalars = r.fields.filter((f) => !f.path.includes("["));
  const toReview = scalars.filter((f) => reviewReason(f) !== null);
  const tables = Object.entries(r.schema.properties ?? {}).filter(
    ([, s]) => typeOf(s) === "array" && typeOf(s.items) === "object",
  );

  function choose(id: string) {
    setSampleId(id);
    setSelected(null);
  }

  function toggle(path: string) {
    setSelected((cur) => (cur === path ? null : path));
  }

  return (
    <div data-testid="sample-demo">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label="Sample document" className="inline-flex rounded-full border border-slate-200 bg-white p-1 shadow-sm">
          {SAMPLES.map((s) => (
            <button
              key={s.id}
              type="button"
              aria-pressed={s.id === sampleId}
              onClick={() => choose(s.id)}
              data-testid={`sample-switch-${s.id}`}
              className={`rounded-full px-4 py-1.5 text-sm font-medium transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 ${
                s.id === sampleId ? "bg-indigo-600 text-white" : "text-slate-700 hover:bg-slate-100"
              }`}
            >
              {s.label}
              <span className={`ml-1.5 hidden text-xs font-normal sm:inline ${s.id === sampleId ? "text-indigo-100" : "text-slate-500"}`}>
                {s.detail}
              </span>
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <a
            href={withBase(`/samples/${sample.id}/export.json`)}
            download={`persistora-sample-${sample.id}.json`}
            className="site-btn-secondary"
            data-testid="download-json"
          >
            <DownloadIcon />
            Download JSON
          </a>
        </div>
      </div>

      <p className="mt-3 text-sm text-slate-600" data-testid="precomputed-note">
        <span className="pill mr-2 bg-amber-100 font-semibold text-amber-900">Sample data</span>
        A fictional {sample.label.toLowerCase()}, processed ahead of time by the real pipeline (engine {r.engine_version}, default
        local settings, no AI model). Nothing is uploaded or processed on this page;{" "}
        <a href="#run-locally" className="site-focus rounded-sm font-medium text-indigo-700 underline underline-offset-2">
          run it locally
        </a>{" "}
        for your own files.
      </p>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="min-w-0 lg:sticky lg:top-28 lg:h-[calc(100vh-8rem)]" aria-label={`Original document: ${sample.description}`} role="region">
          <DocumentPreview
            key={sample.id}
            pageImageUrl={(page) => pageImage(sample.id, page)}
            result={r}
            selected={selected}
            onSelect={setSelected}
            focusableBoxes={false}
          />
        </div>

        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap gap-2 text-xs" data-testid="sample-summary">
            <span
              className={`pill ${v.schema_valid ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"}`}
              data-testid="sample-schema-valid"
            >
              {v.schema_valid ? "Schema valid" : "Schema invalid"}
            </span>
            <span className="pill bg-slate-100 text-slate-700">
              {v.summary.fields_extracted} of {v.summary.fields_total} fields found
            </span>
            <span className="pill bg-slate-100 text-slate-700">
              {v.summary.rules_passed} of {v.rules.length} checks passed
            </span>
            {toReview.length > 0 && (
              <span className="pill bg-amber-100 text-amber-900" data-testid="sample-needs-review-count">
                {toReview.length} {toReview.length === 1 ? "field needs" : "fields need"} review
              </span>
            )}
            <span className="pill bg-slate-100 text-slate-700">{r.extraction.mode} engine · no AI model</span>
            {r.document.ocr_used && <span className="pill bg-violet-50 text-violet-700">OCR · {r.document.ocr_engine}</span>}
          </div>

          <div className="card overflow-hidden">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-200 px-4 py-2.5">
              <h3 className="text-sm font-semibold text-slate-900">Extracted fields</h3>
              <p className="text-xs text-slate-500" id={`${uid}-hint`}>
                Select a value to see where it came from.
              </p>
            </div>
            <ul aria-describedby={`${uid}-hint`}>
              {scalars.map((f) => {
                const open = selected === f.path;
                const detailId = domId(`${uid}-detail`, f.path);
                return (
                  <li key={f.path} className="border-t border-slate-100 first:border-t-0">
                    <button
                      type="button"
                      aria-expanded={open}
                      aria-controls={open ? detailId : undefined}
                      onClick={() => toggle(f.path)}
                      data-testid={`sample-field-${f.path}`}
                      className={`flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm transition focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-indigo-600 ${
                        open ? "bg-indigo-50" : "hover:bg-slate-50"
                      }`}
                    >
                      <span className="w-28 shrink-0 font-medium text-slate-600 sm:w-36">{humanize(f.path)}</span>
                      <span className="min-w-0 flex-1 break-words text-slate-900" data-testid="field-value">
                        {f.status === "missing" ? <span className="text-slate-400 italic">not found</span> : formatValue(f.value)}
                      </span>
                      {f.path === HINT_FIELD && selected === null && (
                        <span className="pill shrink-0 bg-indigo-600 text-white" data-testid="try-this">
                          Try this
                        </span>
                      )}
                      {reviewReason(f) && (
                        <span className="pill shrink-0 bg-amber-100 text-amber-900" data-testid={`needs-review-${f.path}`}>
                          Needs review
                        </span>
                      )}
                      {f.status === "extracted" && f.quality && (
                        <span className="hidden shrink-0 sm:inline-flex">
                          <QualityPill level={f.quality.level} score={f.quality.score} />
                        </span>
                      )}
                      <Chevron open={open} />
                    </button>
                    {open && (
                      <div id={detailId} role="region" aria-label={`Evidence for ${humanize(f.path)}`} className="border-t border-indigo-100 bg-slate-50 p-3">
                        <EvidenceDetail sample={sample} field={f} />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>

          {tables.map(([name, s]) => {
            const cols = Object.keys(s.items?.properties ?? {});
            const rows = (r.data[name] as Record<string, unknown>[] | null) ?? [];
            const inTable = selected?.startsWith(`${name}[`) ? selected : null;
            const detailId = domId(`${uid}-detail`, name);
            return (
              <div key={name} className="card overflow-hidden">
                <div className="flex items-baseline justify-between border-b border-slate-200 px-4 py-2.5">
                  <h3 className="text-sm font-semibold text-slate-900">{humanize(name)}</h3>
                  <span className="text-xs text-slate-500">{rows.length} rows · select a cell</span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm" data-testid={`sample-table-${name}`}>
                    <thead className="bg-slate-50 text-left text-xs text-slate-500">
                      <tr>
                        {cols.map((c) => (
                          <th key={c} scope="col" className="px-3 py-1.5 font-semibold">
                            {humanize(c)}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((row, i) => (
                        <tr key={i} className="border-t border-slate-100">
                          {cols.map((c) => {
                            const path = `${name}[${i}].${c}`;
                            const f = byPath[path] as FieldResult | undefined;
                            const value = row?.[c];
                            const open = selected === path;
                            return (
                              <td key={c} className="p-0">
                                <button
                                  type="button"
                                  aria-expanded={open}
                                  aria-controls={open ? detailId : undefined}
                                  aria-label={`${humanize(c)}, row ${i + 1}: ${value == null ? "not found" : formatValue(value)}`}
                                  onClick={() => f && toggle(path)}
                                  disabled={!f}
                                  data-testid={`sample-field-${path}`}
                                  className={`block w-full px-3 py-1.5 text-left whitespace-nowrap transition focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-indigo-600 ${
                                    open ? "bg-indigo-100" : "hover:bg-slate-50"
                                  }`}
                                >
                                  {value == null ? <span className="text-slate-300">—</span> : formatValue(value)}
                                </button>
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {inTable && byPath[inTable] && (
                  <div
                    id={detailId}
                    role="region"
                    aria-label={`Evidence for ${inTable}`}
                    className="border-t border-indigo-100 bg-slate-50 p-3"
                  >
                    <EvidenceDetail sample={sample} field={byPath[inTable]} />
                  </div>
                )}
              </div>
            );
          })}

          {v.rules.length > 0 && (
            <div className="card p-4">
              <h3 className="text-sm font-semibold text-slate-900">Cross-field checks</h3>
              <ul className="mt-2 space-y-1.5 text-sm" data-testid="sample-rules">
                {v.rules.map((rule) => (
                  <li key={rule.id} className="flex gap-2">
                    <span
                      className={`pill shrink-0 ${
                        rule.status === "passed"
                          ? "bg-emerald-50 text-emerald-700"
                          : rule.status === "failed"
                            ? "bg-red-50 text-red-700"
                            : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {rule.status}
                    </span>
                    <span className="text-slate-700">{rule.description ?? rule.id}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-xs text-slate-500">{r.quality_note}</p>
            </div>
          )}

          <p className="text-xs text-slate-500">
            Source document: <code className="rounded bg-slate-100 px-1">{r.sample.source}</code> (fictional). Regenerated with{" "}
            <a href={LINKS.sampleGenerator} className="text-indigo-700 underline underline-offset-2">
              {r.sample.generator}
            </a>
            .{" "}
            <a href={withBase(`/samples/${sample.id}/result.json`)} className="text-indigo-700 underline underline-offset-2">
              Full pipeline output
            </a>
          </p>
        </div>
      </div>
    </div>
  );
}

function EvidenceDetail({ sample, field }: { sample: Sample; field: FieldResult }) {
  const ev = field.evidence;
  const page = ev?.page != null ? sample.result.document.pages.find((p) => p.number === ev.page) : undefined;
  if (field.status === "missing") {
    return (
      <p className="text-sm text-slate-600" data-testid="evidence-detail">
        Not found in this document. The deterministic engine leaves a field empty rather than guessing; the value is{" "}
        <code className="rounded bg-white px-1">null</code> in the JSON.
      </p>
    );
  }
  const reason = reviewReason(field);
  return (
    <div className="space-y-3" data-testid="evidence-detail">
      {reason && (
        <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-950" data-testid="review-reason">
          <strong className="font-semibold">Needs review.</strong> {reason}
        </p>
      )}
      {ev?.bbox && page?.width && page?.height && (
        <EvidenceLoupe
          src={pageImage(sample.id, page.number)}
          bbox={ev.bbox}
          width={page.width}
          height={page.height}
          unit={page.unit}
          page={page.number}
          label={humanize(field.path)}
        />
      )}
      <EvidencePanel field={field} />
    </div>
  );
}

/** A close-up of the page around the evidence box. Positions are percentages, so it scales with the layout. */
function EvidenceLoupe({
  src,
  bbox,
  width,
  height,
  unit,
  page,
  label,
}: {
  src: string;
  bbox: [number, number, number, number];
  width: number;
  height: number;
  unit: string;
  page: number;
  label: string;
}) {
  const [x0, y0, x1, y1] = bbox;
  // Labels usually sit to the left of their values, so keep more room on the left.
  const cw = Math.min(width, Math.max((x1 - x0) * 3, width * 0.35));
  let cx1 = Math.min(width, x1 + cw * 0.1);
  let cx0 = cx1 - cw;
  if (cx0 < 0) {
    cx0 = 0;
    cx1 = cw;
  }
  const ch = Math.min(height, Math.max((y1 - y0) * 4, height * 0.07));
  let cy0 = Math.max(0, (y0 + y1) / 2 - ch / 2);
  if (cy0 + ch > height) cy0 = height - ch;
  const pct = (n: number, d: number) => `${(n / d) * 100}%`;
  // The frame is a ring, not a border: a border would shrink the box the percentages refer to
  // and shift the close-up against the highlight.
  return (
    <figure className="m-0">
      <div
        className="relative w-full overflow-hidden rounded-lg bg-white shadow-sm ring-1 ring-slate-200"
        style={{ aspectRatio: `${cw} / ${ch}` }}
        data-testid="evidence-loupe"
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={src}
          alt={`Close-up of page ${page} where ${label} was found`}
          className="absolute select-none"
          draggable={false}
          style={{ width: pct(width, cw), maxWidth: "none", height: "auto", left: pct(-cx0, cw), top: pct(-cy0, ch) }}
        />
        <span
          aria-hidden
          data-testid="loupe-box"
          className="absolute rounded-sm border-2 border-indigo-600 bg-indigo-500/20 ring-4 ring-indigo-500/25"
          style={{ left: pct(x0 - cx0, cw), top: pct(y0 - cy0, ch), width: pct(x1 - x0, cw), height: pct(y1 - y0, ch) }}
        />
      </div>
      <figcaption className="mt-1.5 text-xs text-slate-500">
        Page {page}, box {bbox.map((n) => n.toFixed(1)).join(", ")} ({unit === "pt" ? "PDF points" : "pixels"}, from the top-left
        corner)
      </figcaption>
    </figure>
  );
}

function Chevron({ open }: { open: boolean }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 20 20"
      className={`h-4 w-4 shrink-0 text-slate-400 transition ${open ? "rotate-180" : ""}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
    >
      <path d="m5 8 5 5 5-5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function DownloadIcon() {
  return (
    <svg aria-hidden viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M10 3v10m0 0-4-4m4 4 4-4M4 16h12" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
