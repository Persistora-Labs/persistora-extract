"use client";

import { useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";
import type { Batch, BatchExportSummary } from "@/lib/types";

import { ErrorBox } from "./ui";

/**
 * The batch's approved CSV: before the download, how many invoices it holds and which files
 * are left out and why (not approved, changed after approval, failed, still processing).
 */
export function BatchExport({ batch }: { batch: Batch }) {
  const [summary, setSummary] = useState<BatchExportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const c = batch.counts;
  // Refresh whenever anything that changes the export changes.
  const key = `${batch.id}:${c.files}:${c.approved}:${c.not_approved}:${c.failed}:${c.processing}:${batch.updated_at}`;

  useEffect(() => {
    let alive = true;
    api
      .batchExportSummary(batch.id)
      .then((s) => alive && (setSummary(s), setError(null)))
      .catch((e) => alive && setError(errorText(e)));
    return () => {
      alive = false;
    };
  }, [batch.id, key]);

  async function download() {
    setBusy(true);
    setError(null);
    try {
      await api.downloadBatchCsv(batch.id);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  if (!summary || c.files === 0) return <ErrorBox>{error}</ErrorBox>;
  const n = summary.rows;
  return (
    <div className="card p-4" data-testid="export-panel">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="text-sm">
          <h2 className="font-semibold text-slate-800">Approved CSV for this batch</h2>
          <p className="mt-1 text-slate-700">
            One row per approved invoice, with the approved values:{" "}
            <span className="font-semibold" data-testid="export-included">
              {n} approved invoice{n === 1 ? "" : "s"}
            </span>
            .
          </p>
          {summary.excluded.length > 0 ? (
            <div className="mt-1 text-slate-600" data-testid="export-excluded">
              <p>
                Left out: {summary.excluded.length} file{summary.excluded.length === 1 ? "" : "s"}
              </p>
              <ul className="mt-0.5 list-inside list-disc text-xs">
                {summary.excluded.map((e) => (
                  <li key={e.item_id}>
                    <span className="font-mono">{e.filename}</span>: {e.reason}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="mt-1 text-emerald-700" data-testid="export-excluded">
              Every file in the batch is approved.
            </p>
          )}
        </div>
        <button className="btn-primary" onClick={download} disabled={n === 0 || busy} data-testid="download-batch-csv">
          {busy ? "Preparing…" : "Download approved CSV"}
        </button>
      </div>
      <p className="mt-2 text-xs text-slate-500">
        Columns: {summary.columns.join(", ")}. Our own format, described in docs/exports/APPROVED_INVOICES_CSV.md; not an
        accounting product&apos;s import template.
      </p>
      <ErrorBox>{error}</ErrorBox>
    </div>
  );
}
