"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { can, useAccess } from "@/lib/access";
import { api, ApiError, errorText, newIdempotencyKey } from "@/lib/api";
import type {
  AlreadyExported,
  Batch,
  BatchExportSummary,
  ExportedBy,
  ExportProfile,
  ExportRecord,
} from "@/lib/types";

import { ErrorBox } from "./ui";

const APPROVED = "approved";

/**
 * The batch export: the default approved CSV or an accounting profile. Before the download it
 * shows how many invoices the file holds, which files are left out and why, the columns and,
 * for an accounting profile, the cells written with a leading ' against spreadsheet formulas.
 *
 * Every export is recorded (who, when, which invoices) and listed under the button, with an exact
 * re-download of each past file. Exporting invoices that were exported before asks first: the
 * same bills imported twice is the mistake this guards against. A retried click reuses its
 * Idempotency-Key, so a network retry never adds a second record.
 */
export function BatchExport({ batch }: { batch: Batch }) {
  // Preparers see what is ready, but exporting and downloading is for approvers and owners
  // (the server refuses it with 403 permission_denied).
  const mayExport = can(useAccess().identity, "export.create");
  const [profiles, setProfiles] = useState<ExportProfile[]>([]);
  const [profile, setProfile] = useState(APPROVED);
  const [summary, setSummary] = useState<BatchExportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<ExportRecord[]>([]);
  const [confirmRepeat, setConfirmRepeat] = useState<AlreadyExported[] | null>(
    null,
  );
  const pendingKey = useRef<string | null>(null);
  const c = batch.counts;
  // Refresh whenever anything that changes the export changes.
  const key = `${batch.id}:${batch.client_id ?? ""}:${c.files}:${c.approved}:${c.not_approved}:${c.failed}:${c.processing}:${c.duplicates}:${batch.updated_at}:${profile}`;

  useEffect(() => {
    api
      .exportProfiles()
      .then(setProfiles)
      .catch(() => setProfiles([]));
  }, []);

  useEffect(() => {
    let alive = true;
    api
      .batchExportSummary(batch.id, profile)
      .then((s) => alive && (setSummary(s), setError(null)))
      .catch((e) => alive && setError(errorText(e)));
    return () => {
      alive = false;
    };
  }, [batch.id, key, profile]);

  const loadHistory = useCallback(() => {
    api
      .exports(batch.id)
      .then(setHistory)
      .catch(() => setHistory([]));
  }, [batch.id]);
  useEffect(loadHistory, [loadHistory, key]);

  async function exportNow(allowRepeat: boolean) {
    setBusy(true);
    setError(null);
    // One key per intent: a retry after a network error reuses it and gets the same record.
    pendingKey.current ??= newIdempotencyKey();
    try {
      const rec = await api.createExport(
        batch.id,
        profile,
        allowRepeat,
        pendingKey.current,
      );
      pendingKey.current = null;
      setConfirmRepeat(null);
      await api.downloadExport(rec);
      loadHistory();
      api
        .batchExportSummary(batch.id, profile)
        .then(setSummary)
        .catch(() => undefined);
    } catch (e) {
      if (e instanceof ApiError && e.code === "already_exported") {
        pendingKey.current = null;
        const details = e.details as {
          already_exported?: AlreadyExported[];
        } | null;
        setConfirmRepeat(details?.already_exported ?? []);
      } else {
        setError(errorText(e));
      }
    } finally {
      setBusy(false);
    }
  }

  async function redownload(rec: ExportRecord) {
    setError(null);
    try {
      await api.downloadExport(rec);
      loadHistory();
    } catch (e) {
      setError(errorText(e));
    }
  }

  if (!summary || c.files === 0) return <ErrorBox>{error}</ErrorBox>;
  const accounting = profile !== APPROVED && summary.profile;
  const n = summary.rows;
  const chosen = profiles.find((p) => p.name === profile);
  // "Generic CSV" until a real import of this profile into the firm's accounting product was checked.
  const verified = !!(chosen?.verified_import ?? summary.profile?.verified_import);
  return (
    <div className="card p-4" data-testid="export-panel" data-profile={profile}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-semibold text-slate-800">Export</h2>
            {profiles.length > 1 && (
              <select className="input w-auto py-1" value={profile} onChange={(e) => setProfile(e.target.value)} aria-label="Export format" data-testid="export-profile">
                {profiles.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.label}
                  </option>
                ))}
              </select>
            )}
          </div>
          {accounting && summary.counts ? (
            <div className="mt-2 flex flex-wrap gap-2" data-testid="export-counts">
              <span className="pill bg-slate-100 text-slate-700">{summary.counts.total} invoices</span>
              <span className="pill bg-emerald-100 text-emerald-800">{summary.counts.approved} approved</span>
              <span className="pill bg-sky-100 text-sky-800" data-testid="export-exportable">
                {summary.counts.exportable} exportable
              </span>
              <span className="pill bg-amber-50 text-amber-800">{summary.counts.excluded} left out</span>
            </div>
          ) : (
            <p className="mt-1 text-slate-700">
              One row per approved invoice, with the approved values:{" "}
              <span className="font-semibold" data-testid="export-included">
                {n} approved invoice{n === 1 ? "" : "s"}
              </span>
              .
            </p>
          )}
          {summary.excluded.length > 0 ? (
            <div className="mt-2 text-slate-600" data-testid="export-excluded">
              <p>
                Left out: {summary.excluded.length} file{summary.excluded.length === 1 ? "" : "s"}
              </p>
              <ul className="mt-0.5 list-inside list-disc text-xs">
                {summary.excluded.map((e) => (
                  <li key={e.item_id} data-testid="export-excluded-row">
                    <span className="font-mono">{e.filename}</span>: {e.reasons?.length ? e.reasons.join("; ") : e.reason}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="mt-1 text-emerald-700" data-testid="export-excluded">
              {accounting ? "Every file in the batch can be exported." : "Every file in the batch is approved."}
            </p>
          )}
          {accounting && !!summary.modified_cells?.length && (
            <div className="mt-2 text-xs text-amber-900" data-testid="export-modified">
              <p>Written with a leading &apos; so a spreadsheet shows the text instead of running it as a formula:</p>
              <ul className="list-inside list-disc">
                {summary.modified_cells.map((m, i) => (
                  <li key={i}>
                    <span className="font-mono">{m.filename}</span>, column {m.column}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        {mayExport ? (
          <button className="btn-primary" onClick={() => void exportNow(false)} disabled={n === 0 || busy || !!confirmRepeat} data-testid="download-batch-csv">
            {busy ? "Preparing…" : accounting ? (verified ? "Download accounting CSV" : "Download generic CSV") : "Download approved CSV"}
          </button>
        ) : (
          <p className="max-w-xs text-xs text-slate-600" data-testid="export-not-allowed">
            An approver or your firm&apos;s owner exports this batch for the accounting system. Your role prepares and corrects invoices.
          </p>
        )}
      </div>
      <p className="mt-2 text-xs text-slate-500" data-testid="export-columns">
        Columns: {summary.columns.join(", ")}.{" "}
        {accounting
          ? (chosen?.compatibility_note ?? summary.profile?.compatibility_note ?? "")
          : "Our own format, described in docs/exports/APPROVED_INVOICES_CSV.md; not an accounting product's import template."}
      </p>
      {accounting && !verified && (
        <p className="mt-1 text-xs font-medium text-amber-900" data-testid="export-unverified">
          Generic CSV: not yet verified with an import into an accounting product. Map it to your firm&apos;s bill import template and test it in
          a test company before relying on it.
        </p>
      )}
      {accounting && (
        <p className="mt-1 text-xs text-slate-500">
          Required for this export: {(summary.profile?.required ?? []).map((r) => r.replace(/_/g, " ")).join(", ") || "nothing"}. Import the file into
          a test company or a copy first, and check a few invoices against the documents.
        </p>
      )}
      {!confirmRepeat && !!summary.already_exported?.length && (
        <p
          className="mt-2 text-xs font-medium text-amber-900"
          data-testid="export-already"
        >
          {summary.already_exported.length} of these invoice
          {summary.already_exported.length === 1 ? " was" : "s were"} already
          exported from this batch ({describeExports(summary.already_exported)}
          ). Exporting asks before including them again.
        </p>
      )}
      {confirmRepeat && (
        <div
          className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
          role="alertdialog"
          data-testid="export-repeat-warning"
        >
          <p className="font-medium">
            {confirmRepeat.length} invoice
            {confirmRepeat.length === 1 ? " was" : "s were"} already exported
            from this batch.
          </p>
          <ul className="mt-1 list-inside list-disc text-xs">
            {confirmRepeat.map((r) => (
              <li key={r.extraction_id}>
                <span className="font-mono">{r.filename}</span>:{" "}
                {when(r.exported_at)} by {who(r.exported_by)}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs">
            Export again only if the earlier file was not imported, or was
            removed from the accounting system. Otherwise these bills would be
            entered twice. To fetch the earlier file itself, use Download again
            in the history below.
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button
              className="btn-secondary"
              onClick={() => void exportNow(true)}
              disabled={busy}
              data-testid="export-repeat-confirm"
            >
              Export again anyway
            </button>
            <button
              className="btn-secondary"
              onClick={() => setConfirmRepeat(null)}
              data-testid="export-repeat-cancel"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
      <ErrorBox>{error}</ErrorBox>
      <ExportHistory history={history} onDownload={mayExport ? redownload : null} />
    </div>
  );
}

function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

function who(by: ExportedBy): string {
  if (!by.name) return "someone on a server without sign-in";
  return by.verified ? by.name : `${by.name} (API key)`;
}

function describeExports(list: AlreadyExported[]): string {
  const latest = list.reduce((a, b) => (a.exported_at > b.exported_at ? a : b));
  return `last on ${when(latest.exported_at)} by ${who(latest.exported_by)}`;
}

/** Who exported what and when, newest first, with an exact re-download of each file. */
function ExportHistory({
  history,
  onDownload,
}: {
  history: ExportRecord[];
  onDownload: ((r: ExportRecord) => void) | null;
}) {
  if (!history.length) return null;
  return (
    <div
      className="mt-4 border-t border-slate-200 pt-3"
      data-testid="export-history"
    >
      <h3 className="text-sm font-semibold text-slate-800">Export history</h3>
      <ol className="mt-1 space-y-1.5 text-sm">
        {history.map((r) => (
          <li
            key={r.id}
            className="flex flex-wrap items-center gap-x-3 gap-y-1"
            data-testid="export-history-row"
            data-export-id={r.id}
          >
            <span className="text-xs tabular-nums text-slate-500">
              {when(r.created_at)}
            </span>
            <span
              className="font-medium text-slate-800"
              data-testid="export-history-who"
            >
              {who(r.exported_by)}
            </span>
            <span className="text-slate-700">
              {r.rows} bill{r.rows === 1 ? "" : "s"}
              {r.profile !== "approved"
                ? `, ${r.profile} CSV`
                : ", approved CSV"}
              {r.repeated.length > 0 && (
                <span
                  className="ml-1 pill bg-amber-100 text-amber-900"
                  data-testid="export-history-repeat"
                >
                  {r.repeated.length} exported before
                </span>
              )}
            </span>
            <details className="text-xs text-slate-500">
              <summary className="cursor-pointer">Invoices</summary>
              <ul className="list-inside list-disc">
                {r.items.map((i) => (
                  <li key={i.extraction_id} className="font-mono">
                    {i.filename ?? i.extraction_id}
                  </li>
                ))}
              </ul>
            </details>
            {!onDownload ? null : r.file_available ? (
              <button
                className="text-xs text-brand-700 underline"
                onClick={() => onDownload(r)}
                data-testid="export-history-download"
              >
                Download again
              </button>
            ) : (
              <span className="text-xs text-slate-400">
                file removed (retention)
              </span>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
