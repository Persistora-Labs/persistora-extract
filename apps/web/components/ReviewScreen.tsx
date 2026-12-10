"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { can, ROLE_LABEL, useAccess } from "@/lib/access";
import { api, ApiError, errorText } from "@/lib/api";
import { formatAmount, formatValue, humanize, useLeaveGuard } from "@/lib/hooks";
import type { DuplicateDecision, DuplicateMatch, ExtractionResult, ReviewEvent, ReviewField, ReviewState, ReviewStatus } from "@/lib/types";

import { reviewHref } from "./BatchScreen";
import { DocumentPreview } from "./DocumentPreview";
import { ErrorBox, Notice, QualityPill } from "./ui";

const REVIEWER_KEY = "persistora.reviewer";

const LABELS: Record<string, string> = {
  vendor_name: "Vendor",
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  due_date: "Due date",
  currency: "Currency",
  subtotal: "Subtotal",
  tax: "Tax",
  total_amount: "Total",
  account_code: "Account code",
  tax_code: "Tax code",
  description: "Description",
};

const SIGNAL_LABELS: Record<string, string> = {
  vendor_name: "Supplier",
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  currency: "Currency",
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
  empty: ["empty", "bg-slate-100 text-slate-600"],
  entered: ["entered", "bg-indigo-50 text-indigo-800"],
};

/** Where a value came from, in the words the reviewer reads. */
const SOURCE: Record<string, [string, string]> = {
  extracted: ["from document", "bg-slate-100 text-slate-700"],
  corrected: ["corrected", "bg-violet-100 text-violet-800"],
  entered: ["entered by reviewer", "bg-indigo-100 text-indigo-800"],
};

/** The text an input shows for a stored value: amounts with two decimals, empty as "". */
function show(kind: ReviewField["kind"] | undefined, v: unknown): string {
  if (v === null || v === undefined) return "";
  if (kind === "number" && typeof v === "number" && Math.abs(v * 100 - Math.round(v * 100)) < 1e-6) return v.toFixed(2);
  return formatValue(v);
}

/** A stored value for reading (history, what the extractor returned): amounts with separators. */
function display(kind: ReviewField["kind"] | undefined, v: unknown): string {
  return kind === "number" ? formatAmount(v) : show(kind, v);
}

