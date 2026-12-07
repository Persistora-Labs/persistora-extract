"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

import { api, errorText, type CorrectionValidation } from "@/lib/api";
import { formatAmount, formatValue, getAt, humanize, isAmountField, setAt, useLeaveGuard } from "@/lib/hooks";
import type { ExtractionResult, FieldResult, JsonSchema } from "@/lib/types";

import { DocumentPreview } from "./DocumentPreview";
import { ErrorBox, Notice, QualityPill, ValidationPill } from "./ui";

function leafSchema(schema: JsonSchema, path: string): JsonSchema | undefined {
  let cur: JsonSchema | undefined = schema;
  for (const part of path.split(".")) {
    const name = part.replace(/\[\d+\]/g, "");
    cur = cur?.properties?.[name];
    if (part.includes("[")) cur = cur?.items;
  }
  return cur;
}

function typeOf(s: JsonSchema | undefined): string {
  const t = s?.type;
  if (Array.isArray(t)) return t.find((x) => x !== "null") ?? "string";
  return t ?? "string";
}

function coerce(raw: string, s: JsonSchema | undefined): unknown {
  const t = typeOf(s);
  if (raw.trim() === "") return null;
  if (t === "number" || t === "integer") {
    const n = Number(raw);
    return Number.isFinite(n) ? n : raw;
  }
  if (t === "boolean") return raw === "true";
  return raw;
}

/**
 * The result as stored on the server after a correction, with the validation of the corrected
 * values (the stored result keeps the extractor's own validation of what it read).
 */
function withCorrectedValidation(r: ExtractionResult, v: CorrectionValidation): ExtractionResult {
  const count = (status: string) => v.rules.filter((rule) => rule.status === status).length;
  return {
    ...r,
    validation: {
      ...r.validation,
      schema_valid: v.schema_valid,
      errors: v.errors ?? r.validation.errors,
      rules: v.rules,
      summary: { ...r.validation.summary, rules_passed: count("passed"), rules_failed: count("failed"), rules_skipped: count("skipped") },
    },
  };
}

/**
 * A box that keeps the text as typed ("21." on the way to "21.5", "91,56") and reports it; the
 * caller turns it into the value to save. Mounted when editing starts, so it starts from the value
 * shown then.
 */
function TextBox({ initial, onText, ...props }: { initial: unknown; onText: (raw: string) => void } & React.InputHTMLAttributes<HTMLInputElement>) {
  const [text, setText] = useState(formatValue(initial));
  return (
    <input
      {...props}
      type="text"
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        onText(e.target.value);
      }}
    />
  );
}

/** A value for reading: amounts with separators and at least two decimals, the rest as is. */
function shown(path: string, schema: JsonSchema | undefined, v: unknown, currency?: unknown): string {
  const t = typeOf(schema);
  return (t === "number" || t === "integer") && isAmountField(path) ? formatAmount(v, currency) : formatValue(v);
}

