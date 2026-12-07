"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { ErrorBox, Notice, PageHeader, Spinner, StatusBadge } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { timeAgo } from "@/lib/hooks";
import type { Extraction } from "@/lib/types";

const FILTERS = ["", "queued", "running", "succeeded", "failed", "cancelled"];

export default function JobsPage() {
  const [status, setStatus] = useState("");
  const [rows, setRows] = useState<Extraction[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (more = false) => {
      setLoading(true);
      try {
        const page = await api.extractions({ limit: 25, status: status || undefined, cursor: more ? cursor : null });
        setRows((r) => (more ? [...r, ...page.data] : page.data));
        setCursor(page.next_cursor);
        setError(null);
      } catch (e) {
        setError(errorText(e));
      } finally {
        setLoading(false);
      }
    },
    [status, cursor],
  );

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => void load(false), [status]);

  // Refresh while anything is still in flight. Only the newest page is fetched again and merged
  // in, so rows added with "Load more" stay on screen (and the cursor still points past them).
  const active = rows.some((r) => r.status === "queued" || r.status === "running");
  const refresh = useCallback(async () => {
    try {
      const page = await api.extractions({ limit: 25, status: status || undefined, cursor: null });
      const fresh = new Map(page.data.map((r) => [r.id, r]));
      setRows((current) => {
        const shown = new Set(current.map((r) => r.id));
        return [...page.data.filter((r) => !shown.has(r.id)), ...current.map((r) => fresh.get(r.id) ?? r)];
      });
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }, [status]);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(refresh, 2000);
    return () => clearInterval(t);
  }, [active, refresh]);

  async function act(fn: () => Promise<unknown>) {
    try {
      await fn();
      await load(false);
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <div>
      <PageHeader title="Jobs">
        <select className="input w-auto" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
          {FILTERS.map((f) => (
            <option key={f} value={f}>
              {f || "All statuses"}
            </option>
          ))}
        </select>
        <button className="btn-secondary" onClick={() => load(false)}>
          Refresh
        </button>
      </PageHeader>
      <ErrorBox>{error}</ErrorBox>
      {!loading && rows.length === 0 && !error && (
        <Notice>
          No extraction jobs yet. Start one in the <Link className="underline" href="/playground/">playground</Link>.
        </Notice>
      )}
      {rows.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm" data-testid="jobs-table">
            <thead className="bg-slate-50 text-left text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-3 py-2">Created</th>
                <th className="px-3 py-2">Document</th>
                <th className="px-3 py-2">Template / schema</th>
                <th className="px-3 py-2">Engine</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Fields</th>
                <th className="px-3 py-2">Time</th>
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-slate-100" data-testid="job-row">
                  <td className="px-3 py-2 whitespace-nowrap text-slate-600" title={r.created_at}>
                    {timeAgo(r.created_at)}
                  </td>
                  <td className="max-w-[16rem] truncate px-3 py-2" title={r.document?.filename}>
                    {r.document?.filename ?? <span className="text-slate-400">deleted</span>}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs">{r.template ? `${r.template}@${r.template_version}` : r.schema_id ?? "custom"}</td>
                  <td className="px-3 py-2 text-xs">
                    {r.mode}
                    {r.provider ? ` · ${r.provider}` : ""}
                  </td>
                  <td className="px-3 py-2">
                    <StatusBadge status={r.status} />
                    {r.error && r.status === "failed" && <div className="mt-1 text-xs text-red-700">{r.error.code}</div>}
                  </td>
                  <td className="px-3 py-2 text-xs text-slate-600">
                    {r.summary ? `${r.summary.fields_extracted}/${r.summary.fields_total}` : "—"}
                    {r.corrected && <span className="pill ml-1 bg-violet-50 text-violet-700">corrected</span>}
                  </td>
                  <td className="px-3 py-2 text-xs text-slate-600">{r.duration_ms != null ? `${(r.duration_ms / 1000).toFixed(1)} s` : "—"}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">
                    {r.status === "succeeded" && (
                      <Link className="btn-secondary px-2 py-1" href={`/results/?id=${r.id}`}>
                        View
                      </Link>
                    )}
                    {(r.status === "queued" || r.status === "running") && (
                      <button className="btn-secondary px-2 py-1" onClick={() => act(() => api.cancel(r.id))}>
                        Cancel
                      </button>
                    )}
                    {!(r.status === "queued" || r.status === "running") && (
                      <button
                        className="btn-danger ml-1 px-2 py-1"
                        onClick={() => window.confirm("Delete this extraction result?") && act(() => api.deleteExtraction(r.id))}
                      >
                        Delete
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="mt-4 flex justify-center">
        {loading ? (
          <Spinner label="Loading" />
        ) : (
          cursor && (
            <button className="btn-secondary" onClick={() => load(true)}>
              Load more
            </button>
          )
        )}
      </div>
    </div>
  );
}
