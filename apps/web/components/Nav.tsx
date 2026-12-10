"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { can, refreshAccess, ROLE_LABEL, signOut as endSignIn, useAccess } from "@/lib/access";
import { apiKey } from "@/lib/api";
import { REPO } from "@/lib/site";

// The workspace: what a signed-in user (or anyone on a server without authentication) works in.
const WORKSPACE = [
  { href: "/clients/", label: "Clients" },
  { href: "/batches/", label: "Batches" },
  { href: "/jobs/", label: "Jobs" },
  { href: "/settings/", label: "Settings" },
];
const TOOLS = [
  { href: "/playground/", label: "Playground" },
  { href: "/templates/", label: "Templates" },
  { href: "/schemas/", label: "Schema builder" },
  { href: "/quickstart/", label: "Quickstart" },
];
// A signed-out visitor sees the public home page; none of these call the workspace API.
const PUBLIC = [
  { href: "/#workflow", label: "How it works" },
  { href: "/#demo", label: "Sample invoice" },
  { href: "/#request-pilot", label: "Pilots" },
  { href: "/guide/", label: "Bookkeeper guide" },
  { href: "/#run-locally", label: "Run locally" },
  { href: REPO, label: "GitHub" },
];

type Item = { href: string; label: string };

export function Nav() {
  const path = usePathname();
  const { access, settings, message, identity } = useAccess();
  const [open, setOpen] = useState(false);
  const [hasKey, setHasKey] = useState(false);

  useEffect(() => {
    setHasKey(!!apiKey());
    void refreshAccess();
  }, [path]);

  const signedOut = access === "signed_out";
  const groups: { label: string; items: Item[] }[] = signedOut
    ? [{ label: "Public", items: PUBLIC }]
    : access === "checking"
      ? []
      : [
          {
            label: "Workspace",
            // The Team page is for owners (who invite people and set roles and clients).
            items: can(identity, "staff.manage") ? [...WORKSPACE.slice(0, 2), { href: "/team/", label: "Team" }, ...WORKSPACE.slice(2)] : WORKSPACE,
          },
          { label: "Tools", items: TOOLS },
        ];

  function link(l: Item, mobile = false) {
    const active = l.href.startsWith("/") && !l.href.startsWith("/#") && path?.startsWith(l.href.replace(/\/$/, ""));
    const cls = mobile
      ? "block rounded px-2 py-2 text-sm text-slate-700"
      : `rounded-md px-3 py-1.5 text-sm ${active ? "bg-slate-100 font-medium text-slate-900" : "text-slate-600 hover:text-slate-900"}`;
    return l.href.startsWith("http") || l.href.startsWith("/#") ? (
      <a key={l.href} href={l.href} className={cls} onClick={() => setOpen(false)}>
        {l.label}
      </a>
    ) : (
      <Link key={l.href} href={l.href} className={cls} onClick={() => setOpen(false)}>
        {l.label}
      </Link>
    );
  }

  function signOut() {
    setHasKey(false);
    void endSignIn();
  }

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-7xl items-center gap-4 px-4 sm:px-6">
        <Link href="/" className="flex shrink-0 items-center gap-2 font-semibold text-slate-900">
          <span aria-hidden className="grid h-7 w-7 place-items-center rounded-md bg-brand-600 text-sm text-white">
            P
          </span>
          Persistora Extract
          <span className="pill bg-amber-100 text-amber-800">beta</span>
        </Link>
        <div className="hidden flex-1 items-center gap-1 md:flex">
          {groups.map((g, i) => (
            <nav
              key={g.label}
              aria-label={g.label}
              data-testid={`nav-${g.label.toLowerCase()}`}
              className={`flex items-center gap-1 ${i > 0 ? "ml-1 border-l border-slate-200 pl-2" : ""}`}
            >
              {g.items.map((l) => link(l))}
            </nav>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-2">
          {signedOut ? (
            <Link href="/sign-in/" className="btn-primary" data-testid="nav-sign-in">
              Open your workspace
            </Link>
          ) : (
            (access === "workspace" || access === "offline") && (
              <Link
                href="/settings/"
                data-testid="api-status"
                className={`pill ${access === "workspace" ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"}`}
                title={access === "workspace" ? `API v${settings?.version}` : (message ?? "API offline")}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${access === "workspace" ? "bg-emerald-500" : "bg-red-500"}`} />
                {access === "workspace" ? (settings?.local_only ? "Local-only mode" : "Cloud AI allowed") : "API offline"}
              </Link>
            )
          )}
          {access === "workspace" && identity && identity.type !== "local" && (
            <span
              className="hidden max-w-[14rem] truncate text-xs text-slate-600 lg:inline"
              data-testid="nav-identity"
              title={identity.staff?.email ?? identity.name ?? ""}
            >
              {identity.type === "staff"
                ? `${identity.staff?.display_name}${identity.role ? ` · ${ROLE_LABEL[identity.role] ?? identity.role}` : ""}`
                : `Key: ${identity.name ?? identity.tenant}`}
            </span>
          )}
          {access === "workspace" && hasKey && (
            <button className="btn-secondary hidden sm:inline-flex" onClick={signOut} data-testid="nav-sign-out">
              Sign out
            </button>
          )}
          <button className="btn-secondary md:hidden" onClick={() => setOpen(!open)} aria-expanded={open} aria-label="Menu">
            ☰
          </button>
        </div>
      </div>
      {open && (
        <div className="border-t border-slate-200 px-4 py-2 md:hidden">
          {groups.map((g) => (
            <nav key={g.label} aria-label={`${g.label} (mobile)`} className="py-1">
              {groups.length > 1 && <p className="px-2 pt-1 text-xs font-semibold text-slate-500 uppercase">{g.label}</p>}
              {g.items.map((l) => link(l, true))}
            </nav>
          ))}
          {access === "workspace" && hasKey && (
            <button className="block rounded px-2 py-2 text-sm text-slate-700" onClick={signOut}>
              Sign out
            </button>
          )}
        </div>
      )}
    </header>
  );
}
