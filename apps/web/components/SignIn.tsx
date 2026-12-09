"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { refreshAccess } from "@/lib/access";
import { api, ApiError, apiBase, errorText, setApiKey } from "@/lib/api";
import { usePilotContact } from "@/lib/pilot";
import { LINKS } from "@/lib/site";

import { ErrorBox } from "./ui";

/**
 * Sign in to the workspace of a server that requires authentication. Staff sign in with the
 * e-mail address and password they chose from their invitation link; the session token the server
 * returns is kept in this browser's local storage and sent like an API key. "Use an access key
 * instead" keeps the older way in, for server operators and automation keys: the key is checked
 * against the server (GET /v1/settings) and kept only if accepted. Below the form: what to do
 * without an account (request a pilot, or set up your own server).
 */
export function SignInForm({ next, title = "Sign in to your firm's workspace", intro }: { next?: string; title?: string; intro?: React.ReactNode }) {
  const router = useRouter();
  const [mode, setMode] = useState<"password" | "key">("password");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function done() {
    setKey("");
    setPassword("");
    if (next) router.push(next);
  }

  async function submitPassword() {
    try {
      const session = await api.signIn(email.trim(), password);
      setApiKey(session.token);
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 401
          ? "That e-mail and password do not match an active account. Check both, or ask your Persistora contact for a new invitation link."
          : errorText(e),
      );
      return;
    }
    const state = await refreshAccess();
    if (state.access === "workspace") return done();
    setApiKey("");
    setError(
      `Signed in, but the workspace did not open: ${state.message ?? "unknown error"}`,
    );
  }

  async function submitKey() {
    setApiKey(key);
    const state = await refreshAccess();
    if (state.access === "workspace") return done();
    setApiKey("");
    await refreshAccess();
    setError(
      state.access === "signed_out"
        ? "This workspace did not accept that key. Check that you pasted all of it, with no spaces, or ask your Persistora contact for a new one."
        : `Cannot reach the server: ${state.message ?? "unknown error"}`,
    );
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (mode === "password" ? !email.trim() || !password : !key.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await (mode === "password" ? submitPassword() : submitKey());
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-lg space-y-4 py-12" data-testid="sign-in">
      <form className="card space-y-4 p-6" onSubmit={submit} data-mode={mode}>
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">{title}</h1>
          <p className="mt-2 text-sm text-slate-600">
            {intro ??
              "Clients, batches, review and uploads are in your firm's private workspace. Sign in with the e-mail address and password you chose from your invitation link."}
          </p>
        </div>
        {mode === "password" ? (
          <>
            <div>
              <label className="label" htmlFor="sign-in-email">
                E-mail address
              </label>
              <input
                id="sign-in-email"
                type="email"
                autoComplete="username"
                className="input"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                data-testid="sign-in-email"
              />
            </div>
            <div>
              <label className="label" htmlFor="sign-in-password">
                Password
              </label>
              <input
                id="sign-in-password"
                type="password"
                autoComplete="current-password"
                className="input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                data-testid="sign-in-password"
              />
              <p className="mt-1 text-xs text-slate-500">
                Your approvals and exports are recorded under your name. On a
                shared computer, sign out when you finish.
              </p>
            </div>
          </>
        ) : (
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
              For server operators and automation keys. This browser remembers
              the key until you sign out, and sends it only to{" "}
              {apiBase() || "this server"}. Never e-mail a key or put it in a
              ticket. Approvals made with a key record the name you type, not a
              signed-in person.
            </p>
          </div>
        )}
        <ErrorBox>{error}</ErrorBox>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn-primary" disabled={busy || (mode === "password" ? !email.trim() || !password : !key.trim())} data-testid="sign-in-submit">
            {busy ? "Checking…" : mode === "password" ? "Sign in" : "Open the workspace"}
          </button>
          <button
            type="button"
            className="text-sm text-brand-700 underline"
            onClick={() => {
              setMode(mode === "password" ? "key" : "password");
              setError(null);
            }}
            data-testid="sign-in-use-key"
          >
            {mode === "password" ? "Use an access key instead" : "Sign in with e-mail and password"}
          </button>
        </div>
      </form>
      <NoKeyHelp />
    </div>
  );
}

/** The ways forward for someone without an account. */
function NoKeyHelp() {
  const pilot = usePilotContact();
  return (
    <div className="card space-y-3 p-6 text-sm text-slate-700" data-testid="sign-in-help">
      <h2 className="font-semibold text-slate-900">No account yet, or forgot your password?</h2>
      <ul className="space-y-2">
        <li>
          <span className="font-medium text-slate-900">Your firm is in a pilot:</span> each reviewer gets their own invitation link to choose a
          password. Forgot it, or the link expired? Ask the person who set up the pilot for a new invitation link; passwords are never sent by
          e-mail.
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
