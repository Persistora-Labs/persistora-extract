export type ExtractionStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface DocumentInfo {
  id: string;
  filename: string;
  media_type: string;
  file_type: string;
  size_bytes: number;
  sha256: string;
  page_count: number | null;
  preview_pages: number;
  created_at: string;
  expires_at: string | null;
}

export interface ExtractionSummary {
  fields_total?: number;
  fields_extracted?: number;
  fields_missing?: number;
  rules_passed?: number;
  rules_failed?: number;
  rules_skipped?: number;
  schema_valid?: boolean;
  classification?: string | null;
  page_count?: number | null;
  warnings?: number;
}

export interface Extraction {
  id: string;
  document_id: string;
  status: ExtractionStatus;
  stage: string | null;
  mode: string;
  provider: string | null;
  model: string | null;
  template: string | null;
  template_version: string | null;
  schema_id: string | null;
  attempts: number;
  max_attempts: number;
  cancel_requested: boolean;
  error: { code: string; message: string } | null;
  corrected: boolean;
  summary: ExtractionSummary | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  document?: { filename: string; file_type: string } | null;
}

export interface Evidence {
  page: number | null;
  text: string | null;
  bbox: [number, number, number, number] | null;
}

export interface FieldResult {
  path: string;
  value: unknown;
  status: "extracted" | "missing";
  method: string | null;
  evidence: Evidence | null;
  validation: { status: string; messages: string[] };
  quality: { kind: string; score: number; level: "high" | "medium" | "low"; signals: string[] } | null;
  grounded: boolean | null;
  notes: string[];
}

export interface RuleResult {
  id: string;
  description: string | null;
  status: "passed" | "failed" | "skipped";
  expected?: number | string | null;
  actual?: number | string | null;
  message: string | null;
  fields: string[];
}

export interface PageInfo {
  number: number;
  width: number | null;
  height: number | null;
  unit: string;
  ocr: boolean;
  ocr_confidence: number | null;
  text: string;
}

