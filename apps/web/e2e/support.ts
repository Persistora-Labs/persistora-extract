import fs from "node:fs";
import path from "node:path";

import { expect, type APIRequestContext } from "@playwright/test";

// Set-up through the API, for tests about one screen: faster than clicking through the playground.

export const FIXTURES = path.resolve(__dirname, "../../../tests/fixtures");

// How long to wait for the server to read a file (seconds on an idle machine; longer when busy).
const WAIT_MS = Number(process.env.E2E_WAIT_MS ?? 180_000);

function filePart(file: string) {
  return { name: path.basename(file), mimeType: file.endsWith(".pdf") ? "application/pdf" : "application/octet-stream", buffer: fs.readFileSync(file) };
}

/** Upload a file, extract it with a template and wait until it succeeded. Returns the ids. */
export async function extract(request: APIRequestContext, file: string, template = "invoice") {
  const doc = await (await request.post("/v1/documents", { multipart: { file: filePart(file) } })).json();
  const res = await request.post("/v1/extractions", { data: { document_id: doc.id, template } });
  expect(res.ok()).toBeTruthy();
  const ext = await res.json();
  await expect
    .poll(async () => (await (await request.get(`/v1/extractions/${ext.id}`)).json()).status, { timeout: WAIT_MS })
    .toBe("succeeded");
  return { extractionId: ext.id as string, documentId: doc.id as string };
}

export async function createClient(request: APIRequestContext, name: string): Promise<string> {
  const res = await request.post("/v1/clients", { data: { name } });
  expect(res.ok()).toBeTruthy();
  return (await res.json()).id;
}

export async function createBatch(request: APIRequestContext, name: string, clientId: string | null = null): Promise<string> {
  const res = await request.post("/v1/batches", { data: { name, template: "invoice", client_id: clientId } });
  expect(res.ok()).toBeTruthy();
  return (await res.json()).id;
}

/** Add files to a batch and wait until none is processing. */
export async function addToBatch(request: APIRequestContext, batchId: string, files: string[]) {
  for (const file of files) {
    const res = await request.post(`/v1/batches/${batchId}/files`, { multipart: { file: filePart(file) } });
    expect(res.ok()).toBeTruthy();
  }
  await expect
    .poll(async () => (await (await request.get(`/v1/batches/${batchId}`)).json()).counts.processing, { timeout: WAIT_MS })
    .toBe(0);
}
