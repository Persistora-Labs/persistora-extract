"use client";

import { useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";
import type { Batch, BatchExportSummary, ExportProfile } from "@/lib/types";

import { ErrorBox } from "./ui";

const APPROVED = "approved";

/**
 * The batch export: the default approved CSV or an accounting profile. Before the download it
 * shows how many invoices the file holds, which files are left out and why, the columns and,
 * for an accounting profile, the cells written with a leading ' against spreadsheet formulas.
 */
export function BatchExport({ batch }: { batch: Batch }) {
  const [profiles, setProfiles] = useState<ExportProfile[]>([]);
  const [profile, setProfile] = useState(APPROVED);
  const [summary, setSummary] = useState<BatchExportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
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

  async function download() {
    setBusy(true);
    setError(null);
    try {
      await api.downloadBatchCsv(batch.id, profile);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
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
        <button className="btn-primary" onClick={download} disabled={n === 0 || busy} data-testid="download-batch-csv">
          {busy ? "Preparing…" : accounting ? (verified ? "Download accounting CSV" : "Download generic CSV") : "Download approved CSV"}
        </button>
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
      <ErrorBox>{error}</ErrorBox>
    </div>
  );
}
