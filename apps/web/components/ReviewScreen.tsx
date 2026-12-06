"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { api, ApiError, errorText } from "@/lib/api";
import { formatValue, humanize } from "@/lib/hooks";
import type { ExtractionResult, ReviewEvent, ReviewField, ReviewState, ReviewStatus } from "@/lib/types";

import { DocumentPreview } from "./DocumentPreview";
import { ErrorBox, Notice, QualityPill } from "./ui";

const REVIEWER_KEY = "persistora.reviewer";

const LABELS: Record<string, string> = {
  vendor_name: "Vendor",
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  subtotal: "Subtotal",
  tax: "Tax",
  total_amount: "Total",
};

const label = (path: string) => LABELS[path] ?? humanize(path);

const REVIEW_STATUS: Record<ReviewStatus, [string, string]> = {
  not_reviewed: ["Not reviewed", "bg-slate-100 text-slate-700"],
  in_review: ["In review", "bg-sky-100 text-sky-800"],
  approved: ["Approved", "bg-emerald-100 text-emerald-800"],
  changed_after_approval: ["Changed after approval", "bg-amber-100 text-amber-900"],
};

const FIELD_STATUS: Record<ReviewField["status"], [string, string]> = {
  missing_required: ["required, empty", "bg-red-50 text-red-700"],
  invalid: ["invalid", "bg-red-50 text-red-700"],
  missing: ["not found", "bg-amber-50 text-amber-800"],
  rule_failed: ["rule failed", "bg-amber-50 text-amber-800"],
  check: ["check", "bg-amber-50 text-amber-800"],
  valid: ["passes checks", "bg-emerald-50 text-emerald-700"],
};

/** The text an input shows for a stored value: amounts with two decimals, empty as "". */
function show(kind: ReviewField["kind"] | undefined, v: unknown): string {
  if (v === null || v === undefined) return "";
  if (kind === "number" && typeof v === "number" && Math.abs(v * 100 - Math.round(v * 100)) < 1e-6) return v.toFixed(2);
  return formatValue(v);
}

function when(iso: string): string {
  return new Date(iso).toLocaleString();
}

/**
 * Review one invoice: fields with problems first, the page with the evidence box next to them,
 * corrections saved apart from the extractor's result, approval, and the approved CSV.
 */
