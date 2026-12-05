"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";

import { FieldEditor } from "@/components/FieldEditor";
import { ErrorBox, Notice, PageHeader } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { timeAgo, useAsync } from "@/lib/hooks";
import { fromJsonSchema, newField, problems, toJsonSchema, type FieldDef } from "@/lib/schemaBuilder";

const RULE_EXAMPLE = `[
  {
    "id": "totals",
    "type": "sum",
    "terms": [{ "field": "subtotal" }, { "field": "tax", "optional": true }],
    "equals": "total_amount",
    "tolerance": 0.02
  }
]`;

function Builder() {
  const params = useSearchParams();
  const templates = useAsync(() => api.templates(), []);
  const saved = useAsync(() => api.schemas(), []);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [fields, setFields] = useState<FieldDef[]>([newField({ name: "document_number", required: true }), newField({ name: "total_amount", type: "number" })]);
  const [rulesText, setRulesText] = useState("[]");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function loadTemplate(tname: string) {
    if (!tname) return;
    try {
      const t = await api.template(tname);
      setFields(fromJsonSchema(t.schema));
      setRulesText(JSON.stringify(t.rules, null, 2));
      setName(`${t.name} (custom)`);
      setDescription(`Based on ${t.name}@${t.version}`);
    } catch (e) {
      setError(errorText(e));
    }
  }

  useEffect(() => {
    const from = params.get("from");
    if (from) loadTemplate(from);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const schema = useMemo(() => toJsonSchema(fields), [fields]);
  const rules = useMemo(() => {
    try {
      const r = JSON.parse(rulesText || "[]");
      return Array.isArray(r) ? { value: r as Record<string, unknown>[] } : { error: "Rules must be a JSON array." };
    } catch (e) {
      return { error: `Rules are not valid JSON: ${(e as Error).message}` };
    }
  }, [rulesText]);
  const issues = [...problems(fields), ...(rules.error ? [rules.error] : []), ...(name.trim() ? [] : ["Give the schema a name."])];

  async function save() {
    setSaving(true);
    setError(null);
    setOk(null);
    try {
      const s = await api.createSchema(name.trim(), schema, rules.value ?? [], description.trim());
      setOk(`Saved "${s.name}".`);
      saved.reload();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  function downloadSchema() {
    const blob = new Blob([JSON.stringify(schema, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${(name || "schema").replace(/[^a-z0-9_-]+/gi, "_")}.schema.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  return (
    <div>
      <PageHeader title="Schema builder">
        <select className="input w-auto" defaultValue="" onChange={(e) => loadTemplate(e.target.value)} aria-label="Start from template">
          <option value="">Start from a template…</option>
          {(templates.data ?? []).map((t) => (
            <option key={t.name} value={t.name}>
              {t.title}
            </option>
          ))}
        </select>
      </PageHeader>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="space-y-4">
          <section className="card grid gap-3 p-5 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="schema-name">
                Name
              </label>
              <input id="schema-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Supplier invoice" />
            </div>
            <div>
              <label className="label" htmlFor="schema-desc">
                Description
              </label>
              <input id="schema-desc" className="input" value={description} onChange={(e) => setDescription(e.target.value)} />
            </div>
          </section>

          <section className="card p-5">
            <h2 className="mb-1 font-semibold text-slate-800">Fields</h2>
            <p className="mb-3 text-sm text-slate-600">
              Labels (aliases) help the deterministic engine find values; descriptions help AI engines. Missing values are returned as empty,
              never guessed.
            </p>
            <FieldEditor fields={fields} onChange={setFields} />
          </section>

          <section className="card p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold text-slate-800">Validation rules (optional)</h2>
              <button className="text-sm text-brand-700 hover:underline" onClick={() => setRulesText(RULE_EXAMPLE)}>
                Insert example
              </button>
            </div>
            <p className="mt-1 mb-2 text-sm text-slate-600">
              Rule types: <code>sum</code>, <code>array_sum</code>, <code>array_product</code>, <code>date_order</code>. Failed rules flag
              fields for review; they never change values.
            </p>
            <textarea
              className="input h-40 font-mono text-xs"
              value={rulesText}
              onChange={(e) => setRulesText(e.target.value)}
              aria-label="Rules JSON"
              spellCheck={false}
            />
          </section>
        </div>

        <div className="space-y-4">
          <section className="card p-5">
            <h2 className="mb-2 font-semibold text-slate-800">JSON Schema</h2>
            <pre className="code max-h-96 text-xs" data-testid="schema-preview">
              {JSON.stringify(schema, null, 2)}
            </pre>
            {issues.length > 0 && (
              <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-red-700">
                {issues.slice(0, 6).map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              <button className="btn-primary" disabled={issues.length > 0 || saving} onClick={save} data-testid="save-schema">
                {saving ? "Saving…" : "Save schema"}
              </button>
              <button className="btn-secondary" onClick={downloadSchema}>
                Download JSON
              </button>
            </div>
            {ok && <p className="mt-2 text-sm text-emerald-700">{ok}</p>}
            <div className="mt-2">
              <ErrorBox>{error}</ErrorBox>
            </div>
          </section>

          <section className="card p-5">
            <h2 className="mb-2 font-semibold text-slate-800">Saved schemas</h2>
            {saved.error && <ErrorBox>{saved.error}</ErrorBox>}
            {(saved.data ?? []).length === 0 ? (
              <Notice>Nothing saved yet.</Notice>
            ) : (
              <ul className="divide-y divide-slate-100 text-sm" data-testid="saved-schemas">
                {saved.data!.map((s) => (
                  <li key={s.id} className="flex flex-wrap items-center gap-2 py-2">
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium text-slate-800">{s.name}</div>
                      <div className="text-xs text-slate-500">
                        {Object.keys(s.schema.properties ?? {}).length} fields · {timeAgo(s.created_at)}
                      </div>
                    </div>
                    <button
                      className="btn-secondary px-2 py-1"
                      onClick={() => {
                        setFields(fromJsonSchema(s.schema));
                        setRulesText(JSON.stringify(s.rules, null, 2));
                        setName(s.name);
                        setDescription(s.description ?? "");
                      }}
                    >
                      Edit copy
                    </button>
                    <Link className="btn-secondary px-2 py-1" href={`/playground/?schema_id=${s.id}`}>
                      Use
                    </Link>
                    <button
                      className="btn-danger px-2 py-1"
                      onClick={async () => {
                        if (!window.confirm(`Delete schema "${s.name}"?`)) return;
                        try {
                          await api.deleteSchema(s.id);
                          saved.reload();
                        } catch (e) {
                          setError(errorText(e));
                        }
                      }}
                    >
                      Delete
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

export default function SchemasPage() {
  return (
    <Suspense>
      <Builder />
    </Suspense>
  );
}
