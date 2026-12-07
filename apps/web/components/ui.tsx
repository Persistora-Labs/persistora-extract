"use client";

import type { ExtractionStatus } from "@/lib/types";

const STATUS: Record<ExtractionStatus, string> = {
  queued: "bg-slate-100 text-slate-700",
  running: "bg-sky-100 text-sky-800",
  succeeded: "bg-emerald-100 text-emerald-800",
  failed: "bg-red-100 text-red-800",
  cancelled: "bg-amber-100 text-amber-800",
};

export function StatusBadge({ status }: { status: ExtractionStatus }) {
  return (
    <span className={`pill ${STATUS[status] ?? "bg-slate-100"}`} data-testid="status-badge">
      {status === "running" && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-sky-600" />}
      {status}
    </span>
  );
}

export function QualityPill({ level, score }: { level: "high" | "medium" | "low"; score: number }) {
  const cls = { high: "bg-emerald-50 text-emerald-700", medium: "bg-amber-50 text-amber-800", low: "bg-red-50 text-red-700" }[level];
  return (
    <span className={`pill ${cls}`} title="Heuristic quality indicator (not a calibrated probability)">
      {level} · {score.toFixed(2)}
    </span>
  );
}

export function ValidationPill({ status }: { status: string }) {
  const map: Record<string, string> = {
    valid: "bg-emerald-50 text-emerald-700",
    invalid: "bg-red-50 text-red-700",
    rule_failed: "bg-red-50 text-red-700",
    missing_required: "bg-amber-50 text-amber-800",
    not_validated: "bg-slate-100 text-slate-600",
  };
  return <span className={`pill ${map[status] ?? "bg-slate-100 text-slate-600"}`}>{status.replace("_", " ")}</span>;
}

export function ErrorBox({ children }: { children: React.ReactNode }) {
  if (!children) return null;
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
      {children}
    </div>
  );
}

export function Notice({ children, tone = "info" }: { children: React.ReactNode; tone?: "info" | "warn" }) {
  const cls = tone === "warn" ? "border-amber-200 bg-amber-50 text-amber-900" : "border-sky-200 bg-sky-50 text-sky-900";
  return <div className={`rounded-lg border px-4 py-3 text-sm ${cls}`}>{children}</div>;
}

/** Shown while polling has lost the server: what is on screen is the last data received. */
export function Reconnecting({ show }: { show: boolean }) {
  if (!show) return null;
  return (
    <div role="status" className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900" data-testid="reconnecting">
      Lost contact with the server. Reconnecting… What you see is the last information received; it updates as soon as the server answers.
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-slate-600">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-slate-300 border-t-brand-600" />
      {label}
    </span>
  );
}

export function PageHeader({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 pt-8 pb-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}
