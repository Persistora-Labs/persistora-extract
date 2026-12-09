"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { SignInForm } from "@/components/SignIn";
import { apiKey } from "@/lib/api";
import { signOut, useAccess } from "@/lib/access";

/** Only workspace paths of this app: never send a visitor to another origin after signing in. */
function safeNext(raw: string | null): string {
  return raw && /^\/[A-Za-z0-9/_-]*\/?(\?[A-Za-z0-9=&_-]*)?$/.test(raw) && !raw.startsWith("//") ? raw : "/batches/";
}

function SignIn() {
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const { access, identity } = useAccess();

  if (access === "workspace") {
    return (
      <div className="mx-auto max-w-md py-12" data-testid="signed-in">
        <div className="card space-y-3 p-6">
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">You are signed in</h1>
          <p className="text-sm text-slate-600">
            {identity?.type === "staff"
              ? `Signed in as ${identity.staff?.display_name} (${identity.staff?.email}).`
              : apiKey()
                ? "This browser holds an API key the server accepts."
                : "This server does not require an API key."}
          </p>
          <div className="flex flex-wrap gap-3">
            <Link href={next} className="btn-primary">
              Open the workspace
            </Link>
            {apiKey() && (
              <button
                className="btn-secondary"
                onClick={() => void signOut()}
                data-testid="sign-out"
              >
                Sign out
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }
  return <SignInForm next={next} />;
}

export default function SignInPage() {
  return (
    <Suspense>
      <SignIn />
    </Suspense>
  );
}
