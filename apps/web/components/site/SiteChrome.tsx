"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { DB_SITE_URL, HOSTED_APP_URL, LINKS, RELEASE, withBase } from "@/lib/site";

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
  { href: withBase("/#workflow"), label: "How it works" },
  { href: withBase("/#demo"), label: "Demo" },
  { href: withBase("/#request-pilot"), label: "Pilots" },
  { href: withBase("/guide/"), label: "Bookkeeper guide" },
  { href: withBase("/quickstart/"), label: "Quickstart" },
  { href: LINKS.docs, label: "Docs" },
  { href: LINKS.benchmarks, label: "Benchmarks" },
];

export function SiteHeader() {
  const [open, setOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);

  // Escape closes the mobile menu and returns focus to its button.
  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key !== "Escape") return;
      setOpen(false);
      menuButton.current?.focus();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <>
      <a
        href="#content"
        className="sr-only z-50 rounded-md bg-white px-3 py-2 text-sm font-medium text-indigo-700 shadow focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <div className="border-b border-amber-200 bg-amber-50 text-amber-900" data-testid="sample-only-banner">
        <p className="site-container py-1.5 text-center text-xs sm:text-sm">
          <strong className="font-semibold">Sample only:</strong> this website shows fictional invoices and has no workspace. Invited firms
          sign in at{" "}
          <a className="site-focus rounded-sm font-medium underline underline-offset-2" href={LINKS.hostedSignIn}>
            {new URL(HOSTED_APP_URL).host}
          </a>
          .
        </p>
      </div>
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="site-container flex h-16 items-center gap-3 sm:gap-6">
          <Link href="/" className="site-focus flex items-center gap-2.5 rounded-md font-semibold whitespace-nowrap text-slate-950">
            <Logo />
            Persistora Extract
          </Link>
          <nav className="ml-auto hidden items-center gap-1 md:flex" aria-label="Main">
            {NAV.map((l) => (
              <a key={l.label} href={l.href} className="site-focus rounded-md px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100 hover:text-slate-950">
                {l.label}
              </a>
            ))}
          </nav>
          <a
            href={LINKS.hostedSignIn}
            className="site-focus ml-auto hidden rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium whitespace-nowrap text-slate-900 hover:bg-slate-50 sm:inline-block md:ml-0"
            data-testid="site-sign-in"
          >
            Workspace sign-in
          </a>
          <a
            href={LINKS.repo}
            className="site-focus ml-auto rounded-md p-2 text-slate-700 hover:bg-slate-100 hover:text-slate-950 sm:ml-0"
            aria-label="Persistora Extract on GitHub"
          >
            <GitHubIcon />
          </a>
          <button
            ref={menuButton}
            type="button"
            className="site-focus inline-flex items-center gap-1.5 rounded-md border border-slate-300 px-2.5 py-1.5 text-sm text-slate-800 md:hidden"
            onClick={() => setOpen(!open)}
            aria-expanded={open}
            aria-controls="site-menu"
          >
            <MenuIcon open={open} />
            Menu
          </button>
        </div>
        {open && (
          <nav id="site-menu" className="border-t border-slate-200 px-4 py-2 md:hidden" aria-label="Mobile">
            {NAV.map((l) => (
              <a key={l.label} href={l.href} onClick={() => setOpen(false)} className="site-focus block rounded px-2 py-2.5 text-base text-slate-800">
                {l.label}
              </a>
            ))}
            <a href={LINKS.hostedSignIn} onClick={() => setOpen(false)} className="site-focus block rounded px-2 py-2.5 text-base text-slate-800">
              Workspace sign-in
            </a>
          </nav>
        )}
        <p className="border-t border-amber-200 bg-amber-50 px-4 py-1.5 text-center text-xs text-amber-950 sm:text-sm" data-testid="release-status">
          <strong className="font-semibold">Beta software.</strong> Latest release{" "}
          <a href={LINKS.release} className="site-focus rounded-sm font-medium underline underline-offset-2">
            {RELEASE}
          </a>
          <span className="hidden sm:inline">. Accuracy on real supplier invoices is not yet measured</span>
          {" · "}
          <a href={LINKS.limitations} className="site-focus rounded-sm font-medium underline underline-offset-2">
            Limitations
          </a>
        </p>
      </header>
    </>
  );
}

function MenuIcon({ open }: { open: boolean }) {
  return (
    <svg aria-hidden viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      {open ? <path d="m5 5 10 10M15 5 5 15" /> : <path d="M3 6h14M3 10h14M3 14h14" />}
    </svg>
  );
}

