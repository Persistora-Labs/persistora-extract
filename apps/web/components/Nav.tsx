"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";

const LINKS = [
  { href: "/clients/", label: "Clients" },
  { href: "/batches/", label: "Batches" },
  { href: "/playground/", label: "Playground" },
  { href: "/templates/", label: "Templates" },
  { href: "/schemas/", label: "Schema builder" },
  { href: "/jobs/", label: "Jobs" },
  { href: "/settings/", label: "Settings" },
  { href: "/quickstart/", label: "Quickstart" },
];

type Status = { ok: boolean; version?: string; localOnly?: boolean; message?: string };

export function Nav() {
  const path = usePathname();
  const [status, setStatus] = useState<Status | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let alive = true;
    api
      .settings()
      .then((s) => alive && setStatus({ ok: true, version: s.version, localOnly: s.local_only }))
      .catch((e) => alive && setStatus({ ok: false, message: e.code === "unauthorized" ? "API key needed" : "API offline" }));
    return () => {
      alive = false;
    };
  }, [path]);

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-7xl items-center gap-6 px-4 sm:px-6">
        <Link href="/" className="flex items-center gap-2 font-semibold text-slate-900">
          <span aria-hidden className="grid h-7 w-7 place-items-center rounded-md bg-brand-600 text-sm text-white">
            P
          </span>
          Persistora Extract
          <span className="pill bg-amber-100 text-amber-800">alpha</span>
        </Link>
        <nav className="hidden flex-1 items-center gap-1 md:flex" aria-label="Main">
          {LINKS.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className={`rounded-md px-3 py-1.5 text-sm ${
                path?.startsWith(l.href.replace(/\/$/, "")) ? "bg-slate-100 font-medium text-slate-900" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              {l.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          {status && (
            <Link
              href="/settings/"
              data-testid="api-status"
              className={`pill ${status.ok ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"}`}
              title={status.ok ? `API v${status.version}` : status.message}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${status.ok ? "bg-emerald-500" : "bg-red-500"}`} />
              {status.ok ? (status.localOnly ? "Local-only mode" : "Cloud AI allowed") : status.message}
            </Link>
          )}
          <button className="btn-secondary md:hidden" onClick={() => setOpen(!open)} aria-expanded={open} aria-label="Menu">
            ☰
          </button>
        </div>
      </div>
      {open && (
        <nav className="border-t border-slate-200 px-4 py-2 md:hidden" aria-label="Mobile">
          {LINKS.map((l) => (
            <Link key={l.href} href={l.href} onClick={() => setOpen(false)} className="block rounded px-2 py-2 text-sm text-slate-700">
              {l.label}
            </Link>
          ))}
        </nav>
      )}
    </header>
  );
}