const UNSAVED = "You have corrections on this invoice that are not saved. Leave without saving them?";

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
  // Set when an approval was refused because the invoice changed after this screen loaded it.
  const [changedSinceOpened, setChangedSinceOpened] = useState(false);

  // A signed-in staff account approves under its own name (the server records that name, not a
  // typed one); with an API key or a local install the reviewer types a name.
  const { identity } = useAccess();
  const staffName = identity?.type === "staff" ? (identity.staff?.display_name ?? null) : null;
  // The server refuses approval and export to a preparer; the screen says so instead of offering it.
  const mayApprove = can(identity, "review.approve");
  const mayExport = can(identity, "export.create");
  const roleLabel = ROLE_LABEL[identity?.role ?? ""] ?? "";
  useEffect(() => setReviewer(staffName ?? window.localStorage.getItem(REVIEWER_KEY) ?? ""), [staffName]);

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
  useLeaveGuard(dirty.length > 0, UNSAVED);

  if (!review) {
    return error ? <ErrorBox>{error}</ErrorBox> : <p className="text-sm text-slate-500">Loading review…</p>;
  }

  const rows = order.map((p) => byPath[p]).filter(Boolean);
  const invoiceRows = rows.filter((f) => f.origin !== "entered");
  const enteredRows = rows.filter((f) => f.origin === "entered");
  const clientCurrency = review.client?.default_currency ?? null;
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
      // A value the server refused (422 invalid_value) is shown next to its own box.
      const field = e instanceof ApiError ? (e.details as { field?: string } | null)?.field : undefined;
      if (field && byPath[field]) {
        setFieldError({ [field]: e instanceof Error ? e.message : String(e) });
        document.getElementById(`review-${field}`)?.focus();
      } else setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  const save = () =>
    run("save", async () => {
      setFieldError({});
      setChangedSinceOpened(false);
      // Exactly what the reviewer typed: the server checks it and says what is wrong.
      const changes = Object.fromEntries(dirty);
      const r = await api.reviewCorrect(id, changes, reviewer.trim());
      apply(r);
      onChange?.();
      // Clear only what was saved: a box edited while the request ran keeps its new text.
      setDraft((d) => Object.fromEntries(Object.entries(d).filter(([p, v]) => !(p in changes) || changes[p] !== v)));
      setAck(false);
      setMessage(
        `Saved ${dirty.length} correction${dirty.length === 1 ? "" : "s"}. Validation ran again on the reviewed values; the extractor's original result is kept.`,
      );
    });

  const approve = () =>
    run("approve", async () => {
      setChangedSinceOpened(false);
      try {
        apply(await api.reviewApprove(id, reviewer.trim(), ack, review.version));
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 409 && e.code === "review_changed")) throw e;
        // Someone (or another window) changed the invoice after this screen loaded it: show the
        // current values and let the reviewer check them before approving again.
        apply(await api.review(id));
        onChange?.();
        setAck(false);
        setChangedSinceOpened(true);
        return;
      }
      onChange?.();
      setAck(false);
      setMessage("Invoice approved. The approved CSV and JSON are ready to download.");
    });

  /** Typing in a box: keep the text as typed, and drop that box's old server message. */
  function edit(path: string, v: string) {
    setDraft((d) => ({ ...d, [path]: v }));
    setFieldError((fe) => {
      if (!(path in fe)) return fe;
      const rest = { ...fe };
      delete rest[path];
      return rest;
    });
  }

  const decide = (match: DuplicateMatch, decision: DuplicateDecision, reason: string) =>
    run("duplicate", async () => {
      apply(await api.reviewDuplicate(id, match.other.extraction_id, decision, reason.trim(), reviewer.trim()));
      onChange?.();
      setMessage(
        decision === "duplicate"
          ? `Marked as a duplicate of ${match.other.filename}. It stays in the batch and is left out of accounting exports.`
          : `Recorded: not a duplicate of ${match.other.filename}.`,
      );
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
          {staffName ? (
            <p
              className="mt-3 text-sm text-slate-600"
              data-testid="reviewer-identity"
            >
              Reviewing as{" "}
              <span className="font-medium text-slate-900">{staffName}</span>:
              your corrections and approval are recorded under your sign-in.
            </p>
          ) : (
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
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {mayExport && (
            <button
              className="btn-primary"
              onClick={() => run("csv", () => api.downloadApproved(id))}
              disabled={!review.can_export || !!busy}
              data-testid="download-approved"
            >
              Download approved CSV
            </button>
            )}
            {mayExport && (
            <button
              className="btn-secondary"
              onClick={() => run("json", () => api.downloadApproved(id, "json"))}
              disabled={!review.can_export || !!busy}
              data-testid="download-approved-json"
            >
              Download approved JSON
            </button>
            )}
            <button
              className="btn-secondary"
              onClick={() => run("original", () => api.download(id, "json", false))}
              disabled={!!busy}
              title="What the extractor read, before any correction or approval. Not the approved values."
              data-testid="download-original"
            >
              Extractor&apos;s original values, not reviewed (JSON)
            </button>
          </div>
          {!review.can_export && (
            <p className="mt-2 text-xs text-slate-500">
              {review.status === "changed_after_approval"
                ? "A value changed after approval. Approve the invoice again to export it."
                : "The approved CSV and JSON are available once the invoice is approved."}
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
            {invoiceRows.map((f) => (
              <ReviewRow
                key={f.path}
                field={f}
                value={draft[f.path] ?? show(f.kind, f.value)}
                error={fieldError[f.path]}
                selected={selected === f.path}
                onSelect={() => setSelected(f.path)}
                onChange={(v) => edit(f.path, v)}
                clientCurrency={clientCurrency}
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

        {enteredRows.length > 0 && (
          <div className="card overflow-hidden" data-testid="accounting-panel">
            <div className="border-b border-slate-200 px-4 py-2">
              <h2 className="text-sm font-semibold text-slate-700">Accounting</h2>
              <p className="text-xs text-slate-500">
                Typed in by the reviewer: these are not on the invoice and are never filled in automatically. Use the codes from the
                client&apos;s chart of accounts and tax settings.
              </p>
            </div>
            <ul>
              {enteredRows.map((f) => (
                <ReviewRow
                  key={f.path}
                  field={f}
                  value={draft[f.path] ?? show(f.kind, f.value)}
                  error={fieldError[f.path]}
                  selected={selected === f.path}
                  onSelect={() => setSelected(f.path)}
                  onChange={(v) => edit(f.path, v)}
                />
              ))}
            </ul>
            <div className="border-t border-slate-200 px-4 py-3 text-sm">
              {review.accounting && (
                <div data-testid="accounting-readiness" data-ready={review.accounting.ready}>
                  {review.accounting.ready ? (
                    <p className="text-emerald-700">Ready for the {review.accounting.label} once approved.</p>
                  ) : (
                    <>
                      <p className="text-amber-900">Not yet ready for the {review.accounting.label}:</p>
                      <ul className="mt-1 list-inside list-disc text-xs text-amber-900">
                        {review.accounting.problems.map((p, i) => (
                          <li key={i}>{p}</li>
                        ))}
                      </ul>
                    </>
                  )}
                </div>
              )}
              <button className="btn-primary mt-2" onClick={save} disabled={!dirty.length || !!busy} data-testid="save-accounting">
                {busy === "save" ? "Saving…" : "Save corrections"}
              </button>
            </div>
          </div>
        )}

        {!!review.duplicates?.length && (
          <Duplicates
            matches={review.duplicates}
            self={id}
            reviewer={reviewer}
            busy={!!busy}
            onDecide={decide}
          />
        )}

        <div className="card p-4" data-testid="approve-panel">
          <h2 className="mb-2 text-sm font-semibold text-slate-700">Approval</h2>
          {changedSinceOpened && (
            <div className="mb-2" data-testid="review-changed" role="alert">
              <Notice tone="warn">
                Not approved: this invoice was changed after you opened it, by another reviewer or in another window. The screen now shows the
                current values. Check them against the document, then approve again.
              </Notice>
            </div>
          )}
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
              {!mayApprove ? (
                <p className="text-slate-600" data-testid="approve-not-allowed">
                  Your role ({roleLabel || "preparer"}) prepares invoices: save your corrections, and an approver or your firm&apos;s owner
                  approves this invoice. Ask your firm&apos;s owner if you need to approve.
                </p>
              ) : (
                <>
                  {dirty.length > 0 && <p className="text-xs text-slate-500">Save or discard your corrections before approving.</p>}
                  {!reviewer.trim() && <p className="text-xs text-slate-500">Enter your name as reviewer above; it is recorded with the approval.</p>}
                  <button className="btn-primary" onClick={approve} disabled={!canApprove} data-testid="approve">
                    {busy === "approve" ? "Approving…" : "Approve invoice"}
                  </button>
                </>
              )}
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
  clientCurrency,
}: {
  field: ReviewField;
  value: string;
  error?: string;
  selected: boolean;
  onSelect: () => void;
  onChange: (v: string) => void;
  clientCurrency?: string | null;
}) {
  const [statusText, statusClass] = FIELD_STATUS[field.status] ?? [field.status, "bg-slate-100 text-slate-600"];
  const entered = field.origin === "entered";
  const source = field.value_source ? SOURCE[field.value_source] : field.corrected ? SOURCE.corrected : null;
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
          {source && (
            <span className={`pill ${source[1]}`} data-testid="value-source">
              {source[0]}
            </span>
          )}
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
      {/* Amounts are plain text boxes: a number box would silently turn "91,56" into 9156 or "". */}
      <input
        id={inputId}
        className={`input mt-1.5 ${error ? "border-red-400" : ""}`}
        // A date box shows nothing for a value that is not YYYY-MM-DD (from a model or the
        // corrections API), so such a value stays visible as text until it is fixed.
        type={field.kind === "date" && (!value || /^\d{4}-\d{2}-\d{2}$/.test(value)) ? "date" : "text"}
        maxLength={field.kind === "text" ? (field.path === "description" ? 500 : entered ? 100 : 500) : undefined}
        inputMode={field.kind === "number" ? "decimal" : undefined}
        autoComplete="off"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${inputId}-error` : undefined}
        value={value}
        onFocus={onSelect}
        onChange={(e) => onChange(e.target.value)}
      />
      {error && (
        <p id={`${inputId}-error`} className="mt-1 text-xs text-red-700" data-testid="field-error">
          Not saved: {error}
        </p>
      )}
      {field.path === "currency" && !value && clientCurrency && (
        <button
          type="button"
          className="mt-1 text-xs text-brand-700 underline"
          onClick={(e) => (e.stopPropagation(), onChange(clientCurrency))}
          data-testid="use-client-currency"
        >
          The invoice shows no currency. Use the client&apos;s default, {clientCurrency}? (saved as your correction)
        </button>
      )}
      {field.path === "vendor_name" && !field.corrected && field.value != null && (
        <p className="mt-1 text-xs text-slate-500" data-testid="supplier-hint">
          No rule checks supplier names: compare it with the letterhead on the page.
        </p>
      )}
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
      {entered ? (
        <p className="mt-1 text-xs text-slate-500">Not read from the document: only a reviewer fills this in.</p>
      ) : (
        <p className="mt-1 text-xs text-slate-500">
          Extractor returned:{" "}
          <span className="font-mono text-slate-700" data-testid="original-value">
            {field.original_value == null ? "nothing" : display(field.kind, field.original_value)}
          </span>
        </p>
      )}
      {selected && !entered && (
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
                  The box marks where the extractor read its value ({display(field.kind, field.original_value)}), not your correction.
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
  const fmt = (path: string | undefined, v: unknown) => (v == null ? "empty" : display(path ? fields[path]?.kind : undefined, v));
  // Only where people sign in does "typed, not a sign-in" tell the reader something.
  const signInServer = !!useAccess().settings?.auth_enabled;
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
              <span className="font-medium text-slate-700" title={e.reviewer_verified ? "Signed-in account" : "Name typed in, not a sign-in"}>
                {e.reviewer ?? (e.source === "corrections_api" ? "corrections API" : "unnamed")}
                {e.reviewer && !e.reviewer_verified && signInServer && <span className="ml-1 text-xs font-normal text-slate-400">(name typed)</span>}
              </span>
              {e.kind === "correction" ? (
                <span className="text-slate-700">
                  {e.previous_value == null && fields[e.field ?? ""]?.origin === "entered" ? "entered" : "changed"} {label(e.field ?? "")}:{" "}
                  <span className="font-mono">{fmt(e.field, e.previous_value)}</span> → <span className="font-mono">{fmt(e.field, e.new_value)}</span>
                </span>
              ) : e.kind === "duplicate_decision" ? (
                <span className="text-slate-700" data-testid="history-duplicate">
                  {e.decision === "duplicate" ? "marked this invoice as a duplicate of" : "decided this is not a duplicate of"}{" "}
                  <span className="font-mono">{e.other_filename ?? e.other_extraction_id}</span>: “{e.reason}”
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

function Duplicates({
  matches,
  self,
  reviewer,
  busy,
  onDecide,
}: {
  matches: DuplicateMatch[];
  self: string;
  reviewer: string;
  busy: boolean;
  onDecide: (m: DuplicateMatch, decision: DuplicateDecision, reason: string) => void;
}) {
  const unresolved = matches.filter((m) => m.level === "likely" && !m.resolved).length;
  return (
    <div className="card p-4" data-testid="duplicates-panel">
      <h2 className="text-sm font-semibold text-slate-700">
        Possible duplicates {unresolved > 0 && <span className="pill ml-1 bg-orange-100 text-orange-900">{unresolved} to resolve</span>}
      </h2>
      <p className="mt-1 text-xs text-slate-500">
        Compared with this client&apos;s other invoices on supplier and invoice number, after ignoring case, spaces and punctuation. This is a
        check, not proof: decide by looking at both documents. Nothing is deleted.
      </p>
      <ul className="mt-2 space-y-3">
        {matches.map((m) => (
          <DuplicateRow key={m.other.extraction_id} match={m} self={self} reviewer={reviewer} busy={busy} onDecide={onDecide} />
        ))}
      </ul>
    </div>
  );
}

function currencyOf(m: DuplicateMatch, side: "this" | "other"): unknown {
  return m.signals.find((s) => s.field === "currency")?.[side];
}

function signalValue(field: string, v: unknown, currency: unknown): string {
  return field === "total_amount" ? formatAmount(v, currency) : formatValue(v);
}

function DuplicateRow({
  match: m,
  self,
  reviewer,
  busy,
  onDecide,
}: {
  match: DuplicateMatch;
  self: string;
  reviewer: string;
  busy: boolean;
  onDecide: (m: DuplicateMatch, decision: DuplicateDecision, reason: string) => void;
}) {
  const [decision, setDecision] = useState<DuplicateDecision | "">("");
  const [reason, setReason] = useState("");
  const d = m.decision;
  const isThisOne = d?.decision === "duplicate" && d.duplicate_extraction_id === self;
  return (
    <li className="rounded-md border border-slate-200 p-3 text-sm" data-testid="duplicate-match" data-level={m.level} data-resolved={m.resolved}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={`pill ${m.level === "likely" ? "bg-orange-100 text-orange-900" : "bg-orange-50 text-orange-800"}`}>
          {m.level === "likely" ? "likely duplicate" : "similar invoice"}
        </span>
        <Link className="font-mono text-brand-700 underline" href={reviewHref(m.other.batch_id, { id: m.other.item_id, extraction_id: m.other.extraction_id })}>
          {m.other.filename}
        </Link>
        <span className="text-xs text-slate-500">in {m.other.batch_name}</span>
      </div>
      <table className="mt-2 w-full text-xs">
        <thead>
          <tr className="text-left text-slate-500">
            <th className="font-normal" />
            <th className="font-normal">This invoice</th>
            <th className="font-normal">The other</th>
            <th className="font-normal" />
          </tr>
        </thead>
        <tbody>
          {m.signals.map((sg) => (
            <tr key={sg.field} data-testid={`duplicate-signal-${sg.field}`}>
              <td className="pr-2 text-slate-500">{SIGNAL_LABELS[sg.field] ?? humanize(sg.field)}</td>
              <td className="pr-2 font-mono">{signalValue(sg.field, sg.this, currencyOf(m, "this")) || "—"}</td>
              <td className="pr-2 font-mono">{signalValue(sg.field, sg.other, currencyOf(m, "other")) || "—"}</td>
              <td className={sg.same ? "text-orange-800" : "text-slate-400"}>{sg.same ? "same" : "differs"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {d ? (
        <p className="mt-2 text-xs text-slate-700" data-testid="duplicate-decision">
          {d.decision === "duplicate"
            ? isThisOne
              ? "Marked as a duplicate of the other invoice: left out of accounting exports."
              : "The other invoice was marked as the duplicate."
            : "Decided: not a duplicate."}{" "}
          {d.reviewer} · “{d.reason}”
        </p>
      ) : null}
      <div className="mt-2 flex flex-wrap items-end gap-2">
        <label>
          <span className="label">{d ? "Change the decision" : "Decision"}</span>
          <select className="input py-1" value={decision} onChange={(e) => setDecision(e.target.value as DuplicateDecision | "")} data-testid="duplicate-choice">
            <option value="">Choose…</option>
            <option value="not_duplicate">Not a duplicate: both are genuine</option>
            <option value="duplicate">This invoice is a duplicate of the other</option>
          </select>
        </label>
        <label className="min-w-48 flex-1">
          <span className="label">Reason</span>
          <input className="input py-1" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} placeholder="What you checked" data-testid="duplicate-reason" />
        </label>
        <button
          className="btn-secondary"
          disabled={!decision || !reason.trim() || !reviewer.trim() || busy}
          onClick={() => decision && onDecide(m, decision, reason)}
          data-testid="duplicate-save"
        >
          Record decision
        </button>
      </div>
      {!reviewer.trim() && <p className="mt-1 text-xs text-slate-500">Enter your name as reviewer above to record a decision.</p>}
    </li>
  );
}
