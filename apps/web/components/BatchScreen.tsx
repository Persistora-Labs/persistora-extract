"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, errorText, tooLargeText } from "@/lib/api";
import { formatAmount, formatBytes, useAsync, useLeaveGuard } from "@/lib/hooks";
import type { Batch, BatchItem, BatchItemState, BatchQueue } from "@/lib/types";

import { ErrorBox, Notice, Spinner } from "./ui";

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.docx,.xlsx,.csv,.txt,.html,.htm";

const QUEUE: Record<BatchQueue, [string, string]> = {
  must_fix: ["Must fix", "A required value is empty or invalid."],
  check: ["Check", "A value is missing, a check failed, the extractor was unsure, or the invoice may be a duplicate."],
  failed: ["Failed", "The file could not be processed. Retry it, or add a readable copy."],
  ready: ["Ready to approve", "Every value passes the checks."],
  processing: ["Processing", "Being read now."],
  approved: ["Approved", "Included in the batch export."],
  removed: ["Removed", "The document was deleted; the file is left out of the export."],
};

const STATE: Record<BatchItemState, [string, string]> = {
  rejected: ["rejected at upload", "bg-red-100 text-red-800"],
  removed: ["document deleted", "bg-slate-100 text-slate-600"],
  processing: ["processing", "bg-sky-100 text-sky-800"],
  failed: ["failed", "bg-red-100 text-red-800"],
  not_reviewed: ["not reviewed", "bg-slate-100 text-slate-700"],
  in_review: ["in review", "bg-sky-100 text-sky-800"],
  approved: ["approved", "bg-emerald-100 text-emerald-800"],
  changed_after_approval: ["changed after approval", "bg-amber-100 text-amber-900"],
};

type Upload = { name: string; size: number; status: "waiting" | "uploading" | "added" | "duplicate" | "error"; message?: string };

const UPLOAD_STATUS: Record<Upload["status"], string> = {
  waiting: "waiting",
  uploading: "uploading…",
  added: "added",
  duplicate: "already in this batch",
  error: "not added",
};

const UPLOADING = "Files are still being uploaded to this batch. If you leave now, the files not yet uploaded are not added. Leave anyway?";

export function reviewHref(batchId: string, item: Pick<BatchItem, "id" | "extraction_id">): string {
  return `/review/?${new URLSearchParams({ id: item.extraction_id ?? "", batch: batchId, item: item.id })}`;
}

function tooLarge(size: number, maxMb: number): string {
  return `The file is ${formatBytes(size)}; this server accepts files up to ${maxMb} MB. It was not uploaded.`;
}

/**
 * One batch: add files, see each file's status in review-queue order (problems first), open
 * the review screen, retry a failed file, and continue where the reviewer left off.
 */
