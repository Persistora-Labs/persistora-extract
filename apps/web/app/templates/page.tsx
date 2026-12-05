"use client";

import Link from "next/link";
import { useState } from "react";

import { ErrorBox, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { humanize, useAsync } from "@/lib/hooks";
import type { JsonSchema, TemplateDetail } from "@/lib/types";

function typeLabel(s: JsonSchema): string {
  const t = Array.isArray(s.type) ? s.type.find((x) => x !== "null") : s.type;
  if (t === "array") return s.items?.properties ? `table (${Object.keys(s.items.properties).length} columns)` : "list";
  if (s.enum) return "one of";
  if (s.format === "date") return "date";
  return t ?? "string";
}

export default function TemplatesPage() {
  const list = useAsync(() => api.templates(), []);
  const [open, setOpen] = useState<string | null>(null);
  const [details, setDetails] = useState<Record<string, TemplateDetail>>({});

  async function toggle(name: string) {
    setOpen(open === name ? null : name);
    if (!details[name]) {
      const d = await api.template(name);
      setDetails((m) => ({ ...m, [name]: d }));
    }
  }

  return (
    <div>
      <PageHeader title="Templates" />
      <p className="-mt-3 mb-6 max-w-3xl text-sm text-slate-600">
        Versioned extraction templates: a JSON Schema with label hints for the deterministic engine, plus cross-field validation rules. P0
        templates are the most tested; P1 templates cover common layouts and are tested on synthetic samples.
      </p>
      {list.loading && <Spinner label="Loading templates" />}
      <ErrorBox>{list.error}</ErrorBox>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" data-testid="template-list">
        {(list.data ?? []).map((t) => (
          <div key={t.name} className="card flex flex-col p-5" data-testid={`template-${t.name}`}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="font-semibold text-slate-900">{t.title}</h2>
                <div className="font-mono text-xs text-slate-500">
                  {t.name}@{t.version}
                </div>
              </div>
              {t.priority && (
                <span className={`pill ${t.priority === "P0" ? "bg-brand-50 text-brand-700" : "bg-slate-100 text-slate-600"}`}>{t.priority}</span>
              )}
            </div>
            <p className="mt-2 flex-1 text-sm text-slate-600">{t.description}</p>
            <div className="mt-3 text-xs text-slate-500">
              {t.fields.length} fields · {t.rules.length} validation rules
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <Link className="btn-primary" href={`/playground/?template=${t.name}`}>
                Use in playground
              </Link>
              <Link className="btn-secondary" href={`/schemas/?from=${t.name}`}>
                Customize
              </Link>
              <button className="btn-secondary" onClick={() => toggle(t.name)} aria-expanded={open === t.name}>
                {open === t.name ? "Hide" : "Fields"}
              </button>
            </div>
            {open === t.name && details[t.name] && (
              <div className="mt-4 border-t border-slate-200 pt-3 text-sm">
                <table className="w-full">
                  <tbody>
                    {Object.entries(details[t.name].schema.properties ?? {}).map(([name, s]) => (
                      <tr key={name} className="align-top">
                        <td className="py-1 pr-2 font-mono text-xs text-slate-800">{name}</td>
                        <td className="py-1 pr-2 text-xs text-slate-500">{typeLabel(s)}</td>
                        <td className="py-1 text-xs text-slate-600">{s.description ?? humanize(name)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {details[t.name].rules.length > 0 && (
                  <>
                    <div className="label mt-3">Rules</div>
                    <ul className="list-disc pl-5 text-xs text-slate-600">
                      {details[t.name].rules.map((r) => (
                        <li key={String(r.id)}>{String(r.description ?? r.id)}</li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