export function ReviewScreen({ result, onChange }: { result: ExtractionResult; onChange?: () => void }) {
  const id = result.id;
  const [review, setReview] = useState<ReviewState | null>(null);
  const [order, setOrder] = useState<string[]>([]);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => setReviewer(window.localStorage.getItem(REVIEWER_KEY) ?? ""), []);

  const apply = useCallback((r: ReviewState) => {
    setReview(r);
    // Keep the order the reviewer started with, so rows do not jump while they work.
    setOrder((o) => (o.length ? o : r.fields.map((f) => f.path)));
    setSelected((s) => s ?? r.fields[0]?.path ?? null);
  }, []);

  useEffect(() => {
    let alive = true;
    api
      .review(id)
      .then((r) => alive && apply(r))
      .catch((e) => alive && setError(errorText(e)));
    return () => {
      alive = false;
    };
  }, [id, apply]);

  const byPath = useMemo(() => Object.fromEntries((review?.fields ?? []).map((f) => [f.path, f])), [review]);
  const dirty = Object.entries(draft).filter(([p, v]) => byPath[p] && v !== show(byPath[p].kind, byPath[p].value));

  if (!review) {
    return error ? <ErrorBox>{error}</ErrorBox> : <p className="text-sm text-slate-500">Loading review…</p>;
  }

  const rows = order.map((p) => byPath[p]).filter(Boolean);
  const blocking = review.issues.filter((i) => i.severity === "blocking");
  const warnings = review.issues.filter((i) => i.severity === "warning");
  const [statusText, statusClass] = REVIEW_STATUS[review.status];
  const approval = review.approval;

  function rememberReviewer(name: string) {
    setReviewer(name);
    if (name.trim()) window.localStorage.setItem(REVIEWER_KEY, name.trim());
    else window.localStorage.removeItem(REVIEWER_KEY);
  }

  async function run(kind: string, action: () => Promise<void>) {
    setBusy(kind);
    setError(null);
    setMessage(null);
    try {
      await action();
    } catch (e) {
      const field = e instanceof ApiError ? (e.details as { field?: string } | null)?.field : undefined;
      if (field) setFieldError({ [field]: e instanceof Error ? e.message : String(e) });
      else setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  const save = () =>
    run("save", async () => {
      setFieldError({});
      const changes = Object.fromEntries(dirty.map(([p, v]) => [p, v.trim() === "" ? null : v.trim()]));
      const r = await api.reviewCorrect(id, changes, reviewer.trim());
      apply(r);
      onChange?.();
      setDraft({});
      setAck(false);
      setMessage(
        `Saved ${dirty.length} correction${dirty.length === 1 ? "" : "s"}. Validation ran again on the reviewed values; the extractor's original result is kept.`,
      );
    });

  const approve = () =>
    run("approve", async () => {
      apply(await api.reviewApprove(id, reviewer.trim(), ack));
      onChange?.();
      setAck(false);
      setMessage("Invoice approved. The approved CSV is ready to download.");
    });

  const canApprove =
    review.status !== "approved" && !blocking.length && !dirty.length && !!reviewer.trim() && (!warnings.length || ack) && !busy;

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" data-testid="review-screen">
      <div className="lg:sticky lg:top-20 lg:h-[calc(100vh-7rem)]">
        <DocumentPreview documentId={result.document_id} result={result} selected={selected} onSelect={setSelected} />
      </div>

      <div className="space-y-4">
        <div className="card p-4">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className={`pill ${statusClass}`} data-testid="review-status">
              {statusText}
            </span>
            {approval && (
              <span className="text-slate-600" data-testid="approval-note">
                {review.status === "approved" ? "Approved" : "Last approved"} by {approval.reviewer} · {when(approval.created_at)}
              </span>
            )}
            {review.document && <span className="ml-auto truncate text-xs text-slate-500">{review.document.filename}</span>}
          </div>
          <label className="mt-3 block">
            <span className="label">Reviewer</span>
            <input
              className="input"
              value={reviewer}
              onChange={(e) => rememberReviewer(e.target.value)}
              placeholder="Your name: recorded with each correction and approval"
              maxLength={100}
              data-testid="reviewer"
            />
          </label>
          <div className="mt-3 flex flex-wrap gap-2">
            <button
              className="btn-primary"
              onClick={() => run("csv", () => api.downloadApproved(id))}
              disabled={!review.can_export || !!busy}
              data-testid="download-approved"
            >
              Download approved CSV
            </button>
            <button className="btn-secondary" onClick={() => run("original", () => api.download(id, "json", false))} disabled={!!busy}>
              Original extraction (JSON)
            </button>
          </div>
          {!review.can_export && (
            <p className="mt-2 text-xs text-slate-500">
              {review.status === "changed_after_approval"
                ? "A value changed after approval. Approve the invoice again to export it."
                : "The approved CSV is available once the invoice is approved."}
            </p>
          )}
          {message && (
            <p className="mt-3 text-sm text-emerald-700" data-testid="review-message">
              {message}
            </p>
          )}
          {error && (
            <div className="mt-3">
              <ErrorBox>{error}</ErrorBox>
            </div>
          )}
        </div>

        <div className="card p-4" data-testid="review-issues">
          <h2 className="mb-2 text-sm font-semibold text-slate-700">
            Unresolved issues {review.issues.length > 0 && <span className="text-slate-500">({review.issues.length})</span>}
          </h2>
          {review.issues.length === 0 ? (
            <p className="text-sm text-emerald-700">None. The reviewed values pass the schema and every invoice rule.</p>
          ) : (
            <ul className="space-y-1.5 text-sm">
              {review.issues.map((issue, i) => (
                <li key={i} className="flex gap-2" data-testid="review-issue">
                  <span
                    className={`pill shrink-0 ${issue.severity === "blocking" ? "bg-red-50 text-red-700" : "bg-amber-50 text-amber-800"}`}
                  >
                    {issue.severity === "blocking" ? "must fix" : "check"}
                  </span>
                  <button
                    type="button"
                    className="text-left text-slate-700 hover:underline disabled:no-underline"
                    disabled={!issue.field || !byPath[issue.field]}
                    onClick={() => issue.field && setSelected(issue.field)}
                  >
                    {issue.field && byPath[issue.field] ? <strong>{label(issue.field)}: </strong> : null}
                    {issue.message}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="card overflow-hidden">
          <div className="flex items-baseline justify-between gap-2 border-b border-slate-200 px-4 py-2">
            <h2 className="text-sm font-semibold text-slate-700">Invoice fields</h2>
            <span className="text-xs text-slate-500">Problems first · select a field to see its source on the page</span>
          </div>
          <ul>
            {rows.map((f) => (
              <ReviewRow
                key={f.path}
                field={f}
                value={draft[f.path] ?? show(f.kind, f.value)}
                error={fieldError[f.path]}
                selected={selected === f.path}
                onSelect={() => setSelected(f.path)}
                onChange={(v) => setDraft((d) => ({ ...d, [f.path]: v }))}
              />
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 px-4 py-3">
            <button className="btn-primary" onClick={save} disabled={!dirty.length || !!busy} data-testid="save-review">
              {busy === "save" ? "Saving…" : "Save corrections"}
            </button>
            {dirty.length > 0 && (
              <>
                <button className="btn-secondary" onClick={() => (setDraft({}), setFieldError({}))} disabled={!!busy}>
                  Discard
                </button>
                <span className="text-xs text-slate-500">
                  {dirty.length} unsaved change{dirty.length === 1 ? "" : "s"}
                </span>
              </>
            )}
          </div>
        </div>

        <div className="card p-4" data-testid="approve-panel">
          <h2 className="mb-2 text-sm font-semibold text-slate-700">Approval</h2>
          {review.status === "approved" && approval ? (
            <p className="text-sm text-emerald-700">
              Approved by {approval.reviewer} on {when(approval.created_at)}
              {approval.acknowledged_issues?.length
                ? `, with ${approval.acknowledged_issues.length} issue${approval.acknowledged_issues.length === 1 ? "" : "s"} acknowledged`
                : ""}
              . Changing any value will require approval again.
            </p>
          ) : (
            <div className="space-y-2 text-sm">
              {review.status === "changed_after_approval" && approval && (
                <Notice tone="warn">
                  A value changed after {approval.reviewer} approved this invoice on {when(approval.created_at)}. Check the history below and
                  approve again before exporting.
                </Notice>
              )}
              {blocking.length > 0 && (
                <p className="text-red-700">
                  Fix {blocking.length} issue{blocking.length === 1 ? "" : "s"} marked “must fix” before approving.
                </p>
              )}
              {!blocking.length && warnings.length > 0 && (
                <label className="flex items-start gap-2 text-slate-700">
                  <input type="checkbox" className="mt-0.5" checked={ack} onChange={(e) => setAck(e.target.checked)} data-testid="acknowledge" />
                  <span>
                    I checked the {warnings.length} open issue{warnings.length === 1 ? "" : "s"} against the document and approve anyway.
                  </span>
                </label>
              )}
              {dirty.length > 0 && <p className="text-xs text-slate-500">Save or discard your corrections before approving.</p>}
              {!reviewer.trim() && <p className="text-xs text-slate-500">Enter your name as reviewer above; it is recorded with the approval.</p>}
              <button className="btn-primary" onClick={approve} disabled={!canApprove} data-testid="approve">
                {busy === "approve" ? "Approving…" : "Approve invoice"}
              </button>
            </div>
          )}
        </div>

        <History events={review.history} fields={byPath} />
      </div>
    </div>
  );
}

function ReviewRow({
  field,
  value,
  error,
  selected,
  onSelect,
  onChange,
}: {
  field: ReviewField;
  value: string;
  error?: string;
  selected: boolean;
  onSelect: () => void;
  onChange: (v: string) => void;
}) {
  const [statusText, statusClass] = FIELD_STATUS[field.status];
  const lowQuality = !field.corrected && field.quality?.level === "low" && field.status === "valid";
  const inputId = `review-${field.path}`;
  const ev = field.evidence;
  return (
    <li
      className={`border-t border-slate-100 px-4 py-3 first:border-t-0 ${selected ? "bg-brand-50" : "hover:bg-slate-50"}`}
      onClick={onSelect}
      data-testid={`review-field-${field.path}`}
      data-selected={selected}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label htmlFor={inputId} className="font-medium text-slate-800">
          {label(field.path)}
          {field.required && <span className="text-slate-400"> (required)</span>}
        </label>
        <div className="flex flex-wrap gap-1">
          {field.corrected && <span className="pill bg-violet-100 text-violet-800">corrected</span>}
          <span className={`pill ${statusClass}`} data-testid="field-review-status">
            {statusText}
          </span>
          {lowQuality && (
            <span className="pill bg-red-50 text-red-700" title="Heuristic quality indicator, not a calibrated probability">
              low quality: check
            </span>
          )}
        </div>
      </div>
      <input
        id={inputId}
        className="input mt-1.5"
        type={field.kind === "number" ? "number" : field.kind === "date" ? "date" : "text"}
        step={field.kind === "number" ? "0.01" : undefined}
        inputMode={field.kind === "number" ? "decimal" : undefined}
        value={value}
        onFocus={onSelect}
        onChange={(e) => onChange(e.target.value)}
      />
      {error && <p className="mt-1 text-xs text-red-700">{error}</p>}
      {field.messages.map((m, i) => (
        <p key={i} className="mt-1 text-xs text-amber-800">
          {m}
        </p>
      ))}
      {(field.review_reasons ?? []).map((m, i) => (
        <p key={`r${i}`} className="mt-1 text-xs text-amber-800" data-testid="review-reason">
          {m}
        </p>
      ))}
      <p className="mt-1 text-xs text-slate-500">
        Extractor returned:{" "}
        <span className="font-mono text-slate-700" data-testid="original-value">
          {field.original_value == null ? "nothing" : show(field.kind, field.original_value)}
        </span>
      </p>
      {selected && (
        <div className="mt-2 rounded-md border border-slate-200 bg-white p-2 text-xs" data-testid="field-source">
          {ev?.page != null ? (
            <>
              <div>
                <span className="text-slate-500">Source on page {ev.page}: </span>
                <span className="font-mono break-words text-slate-800">{ev.text ?? "—"}</span>
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-slate-500">
                <span className="font-mono">{field.method ?? "—"}</span>
                {field.quality && <QualityPill level={field.quality.level} score={field.quality.score} />}
              </div>
              {field.corrected && (
                <p className="mt-1 text-violet-800">
                  The box marks where the extractor read its value ({show(field.kind, field.original_value)}), not your correction.
                </p>
              )}
            </>
          ) : field.corrected ? (
            <p className="text-slate-600" data-testid="no-evidence">
              The extractor found no source for {label(field.path).toLowerCase()}; this value was entered by a reviewer. Compare it with the
              page on the left.
            </p>
          ) : (
            <p className="text-amber-800" data-testid="no-evidence">
              The extractor found no source for {label(field.path).toLowerCase()}. The page stays on the left: find the value there and
              type it in.
            </p>
          )}
        </div>
      )}
    </li>
  );
}

function History({ events, fields }: { events: ReviewEvent[]; fields: Record<string, ReviewField> }) {
  const fmt = (path: string | undefined, v: unknown) => (v == null ? "empty" : show(path ? fields[path]?.kind : undefined, v));
  return (
    <div className="card p-4" data-testid="review-history">
      <h2 className="mb-2 text-sm font-semibold text-slate-700">Review history</h2>
      {events.length === 0 ? (
        <p className="text-sm text-slate-500">No changes yet: every value above is what the extractor returned.</p>
      ) : (
        <ol className="space-y-1.5 text-sm">
          {events.map((e) => (
            <li key={e.id} className="flex flex-wrap gap-x-2" data-testid="history-entry">
              <span className="text-xs text-slate-500 tabular-nums">{when(e.created_at)}</span>
              <span className="font-medium text-slate-700">{e.reviewer ?? (e.source === "corrections_api" ? "corrections API" : "unnamed")}</span>
              {e.kind === "correction" ? (
                <span className="text-slate-700">
                  changed {label(e.field ?? "")}: <span className="font-mono">{fmt(e.field, e.previous_value)}</span> →{" "}
                  <span className="font-mono">{fmt(e.field, e.new_value)}</span>
                </span>
              ) : (
                <span className="text-emerald-700">
                  approved the invoice
                  {e.acknowledged_issues?.length ? ` (${e.acknowledged_issues.length} issue${e.acknowledged_issues.length === 1 ? "" : "s"} acknowledged)` : ""}
                </span>
              )}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
