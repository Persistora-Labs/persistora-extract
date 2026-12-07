import type { Metadata } from "next";

import { CodeBlock } from "@/components/CodeBlock";
import { PageHeader } from "@/components/ui";
import { LINKS, PUBLIC_SITE, RELEASE, SOCIAL_IMAGE, siteUrl } from "@/lib/site";

const DESCRIPTION =
  "Run Persistora Extract on your own machine with Docker or from source, then use the CLI, REST API, Python SDK or your own JSON Schema.";

export const metadata: Metadata = PUBLIC_SITE
  ? {
      title: "Quickstart · Persistora Extract",
      description: DESCRIPTION,
      alternates: { canonical: siteUrl("/quickstart/") },
      openGraph: {
        type: "website",
        siteName: "Persistora Extract",
        title: "Persistora Extract quickstart",
        description: DESCRIPTION,
        url: siteUrl("/quickstart/"),
        images: [SOCIAL_IMAGE],
      },
    }
  : { title: "Quickstart · Persistora Extract" };

const SECTIONS: { id: string; title: string; lang: string; intro?: string; code: string }[] = [
  {
    id: "server",
    lang: "Terminal",
    title: "Run the server",
    intro: `Docker builds one image with the web UI and the API on one port. From source you need Python 3.11–3.13 and uv; the second command serves the API only (build the web UI as in the README to add it). Both are pinned to ${RELEASE}.`,
    code: `git clone --branch ${RELEASE} https://github.com/Persistora-Labs/persistora-extract
cd persistora-extract
docker compose up -d                 # http://localhost:8000

# or, from the same clone:
uv sync && uv run persistora-extract serve`,
  },
  {
    id: "cli",
    lang: "Terminal",
    title: "Command line",
    intro: "Runs the same pipeline locally, no server needed. In a source clone, put uv run in front.",
    code: `persistora-extract extract invoice.pdf --template invoice --format data
persistora-extract extract scan.jpg --schema my-schema.json --output result.json
persistora-extract extract invoice.pdf -t invoice --format csv -o invoice.csv
persistora-extract templates list`,
  },
  {
    id: "api",
    lang: "Terminal",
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
    id: "sdk",
    lang: "Python",
    title: "Python SDK",
    code: `from persistora_extract_sdk import PersistoraClient

with PersistoraClient("http://localhost:8000", api_key=None) as client:
    result = client.extract_file("invoice.pdf", template="invoice")
    print(result["data"]["total_amount"])
    for field in result["fields"]:
        print(field["path"], field["value"], field["evidence"])`,
  },
  {
    id: "js",
    lang: "JavaScript",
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
    id: "schema",
    lang: "JSON Schema",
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
    id: "ai",
    lang: ".env and terminal",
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
  if (!PUBLIC_SITE) {
    return (
      <div>
        <PageHeader title="Quickstart" />
        <p className="-mt-3 mb-6 max-w-3xl text-sm text-slate-600">
          Full API reference: <a className="text-brand-700 underline" href="/docs">/docs</a> (OpenAPI, interactive) and{" "}
          <a className="text-brand-700 underline" href="/redoc">/redoc</a>.
        </p>
        <div className="space-y-6">
          {SECTIONS.map((s) => (
            <section key={s.id}>
              <h2 className="mb-1 text-lg font-semibold text-slate-900">{s.title}</h2>
              {s.intro && <p className="mb-2 text-sm text-slate-600">{s.intro}</p>}
              <CodeBlock code={s.code} label={s.title} caption={s.lang} />
            </section>
          ))}
        </div>
      </div>
    );
  }
  return (
    <div className="site-container py-12 sm:py-16">
      <header className="max-w-3xl">
        <p className="site-eyebrow">Quickstart · {RELEASE}</p>
        <h1 className="mt-1 text-4xl font-semibold tracking-tight text-slate-950">Quickstart</h1>
        <p className="mt-4 text-lg leading-relaxed text-slate-600">
          Everything below runs on your own machine; nothing is sent to this website. Once the server is running, the interactive
          API reference is at <code className="rounded bg-slate-100 px-1 text-base text-slate-800">http://localhost:8000/docs</code>.
        </p>
      </header>
      <div className="mt-10 grid grid-cols-1 gap-10 lg:grid-cols-[12rem_minmax(0,1fr)]">
        <nav aria-label="On this page" className="hidden lg:block">
          <ul className="sticky top-32 space-y-1 border-l border-slate-200 text-sm">
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <a href={`#${s.id}`} className="site-focus -ml-px block border-l border-transparent py-1 pl-4 text-slate-600 hover:border-slate-400 hover:text-slate-950">
                  {s.title}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="min-w-0 space-y-12">
          {SECTIONS.map((s, i) => (
            <section key={s.id} id={s.id} className="scroll-mt-32" aria-labelledby={`${s.id}-title`}>
              <h2 id={`${s.id}-title`} className="flex items-baseline gap-3 text-xl font-semibold tracking-tight text-slate-950">
                <span className="text-sm font-semibold text-indigo-700 tabular-nums" aria-hidden>
                  {String(i + 1).padStart(2, "0")}
                </span>
                {s.title}
              </h2>
              {s.intro && <p className="mt-2 max-w-3xl leading-relaxed text-slate-600">{s.intro}</p>}
              <CodeBlock code={s.code} label={s.title} caption={s.lang} className="mt-3" />
            </section>
          ))}
          <p className="border-t border-slate-200 pt-6 text-sm text-slate-600">
            More: the{" "}
            <a className="site-focus rounded-sm text-indigo-700 underline underline-offset-2" href={LINKS.api}>
              REST API reference
            </a>
            ,{" "}
            <a className="site-focus rounded-sm text-indigo-700 underline underline-offset-2" href={LINKS.configuration}>
              configuration
            </a>{" "}
            and the{" "}
            <a className="site-focus rounded-sm text-indigo-700 underline underline-offset-2" href={LINKS.releaseNotes}>
              {RELEASE} release notes
            </a>
            .
          </p>
        </div>
      </div>
    </div>
  );
}
