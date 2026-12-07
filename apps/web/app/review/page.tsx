"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { BatchBar } from "@/components/BatchBar";
import { JobStatus } from "@/components/JobStatus";
import { ReviewScreen } from "@/components/ReviewScreen";
import { ErrorBox, Notice, PageHeader, Reconnecting } from "@/components/ui";
import { useExtraction } from "@/lib/hooks";

function Review() {
  const params = useSearchParams();
  const id = params.get("id");
  const batchId = params.get("batch");
  const itemId = params.get("item");
  const job = useExtraction(id);
  const [changes, setChanges] = useState(0);
  if (!id) {
    return (
      <Notice>
        No extraction selected. Open an invoice from a <Link className="underline" href="/batches/">batch</Link> or from{" "}
        <Link className="underline" href="/jobs/">Jobs</Link> and choose Review invoice.
      </Notice>
    );
  }
  return (
    <div className="space-y-4">
      <PageHeader title="Review invoice">
        <Link className="btn-secondary" href={`/results/?id=${encodeURIComponent(id)}`}>
          Extraction result
        </Link>
        <Link className="btn-secondary" href={batchId ? "/batches/" : "/jobs/"}>
          {batchId ? "All batches" : "All jobs"}
        </Link>
      </PageHeader>
      {batchId && <BatchBar batchId={batchId} itemId={itemId} refresh={changes} />}
      <Reconnecting show={job.reconnecting} />
      <ErrorBox>{job.error}</ErrorBox>
      {job.extraction && job.extraction.status !== "succeeded" && <JobStatus extraction={job.extraction} onCancelled={job.reload} />}
      {job.result && <ReviewScreen key={id} result={job.result} onChange={() => setChanges((n) => n + 1)} />}
    </div>
  );
}

export default function ReviewPage() {
  return (
    <Suspense>
      <Review />
    </Suspense>
  );
}
