"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { refreshAccess } from "@/lib/access";
import { apiBase, setApiKey } from "@/lib/api";

import { ErrorBox } from "./ui";

/**
 * Sign in to the workspace of a server that requires API keys. The key is checked against the
 * server (GET /v1/settings) and kept in this browser's local storage only if it is accepted.
 */
export function SignInForm({ next, title = "Sign in to the workspace", intro }: { next?: string; title?: string; intro?: React.ReactNode }) {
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
        ? "This server did not accept that API key."
        : `Cannot reach the server: ${state.message ?? "unknown error"}`,
    );
  }

  return (
    <div className="mx-auto max-w-md py-12" data-testid="sign-in">
      <form className="card space-y-4 p-6" onSubmit={submit}>
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">{title}</h1>
          <p className="mt-2 text-sm text-slate-600">
            {intro ??
              "Clients, batches, review and uploads on this server need an API key from its operator. Without one you can still try the sample invoice on the home page."}
          </p>
        </div>
        <div>
          <label className="label" htmlFor="sign-in-key">
            API key
          </label>
          <input
            id="sign-in-key"
            type="password"
            autoComplete="off"
            className="input"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            data-testid="sign-in-key"
          />
          <p className="mt-1 text-xs text-slate-500">
            Kept in this browser&apos;s local storage and sent only to {apiBase() || "this server"}. Sign out removes it.
          </p>
        </div>
        <ErrorBox>{error}</ErrorBox>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn-primary" disabled={busy || !key.trim()} data-testid="sign-in-submit">
            {busy ? "Checking…" : "Sign in"}
          </button>
          <Link href="/#demo" className="text-sm text-brand-700 underline">
            Try a sample invoice instead
          </Link>
        </div>
      </form>
    </div>
  );
}
