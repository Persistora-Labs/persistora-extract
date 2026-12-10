"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { can, useAccess } from "@/lib/access";
import { api } from "@/lib/api";
import type { Onboarding } from "@/lib/types";

const HIDE_KEY = "persistora.gettingStartedHidden";

/**
 * The firm's first run, from invitation to first export, as a checklist (GET /v1/onboarding).
 * Shown at the top of the batches page until every step is done or the person hides it. Steps
 * another role does are labelled, so a preparer knows who approves and exports.
 */
export function GettingStarted() {
  const { identity } = useAccess();
  const [data, setData] = useState<Onboarding | null>(null);
  const [hidden, setHidden] = useState(true);

  useEffect(() => {
    setHidden(window.localStorage.getItem(HIDE_KEY) === "1");
    api
      .onboarding()
      .then(setData)
      .catch(() => setData(null)); // an older server has no checklist
  }, []);

  if (!data || data.done || hidden) return null;
  const owner = can(identity, "staff.manage");
  const approver = can(identity, "review.approve");
  const staff = identity?.type === "staff";
  const steps = data.steps.filter((s) => s.id !== "invite_team" || staff);
  const next = steps.find((s) => !s.done);

  function hide() {
    window.localStorage.setItem(HIDE_KEY, "1");
    setHidden(true);
  }

  function whoDoes(who: string): string | null {
    if (who === "owner" && !owner) return "your firm's owner";
    if (who === "approver" && !approver) return "an approver";
    return null;
  }

  return (
    <section className="card p-4" data-testid="getting-started" aria-label="Getting started">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-800">Getting started: your first batch, from invitation to export</h2>
        <button className="text-xs text-slate-500 underline" onClick={hide} data-testid="getting-started-hide">
          Hide
        </button>
      </div>
      <ol className="mt-2 grid gap-1.5 text-sm sm:grid-cols-2 lg:grid-cols-3">
        {steps.map((s, i) => {
          const other = whoDoes(s.who);
          return (
            <li key={s.id} className="flex items-start gap-2" data-testid={`getting-started-${s.id}`} data-done={s.done}>
              <span
                aria-hidden
                className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full text-xs ${s.done ? "bg-emerald-600 text-white" : s === next ? "bg-brand-600 text-white" : "bg-slate-200 text-slate-600"}`}
              >
                {s.done ? "✓" : i + 1}
              </span>
              <span>
                {s.done || other ? (
                  <span className={s.done ? "text-slate-500" : "text-slate-800"}>{s.title}</span>
                ) : (
                  <Link href={s.href} className="text-brand-700 underline">
                    {s.title}
                  </Link>
                )}
                <span className="block text-xs text-slate-500">
                  {s.done ? "Done" : other ? `Done by ${other}` : s.detail}
                </span>
              </span>
            </li>
          );
        })}
      </ol>
      <p className="mt-2 text-xs text-slate-500">
        Step by step, with what to do when an invitation expires or a button is missing: the{" "}
        <Link className="underline" href="/guide/">
          bookkeeper guide
        </Link>
        .
      </p>
    </section>
  );
}