export function SiteFooter() {
  return (
    <footer className="border-t border-slate-200 bg-slate-50">
      <div className="site-container grid gap-8 py-10 text-sm text-slate-600 sm:grid-cols-[1fr_auto]">
        <div>
          <div className="flex items-center gap-2 font-semibold text-slate-900">
            <Logo className="h-6 w-6" />
            Persistora Extract
          </div>
          <p className="mt-3 max-w-md">
            Open source under Apache-2.0. Beta software from Persistora Labs. This website is static: no account, cookies,
            analytics or uploads.
          </p>
          <p className="mt-2">
            Also from Persistora Labs:{" "}
            <a href={DB_SITE_URL} className="site-focus rounded-sm text-indigo-700 underline underline-offset-2">
              Persistora DB
            </a>
          </p>
        </div>
        <nav aria-label="Footer" className="grid grid-cols-2 gap-x-10 gap-y-2">
          <a className="site-focus rounded-sm hover:text-slate-950" href={LINKS.repo}>
            Repository
          </a>
          <a className="site-focus rounded-sm hover:text-slate-950" href={LINKS.release}>
            Releases
          </a>
          <Link className="site-focus rounded-sm hover:text-slate-950" href="/quickstart/">
            Quickstart
          </Link>
          <a className="site-focus rounded-sm hover:text-slate-950" href={LINKS.docs}>
            Documentation
          </a>
          <a className="site-focus rounded-sm hover:text-slate-950" href={LINKS.benchmarks}>
            Benchmarks
          </a>
          <a className="site-focus rounded-sm hover:text-slate-950" href={LINKS.roadmap}>
            Roadmap
          </a>
          <a className="site-focus rounded-sm hover:text-slate-950" href={LINKS.security}>
            Security
          </a>
          <a className="site-focus rounded-sm hover:text-slate-950" href={LINKS.license}>
            License
          </a>
        </nav>
      </div>
    </footer>
  );
}

// Routes of the self-hosted app that need a running API server: every page under app/ except the
// home page and /quickstart. e2e-site/site.spec.ts reads app/ and fails if a page is missing here.
const SERVER_ROUTES = ["/batches", "/clients", "/invite", "/jobs", "/playground", "/results", "/review", "/schemas", "/settings", "/sign-in", "/team", "/templates"];

// Each of these routes has a layout.tsx that sets its title with appPageMetadata (lib/site.ts),
// which also keeps the notice out of search results.
const PAGE_NAMES: Record<string, string> = {
  "/batches": "Batches",
  "/clients": "Clients",
  "/invite": "The invitation page",
  "/jobs": "Job history",
  "/playground": "The playground",
  "/results": "Results",
  "/review": "Invoice review",
  "/schemas": "The schema builder",
  "/settings": "Settings",
  "/sign-in": "Signing in",
  "/team": "The Team page",
  "/templates": "Templates",
};

/** App pages added after the release the install commands are pinned to. */
// Empty while every app page is in the release; add a route here when a page lands on main first.
const UNRELEASED = new Set<string>(["/invite", "/team"]);

/** On the public website, pages that need the API explain how to run it instead of calling a backend. */
export function PublicRouteGuard({ children }: { children: React.ReactNode }) {
  const path = (usePathname() ?? "/").replace(/\/+$/, "") || "/";
  const route = SERVER_ROUTES.find((r) => path === r || path.startsWith(`${r}/`));
  if (!route) return <>{children}</>;
  const name = PAGE_NAMES[route] ?? "This page";
  return (
    <div className="site-container py-16 sm:py-24">
      <div className="mx-auto max-w-xl text-center" data-testid="self-hosted-notice">
        <p className="text-sm font-semibold text-indigo-700">Self-hosted app only</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-balance text-slate-950">This page is part of the self-hosted app</h1>
        <p className="mt-4 text-slate-600">
          {name} needs a running Persistora Extract server, which you run on your own machine. This website is static and has no
          backend, so it cannot open your files or saved work.
        </p>
        {UNRELEASED.has(route) && (
          <p className="mt-3 text-sm text-slate-600" data-testid="unreleased-note">
            {name} is on the <code className="rounded bg-slate-100 px-1 text-slate-700">main</code> branch and not yet in a release
            ({RELEASE} does not have it). To try it, clone the repository without <code className="rounded bg-slate-100 px-1 text-slate-700">--branch</code>.
          </p>
        )}
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <a href={withBase("/#run-locally")} className="site-btn-primary">
            Run locally
          </a>
          <a href={withBase("/#demo")} className="site-btn-secondary">
            Try a sample invoice
          </a>
        </div>
        <p className="mt-8 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700" data-testid="hosted-workspace-path">
          <strong className="font-semibold text-slate-900">Invited to a pilot?</strong> Your firm&apos;s workspace is on the hosted service.{" "}
          <a href={`${HOSTED_APP_URL}${route}/`} className="site-focus rounded-sm font-medium text-indigo-700 underline underline-offset-2">
            Open {name.toLowerCase().replace(/^the /, "")} in your workspace
          </a>{" "}
          and sign in with the e-mail and password from your invitation, or the access key you were sent.
        </p>
        <p className="mt-6 text-sm text-slate-500">
          Already running it? Open this page on your server, for example{" "}
          <code className="rounded bg-slate-100 px-1 text-slate-700">http://localhost:8000{route}/</code>.
        </p>
      </div>
    </div>
  );
}
