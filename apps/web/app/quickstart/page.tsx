import { CodeBlock } from "@/components/CodeBlock";
import { PageHeader } from "@/components/ui";
import { LINKS, PUBLIC_SITE } from "@/lib/site";

const SECTIONS: { title: string; intro?: string; code: string }[] = [
  {
    title: "Run the server",
    intro: "Docker (web UI + API on one port), or Python 3.11–3.13.",
    code: `git clone https://github.com/Persistora-Labs/persistora-extract
cd persistora-extract
docker compose up -d                 # http://localhost:8000

# or, from a clone:
uv sync && uv run persistora-extract serve`,
  },
  {
    title: "Command line",
    intro: "Runs the same pipeline locally, no server needed.",
    code: `persistora-extract extract invoice.pdf --template invoice --format data
persistora-extract extract scan.jpg --schema my-schema.json --output result.json
persistora-extract extract invoice.pdf -t invoice --format csv -o invoice.csv
persistora-extract templates list`,
  },
  {
    title: "REST API with curl",
    code: `# 1. upload
DOC=$(curl -s -F file=@invoice.pdf http://localhost:8000/v1/documents | jq -r .id)

# 2. start an extraction (asynchronous)
JOB=$(curl -s -H 'Content-Type: application/json' \\
  -d "{\\"document_id\\": \\"$DOC\\", \\"template\\": \\"invoice\\"}" \\
  http://localhost:8000/v1/extractions | jq -r .id)

# 3. poll until status is "succeeded", then fetch the result or export it
curl -s http://localhost:8000/v1/extractions/$JOB | jq .status
curl -s http://localhost:8000/v1/extractions/$JOB/result | jq .data
curl -s "http://localhost:8000/v1/extractions/$JOB/export?format=csv" -o invoice.csv`,
  },
  {
    title: "Python SDK",
    code: `from persistora_extract_sdk import PersistoraClient

with PersistoraClient("http://localhost:8000", api_key=None) as client:
    result = client.extract_file("invoice.pdf", template="invoice")
    print(result["data"]["total_amount"])
    for field in result["fields"]:
        print(field["path"], field["value"], field["evidence"])`,
  },
  {
    title: "JavaScript (fetch)",
    code: `const base = "http://localhost:8000";
const form = new FormData();
form.append("file", fileInput.files[0]);
const doc = await (await fetch(\`\${base}/v1/documents\`, { method: "POST", body: form })).json();

let job = await (await fetch(\`\${base}/v1/extractions\`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ document_id: doc.id, template: "invoice" }),
})).json();

while (!["succeeded", "failed", "cancelled"].includes(job.status)) {
  await new Promise((r) => setTimeout(r, 1000));
  job = await (await fetch(\`\${base}/v1/extractions/\${job.id}\`)).json();
}
const result = await (await fetch(\`\${base}/v1/extractions/\${job.id}/result\`)).json();`,
  },
  {
    title: "Use your own JSON Schema",
    code: `{
  "type": "object",
  "properties": {
    "contract_number": { "type": "string", "x-persistora": { "aliases": ["agreement no", "contract #"] } },
    "start_date":      { "type": "string", "format": "date" },
    "monthly_fee":     { "type": "number", "description": "Recurring fee per month" }
  },
  "required": ["contract_number"]
}`,
  },
  {
    title: "AI engines (optional)",
    intro:
      "Deterministic extraction needs no model. For harder layouts, point the server at a local model, or allow a cloud provider with your own key. Cloud calls are blocked until PERSISTORA_LOCAL_ONLY=false.",
    code: `# local model via Ollama
PERSISTORA_OLLAMA_BASE_URL=http://localhost:11434
PERSISTORA_OLLAMA_MODEL=qwen3:4b

# your own cloud key (server-side only; never sent to the browser)
PERSISTORA_LOCAL_ONLY=false
PERSISTORA_OPENAI_API_KEY=...

curl -H 'Content-Type: application/json' -d '{"document_id": "...", "template": "invoice", "provider": "ollama"}' \\
  http://localhost:8000/v1/extractions`,
  },
];

export default function QuickstartPage() {
  return (
    <div>
      <PageHeader title="Quickstart" />
      {PUBLIC_SITE ? (
        <p className="-mt-3 mb-6 max-w-3xl text-sm text-slate-600">
          Everything below runs on your own machine. Once the server is running, the interactive API reference is at{" "}
          <code>http://localhost:8000/docs</code>; it is also in{" "}
          <a className="text-indigo-700 underline" href={LINKS.api}>
            docs/API.md
          </a>
          . Settings:{" "}
          <a className="text-indigo-700 underline" href={LINKS.configuration}>
            docs/CONFIGURATION.md
          </a>
          .
        </p>
      ) : (
        <p className="-mt-3 mb-6 max-w-3xl text-sm text-slate-600">
          Full API reference: <a className="text-brand-700 underline" href="/docs">/docs</a> (OpenAPI, interactive) and{" "}
          <a className="text-brand-700 underline" href="/redoc">/redoc</a>.
        </p>
      )}
      <div className="space-y-6">
        {SECTIONS.map((s) => (
          <section key={s.title}>
            <h2 className="mb-1 text-lg font-semibold text-slate-900">{s.title}</h2>
            {s.intro && <p className="mb-2 text-sm text-slate-600">{s.intro}</p>}
            <CodeBlock code={s.code} label={s.title} />
          </section>
        ))}
      </div>
    </div>
  );
}
