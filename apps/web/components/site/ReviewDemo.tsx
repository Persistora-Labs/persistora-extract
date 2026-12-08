"use client";

import { useId, useMemo, useState } from "react";

import type { FieldResult } from "@/lib/types";

import { SAMPLES } from "./samples";

// The rest of a bookkeeper's review, on the same fictional invoice as the evidence demo above:
// fix the exceptions, approve the bill, export it. Everything happens in this browser; the rules
// mirror the workspace (docs/exports/ACCOUNTING_CSV.md): only an approved bill is exported, every
// required value must be present, an edit after approval withdraws it, the original is kept.

const SAMPLE = SAMPLES[0];

/** The header of the workspace's generic accounting CSV, in its order. */
const CSV_COLUMNS = [
  "supplier_name",
  "invoice_number",
  "invoice_date",
  "due_date",
  "currency",
  "subtotal",
  "tax_amount",
  "total_amount",
  "account_code",
  "tax_code",
  "description",
  "source_document",
  "extraction_id",
] as const;

type Key = "vendor_name" | "invoice_number" | "invoice_date" | "due_date" | "currency" | "subtotal" | "tax" | "total_amount" | "account_code";

const FIELDS: { key: Key; label: string; required: boolean; amount?: boolean }[] = [
  { key: "vendor_name", label: "Supplier", required: true },
  { key: "invoice_number", label: "Invoice number", required: true },
  { key: "invoice_date", label: "Invoice date", required: true },
  { key: "due_date", label: "Due date", required: false },
  { key: "currency", label: "Currency", required: true },
  { key: "subtotal", label: "Subtotal", required: false, amount: true },
  { key: "tax", label: "Tax", required: false, amount: true },
  { key: "total_amount", label: "Total", required: true, amount: true },
  { key: "account_code", label: "Account code", required: true },
];

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const AMOUNT = /^-?\d+(\.\d{1,2})?$/;

function initial(): Record<Key, string> {
  const d = SAMPLE.result.data as Record<string, unknown>;
  const out = {} as Record<Key, string>;
  for (const f of FIELDS) {
    const v = f.key === "account_code" ? null : d[f.key];
    out[f.key] = v === null || v === undefined ? "" : f.amount ? Number(v).toFixed(2) : String(v);
  }
  return out;
}

/** What is wrong with a value, as the review screen would say it; null when it can be approved. */
function problem(key: Key, value: string, required: boolean): string | null {
  const v = value.trim();
  if (!v) return required ? "Required for the export" : null;
  if (key === "currency" && !/^[A-Z]{3}$/.test(v)) return "Three-letter code, such as USD";
  if ((key === "invoice_date" || key === "due_date") && !DATE.test(v)) return "Date as YYYY-MM-DD";
  if ((key === "subtotal" || key === "tax" || key === "total_amount") && !AMOUNT.test(v)) return "A number with up to 2 decimals";
  return null;
}

