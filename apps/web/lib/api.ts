"use client";

import type { Batch, BatchExportSummary, BatchItem, BatchSummary, Client, DocumentInfo, DuplicateDecision, ExportProfile, ExportRecord, Extraction, ExtractionResult, Identity, JsonSchema, Onboarding, Page, PublicInfo, ReviewState, RuleResult, Sample, SavedSchema, ServerSettings, StaffInvitation, StaffMember, StaffRole, StaffSession, TemplateDetail, TemplateSummary } from "./types";

const BASE_KEY = "persistora.apiBase";
const KEY_KEY = "persistora.apiKey";

/** The API origin. Empty string = same origin (the API server also serves this UI). */
export function apiBase(): string {
  if (typeof window !== "undefined") {
    const stored = window.localStorage.getItem(BASE_KEY);
    if (stored) return stored.replace(/\/+$/, "");
  }
  return (process.env.NEXT_PUBLIC_API_BASE ?? "").replace(/\/+$/, "");
}

export function setApiBase(value: string) {
  if (value.trim()) window.localStorage.setItem(BASE_KEY, value.trim());
  else window.localStorage.removeItem(BASE_KEY);
}

/** API keys stay in this browser's localStorage and are only sent to the configured API origin. */
export function apiKey(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(KEY_KEY);
}

export function setApiKey(value: string) {
  if (value.trim()) window.localStorage.setItem(KEY_KEY, value.trim());
  else window.localStorage.removeItem(KEY_KEY);
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public requestId: string | null = null,
    public details: unknown = null,
  ) {
    super(message);
  }
}

function headers(extra?: Record<string, string>): Record<string, string> {
  const h: Record<string, string> = { ...(extra ?? {}) };
  const key = apiKey();
  if (key) h["Authorization"] = `Bearer ${key}`;
  return h;
}

async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`${apiBase()}${path}`, { ...init, headers: headers(init.headers as Record<string, string>) });
  } catch {
    throw new ApiError(0, "network_error", `Cannot reach the API at ${apiBase() || window.location.origin}.`);
  }
  if (!res.ok) {
    let code = "http_error";
    let message = `${res.status} ${res.statusText}`;
    let requestId = res.headers.get("x-request-id");
    let details: unknown = null;
    try {
      const body = await res.json();
      if (body?.error) {
        code = body.error.code ?? code;
        message = body.error.message ?? message;
        requestId = body.error.request_id ?? requestId;
        details = body.error.details ?? null;
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, code, message, requestId, details);
  }
  return res;
}

async function json<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await raw(path, init);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

function body(data: unknown, extra?: Record<string, string>): RequestInit {
  return { body: JSON.stringify(data), headers: { "Content-Type": "application/json", ...(extra ?? {}) } };
}

export interface CreateExtraction {
  document_id: string;
  template?: string;
  schema?: JsonSchema;
  schema_id?: string;
  rules?: Record<string, unknown>[];
  mode?: string;
  provider?: string;
  model?: string;
  ocr?: "auto" | "force" | "off";
}

/** Validation of corrected values, as PUT /corrections returns it. */
export interface CorrectionValidation {
  schema_valid: boolean;
  errors?: ExtractionResult["validation"]["errors"];
  rules: RuleResult[];
}

