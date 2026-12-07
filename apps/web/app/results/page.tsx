"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { JobStatus } from "@/components/JobStatus";
import { ResultViewer } from "@/components/ResultViewer";
import { ErrorBox, Notice, PageHeader, Reconnecting } from "@/components/ui";
import { useExtraction } from "@/lib/hooks";

function Results() {
  const id = useSearchParams().get("id");
  const router = useRouter();
  const job = useExtraction(id);
  if (!id) {
    return (
      <Notice>
        No extraction selected. Pick one from <Link className="underline" href="/jobs/">Jobs</Link>.
      </Notice>
    );
  }
  return (
    <div className="space-y-4">
      <PageHeader title={job.extraction?.document?.filename ?? "Extraction result"}>
        <Link className="btn-secondary" href="/jobs/">
          All jobs
        </Link>
      </PageHeader>
      <Reconnecting show={job.reconnecting} />
      <ErrorBox>{job.error}</ErrorBox>
      {job.extraction && job.extraction.status !== "succeeded" && <JobStatus extraction={job.extraction} onCancelled={job.reload} />}
      {job.result && <ResultViewer result={job.result} onChange={job.setResult} onDeleted={() => router.push("/jobs/")} />}
    </div>
  );
}

export default function ResultsPage() {
  return (
    <Suspense>
      <Results />
    </Suspense>
  );
}