export function ResultViewer({
  result,
  onChange,
  onDeleted,
  showDelete = true,
}: {
  result: ExtractionResult;
  onChange?: (r: ExtractionResult) => void;
  onDeleted?: () => void;
  showDelete?: boolean;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Record<string, unknown>>(result.corrected_data ?? result.data);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const current = result.corrected_data ?? result.data;
  useLeaveGuard(
    editing && JSON.stringify(draft) !== JSON.stringify(current),
    "You have corrected values that are not saved. Leave without saving them?",
  );
  const currency = getAt(current, "currency");
  // After a correction, show the checks of the corrected values, also after a reload.
  const v = (result.corrected_data && result.corrected_validation ? withCorrectedValidation(result, result.corrected_validation) : result).validation;
  const byPath = useMemo(() => Object.fromEntries(result.fields.map((f) => [f.path, f])), [result.fields]);

  const scalars = result.fields.filter((f) => !f.path.includes("[") && typeOf(leafSchema(result.schema, f.path)) !== "array");
  const tables = Object.entries(result.schema.properties ?? {}).filter(
    ([, s]) => typeOf(s) === "array" && typeOf(s.items) === "object",
  );
  const lists = Object.entries(result.schema.properties ?? {}).filter(
    ([, s]) => typeOf(s) === "array" && typeOf(s.items) !== "object",
  );

  async function save() {
    setBusy("save");
    setError(null);
    try {
      const res = await api.correct(result.id, draft);
      // Load the result again so the screen shows what the server stored, not the old copy.
      let fresh: ExtractionResult;
      try {
        fresh = await api.result(result.id);
      } catch {
        fresh = { ...result, corrected_data: res.corrected_data, corrected_at: new Date().toISOString() };
      }
      onChange?.(withCorrectedValidation(fresh, res.validation));
      setEditing(false);
      setMessage(
        res.validation.schema_valid
          ? "Corrections saved. The original extraction is kept alongside them."
          : "Corrections saved, but they do not pass schema validation.",
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  async function download(format: "json" | "csv") {
    setBusy(format);
    setError(null);
    try {
      await api.download(result.id, format);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  async function remove() {
    if (!window.confirm("Delete this document, its previews and all extraction results? This cannot be undone.")) return;
    setBusy("delete");
    try {
      await api.deleteDocument(result.document_id);
      onDeleted?.();
    } catch (e) {
      setError(errorText(e));
      setBusy(null);
    }
  }

  const sel = selected ? byPath[selected] : undefined;

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" data-testid="result-viewer">
      <div className="lg:sticky lg:top-20 lg:h-[calc(100vh-7rem)]">
        <DocumentPreview documentId={result.document_id} result={result} selected={selected} onSelect={setSelected} />
      </div>

      <div className="space-y-4">
        <div className="card p-4">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className={`pill ${v.schema_valid ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"}`} data-testid="schema-valid">
              {v.schema_valid ? "Schema valid" : "Schema invalid"}
            </span>
            <span className="pill bg-slate-100 text-slate-700">
              {v.summary.fields_extracted}/{v.summary.fields_total} fields
            </span>
            <span className="pill bg-slate-100 text-slate-700">
              rules {v.summary.rules_passed} ✓ · {v.summary.rules_failed} ✗ · {v.summary.rules_skipped} skipped
            </span>
            {result.classification && <span className="pill bg-slate-100 text-slate-700">looks like: {result.classification.label}</span>}
            <span className="pill bg-slate-100 text-slate-700">
              {result.extraction.mode}
              {result.extraction.provider ? ` · ${result.extraction.provider}` : ""}
            </span>
            <span className="pill bg-slate-100 text-slate-700">{result.timings_ms.total} ms</span>
            {result.corrected_data && <span className="pill bg-violet-100 text-violet-800">corrected</span>}
          </div>
          <p className="mt-3 text-xs text-slate-500">{result.quality_note}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {result.extraction.template === "invoice" && !editing && (
              <Link className="btn-primary" href={`/review/?id=${result.id}`} data-testid="review-invoice">
                Review invoice
              </Link>
            )}
            {!editing ? (
              <button className="btn-secondary" onClick={() => (setDraft(current), setEditing(true), setMessage(null))}>
                Correct values
              </button>
            ) : (
              <>
                <button className="btn-primary" onClick={save} disabled={busy === "save"}>
                  {busy === "save" ? "Saving…" : "Save corrections"}
                </button>
                <button className="btn-secondary" onClick={() => setEditing(false)}>
                  Cancel
                </button>
              </>
            )}
            <button className="btn-secondary" onClick={() => download("json")} disabled={!!busy}>
              Download JSON
            </button>
            <button className="btn-secondary" onClick={() => download("csv")} disabled={!!busy}>
              Download CSV
            </button>
            {showDelete && (
              <button className="btn-danger ml-auto" onClick={remove} disabled={!!busy}>
                Delete document
              </button>
            )}
          </div>
          {message && <p className="mt-3 text-sm text-emerald-700">{message}</p>}
          {error && (
            <div className="mt-3">
              <ErrorBox>{error}</ErrorBox>
            </div>
          )}
        </div>

        {result.warnings.length > 0 && (
          <Notice tone="warn">
            <ul className="list-disc space-y-1 pl-4">
              {result.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </Notice>
        )}

        <div className="card overflow-hidden">
          <table className="w-full text-sm" data-testid="fields-table">
            <thead className="bg-slate-50 text-left text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-3 py-2 font-semibold">Field</th>
                <th className="px-3 py-2 font-semibold">Value</th>
                <th className="hidden px-3 py-2 font-semibold sm:table-cell">Quality</th>
              </tr>
            </thead>
            <tbody>
              {scalars.map((f) => (
                <FieldRow
                  key={f.path}
                  field={f}
                  value={editing ? getAt(draft, f.path) : getAt(current, f.path)}
                  original={f.value}
                  currency={currency}
                  editing={editing}
                  schema={leafSchema(result.schema, f.path)}
                  selected={selected === f.path}
                  onSelect={() => setSelected(f.path)}
                  onEdit={(val) => setDraft((d) => setAt(d, f.path, val))}
                />
              ))}
              {lists.map(([name]) => {
                const val = getAt(editing ? draft : current, name);
                return (
                  <tr key={name} className="border-t border-slate-100">
                    <td className="px-3 py-2 align-top font-medium text-slate-700">{humanize(name)}</td>
                    <td className="px-3 py-2" colSpan={2}>
                      {editing ? (
                        <input
                          className="input"
                          aria-label={`${humanize(name)}, separated by commas`}
                          value={Array.isArray(val) ? val.join(", ") : ""}
                          onChange={(e) =>
                            setDraft((d) =>
                              setAt(
                                d,
                                name,
                                e.target.value.split(",").map((x) => x.trim()).filter(Boolean),
                              ),
                            )
                          }
                        />
                      ) : Array.isArray(val) && val.length ? (
                        <div className="flex flex-wrap gap-1">
                          {val.map((x, i) => (
                            <span key={i} className="pill bg-slate-100 text-slate-700">
                              {formatValue(x)}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="text-slate-400 italic">not found</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {tables.map(([name, s]) => {
          const cols = Object.keys(s.items?.properties ?? {});
          const rows = (getAt(editing ? draft : current, name) as Record<string, unknown>[] | null) ?? [];
          return (
            <div key={name} className="card overflow-hidden">
              <div className="flex items-center justify-between border-b border-slate-200 px-3 py-2">
                <h3 className="text-sm font-semibold text-slate-700">
                  {humanize(name)}
                  {typeof currency === "string" && currency && cols.some((c) => isAmountField(c)) && (
                    <span className="ml-1 font-normal text-slate-500">· amounts in {currency}</span>
                  )}
                </h3>
                <span className="text-xs text-slate-500">{rows.length} rows</span>
              </div>
              {rows.length === 0 ? (
                <p className="px-3 py-3 text-sm text-slate-400 italic">No rows found.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm" data-testid={`table-${name}`}>
                    <thead className="bg-slate-50 text-left text-xs text-slate-500">
                      <tr>
                        {cols.map((c) => (
                          <th key={c} className="px-3 py-1.5 font-semibold">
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
                            const f = byPath[path];
                            return (
                              <td
                                key={c}
                                className={`cursor-pointer px-3 py-1.5 ${selected === path ? "bg-brand-50" : ""}`}
                                onClick={() => setSelected(path)}
                              >
                                {editing ? (
                                  <TextBox
                                    className="input px-2 py-1"
                                    aria-label={path}
                                    initial={row?.[c]}
                                    onText={(raw) => setDraft((d) => setAt(d, path, coerce(raw, leafSchema(result.schema, path))))}
                                  />
                                ) : (
                                  // A button, so the evidence of a cell can be opened from the keyboard too.
                                  <button
                                    type="button"
                                    className="w-full text-left focus-visible:outline-2 focus-visible:outline-brand-500"
                                    aria-pressed={selected === path}
                                    aria-label={`${humanize(c)}, row ${i + 1}: show evidence`}
                                  >
                                    {row?.[c] == null ? (
                                      <span className="text-slate-300">—</span>
                                    ) : (
                                      <span className={f?.quality?.level === "low" ? "text-red-700" : undefined}>
                                        {shown(path, leafSchema(result.schema, path), row[c])}
                                      </span>
                                    )}
                                  </button>
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          );
        })}

        {sel && <EvidencePanel field={sel} />}

        {v.rules.length > 0 && (
          <div className="card p-4">
            <h3 className="mb-2 text-sm font-semibold text-slate-700">Validation rules</h3>
            <ul className="space-y-1.5 text-sm" data-testid="rules">
              {v.rules.map((r) => (
                <li key={r.id} className="flex gap-2">
                  <span
                    className={`pill shrink-0 ${
                      r.status === "passed"
                        ? "bg-emerald-50 text-emerald-700"
                        : r.status === "failed"
                          ? "bg-red-50 text-red-700"
                          : "bg-slate-100 text-slate-600"
                    }`}
                  >
                    {r.status}
                  </span>
                  <span className="text-slate-700">
                    {r.description ?? r.id}
                    {r.message && <span className="text-slate-500"> — {r.message}</span>}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {v.errors.length > 0 && (
          <div className="card p-4">
            <h3 className="mb-2 text-sm font-semibold text-slate-700">Schema validation errors</h3>
            <ul className="list-disc space-y-1 pl-5 text-sm text-red-700">
              {v.errors.map((e, i) => (
                <li key={i}>
                  <code>{e.path || "(root)"}</code>: {e.message}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}

function FieldRow({
  field,
  value,
  original,
  currency,
  editing,
  schema,
  selected,
  onSelect,
  onEdit,
}: {
  field: FieldResult;
  value: unknown;
  original: unknown;
  currency: unknown;
  editing: boolean;
  schema: JsonSchema | undefined;
  selected: boolean;
  onSelect: () => void;
  onEdit: (v: unknown) => void;
}) {
  const t = typeOf(schema);
  const changed = !editing && formatValue(value) !== formatValue(original);
  return (
    <tr
      className={`cursor-pointer border-t border-slate-100 align-top ${selected ? "bg-brand-50" : "hover:bg-slate-50"}`}
      onClick={onSelect}
      data-testid={`field-${field.path}`}
    >
      <td className="px-3 py-2">
        {editing ? (
          <div className="font-medium text-slate-700">{humanize(field.path)}</div>
        ) : (
          // The row is clickable; this button is the keyboard way to open the field's evidence.
          <button
            type="button"
            className="text-left font-medium text-slate-700 focus-visible:outline-2 focus-visible:outline-brand-500"
            aria-pressed={selected}
          >
            {humanize(field.path)}
          </button>
        )}
        {field.evidence?.page != null && <div className="text-xs text-slate-400">page {field.evidence.page}</div>}
      </td>
      <td className="px-3 py-2">
        {editing ? (
          t === "boolean" ? (
            <select
              className="input"
              aria-label={field.path}
              value={value == null ? "" : String(value)}
              onChange={(e) => onEdit(e.target.value === "" ? null : e.target.value === "true")}
            >
              <option value="">(empty)</option>
              <option value="true">true</option>
              <option value="false">false</option>
            </select>
          ) : (
            // Text, not a number box: a number box silently turns "91,56" into 9156 or into nothing.
            <TextBox
              className="input"
              aria-label={field.path}
              inputMode={t === "number" ? "decimal" : t === "integer" ? "numeric" : undefined}
              initial={value}
              onText={(raw) => onEdit(coerce(raw, schema))}
            />
          )
        ) : value == null ? (
          <span className="text-slate-400 italic">not found</span>
        ) : (
          <span className="break-words text-slate-900" data-testid="field-value">
            {shown(field.path, schema, value, currency)}
            {changed && (
              <span className="ml-2 text-xs text-violet-700" title={`Extracted: ${shown(field.path, schema, original, currency)}`}>
                (corrected)
              </span>
            )}
          </span>
        )}
        {field.grounded === false && <div className="mt-1 text-xs text-red-700">Not found in the document text — verify.</div>}
      </td>
      <td className="hidden px-3 py-2 sm:table-cell">
        <div className="flex flex-wrap gap-1">
          {field.status === "missing" ? (
            <span className="pill bg-slate-100 text-slate-500">missing</span>
          ) : (
            field.quality && <QualityPill level={field.quality.level} score={field.quality.score} />
          )}
          {field.validation.status !== "not_validated" && field.validation.status !== "valid" && (
            <ValidationPill status={field.validation.status} />
          )}
        </div>
      </td>
    </tr>
  );
}

export function EvidencePanel({ field }: { field: FieldResult }) {
  return (
    <div className="card p-4 text-sm" data-testid="evidence-panel">
      <h3 className="mb-2 font-semibold text-slate-700">Evidence · {field.path}</h3>
      <dl className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 sm:grid-cols-[8rem_minmax(0,1fr)]">
        <dt className="text-slate-500">Status</dt>
        <dd>{field.status}</dd>
        <dt className="text-slate-500">Method</dt>
        <dd className="font-mono text-xs break-words">{field.method ?? "—"}</dd>
        <dt className="text-slate-500">Page</dt>
        <dd>{field.evidence?.page ?? "—"}</dd>
        <dt className="text-slate-500">Supporting text</dt>
        <dd className="font-mono text-xs break-words">{field.evidence?.text ?? "—"}</dd>
        <dt className="text-slate-500">Bounding box</dt>
        <dd className="font-mono text-xs break-words">{field.evidence?.bbox ? field.evidence.bbox.map((n) => n.toFixed(1)).join(", ") : "not available for this format"}</dd>
        <dt className="text-slate-500">Validation</dt>
        <dd>
          <ValidationPill status={field.validation.status} />
          {field.validation.messages.map((m, i) => (
            <div key={i} className="text-xs text-slate-600">
              {m}
            </div>
          ))}
        </dd>
        {field.quality && (
          <>
            <dt className="text-slate-500">Quality (heuristic)</dt>
            <dd>
              <QualityPill level={field.quality.level} score={field.quality.score} />
              <div className="mt-1 font-mono text-xs break-words text-slate-500">{field.quality.signals.join(" · ")}</div>
            </dd>
          </>
        )}
        {field.notes.length > 0 && (
          <>
            <dt className="text-slate-500">Notes</dt>
            <dd className="text-xs text-slate-600">{field.notes.join("; ")}</dd>
          </>
        )}
      </dl>
    </div>
  );
}