export const api = {
  settings: () => json<ServerSettings>("/v1/settings"),
  publicInfo: () => json<PublicInfo>("/v1/public-info"),
  me: () => json<Identity>("/v1/auth/me"),
  signIn: (email: string, password: string) =>
    json<StaffSession>("/v1/auth/sign-in", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) }),
  signOut: () => json<void>("/v1/auth/sign-out", { method: "POST" }),
  invitation: (token: string) =>
    json<StaffInvitation>("/v1/auth/invitation", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }) }),
  acceptInvite: (token: string, password: string) =>
    json<StaffSession>("/v1/auth/accept-invite", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token, password }) }),
  templates: () => json<{ data: TemplateSummary[] }>("/v1/templates").then((r) => r.data),
  template: (name: string) => json<TemplateDetail>(`/v1/templates/${seg(name)}`),
  samples: () => json<{ data: Sample[] }>("/v1/samples").then((r) => r.data),
  createSample: (name: string) => json<DocumentInfo>(`/v1/samples/${seg(name)}`, { method: "POST" }),

  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return json<DocumentInfo>("/v1/documents", { method: "POST", body: form });
  },
  deleteDocument: (id: string) => json<void>(`/v1/documents/${seg(id)}`, { method: "DELETE" }),
  pageImage: async (id: string, page: number): Promise<string> => {
    const res = await raw(`/v1/documents/${seg(id)}/pages/${seg(String(page))}/image`);
    return URL.createObjectURL(await res.blob());
  },

  createExtraction: (req: CreateExtraction, idempotencyKey?: string) =>
    json<Extraction>("/v1/extractions", {
      method: "POST",
      ...body(req, idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined),
    }),
  extraction: (id: string) => json<Extraction>(`/v1/extractions/${seg(id)}`),
  extractions: (params: { limit?: number; cursor?: string | null; status?: string; document_id?: string } = {}) => {
    const q = new URLSearchParams();
    if (params.limit) q.set("limit", String(params.limit));
    if (params.cursor) q.set("cursor", params.cursor);
    if (params.status) q.set("status", params.status);
    if (params.document_id) q.set("document_id", params.document_id);
    return json<Page<Extraction>>(`/v1/extractions?${q}`);
  },
  cancel: (id: string) => json<Extraction>(`/v1/extractions/${seg(id)}/cancel`, { method: "POST" }),
  deleteExtraction: (id: string) => json<void>(`/v1/extractions/${seg(id)}`, { method: "DELETE" }),
  result: (id: string) => json<ExtractionResult>(`/v1/extractions/${seg(id)}/result`),
  correct: (id: string, data: Record<string, unknown>) =>
    json<{ corrected_data: Record<string, unknown>; validation: CorrectionValidation }>(
      `/v1/extractions/${seg(id)}/corrections`,
      { method: "PUT", ...body({ data }) },
    ),
  download: (id: string, format: "json" | "csv", corrected = true) =>
    saveFile(`/v1/extractions/${seg(id)}/export?format=${format}&corrected=${corrected}`, `${id}${corrected ? "" : "-original"}.${format}`),

  review: (id: string) => json<ReviewState>(`/v1/extractions/${seg(id)}/review`),
  reviewCorrect: (id: string, changes: Record<string, unknown>, reviewer: string) =>
    json<ReviewState>(`/v1/extractions/${seg(id)}/review/corrections`, { method: "POST", ...body({ changes, reviewer: reviewer || null }) }),
  /**
   * Approve the values the reviewer saw. ``expectedVersion`` is the review's ``version`` when the
   * screen loaded it: the server refuses (409 review_changed) if anything was recorded since. A
   * server without review versions sends none, and then none is sent back.
   */
  reviewApprove: (id: string, reviewer: string, acknowledgeIssues: boolean, expectedVersion?: number | null) =>
    json<ReviewState>(`/v1/extractions/${seg(id)}/review/approve`, {
      method: "POST",
      ...body({
        reviewer,
        acknowledge_issues: acknowledgeIssues,
        ...(typeof expectedVersion === "number" ? { expected_version: expectedVersion } : {}),
      }),
    }),
  /** The approved values only (refused until the invoice is approved): CSV row or JSON. */
  downloadApproved: (id: string, format: "csv" | "json" = "csv") =>
    saveFile(`/v1/extractions/${seg(id)}/review/export?format=${format}`, `${id}-approved.${format}`),

  /** Batches, newest first; with a client id only that client's, with "none" those without a client. Every page. */
  batches: (clientId?: string) => listAll<BatchSummary>("/v1/batches", clientId ? { client_id: clientId } : {}),
  createBatch: (name: string, clientId?: string | null) =>
    json<BatchSummary>("/v1/batches", { method: "POST", ...body({ name, template: "invoice", client_id: clientId || null }) }),
  updateBatch: (id: string, patch: { name?: string; client_id?: string | null }) =>
    json<Batch>(`/v1/batches/${seg(id)}`, { method: "PATCH", ...body(patch) }),
  batch: (id: string) => json<Batch>(`/v1/batches/${seg(id)}`),
  /** Delete the batch with every file uploaded to it, their extractions and reviews. */
  deleteBatch: (id: string) => json<void>(`/v1/batches/${seg(id)}`, { method: "DELETE" }),
  /** Add one file; ``duplicate`` is true when the same content was already in the batch. */
  addBatchFile: async (id: string, file: File): Promise<{ item: BatchItem; duplicate: boolean }> => {
    const form = new FormData();
    form.append("file", file, file.name);
    const res = await raw(`/v1/batches/${seg(id)}/files`, { method: "POST", body: form });
    return { item: (await res.json()) as BatchItem, duplicate: res.headers.get("batch-duplicate") === "true" };
  },
  retryBatchItem: (id: string, itemId: string) => json<BatchItem>(`/v1/batches/${seg(id)}/items/${seg(itemId)}/retry`, { method: "POST" }),
  setBatchPosition: (id: string, itemId: string) =>
    json<{ last_item_id: string }>(`/v1/batches/${seg(id)}/position`, { method: "PUT", ...body({ item_id: itemId }) }),
  /** Without a profile (or "approved"): the default approved CSV; else an accounting profile. */
  batchExportSummary: (id: string, profile?: string) =>
    json<BatchExportSummary>(`/v1/batches/${seg(id)}/export/summary${profileQuery(profile)}`),
  downloadBatchCsv: (id: string, profile?: string) =>
    saveFile(`/v1/batches/${seg(id)}/export${profileQuery(profile)}`, `${id}-${profile && profile !== "approved" ? profile : "approved"}.csv`),
  /** Record an export of the batch (409 already_exported unless allowRepeat); download it with downloadExport. */
  createExport: (id: string, profile: string | undefined, allowRepeat: boolean, idempotencyKey: string) =>
    json<ExportRecord>(`/v1/batches/${seg(id)}/exports`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
      body: JSON.stringify({ profile: profile && profile !== "approved" ? profile : null, allow_repeat: allowRepeat }),
    }),
  exports: (batchId: string) => json<Page<ExportRecord>>(`/v1/exports?batch_id=${encodeURIComponent(batchId)}&limit=50`).then((r) => r.data),
  /** The exact file of a past export (a re-download: it does not make a new export). */
  downloadExport: (rec: ExportRecord) => saveFile(`/v1/exports/${seg(rec.id)}/download`, rec.filename),
  exportProfiles: () => json<{ data: ExportProfile[] }>("/v1/export-profiles").then((r) => r.data),

  /** The firm's team (owners only). */
  team: () => json<{ data: StaffMember[] }>("/v1/staff").then((r) => r.data),
  inviteStaff: (m: { email: string; display_name: string; role: StaffRole; client_ids?: string[] }) =>
    json<StaffMember>("/v1/staff", { method: "POST", ...body(m) }),
  updateStaff: (id: string, patch: { role?: StaffRole; all_clients?: boolean; client_ids?: string[]; disabled?: boolean }) =>
    json<StaffMember>(`/v1/staff/${seg(id)}`, { method: "PATCH", ...body(patch) }),
  /** A new invitation link (expired invitation, lost link or forgotten password). */
  newInvitation: (id: string) => json<StaffMember>(`/v1/staff/${seg(id)}/invitation`, { method: "POST", ...body({}) }),
  onboarding: () => json<Onboarding>("/v1/onboarding"),

  /** Every client of the firm (all pages, not only the first 100). */
  clients: () => listAll<Client>("/v1/clients"),
  client: (id: string) => json<Client>(`/v1/clients/${seg(id)}`),
  createClient: (c: { name: string; accounting_system?: string | null; default_currency?: string | null }) =>
    json<Client>("/v1/clients", { method: "POST", ...body(c) }),
  updateClient: (id: string, patch: { name?: string; accounting_system?: string | null; default_currency?: string | null }) =>
    json<Client>(`/v1/clients/${seg(id)}`, { method: "PATCH", ...body(patch) }),
  /** Delete a client without batches (409 client_has_batches otherwise). */
  deleteClient: (id: string) => json<void>(`/v1/clients/${seg(id)}`, { method: "DELETE" }),

  reviewDuplicate: (id: string, otherExtractionId: string, decision: DuplicateDecision, reason: string, reviewer: string) =>
    json<ReviewState>(`/v1/extractions/${seg(id)}/review/duplicates`, {
      method: "POST",
      ...body({ other_extraction_id: otherExtractionId, decision, reason, reviewer }),
    }),

  schemas: () => listAll<SavedSchema>("/v1/schemas"),
  createSchema: (name: string, schema: JsonSchema, rules: Record<string, unknown>[], description = "") =>
    json<SavedSchema>("/v1/schemas", { method: "POST", ...body({ name, description, schema, rules }) }),
  deleteSchema: (id: string) => json<void>(`/v1/schemas/${seg(id)}`, { method: "DELETE" }),
};

