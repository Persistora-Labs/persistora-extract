"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ErrorBox } from "@/components/ui";
import { refreshAccess } from "@/lib/access";
import { api, errorText, setApiKey } from "@/lib/api";
import type { StaffInvitation } from "@/lib/types";

/**
 * Accept a staff invitation: the link is /invite/#token=pinv_…. The token is after '#', so the
 * browser never sends it to the server in a URL (it stays out of access logs); this page reads it,
 * removes it from the address bar, and posts it. The person chooses a password and is signed in.
 */
export default function InvitePage() {
  const router = useRouter();
  const [token, setToken] = useState<string | null>(null);
  const [invitation, setInvitation] = useState<StaffInvitation | null>(null);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const found = new URLSearchParams(
      window.location.hash.replace(/^#/, ""),
    ).get("token");
    if (found) window.history.replaceState(null, "", window.location.pathname);
    setToken(found ?? "");
    if (!found) return;
    api
      .invitation(found)
      .then(setInvitation)
      .catch((e) => setError(errorText(e)));
  }, []);

  const min = invitation?.password_min_length ?? 12;
  const mismatch = confirm.length > 0 && confirm !== password;
  const ready =
    !!invitation && password.length >= min && password === confirm && !busy;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !ready) return;
    setBusy(true);
    setError(null);
    try {
      const session = await api.acceptInvite(token, password);
      setApiKey(session.token);
      await refreshAccess();
      router.push("/batches/");
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-lg space-y-4 py-12" data-testid="invite">
      <form className="card space-y-4 p-6" onSubmit={submit}>
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">
          Set up your sign-in
        </h1>
        {token === "" && (
          <p className="text-sm text-slate-600" data-testid="invite-missing">
            This page needs the full invitation link from your Persistora
            contact. Open the link exactly as you received it, or ask for a new
            one.
          </p>
        )}
        {invitation && (
          <>
            <p className="text-sm text-slate-600" data-testid="invite-for">
              Invitation for{" "}
              <span className="font-medium text-slate-900">
                {invitation.display_name}
              </span>{" "}
              ({invitation.email}). Choose a password of at least {min}{" "}
              characters; a few unrelated words work well. You sign in with this
              e-mail address, and your approvals and exports are recorded under
              your name.
            </p>
            <div>
              <label className="label" htmlFor="invite-password">
                New password
              </label>
              <input
                id="invite-password"
                type="password"
                autoComplete="new-password"
                className="input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                data-testid="invite-password"
              />
            </div>
            <div>
              <label className="label" htmlFor="invite-confirm">
                The same password again
              </label>
              <input
                id="invite-confirm"
                type="password"
                autoComplete="new-password"
                className="input"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                data-testid="invite-confirm"
              />
              {mismatch && (
                <p className="mt-1 text-xs text-amber-800">
                  The two passwords are not the same.
                </p>
              )}
            </div>
          </>
        )}
        <ErrorBox>{error}</ErrorBox>
        <div className="flex flex-wrap items-center gap-3">
          {invitation && (
            <button
              className="btn-primary"
              disabled={!ready}
              data-testid="invite-submit"
            >
              {busy ? "Setting up…" : "Set password and sign in"}
            </button>
          )}
          <Link href="/sign-in/" className="text-sm text-brand-700 underline">
            Already set up? Sign in
          </Link>
        </div>
      </form>
    </div>
  );
}
