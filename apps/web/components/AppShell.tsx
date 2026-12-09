"use client";

import { usePathname } from "next/navigation";

import { isPublicRoute, useAccess } from "@/lib/access";

import { Nav } from "./Nav";
import { SignInForm } from "./SignIn";
import { Spinner } from "./ui";

/**
 * The self-hosted app's frame. A signed-out visitor (the server requires an API key and this
 * browser has none) gets the public home page and, on every workspace page, a sign-in form
 * instead of the page, so the UI never calls the workspace API for them.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { access } = useAccess();
  const publicRoute = isPublicRoute(path);
  // The home page of a signed-out visitor is the public website's page, full width.
  const wide = access === "signed_out" && publicRoute && (path ?? "/").replace(/\/+$/, "") === "";

  let content: React.ReactNode = children;
  if (!publicRoute && access === "checking") {
    content = (
      <div className="py-16 text-center">
        <Spinner label="Connecting…" />
      </div>
    );
  } else if (!publicRoute && access === "signed_out") {
    content = (
      <SignInForm
        next={withQuery(path)}
        title={`Sign in to open ${pageName(path)}`}
        intro="This page is part of a firm's private workspace on this server. Sign in with the workspace access key your Persistora contact sent you, and you will land back here."
      />
    );
  }

  return (
    <>
      <Nav />
      <main className={wide ? "bg-white text-slate-700" : "mx-auto max-w-7xl px-4 pb-16 sm:px-6"}>{content}</main>
      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 px-4 py-6 text-xs text-slate-500 sm:px-6">
          <span>Persistora Extract · Apache-2.0 · beta software</span>
          <span>
            <a className="hover:text-slate-800" href="https://github.com/Persistora-Labs/persistora-extract">
              Source on GitHub
            </a>
            {" · "}
            <a className="hover:text-slate-800" href="/docs">
              API reference
            </a>
          </span>
        </div>
      </footer>
    </>
  );
}

const PAGE_NAMES: Record<string, string> = {
  clients: "your clients",
  batches: "your batches",
  review: "this invoice",
  results: "this result",
  jobs: "the jobs list",
  settings: "the settings",
  playground: "the playground",
  templates: "the templates",
  schemas: "the schema builder",
};

/** What a signed-out visitor was trying to open, in words. */
function pageName(path: string | null): string {
  const first = (path ?? "/").split("/").filter(Boolean)[0] ?? "";
  return PAGE_NAMES[first] ?? "this page";
}

function withQuery(path: string | null): string {
  const query = typeof window === "undefined" ? "" : window.location.search;
  return `${path ?? "/"}${query}`;
}
