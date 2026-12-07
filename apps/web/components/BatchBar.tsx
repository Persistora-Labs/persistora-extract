"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import type { Batch } from "@/lib/types";

import { reviewHref } from "./BatchScreen";

/**
 * Batch context above the review screen: which batch and file this is, the way back to the
 * same place in the batch, and the next invoice that needs a reviewer. Opening an invoice
 * records it on the server as the batch's last position, so the batch resumes here after a
 * refresh or a restart.
 */
export function BatchBar({ batchId, itemId, refresh }: { batchId: string; itemId: string | null; refresh: number }) {
  const [batch, setBatch] = useState<Batch | null>(null);

  useEffect(() => {
    if (itemId) api.setBatchPosition(batchId, itemId).catch(() => undefined);
  }, [batchId, itemId]);

  useEffect(() => {
    let alive = true;
    api
      .batch(batchId)
      .then((b) => alive && setBatch(b))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [batchId, itemId, refresh]);

  if (!batch) return null;
  const current = batch.items.find((i) => i.id === itemId);
  const next = batch.items.find((i) => ["must_fix", "check", "ready"].includes(i.queue) && i.id !== itemId);
  const back = `/batches/?${new URLSearchParams(itemId ? { id: batch.id, item: itemId } : { id: batch.id })}`;
  return (
    <div className="card flex flex-wrap items-center gap-3 p-3 text-sm" data-testid="batch-bar">
      <Link className="btn-secondary" href={back} data-testid="back-to-batch">
        ← {batch.name}
      </Link>
      {current && (
        <span className="text-slate-600">
          File #{current.position} of {batch.counts.files}:{" "}
          <span className="font-medium text-slate-800" data-testid="batch-file">
            {current.filename}
          </span>
        </span>
      )}
      <span className="text-slate-500">
        {batch.counts.approved} approved · {batch.counts.not_approved} not approved · {batch.counts.failed} failed
      </span>
      <span className="ml-auto">
        {next ? (
          <Link className="btn-primary" href={reviewHref(batch.id, next)} data-testid="next-invoice">
            Next to review →
          </Link>
        ) : (
          <span className="text-emerald-700" data-testid="batch-done">
            No other invoice needs review.
          </span>
        )}
      </span>
    </div>
  );
}
