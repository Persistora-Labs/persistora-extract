// Upload a document and extract it with plain fetch (Node.js 20+ or a modern browser).
//   node examples/javascript/extract.mjs path/to/invoice.pdf [template]
// Environment: PERSISTORA_URL (default http://localhost:8000), PERSISTORA_API_KEY if auth is on.
import { readFile } from "node:fs/promises";
import { basename } from "node:path";

const [file, template = "invoice"] = process.argv.slice(2);
if (!file) {
  console.error("usage: node extract.mjs FILE [TEMPLATE]");
  process.exit(2);
}
const BASE = process.env.PERSISTORA_URL ?? "http://localhost:8000";
const headers = process.env.PERSISTORA_API_KEY ? { Authorization: `Bearer ${process.env.PERSISTORA_API_KEY}` } : {};

async function call(path, init = {}) {
  const res = await fetch(BASE + path, { ...init, headers: { ...headers, ...(init.headers ?? {}) } });
  const body = await res.json();
  if (!res.ok) throw new Error(`${body.error.code}: ${body.error.message} (request ${body.error.request_id})`);
  return body;
}

// 1. Upload (multipart).
const form = new FormData();
form.append("file", new Blob([await readFile(file)]), basename(file));
const doc = await call("/v1/documents", { method: "POST", body: form });

// 2. Queue the extraction.
const job = await call("/v1/extractions", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ document_id: doc.id, template }),
});

// 3. Poll until done.
let ext = job;
while (ext.status === "queued" || ext.status === "running") {
  await new Promise((r) => setTimeout(r, 1000));
  ext = await call(`/v1/extractions/${job.id}`);
}
if (ext.status !== "succeeded") throw new Error(`extraction ${ext.status}: ${ext.error?.code} ${ext.error?.message}`);

// 4. Use the result: values plus where each one came from.
const result = await call(`/v1/extractions/${job.id}/result`);
console.log(JSON.stringify(result.data, null, 2));
for (const f of result.fields.filter((f) => f.status === "extracted")) {
  console.log(`${f.path}: page ${f.evidence?.page ?? "-"}, "${f.evidence?.text ?? ""}" (${f.quality.level})`);
}
