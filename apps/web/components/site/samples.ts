// Precomputed samples for the public website. The JSON files are written by
// scripts/build_site_sample.py, which runs the real extraction pipeline (default local
// settings) on fictional documents bundled with the package. Do not edit them by hand.
import invoiceResult from "@/site-assets/samples/invoice-classic/result.json";
import receiptResult from "@/site-assets/samples/receipt-scanned/result.json";

import type { ExtractionResult } from "@/lib/types";

/** What `run_extraction` returns (the API adds ids and corrections around it). */
export type SampleResult = Omit<ExtractionResult, "id" | "document_id" | "corrected_data" | "corrected_at"> & {
  sample: { name: string; source: string; template: string; generator: string };
};

export interface Sample {
  id: string;
  label: string;
  detail: string;
  /** Short description of the document for screen readers. */
  description: string;
  result: SampleResult;
}

export const SAMPLES: Sample[] = [
  {
    id: "invoice-classic",
    label: "Invoice",
    detail: "PDF with a text layer",
    description: "A fictional one-page invoice from Kestrel Engineering to Orchid Health Partners.",
    result: invoiceResult as unknown as SampleResult,
  },
  {
    id: "receipt-scanned",
    label: "Receipt",
    detail: "Scanned photo, read with OCR",
    description: "A fictional photographed receipt from Granite Peak Outfitters.",
    result: receiptResult as unknown as SampleResult,
  },
];