/** A CSV cell: quoted when needed; a leading = + - @ is written after a ' so spreadsheets do not run it. */
function cell(value: string): string {
  let v = value;
  if (/^[=+\-@\t\r]/.test(v) && !AMOUNT.test(v)) v = `'${v}`;
  return /[",\n\r;]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v;
}

export function ReviewDemo() {
  const uid = useId();
  const original = useMemo(initial, []);
  const fields = useMemo(
    () => Object.fromEntries(SAMPLE.result.fields.map((f) => [f.path, f])) as Record<string, FieldResult>,
    [],
  );
  const [values, setValues] = useState<Record<Key, string>>(original);
  const [checkedSupplier, setCheckedSupplier] = useState(false);
  const [reviewer, setReviewer] = useState("");
  const [approved, setApproved] = useState<{ by: string; at: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const problems = FIELDS.map((f) => ({ ...f, problem: problem(f.key, values[f.key], f.required) })).filter((f) => f.problem);
  const supplierOpen = !checkedSupplier && values.vendor_name === original.vendor_name;
  const open = problems.length + (supplierOpen ? 1 : 0);
  const filename = SAMPLE.result.sample.source.split("/").pop() ?? "invoice.pdf";

  function edit(key: Key, value: string) {
    setValues((cur) => ({ ...cur, [key]: value }));
    if (approved) {
      setApproved(null);
      setNotice("A value changed after approval, so the approval was withdrawn. Approve again to export.");
    }
  }

  function reset() {
    setValues(original);
    setCheckedSupplier(false);
    setReviewer("");
    setApproved(null);
    setNotice(null);
  }

  function approve(e: React.FormEvent) {
    e.preventDefault();
    if (open > 0 || !reviewer.trim()) return;
    setApproved({ by: reviewer.trim(), at: new Date().toISOString().slice(0, 16).replace("T", " ") });
    setNotice(null);
  }

  const row: Record<(typeof CSV_COLUMNS)[number], string> = {
    supplier_name: values.vendor_name.trim(),
    invoice_number: values.invoice_number.trim(),
    invoice_date: values.invoice_date.trim(),
    due_date: values.due_date.trim(),
    currency: values.currency.trim(),
    subtotal: values.subtotal.trim(),
    tax_amount: values.tax.trim(),
    total_amount: values.total_amount.trim(),
    account_code: values.account_code.trim(),
    tax_code: "",
    description: "",
    source_document: filename,
    extraction_id: "sample",
  };
  const csv = [CSV_COLUMNS.join(","), ...(approved ? [CSV_COLUMNS.map((c) => cell(row[c])).join(",")] : [])].join("\r\n") + "\r\n";
  const csvHref = `data:text/csv;charset=utf-8,${encodeURIComponent(csv)}`;

  return (
    <div className="rounded-xl border border-slate-200 bg-white shadow-sm" data-testid="review-demo">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <h3 className="font-semibold text-slate-900">
          {SAMPLE.result.data.vendor_name as string} · invoice {SAMPLE.result.data.invoice_number as string}
        </h3>
        <p className="text-sm" aria-live="polite" data-testid="review-demo-status">
          {approved ? (
            <span className="pill bg-emerald-100 text-emerald-800">
              Approved by {approved.by}, {approved.at}
            </span>
          ) : open > 0 ? (
            <span className="pill bg-amber-100 text-amber-900">
              {open} {open === 1 ? "item needs" : "items need"} attention
            </span>
          ) : (
            <span className="pill bg-sky-100 text-sky-800">Ready to approve</span>
          )}
        </p>
      </div>

      <div className="grid gap-0 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="min-w-0 p-4">
          <p className="text-sm font-semibold text-slate-900">
            <span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-indigo-600 text-xs text-white">3</span>
            Fix the exceptions
          </p>
          <div className="mt-3 space-y-3">
            {FIELDS.map((f) => {
              const id = `${uid}-${f.key}`;
              const source = fields[f.key];
              const changed = values[f.key] !== original[f.key];
              const err = problem(f.key, values[f.key], f.required);
              const label = changed ? (original[f.key] ? "corrected" : "entered") : f.key === "account_code" ? "typed by reviewer" : source?.status === "missing" ? "not found" : "extracted";
              return (
                <div key={f.key} className="grid gap-x-3 gap-y-1 sm:grid-cols-[9rem_minmax(0,1fr)]" data-testid={`review-demo-field-${f.key}`}>
                  <label htmlFor={id} className="pt-2 text-sm font-medium text-slate-700">
                    {f.label}
                    {f.required && <span className="sr-only"> (required)</span>}
                  </label>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <input
                        id={id}
                        className={`input ${err ? "border-amber-400" : ""}`}
                        value={values[f.key]}
                        inputMode={f.amount ? "decimal" : undefined}
                        placeholder={f.key === "currency" ? "e.g. USD" : f.key === "account_code" ? "e.g. 6100" : undefined}
                        aria-invalid={!!err}
                        aria-describedby={`${id}-note`}
                        onChange={(e) => edit(f.key, f.key === "currency" ? e.target.value.toUpperCase() : e.target.value)}
                        data-testid={`review-demo-input-${f.key}`}
                      />
                      <span
                        className={`pill shrink-0 ${changed ? "bg-violet-100 text-violet-800" : "bg-slate-100 text-slate-600"}`}
                        data-testid={`review-demo-origin-${f.key}`}
                      >
                        {label}
                      </span>
                    </div>
                    <p id={`${id}-note`} className="mt-1 text-xs text-slate-500">
                      {err ? <span className="font-medium text-amber-800">{err}. </span> : null}
                      {f.key === "vendor_name" && (
                        <>
                          Low heuristic quality: the page reads <q className="font-mono">{source?.evidence?.text}</q>.{" "}
                          {values.vendor_name === original.vendor_name && (
                            <label className="inline-flex items-center gap-1.5 font-medium text-slate-700">
                              <input
                                type="checkbox"
                                checked={checkedSupplier}
                                onChange={(e) => {
                                  setCheckedSupplier(e.target.checked);
                                  if (approved && !e.target.checked) {
                                    setApproved(null);
                                    setNotice("The supplier is no longer marked as checked, so the approval was withdrawn.");
                                  }
                                }}
                                data-testid="review-demo-check-supplier"
                              />
                              Checked against the page
                            </label>
                          )}
                        </>
                      )}
                      {f.key === "currency" && !changed && "The invoice prints amounts with $ but no currency code, so the engine left it empty rather than guess. Enter the client's currency."}
                      {f.key === "account_code" && "Never filled in automatically: the reviewer chooses the expense account."}
                      {changed && original[f.key] && (
                        <>
                          {" "}Original kept: <span className="font-mono">{original[f.key]}</span>
                        </>
                      )}
                      {f.key !== "vendor_name" && f.key !== "currency" && f.key !== "account_code" && !changed && source?.evidence?.text && (
                        <>
                          From the page: <q className="font-mono">{source.evidence.text}</q>
                        </>
                      )}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
          <button type="button" onClick={reset} className="mt-4 text-sm text-indigo-700 underline underline-offset-2" data-testid="review-demo-reset">
            Start over
          </button>
        </div>

        <div className="min-w-0 space-y-5 border-t border-slate-200 bg-slate-50 p-4 lg:border-t-0 lg:border-l">
          <form onSubmit={approve} className="space-y-2">
            <p className="text-sm font-semibold text-slate-900">
              <span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-indigo-600 text-xs text-white">4</span>
              Approve the bill
            </p>
            <label htmlFor={`${uid}-reviewer`} className="block text-sm text-slate-700">
              Reviewer name
            </label>
            <div className="flex gap-2">
              <input
                id={`${uid}-reviewer`}
                className="input"
                value={reviewer}
                onChange={(e) => setReviewer(e.target.value)}
                placeholder="e.g. Sam Rivera"
                data-testid="review-demo-reviewer"
              />
              <button className="site-btn-primary shrink-0" disabled={open > 0 || !reviewer.trim() || !!approved} data-testid="review-demo-approve">
                Approve
              </button>
            </div>
            <p className="text-xs text-slate-500" data-testid="review-demo-approve-hint">
              {approved
                ? "Changing any value now withdraws the approval."
                : open > 0
                  ? `Resolve the ${open} open ${open === 1 ? "item" : "items"} first: ${[...(supplierOpen ? ["check the supplier"] : []), ...problems.map((p) => p.label.toLowerCase())].join(", ")}.`
                  : "Every required value is present."}
            </p>
            {notice && (
              <p className="rounded-md border border-amber-200 bg-amber-50 px-2 py-1.5 text-xs text-amber-950" role="status" data-testid="review-demo-notice">
                {notice}
              </p>
            )}
          </form>

          <div className="space-y-2">
            <p className="text-sm font-semibold text-slate-900">
              <span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-indigo-600 text-xs text-white">5</span>
              Export
            </p>
            <p className="text-sm text-slate-700" data-testid="review-demo-export-summary">
              {approved ? "1 approved bill in the export, 0 left out." : "0 bills in the export. Left out: this invoice, because it is not approved."}
            </p>
            <pre className="max-h-40 overflow-auto rounded-md bg-slate-900 p-2 text-[11px] leading-relaxed text-slate-100" data-testid="review-demo-csv">
              {csv}
            </pre>
            <a
              href={approved ? csvHref : undefined}
              download={approved ? "sample-generic.csv" : undefined}
              aria-disabled={!approved}
              className={`site-btn-secondary ${approved ? "" : "pointer-events-none opacity-50"}`}
              data-testid="review-demo-download"
            >
              Download generic CSV
            </a>
            <p className="text-xs text-slate-500">
              Generic CSV: the workspace&apos;s own column layout. It has not yet been verified with an accounting product&apos;s import; during a
              pilot it is mapped to your firm&apos;s bill import template and checked in a test company first.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
