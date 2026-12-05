import type { JsonSchema } from "./types";

export type FieldType = "string" | "number" | "integer" | "date" | "boolean" | "enum" | "list" | "table";

export interface FieldDef {
  id: string;
  name: string;
  type: FieldType;
  description: string;
  required: boolean;
  aliases: string;
  options: string;
  columns: FieldDef[];
  /** Other x-persistora hints carried over from an imported template (strategy, pick, ...). */
  hints?: Record<string, unknown>;
}

export const FIELD_TYPES: { value: FieldType; label: string }[] = [
  { value: "string", label: "Text" },
  { value: "number", label: "Number" },
  { value: "integer", label: "Integer" },
  { value: "date", label: "Date" },
  { value: "boolean", label: "Yes / no" },
  { value: "enum", label: "One of…" },
  { value: "list", label: "List of text" },
  { value: "table", label: "Table (rows)" },
];

export const NAME_RX = /^[a-z][a-z0-9_]{0,63}$/;

let counter = 0;
export function newField(partial: Partial<FieldDef> = {}): FieldDef {
  counter += 1;
  return {
    id: `f${Date.now().toString(36)}${counter}`,
    name: "",
    type: "string",
    description: "",
    required: false,
    aliases: "",
    options: "",
    columns: [],
    ...partial,
  };
}

function leaf(f: FieldDef): JsonSchema {
  let s: JsonSchema;
  switch (f.type) {
    case "date":
      s = { type: "string", format: "date" };
      break;
    case "enum":
      s = {
        type: "string",
        enum: f.options
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean),
      };
      break;
    case "list":
      s = { type: "array", items: { type: "string" } };
      break;
    case "table":
      s = { type: "array", items: toJsonSchema(f.columns, false) };
      break;
    default:
      s = { type: f.type };
  }
  if (f.description.trim()) s.description = f.description.trim();
  const aliases = f.aliases
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
  const hints = { ...(f.hints ?? {}) };
  if (aliases.length) hints.aliases = aliases;
  else delete hints.aliases;
  if (Object.keys(hints).length) s["x-persistora"] = hints;
  return s;
}

export function toJsonSchema(fields: FieldDef[], top = true): JsonSchema {
  const properties: Record<string, JsonSchema> = {};
  const required: string[] = [];
  for (const f of fields) {
    if (!NAME_RX.test(f.name)) continue;
    properties[f.name] = leaf(f);
    if (f.required) required.push(f.name);
  }
  const s: JsonSchema = { type: "object", properties };
  if (top) s.$schema = "https://json-schema.org/draft/2020-12/schema";
  if (required.length) s.required = required;
  return s;
}

function typeOf(s: JsonSchema): string {
  const t = s.type;
  if (Array.isArray(t)) return t.find((x) => x !== "null") ?? "string";
  return t ?? (s.properties ? "object" : "string");
}

export function fromJsonSchema(schema: JsonSchema): FieldDef[] {
  const req = new Set(schema.required ?? []);
  return Object.entries(schema.properties ?? {}).map(([name, s]) => {
    const t = typeOf(s);
    const hints = { ...((s["x-persistora"] as Record<string, unknown>) ?? {}) };
    const aliases = Array.isArray(hints.aliases) ? (hints.aliases as string[]).join(", ") : "";
    delete hints.aliases;
    let type: FieldType = "string";
    let columns: FieldDef[] = [];
    let options = "";
    if (t === "array") {
      if (s.items && typeOf(s.items) === "object") {
        type = "table";
        columns = fromJsonSchema(s.items);
      } else type = "list";
    } else if (s.enum) {
      type = "enum";
      options = s.enum.map(String).join(", ");
    } else if (t === "string" && s.format === "date") type = "date";
    else if (["number", "integer", "boolean"].includes(t)) type = t as FieldType;
    return newField({
      name,
      type,
      description: (s.description as string) ?? "",
      required: req.has(name),
      aliases,
      options,
      columns,
      hints: Object.keys(hints).length ? hints : undefined,
    });
  });
}

export function problems(fields: FieldDef[]): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  if (!fields.length) out.push("Add at least one field.");
  for (const f of fields) {
    if (!NAME_RX.test(f.name)) out.push(`"${f.name || "(empty)"}": use lowercase letters, digits and underscores, starting with a letter.`);
    if (seen.has(f.name)) out.push(`Duplicate field name "${f.name}".`);
    seen.add(f.name);
    if (f.type === "enum" && !f.options.trim()) out.push(`"${f.name}": list the allowed values.`);
    if (f.type === "table") {
      if (!f.columns.length) out.push(`"${f.name}": add at least one column.`);
      out.push(...problems(f.columns).filter((p) => !p.startsWith("Add at least")).map((p) => `${f.name} → ${p}`));
    }
  }
  return out;
}