/**
 * One path segment from data or from the page address, encoded so it cannot reach another
 * resource ("../documents/doc_x" stays one segment). A whole "." or ".." would still be resolved
 * by the browser (even written as %2E), so its dots are encoded twice: the server then looks up
 * an id that does not exist and answers 404, instead of the request reaching a parent path.
 */
export function seg(value: string): string {
  const encoded = encodeURIComponent(value);
  return encoded === "." || encoded === ".." ? encoded.replace(/\./g, "%252E") : encoded;
}

/** Follow ``next_cursor`` until the last page: lists are never cut off at the first 100. */
async function listAll<T>(path: string, params: Record<string, string> = {}): Promise<T[]> {
  const out: T[] = [];
  let cursor: string | null = null;
  for (let pages = 0; pages < 10_000; pages++) {
    const q = new URLSearchParams({ ...params, limit: "100" });
    if (cursor) q.set("cursor", cursor);
    const page: Page<T> = await json<Page<T>>(`${path}?${q}`);
    out.push(...page.data);
    if (!page.has_more || !page.next_cursor) break;
    cursor = page.next_cursor;
  }
  return out;
}

function profileQuery(profile?: string): string {
  return profile && profile !== "approved" ? `?profile=${encodeURIComponent(profile)}` : "";
}

