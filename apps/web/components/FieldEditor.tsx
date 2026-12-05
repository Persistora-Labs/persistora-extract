"use client";

import { FIELD_TYPES, newField, type FieldDef, type FieldType } from "@/lib/schemaBuilder";

export function FieldEditor({
  fields,
  onChange,
  compact = false,
  nested = false,
}: {
  fields: FieldDef[];
  onChange: (f: FieldDef[]) => void;
  compact?: boolean;
  nested?: boolean;
}) {
  const update = (id: string, patch: Partial<FieldDef>) => onChange(fields.map((f) => (f.id === id ? { ...f, ...patch } : f)));
  const types = nested ? FIELD_TYPES.filter((t) => t.value !== "table") : FIELD_TYPES;
  return (
    <div className="space-y-2">
      {fields.map((f, i) => (
        <div key={f.id} className={`rounded-lg border border-slate-200 ${nested ? "bg-slate-50" : "bg-white"} p-3`} data-testid="field-editor-row">
          <div className="grid gap-2 sm:grid-cols-[1fr_10rem_auto]">
            <input
              className="input font-mono"
              placeholder="field_name"
              aria-label="Field name"
              value={f.name}
              onChange={(e) => update(f.id, { name: e.target.value.trim().toLowerCase().replace(/[^a-z0-9_]/g, "_") })}
            />
            <select
              className="input"
              aria-label="Field type"
              value={f.type}
              onChange={(e) => update(f.id, { type: e.target.value as FieldType, columns: e.target.value === "table" && !f.columns.length ? [newField()] : f.columns })}
            >
              {types.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
            <div className="flex items-center gap-1">
              <button className="btn-secondary px-2" disabled={i === 0} onClick={() => onChange(swap(fields, i, i - 1))} aria-label="Move up">
                ↑
              </button>
              <button
                className="btn-secondary px-2"
                disabled={i === fields.length - 1}
                onClick={() => onChange(swap(fields, i, i + 1))}
                aria-label="Move down"
              >
                ↓
              </button>
              <button className="btn-danger px-2" onClick={() => onChange(fields.filter((x) => x.id !== f.id))} aria-label="Remove field">
                ✕
              </button>
            </div>
          </div>
          {!compact && (
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              <input
                className="input"
                placeholder="Description (helps AI modes)"
                aria-label="Description"
                value={f.description}
                onChange={(e) => update(f.id, { description: e.target.value })}
              />
              <input
                className="input"
                placeholder="Labels in documents, comma separated (e.g. Total Due, Amount)"
                aria-label="Aliases"
                value={f.aliases}
                onChange={(e) => update(f.id, { aliases: e.target.value })}
              />
              {f.type === "enum" && (
                <input
                  className="input sm:col-span-2"
                  placeholder="Allowed values, comma separated"
                  aria-label="Allowed values"
                  value={f.options}
                  onChange={(e) => update(f.id, { options: e.target.value })}
                />
              )}
              {!nested && (
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" checked={f.required} onChange={(e) => update(f.id, { required: e.target.checked })} />
                  Required
                </label>
              )}
            </div>
          )}
          {f.type === "table" && (
            <div className="mt-3 border-l-2 border-brand-100 pl-3">
              <div className="label">Columns</div>
              <FieldEditor fields={f.columns} onChange={(columns) => update(f.id, { columns })} compact={compact} nested />
            </div>
          )}
        </div>
      ))}
      <button className="btn-secondary" onClick={() => onChange([...fields, newField()])} data-testid="add-field">
        + Add {nested ? "column" : "field"}
      </button>
    </div>
  );
}

function swap<T>(arr: T[], a: number, b: number): T[] {
  const copy = [...arr];
  [copy[a], copy[b]] = [copy[b], copy[a]];
  return copy;
}