export function BatchScreen({
  id,
  focusItem,
  refresh = 0,
  children,
}: {
  id: string;
  focusItem: string | null;
  /** Changes when something outside this screen changed the batch (e.g. its client): reload. */
  refresh?: number;
  children?: (b: Batch) => React.ReactNode;
}) {
  const [batch, setBatch] = useState<Batch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const scrolled = useRef(false);
  const settings = useAsync(() => api.settings(), []);
  const maxMb = settings.data?.limits.max_upload_mb ?? null;

  const load = useCallback(async () => {
    try {
      setBatch(await api.batch(id));
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }, [id]);

  useEffect(() => void load(), [load, refresh]);

  const uploading = uploads.some((u) => u.status === "waiting" || u.status === "uploading");
  useLeaveGuard(uploading, UPLOADING);
  const processing = (batch?.counts.processing ?? 0) > 0;
  useEffect(() => {
    if (!processing && !uploading) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [processing, uploading, load]);

  // Return to the same place: the item the reviewer came back from, else the one opened last.
  const focus = focusItem ?? batch?.last_item_id ?? null;
  useEffect(() => {
    if (!batch || !focus || scrolled.current) return;
    scrolled.current = true;
    document.querySelector(`[data-item-id="${focus}"]`)?.scrollIntoView({ block: "center" });
  }, [batch, focus]);

  async function addFiles(files: File[]) {
    if (!files.length) return;
    const start = uploads.length;
    setUploads((u) => [...u, ...files.map((f) => ({ name: f.name, size: f.size, status: "waiting" as const }))]);
    const mark = (i: number, patch: Partial<Upload>) => setUploads((u) => u.map((x, k) => (k === start + i ? { ...x, ...patch } : x)));
    // One file at a time keeps the upload order as the batch order and the server unhurried.
    for (const [i, file] of files.entries()) {
      // Too large for the server: it would refuse the request before any batch item exists, so
      // the file stays listed here with the reason instead of silently missing from the batch.
      if (maxMb && file.size > maxMb * 1024 * 1024) {
        mark(i, { status: "error", message: tooLarge(file.size, maxMb) });
        continue;
      }
      mark(i, { status: "uploading" });
      try {
        const { item, duplicate } = await api.addBatchFile(id, file);
        mark(i, item.state === "rejected" ? { status: "error", message: item.error?.message } : { status: duplicate ? "duplicate" : "added" });
      } catch (e) {
        const message =
          e instanceof ApiError && (e.status === 413 || e.code === "file_too_large")
            ? maxMb
              ? tooLarge(file.size, maxMb)
              : tooLargeText(e)
            : errorText(e);
        mark(i, { status: "error", message });
      }
    }
    await load();
  }

  async function retry(item: BatchItem) {
    setBusy(item.id);
    setError(null);
    try {
      await api.retryBatchItem(id, item.id);
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  if (!batch) return error ? <ErrorBox>{error}</ErrorBox> : <Spinner label="Loading batch…" />;

  const c = batch.counts;
  const byId = Object.fromEntries(batch.items.map((i) => [i.id, i]));
  const next = batch.next_item_id ? byId[batch.next_item_id] : null;
  const last = batch.last_item_id ? byId[batch.last_item_id] : null;
  const groups = (Object.keys(QUEUE) as BatchQueue[]).map((q) => [q, batch.items.filter((i) => i.queue === q)] as const);

  return (
    <div className="space-y-4" data-testid="batch-screen">
      <div className="card p-4">
        <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="batch-counts">
          <span className="pill bg-slate-100 text-slate-700" data-testid="count-files">
            {c.files} file{c.files === 1 ? "" : "s"}
          </span>
          {c.processing > 0 && <span className="pill bg-sky-100 text-sky-800">{c.processing} processing</span>}
          <span className="pill bg-amber-50 text-amber-800" data-testid="count-issues">
            {c.with_issues} with issues
          </span>
          <span className="pill bg-red-50 text-red-700" data-testid="count-failed">
            {c.failed} failed
          </span>
          {(c.removed ?? 0) > 0 && (
            <span className="pill bg-slate-100 text-slate-600" data-testid="count-removed">
              {c.removed} removed
            </span>
          )}
          <span className="pill bg-slate-100 text-slate-700" data-testid="count-not-approved">
            {c.not_approved} not approved
          </span>
          <span className="pill bg-emerald-100 text-emerald-800" data-testid="count-approved">
            {c.approved} approved
          </span>
          {(c.duplicates ?? 0) > 0 && (
            <span className="pill bg-orange-100 text-orange-900" data-testid="count-duplicates">
              {c.duplicates} possible duplicate{c.duplicates === 1 ? "" : "s"} to resolve
            </span>
          )}
        </div>
        {c.files > 0 && (
          <div className="mt-3" data-testid="batch-progress">
            <div className="flex justify-between text-xs text-slate-500">
              <span>
                {c.files - c.processing} of {c.files} file{c.files === 1 ? "" : "s"} processed
              </span>
              <span>
                {c.approved} of {c.files} approved
              </span>
            </div>
            <div className="mt-1 flex h-2 overflow-hidden rounded-full bg-slate-100" aria-hidden>
              <div className="bg-emerald-500" style={{ width: `${(100 * c.approved) / c.files}%` }} />
              <div className="bg-sky-300" style={{ width: `${(100 * (c.files - c.processing - c.approved)) / c.files}%` }} />
            </div>
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {next ? (
            <Link className="btn-primary" href={reviewHref(batch.id, next)} data-testid="next-to-review">
              Next to review: {next.filename}
            </Link>
          ) : (
            c.files > 0 && !c.processing && <span className="text-sm text-emerald-700">Nothing left to review.</span>
          )}
          {last && last.extraction_id && last.id !== next?.id && (
            <Link className="btn-secondary" href={reviewHref(batch.id, last)} data-testid="resume-last">
              Back to the invoice you opened last: {last.filename}
            </Link>
          )}
        </div>
      </div>

      {/* A label around a focusable (visually hidden) file input: Tab reaches it, Enter or Space
          opens the file chooser, and a click anywhere on the area does too. */}
      <label
        data-testid="batch-dropzone"
        onDragOver={(e) => (e.preventDefault(), setDragOver(true))}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          void addFiles(Array.from(e.dataTransfer.files));
        }}
        className={`card relative block cursor-pointer border-2 border-dashed p-6 text-center text-sm focus-within:border-brand-500 focus-within:ring-2 focus-within:ring-brand-500 ${dragOver ? "border-brand-500 bg-brand-50" : "border-slate-300"}`}
      >
        <span className="block font-medium text-slate-800">Add invoices to this batch</span>
        <span className="mt-1 block text-slate-500">
          Drop files here or click to choose several. PDF, scans and photos (PNG, JPEG){maxMb ? `, up to ${maxMb} MB each` : ""}.
        </span>
        <input
          type="file"
          multiple
          accept={ACCEPT}
          className="sr-only"
          data-testid="batch-file-input"
          onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            e.target.value = "";
            void addFiles(files);
          }}
        />
      </label>

      {uploads.length > 0 && (
        <div className="card p-4" data-testid="batch-uploads">
          <h2 className="mb-2 text-sm font-semibold text-slate-700">
            Uploads {uploading && <Spinner />}
          </h2>
          <ul className="space-y-1 text-sm">
            {uploads.map((u, i) => (
              <li key={i} className="flex flex-wrap gap-2" data-testid="upload-row" data-status={u.status}>
                <span className="font-mono text-slate-700">{u.name}</span>
                <span className="text-xs text-slate-500">{formatBytes(u.size)}</span>
                <span className={u.status === "error" ? "text-red-700" : "text-slate-600"} data-testid="upload-status">
                  {UPLOAD_STATUS[u.status]}
                  {u.message ? `: ${u.message}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <ErrorBox>{error}</ErrorBox>
      {children?.(batch)}

      {batch.items.length === 0 ? (
        <Notice>No files yet. Add the client&apos;s invoices above; each one is read on this server.</Notice>
      ) : (
        <div className="card overflow-hidden" data-testid="batch-queue">
          {groups.map(([q, items]) =>
            items.length === 0 ? null : (
              <section key={q} data-testid={`queue-${q}`}>
                <div className="flex items-baseline justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-2">
                  <h2 className="text-sm font-semibold text-slate-700">
                    {QUEUE[q][0]} <span className="text-slate-500">({items.length})</span>
                  </h2>
                  <span className="text-xs text-slate-500">{QUEUE[q][1]}</span>
                </div>
                <ul>
                  {items.map((it) => (
                    <ItemRow key={it.id} batchId={batch.id} item={it} focused={it.id === focus} busy={busy === it.id} onRetry={() => retry(it)} />
                  ))}
                </ul>
              </section>
            ),
          )}
        </div>
      )}
    </div>
  );
}

function ItemRow({ batchId, item, focused, busy, onRetry }: { batchId: string; item: BatchItem; focused: boolean; busy: boolean; onRetry: () => void }) {
  const [text, cls] = STATE[item.state];
  const reviewable = item.extraction_id && !["processing", "failed", "rejected", "removed"].includes(item.state);
  const v = item.values;
  return (
    <li
      className={`grid gap-2 border-t border-slate-100 px-4 py-3 text-sm first:border-t-0 md:grid-cols-[2.5rem_minmax(0,1.4fr)_minmax(0,2fr)_auto] ${focused ? "bg-brand-50" : ""}`}
      data-testid="batch-item"
      data-item-id={item.id}
      data-filename={item.filename}
      data-state={item.state}
      data-focused={focused}
    >
      <span className="text-xs text-slate-400 tabular-nums">#{item.position}</span>
      <div className="min-w-0">
        <div className="truncate font-medium text-slate-800">{item.filename}</div>
        <div className="mt-0.5 flex flex-wrap gap-1">
          <span className={`pill ${cls}`} data-testid="item-state">
            {text}
          </span>
          {item.retries > 0 && <span className="pill bg-slate-100 text-slate-600">retried {item.retries}×</span>}
          {item.duplicates?.marked_duplicate_of ? (
            <span className="pill bg-slate-100 text-slate-700" data-testid="item-duplicate" title="Left out of accounting exports">
              marked duplicate
            </span>
          ) : (item.duplicates?.unresolved ?? 0) > 0 ? (
            <span className="pill bg-orange-100 text-orange-900" data-testid="item-duplicate">
              possible duplicate: resolve
            </span>
          ) : (item.duplicates?.possible ?? 0) > 0 ? (
            <span className="pill bg-orange-50 text-orange-800" data-testid="item-duplicate">
              similar invoice
            </span>
          ) : null}
        </div>
      </div>
      <div className="min-w-0 text-slate-700">
        {item.error ? (
          <p className="text-red-700" data-testid="item-error">
            {item.error.message}
          </p>
        ) : item.state === "processing" ? (
          <p className="text-slate-500">{item.stage ? `${item.stage}…` : "queued…"}</p>
        ) : (
          <>
            <p className="truncate">
              <span className="text-slate-500">Supplier </span>
              {String(v.vendor_name ?? "—")} <span className="text-slate-500">· No. </span>
              {String(v.invoice_number ?? "—")} <span className="text-slate-500">· Total </span>
              <span className="font-mono" data-testid="item-total">
                {v.total_amount == null ? "—" : formatAmount(v.total_amount, v.currency)}
              </span>
            </p>
            {item.issues.length > 0 && (
              <ul className="mt-0.5 space-y-0.5 text-xs text-amber-800" data-testid="item-issues">
                {item.issues.slice(0, 3).map((i, k) => (
                  <li key={k}>
                    {i.severity === "blocking" ? "must fix: " : ""}
                    {i.field ? `${i.field.replace(/_/g, " ")}: ` : ""}
                    {i.message}
                  </li>
                ))}
                {item.issues.length > 3 && <li>and {item.issues.length - 3} more</li>}
              </ul>
            )}
          </>
        )}
      </div>
      <div className="flex items-start gap-2">
        {reviewable && (
          <Link className={item.state === "approved" ? "btn-secondary" : "btn-primary"} href={reviewHref(batchId, item)} data-testid="review-item">
            {item.state === "approved" ? "Open" : "Review"}
          </Link>
        )}
        {item.can_retry && (
          <button className="btn-secondary" onClick={onRetry} disabled={busy} data-testid="retry-item">
            {busy ? "Retrying…" : "Retry"}
          </button>
        )}
      </div>
    </li>
  );
}