/** Fetch a file from the API (with the API key) and hand it to the browser as a download. */
async function saveFile(path: string, filename: string): Promise<void> {
  const res = await raw(path);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const TERMINAL = ["succeeded", "failed", "cancelled"];

/** Idempotency key for one user action (crypto.randomUUID needs a secure context, so fall back). */
export function newIdempotencyKey(): string {
  const c = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID();
  const bytes = new Uint8Array(16);
  c?.getRandomValues?.(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("") + Date.now().toString(36);
}

/** "name: String should have at most 200 characters", one per rejected value of a 422 invalid_request. */
export function fieldMessages(err: ApiError): string[] {
  const errors = (err.details as { errors?: unknown } | null)?.errors;
  if (!Array.isArray(errors)) return [];
  return errors
    .map((e: { loc?: unknown; message?: unknown; msg?: unknown }) => {
      const loc = Array.isArray(e?.loc) ? e.loc.map(String).filter((p, i) => !(i === 0 && ["body", "query", "path", "header"].includes(p))) : [];
      const message = String(e?.message ?? e?.msg ?? "")
        .replace(/^Value error, /, "")
        .trim();
      if (!message) return "";
      return loc.length ? `${loc.join(".")}: ${message}` : message;
    })
    .filter(Boolean);
}

/** The upload limit in words, from the 413's details when the server gives them. */
export function tooLargeText(err: ApiError, limitMb?: number | null): string {
  const limitBytes = (err.details as { limit_bytes?: unknown } | null)?.limit_bytes;
  const mb = typeof limitBytes === "number" ? Math.round((limitBytes / 1024 / 1024) * 10) / 10 : limitMb;
  return `The file is larger than this server accepts${mb ? ` (up to ${mb} MB per file)` : ""}. It was not uploaded.`;
}

export function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    const code = err.code && err.code !== "http_error" ? ` (${err.code})` : "";
    if (err.status === 413 || err.code === "file_too_large") return `${tooLargeText(err)}${code}`;
    const fields = fieldMessages(err);
    return `${err.message}${fields.length ? `: ${fields.join("; ")}` : ""}${code}`;
  }
  return err instanceof Error ? err.message : String(err);
}
