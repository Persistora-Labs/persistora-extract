"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { JobStatus } from "@/components/JobStatus";
import { ReviewScreen } from "@/components/ReviewScreen";
import { ErrorBox, Notice, PageHeader } from "@/components/ui";
import { useExtraction } from "@/lib/hooks";

function Review() {
  const id = useSearchParams().get("id");
  const job = useExtraction(id);
  if (!id) {
    return (
      <Notice>
        No extraction selected. Open an invoice result from <Link className="underline" href="/jobs/">Jobs</Link> and choose Review invoice.
      </Notice>
    );
  }
  return (
    <div className="space-y-4">
      <PageHeader title="Review invoice">
        <Link className="btn-secondary" href={`/results/?id=${id}`}>
          Extraction result
        </Link>
        <Link className="btn-secondary" href="/jobs/">
          All jobs
        </Link>
      </PageHeader>
      <ErrorBox>{job.error}</ErrorBox>
      {job.extraction && job.extraction.status !== "succeeded" && <JobStatus extraction={job.extraction} onCancelled={job.reload} />}
      {job.result && <ReviewScreen result={job.result} />}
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
