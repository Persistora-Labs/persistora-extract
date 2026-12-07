"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { DB_SITE_URL, LINKS, withBase } from "@/lib/site";

/** The Persistora Labs mark, shared with the Persistora DB website. */
export function Logo({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="7" fill="#3730a3" />
      <path
        d="M11 24.5V7.5h6.25a5.75 5.75 0 0 1 0 11.5H11"
        fill="none"
        stroke="#fff"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="21.75" cy="24.25" r="2.25" fill="#a5b4fc" />
    </svg>
  );
}

export function GitHubIcon({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" className={className} fill="currentColor" aria-hidden>
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
    </svg>
  );
}

const NAV = [
  { href: withBase("/#sample"), label: "Sample" },
  { href: withBase("/#run-locally"), label: "Run locally" },
  { href: LINKS.docs, label: "Docs" },
  { href: LINKS.benchmarks, label: "Benchmarks" },
];

export function SiteHeader() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <a
        href="#content"
        className="sr-only z-50 rounded-md bg-white px-3 py-2 text-sm font-medium text-indigo-700 shadow focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <header className="sticky top-0 z-30 border-b border-zinc-100 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-3 px-4 sm:gap-6 sm:px-6">
          <Link href="/" className="flex items-center gap-2.5 text-lg font-semibold whitespace-nowrap text-zinc-950">
            <Logo />
            Persistora Extract
            <span className="pill hidden bg-amber-100 text-amber-800 sm:inline-flex">alpha</span>
          </Link>
          <nav className="ml-auto hidden items-center gap-1 md:flex" aria-label="Main">
            {NAV.map((l) => (
              <a key={l.label} href={l.href} className="rounded-md px-3 py-1.5 text-sm text-zinc-600 hover:bg-zinc-50 hover:text-zinc-950">
                {l.label}
              </a>
            ))}
          </nav>
          <a
            href={LINKS.repo}
            className="ml-auto rounded-md p-2 text-zinc-700 hover:bg-zinc-50 hover:text-zinc-950 md:ml-0"
            aria-label="Persistora Extract on GitHub"
          >
            <GitHubIcon />
          </a>
          <button
            type="button"
            className="rounded-md border border-zinc-200 px-2.5 py-1.5 text-sm text-zinc-700 md:hidden"
            onClick={() => setOpen(!open)}
            aria-expanded={open}
            aria-controls="site-menu"
          >
            Menu
          </button>
        </div>
        {open && (
          <nav id="site-menu" className="border-t border-zinc-100 px-4 py-2 md:hidden" aria-label="Mobile">
            {NAV.map((l) => (
              <a key={l.label} href={l.href} onClick={() => setOpen(false)} className="block rounded px-2 py-2 text-sm text-zinc-700">
                {l.label}
              </a>
            ))}
          </nav>
        )}
        <div className="border-t border-indigo-100 bg-indigo-50 px-4 py-1.5 text-center text-xs text-indigo-950 sm:text-sm" role="note" aria-label="Release status">
          <strong>Alpha software (v0.1.0-alpha.1).</strong>{" "}
          <span className="hidden sm:inline">
            Works end to end and is covered by automated tests; accuracy is measured only on synthetic documents and one public set of
            real receipts.{" "}
          </span>
          <a href={LINKS.limitations} className="font-medium underline underline-offset-2">
            Limitations
          </a>
        </div>
      </header>
    </>
  );
}

export function SiteFooter() {
  return (
    <footer className="border-t border-zinc-200 bg-white">
      <div className="mx-auto grid max-w-7xl gap-6 px-4 py-8 text-sm text-zinc-600 sm:grid-cols-[1fr_auto] sm:px-6">
        <div>
          <div className="flex items-center gap-2 font-semibold text-zinc-900">
            <Logo className="h-6 w-6" />
            Persistora Extract
          </div>
          <p className="mt-2 max-w-md text-xs">
            Apache-2.0 · alpha software · Copyright 2026 Persistora Labs. This website is static: no account, no cookies, no
            analytics and no uploads. No compliance certification is claimed.
          </p>
          <p className="mt-2 text-xs">
            Also from Persistora Labs:{" "}
            <a href={DB_SITE_URL} className="text-indigo-700 underline underline-offset-2">
              Persistora DB
            </a>
          </p>
        </div>
        <nav aria-label="Footer" className="grid grid-cols-2 gap-x-8 gap-y-1.5 text-sm">
          <a className="hover:text-zinc-950" href={LINKS.repo}>
            Repository
          </a>
          <a className="hover:text-zinc-950" href={LINKS.docs}>
            Documentation
          </a>
          <a className="hover:text-zinc-950" href={LINKS.benchmarks}>
            Benchmark results
          </a>
          <Link className="hover:text-zinc-950" href="/quickstart/">
            Quickstart
          </Link>
          <a className="hover:text-zinc-950" href={LINKS.security}>
            Security
          </a>
          <a className="hover:text-zinc-950" href={LINKS.roadmap}>
            Roadmap
          </a>
        </nav>
      </div>
    </footer>
  );
}

// Routes of the self-hosted app that need a running API server: every page under app/ except the
// home page and /quickstart. e2e-site/site.spec.ts reads app/ and fails if a page is missing here.
const SERVER_ROUTES = ["/batches", "/clients", "/jobs", "/playground", "/results", "/review", "/schemas", "/settings", "/templates"];

/** On the public website, pages that need the API explain how to run it instead of calling a backend. */
export function PublicRouteGuard({ children }: { children: React.ReactNode }) {
  const path = (usePathname() ?? "/").replace(/\/+$/, "") || "/";
  if (!SERVER_ROUTES.some((r) => path === r || path.startsWith(`${r}/`))) return <>{children}</>;
  return (
    <div className="mx-auto max-w-2xl py-16 text-center">
      <h1 className="text-2xl font-semibold text-zinc-950">This page is part of the self-hosted app</h1>
      <p className="mt-3 text-zinc-600">
        Batches, clients, review, the playground, templates, schema builder, job history and settings need a running Persistora
        Extract server. This website has no backend, so nothing you upload could be processed here.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-3">
        <a href={withBase("/#run-locally")} className="site-btn-primary">
          Run locally
        </a>
        <a href={withBase("/#sample")} className="site-btn-secondary">
          Try the sample
        </a>
      </div>
    </div>
  );
}
