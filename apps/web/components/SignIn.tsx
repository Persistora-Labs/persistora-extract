"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { refreshAccess } from "@/lib/access";
import { apiBase, setApiKey } from "@/lib/api";
import { usePilotContact } from "@/lib/pilot";
import { LINKS } from "@/lib/site";

import { ErrorBox } from "./ui";

/**
 * Sign in to the workspace of a server that requires API keys. To a bookkeeper the key is the
 * "workspace access key" their Persistora contact (the server's operator) sent them. The key is
 * checked against the server (GET /v1/settings) and kept in this browser's local storage only if
 * it is accepted. Below the form: what to do without a key (request a pilot, or set up your own
 * server).
 */
export function SignInForm({ next, title = "Open your firm's workspace", intro }: { next?: string; title?: string; intro?: React.ReactNode }) {
  const router = useRouter();
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!key.trim()) return;
    setBusy(true);
    setError(null);
    setApiKey(key);
    const state = await refreshAccess();
    setBusy(false);
    if (state.access === "workspace") {
      setKey("");
      if (next) router.push(next);
      return;
    }
    setApiKey("");
    await refreshAccess();
    setError(
      state.access === "signed_out"
        ? "This workspace did not accept that key. Check that you pasted all of it, with no spaces, or ask your Persistora contact for a new one."
        : `Cannot reach the server: ${state.message ?? "unknown error"}`,
    );
  }

  return (
    <div className="mx-auto max-w-lg space-y-4 py-12" data-testid="sign-in">
      <form className="card space-y-4 p-6" onSubmit={submit}>
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">{title}</h1>
          <p className="mt-2 text-sm text-slate-600">
            {intro ??
              "Clients, batches, review and uploads are in your firm's private workspace. Sign in with the workspace access key your Persistora contact sent you when your firm was invited."}
          </p>
        </div>
        <div>
          <label className="label" htmlFor="sign-in-key">
            Workspace access key
          </label>
          <input
            id="sign-in-key"
            type="password"
            autoComplete="off"
            spellCheck={false}
            className="input font-mono"
            placeholder="Paste your key"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            aria-describedby="sign-in-key-help"
            data-testid="sign-in-key"
          />
          <p id="sign-in-key-help" className="mt-1 text-xs text-slate-500">
            Paste it once: this browser remembers it until you sign out, and sends it only to {apiBase() || "this server"}. On a shared
            computer, sign out when you finish. Never e-mail the key or put it in a ticket.
          </p>
        </div>
        <ErrorBox>{error}</ErrorBox>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn-primary" disabled={busy || !key.trim()} data-testid="sign-in-submit">
            {busy ? "Checking…" : "Open the workspace"}
          </button>
          <Link href="/#demo" className="text-sm text-brand-700 underline">
            Try the sample invoice instead
          </Link>
        </div>
      </form>
      <NoKeyHelp />
    </div>
  );
}

/** The ways forward for someone without a key. */
function NoKeyHelp() {
  const pilot = usePilotContact();
  return (
    <div className="card space-y-3 p-6 text-sm text-slate-700" data-testid="sign-in-help">
      <h2 className="font-semibold text-slate-900">No access key?</h2>
      <ul className="space-y-2">
        <li>
          <span className="font-medium text-slate-900">Your firm is in a pilot:</span> ask the person who set it up. Each reviewer gets their own
          key, shared through a password manager or a link that works once. A lost or exposed key is revoked and replaced, not recovered.
        </li>
        <li data-testid="sign-in-help-pilot">
          <span className="font-medium text-slate-900">Your firm is not set up yet:</span>{" "}
          {pilot.state === "ready" ? (
            <a
              href={pilot.href}
              className="text-brand-700 underline"
              data-testid="sign-in-request-pilot"
              {...(pilot.external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
            >
              request a pilot
            </a>
          ) : (
            <Link href="/#request-pilot" className="text-brand-700 underline">
              see how a pilot works
            </Link>
          )}
          .
        </li>
        <li>
          <span className="font-medium text-slate-900">You run this server:</span> create a key on the server with{" "}
          <code className="rounded bg-slate-100 px-1 text-xs">persistora-extract keys create --tenant &lt;firm&gt;</code> and paste it here.{" "}
          <a href={LINKS.pilotLaunch} className="text-brand-700 underline">
            Setup guide
          </a>
        </li>
      </ul>
    </div>
  );
}
