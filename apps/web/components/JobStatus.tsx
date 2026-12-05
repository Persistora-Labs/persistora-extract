"use client";

import { useState } from "react";

import { api, errorText } from "@/lib/api";
import type { Extraction } from "@/lib/types";

import { ErrorBox, Spinner, StatusBadge } from "./ui";

const STAGES: Record<string, string> = {
  starting: "Starting",
  parsing: "Parsing the document",
  ocr: "Running OCR",
  classifying: "Classifying",
  extracting: "Extracting fields",
  validating: "Validating",
  rendering_previews: "Rendering page previews",
};

export function JobStatus({ extraction, onCancelled }: { extraction: Extraction; onCancelled?: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const active = extraction.status === "queued" || extraction.status === "running";
  return (
    <div className="card flex flex-wrap items-center gap-3 p-4" data-testid="job-status">
      <StatusBadge status={extraction.status} />
      {active && <Spinner label={extraction.stage ? (STAGES[extraction.stage] ?? extraction.stage) : "Waiting for a worker"} />}
      {extraction.attempts > 1 && (
        <span className="text-xs text-slate-500">
          attempt {extraction.attempts} of {extraction.max_attempts}
        </span>
      )}
      {extraction.status === "succeeded" && extraction.duration_ms != null && (
        <span className="text-sm text-slate-600">finished in {(extraction.duration_ms / 1000).toFixed(1)} s</span>
      )}
      {extraction.error && extraction.status === "failed" && (
        <span className="text-sm text-red-700" data-testid="job-error">
          {extraction.error.message} <code className="text-xs">({extraction.error.code})</code>
        </span>
      )}
      {active && (
        <button
          className="btn-secondary ml-auto"
          onClick={async () => {
            try {
              await api.cancel(extraction.id);
              onCancelled?.();
            } catch (e) {
              setError(errorText(e));
            }
          }}
        >
          Cancel
        </button>
      )}
      {error && <ErrorBox>{error}</ErrorBox>}
    </div>
  );
}