export interface JsonSchema {
  type?: string | string[];
  title?: string;
  description?: string;
  format?: string;
  enum?: unknown[];
  properties?: Record<string, JsonSchema>;
  items?: JsonSchema;
  required?: string[];
  "x-persistora"?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface ExtractionResult {
  id: string;
  document_id: string;
  engine_version: string;
  extraction: {
    mode: string;
    provider: string | null;
    model: string | null;
    template: string | null;
    template_version: string | null;
    ocr: string;
  };
  data: Record<string, unknown>;
  fields: FieldResult[];
  validation: {
    schema_valid: boolean;
    errors: { path: string; message: string }[];
    rules: RuleResult[];
    summary: ExtractionSummary;
  };
  classification: { label: string; method: string; margin?: number } | null;
  document: {
    file_type: string;
    page_count: number;
    ocr_used: boolean;
    ocr_engine: string | null;
    pages: PageInfo[];
  };
  warnings: string[];
  usage: { provider?: string; model?: string; input_tokens?: number; output_tokens?: number; estimated_cost_usd?: number | null } | null;
  timings_ms: Record<string, number>;
  quality_note: string;
  schema: JsonSchema;
  corrected_data: Record<string, unknown> | null;
  corrected_at: string | null;
  /** Schema and rule checks of the corrected values; null without corrections (older servers omit it). */
  corrected_validation?: {
    schema_valid: boolean;
    errors?: { path: string; message: string }[];
    rules: RuleResult[];
  } | null;
}

export interface TemplateSummary {
  name: string;
  version: string;
  title: string;
  priority: string | null;
  description: string;
  fields: string[];
  rules: string[];
}

export interface TemplateDetail {
  name: string;
  version: string;
  title: string;
  priority: string | null;
  description: string;
  keywords: string[];
  schema: JsonSchema;
  rules: Record<string, unknown>[];
}

export interface SavedSchema {
  id: string;
  name: string;
  description: string | null;
  schema: JsonSchema;
  rules: Record<string, unknown>[];
  created_at: string;
}

export interface ProviderStatus {
  name: string;
  kind: "local" | "cloud";
  configured: boolean;
  available: boolean;
  blocked_reason: string | null;
  model: string | null;
  base_url: string | null;
}

/** GET /v1/public-info: what the public home page may say without an API key. */
export interface PublicInfo {
  /** `mailto:` or `https://` link for "Request a pilot", or null when the operator set none. */
  pilot_contact: string | null;
  /** `mailto:` or `https://` link for support (wrong extraction, data export, closure); older servers: absent. */
  support_contact?: string | null;
  auth_enabled: boolean;
  retention_hours: number;
  local_only: boolean;
}

export interface ServerSettings {
  version: string;
  local_only: boolean;
  auth_enabled: boolean;
  ocr_engine: string;
  isolation: string;
  retention_hours: number;
  limits: {
    max_upload_mb: number;
    max_pages: number;
    max_image_pixels: number;
    job_timeout_seconds: number;
    rate_limit_per_minute: number;
  };
  providers: ProviderStatus[];
}

export interface Sample {
  name: string;
  filename: string;
  template: string;
}

export interface Page<T> {
  object: "list";
  data: T[];
  has_more: boolean;
  next_cursor: string | null;
}

// --- invoice review ---------------------------------------------------------------------------

export type ReviewStatus = "not_reviewed" | "in_review" | "approved" | "changed_after_approval";

export interface ReviewField {
  path: string;
  kind: "number" | "date" | "text";
  required: boolean;
  value: unknown;
  original_value: unknown;
  corrected: boolean;
  extraction_status: "extracted" | "missing" | "not_extracted";
  evidence: Evidence | null;
  method: string | null;
  quality: FieldResult["quality"];
  /** "empty": an optional value the invoice may not print; "entered": typed in by a reviewer. */
  status: "valid" | "missing" | "missing_required" | "invalid" | "rule_failed" | "check" | "empty" | "entered";
  messages: string[];
  /** Why the extractor doubts its own value (two candidate suppliers, a rate without an amount). */
  review_reasons?: string[];
  /** "extracted": read from the document; "entered": only a reviewer fills it in (account code…). */
  origin?: "extracted" | "entered";
  /** Where the current value came from. */
  value_source?: "extracted" | "corrected" | "entered" | "empty";
}

export interface ReviewIssue {
  severity: "blocking" | "warning";
  field: string | null;
  rule?: string;
  message: string;
}

export interface ReviewEvent {
  id: number;
  kind: "correction" | "approval" | "duplicate_decision";
  reviewer: string | null;
  /** True when a signed-in staff account made the change; otherwise the name was typed in (or absent). */
  reviewer_verified?: boolean;
  actor?: { type: "staff" | "api_key"; id: string | null } | null;
  source: "review" | "corrections_api";
  created_at: string;
  field?: string;
  previous_value?: unknown;
  new_value?: unknown;
  values?: Record<string, unknown>;
  acknowledged_issues?: ReviewIssue[];
  other_extraction_id?: string;
  other_filename?: string;
  decision?: DuplicateDecision;
  reason?: string;
}

export type DuplicateDecision = "not_duplicate" | "duplicate";

export interface InvoiceRef {
  extraction_id: string;
  item_id: string;
  batch_id: string;
  batch_name: string;
  filename: string;
}

export interface DuplicateMatch {
  level: "likely" | "possible";
  other: InvoiceRef;
  signals: { field: string; same: boolean; this: unknown; other: unknown }[];
  decision: {
    decision: DuplicateDecision;
    reason: string;
    reviewer: string | null;
    created_at: string;
    duplicate_extraction_id: string | null;
  } | null;
  resolved: boolean;
}

export interface DuplicateSummary {
  likely: number;
  possible: number;
  unresolved: number;
  marked_duplicate_of: InvoiceRef | null;
}

export interface AccountingReadiness {
  profile: string;
  label: string;
  required: string[];
  ready: boolean;
  problems: string[];
}

export interface ClientRef {
  id: string;
  name: string;
  accounting_system?: string | null;
  default_currency: string | null;
}

export interface ReviewState {
  object: "review";
  extraction_id: string;
  document_id: string;
  document: { filename: string; file_type: string } | null;
  template: string | null;
  status: ReviewStatus;
  /**
   * How many review events (corrections, entered values, duplicate decisions, approvals) the
   * server has recorded; it only grows. Sent back as ``expected_version`` when approving, so an
   * approval never covers values the reviewer did not see. Absent on older servers.
   */
  version?: number;
  can_export: boolean;
  approval: ReviewEvent | null;
  fields: ReviewField[];
  rules: RuleResult[];
  schema_valid: boolean;
  issues: ReviewIssue[];
  history: ReviewEvent[];
  batch?: { id: string; name: string; item_id: string } | null;
  client?: ClientRef | null;
  duplicates?: DuplicateMatch[];
  duplicate_summary?: DuplicateSummary | null;
  accounting?: AccountingReadiness;
}

export type BatchItemState =
  | "rejected"
  | "removed"
  | "processing"
  | "failed"
  | "not_reviewed"
  | "in_review"
  | "approved"
  | "changed_after_approval";

export type BatchQueue = "must_fix" | "check" | "failed" | "ready" | "processing" | "approved" | "removed";

export interface BatchItem {
  object: "batch_item";
  id: string;
  position: number;
  filename: string;
  document_id: string | null;
  extraction_id: string | null;
  retries: number;
  state: BatchItemState;
  stage?: string | null;
  queue: BatchQueue;
  error: { code: string; message: string } | null;
  issues: ReviewIssue[];
  issue_counts: { blocking: number; warning: number };
  values: Record<string, unknown>;
  can_retry: boolean;
  duplicates?: DuplicateSummary | null;
}

export interface BatchCounts {
  files: number;
  processing: number;
  failed: number;
  /** Files whose document was deleted after upload. */
  removed?: number;
  approved: number;
  not_approved: number;
  with_issues: number;
  /** Invoices with a likely duplicate that no reviewer has decided on. */
  duplicates?: number;
}

export interface BatchSummary {
  object: "batch";
  id: string;
  name: string;
  client_id?: string | null;
  client?: ClientRef | null;
  template: string;
  files: number;
  last_item_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface Batch extends BatchSummary {
  counts: BatchCounts;
  next_item_id: string | null;
  items: BatchItem[];
}

export interface BatchExportSummary {
  object: "batch_export_summary";
  batch_id: string;
  rows: number;
  columns: string[];
  included: { item_id: string; filename: string; extraction_id: string }[];
  excluded: { item_id: string; filename: string; state: BatchItemState; reason: string; reasons?: string[] }[];
  /** Accounting profiles only. */
  profile?: ExportProfile;
  counts?: { total: number; approved: number; exportable: number; excluded: number };
  modified_cells?: { item_id: string; filename: string; column: string; note: string }[];
  /** Included invoices that an earlier export of this batch already held. */
  already_exported?: AlreadyExported[];
}

export interface ExportedBy {
  type: "staff" | "api_key" | null;
  id: string | null;
  name: string | null;
  /** True for a signed-in staff account. */
  verified: boolean;
}

export interface AlreadyExported {
  extraction_id: string;
  item_id: string | null;
  filename: string | null;
  export_id: string;
  exported_at: string;
  exported_by: ExportedBy;
}

/** One batch export in the history (POST /v1/batches/{id}/exports, GET /v1/exports). */
export interface ExportRecord {
  object: "export";
  id: string;
  batch_id: string | null;
  batch_name: string;
  client_id?: string | null;
  client_name: string | null;
  profile: string;
  filename: string;
  rows: number;
  excluded: number;
  sha256: string;
  size_bytes: number;
  created_at: string;
  exported_by: ExportedBy;
  source: "export" | "download";
  items: {
    item_id: string | null;
    extraction_id: string;
    filename: string | null;
    approval_id: number | null;
  }[];
  repeated: string[];
  downloads: number;
  last_downloaded_at: string | null;
  last_downloaded_by: string | null;
  file_available: boolean;
  file_purged_at: string | null;
  download_url: string;
}

/** Who this browser is signed in as (GET /v1/auth/me). */
export interface Identity {
  object: "identity";
  tenant: string;
  type: "staff" | "api_key" | "local";
  name: string | null;
  staff?: { id: string; email: string; display_name: string };
  session_expires_at?: string;
  api_key?: { id: string | null; name: string | null };
  /** owner / approver / preparer for staff; api_key or local otherwise (servers before 0.2: absent). */
  role?: StaffRole | "api_key" | "local";
  /** What this caller may do beyond reading, uploading and correcting (e.g. review.approve). */
  permissions?: Permission[];
  /** False when the account is limited to the clients listed in `clients`. */
  all_clients?: boolean;
  clients?: { id: string; name: string }[];
}

export type StaffRole = "owner" | "approver" | "preparer";
export type Permission = "review.approve" | "export.create" | "delete" | "client.manage" | "configure" | "staff.manage";

export interface StaffMember {
  object: "staff";
  id: string;
  email: string;
  display_name: string;
  role: StaffRole;
  all_clients: boolean;
  clients: { id: string; name: string | null }[];
  state: "active" | "invited" | "invitation_expired" | "disabled";
  invite_expires_at: string | null;
  activated_at: string | null;
  last_sign_in_at: string | null;
  created_at: string;
  /** Only in the answer that created the link: pass it on to the person, it is not shown again. */
  invitation?: { token: string; path: string; url: string | null; expires_at: string };
}

export interface OnboardingStep {
  id: "invite_team" | "add_client" | "upload_batch" | "review" | "approve" | "export";
  title: string;
  done: boolean;
  detail: string;
  href: string;
  who: "owner" | "approver" | "any";
}

export interface Onboarding {
  object: "onboarding";
  steps: OnboardingStep[];
  done: boolean;
  team: { accounts: number; signed_in: number; client_limited: number };
}

export interface StaffSession {
  object: "staff_session";
  token: string;
  expires_at: string;
  staff: { id: string; email: string; display_name: string; tenant: string; role?: StaffRole };
}

export interface StaffInvitation {
  object: "staff_invitation";
  email: string;
  display_name: string;
  tenant: string;
  role?: StaffRole;
  role_label?: string;
  expires_at: string;
  password_min_length: number;
}

export interface ExportProfile {
  object: "export_profile";
  name: string;
  label: string;
  description: string;
  columns: ({ header: string; source?: string; value?: string } | string)[];
  required: string[];
  compatibility_note?: string;
  builtin: boolean;
  /** True only when the profile file records a checked import (verification). */
  verified_import: boolean;
  verification?: { date: string; system: string; note: string } | null;
}

export interface Client {
  object: "client";
  id: string;
  name: string;
  accounting_system: string | null;
  default_currency: string | null;
  batches: number;
  created_at: string;
  updated_at: string;
}
