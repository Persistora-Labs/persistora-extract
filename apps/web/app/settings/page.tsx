"use client";

import { useEffect, useState } from "react";

import { ErrorBox, Notice, PageHeader } from "@/components/ui";
import { refreshAccess } from "@/lib/access";
import { api, apiBase, apiKey, errorText, setApiBase, setApiKey } from "@/lib/api";
import type { ServerSettings } from "@/lib/types";

const ENV_HINTS: Record<string, string> = {
  ollama: "PERSISTORA_OLLAMA_BASE_URL, PERSISTORA_OLLAMA_MODEL",
  openai_compatible: "PERSISTORA_OPENAI_COMPATIBLE_BASE_URL, PERSISTORA_OPENAI_COMPATIBLE_MODEL",
  openai: "PERSISTORA_OPENAI_API_KEY, PERSISTORA_OPENAI_MODEL",
  anthropic: "PERSISTORA_ANTHROPIC_API_KEY, PERSISTORA_ANTHROPIC_MODEL",
  gemini: "PERSISTORA_GEMINI_API_KEY, PERSISTORA_GEMINI_MODEL",
};

export default function SettingsPage() {
  const [base, setBase] = useState("");
  const [key, setKey] = useState("");
  const [settings, setSettings] = useState<ServerSettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function test() {
    setError(null);
    try {
      setSettings(await api.settings());
    } catch (e) {
      setSettings(null);
      setError(errorText(e));
    }
  }

  useEffect(() => {
    setBase(window.localStorage.getItem("persistora.apiBase") ?? "");
    setKey(apiKey() ?? "");
    test();
  }, []);

  function save() {
    setApiBase(base);
    setApiKey(key);
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
    test();
    void refreshAccess();
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Settings" />

      <section className="card space-y-3 p-5">
        <h2 className="font-semibold text-slate-800">Connection (this browser)</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor="api-base">
              API base URL
            </label>
            <input
              id="api-base"
              className="input"
              placeholder="Same origin (default)"
              value={base}
              onChange={(e) => setBase(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="api-key">
              Workspace access key (API key)
            </label>
            <input
              id="api-key"
              type="password"
              autoComplete="off"
              className="input"
              placeholder="The key your Persistora contact sent you; not needed on a local install"
              value={key}
              onChange={(e) => setKey(e.target.value)}
            />
          </div>
        </div>
        <p className="text-xs text-slate-500">
          Stored in this browser&apos;s local storage and sent only to {apiBase() || "this server"}. AI provider keys are configured on the server
          and never reach the browser.
        </p>
        <div className="flex gap-2">
          <button className="btn-primary" onClick={save}>
            Save and test
          </button>
          {saved && <span className="self-center text-sm text-emerald-700">Saved.</span>}
        </div>
        <ErrorBox>{error}</ErrorBox>
      </section>

      {settings && (
        <>
          <section className="card p-5" data-testid="server-settings">
            <h2 className="mb-3 font-semibold text-slate-800">Server</h2>
            <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[12rem_1fr]">
              <dt className="text-slate-500">Version</dt>
              <dd>{settings.version}</dd>
              <dt className="text-slate-500">Privacy mode</dt>
              <dd>
                {settings.local_only ? (
                  <span className="pill bg-emerald-50 text-emerald-700" data-testid="local-only">
                    Local-only: cloud AI calls are blocked
                  </span>
                ) : (
                  <span className="pill bg-amber-50 text-amber-800">Cloud AI providers allowed when configured</span>
                )}
              </dd>
              <dt className="text-slate-500">Authentication</dt>
              <dd>{settings.auth_enabled ? "API keys required" : "Disabled (single-user / trusted network)"}</dd>
              <dt className="text-slate-500">OCR engine</dt>
              <dd>{settings.ocr_engine}</dd>
              <dt className="text-slate-500">Job isolation</dt>
              <dd>{settings.isolation === "process" ? "Separate process per job" : "In-process threads"}</dd>
              <dt className="text-slate-500">Retention</dt>
              <dd>{settings.retention_hours > 0 ? `Documents deleted after ${settings.retention_hours} h` : "Kept until deleted"}</dd>
              <dt className="text-slate-500">Limits</dt>
              <dd>
                {settings.limits.max_upload_mb} MB upload · {settings.limits.max_pages} pages · {settings.limits.job_timeout_seconds} s per job ·{" "}
                {settings.limits.rate_limit_per_minute} requests/min
              </dd>
            </dl>
          </section>

          <section className="card overflow-x-auto p-5">
            <h2 className="mb-3 font-semibold text-slate-800">AI providers</h2>
            <table className="w-full text-sm" data-testid="providers">
              <thead className="text-left text-xs text-slate-500 uppercase">
                <tr>
                  <th className="py-1 pr-3">Provider</th>
                  <th className="py-1 pr-3">Runs</th>
                  <th className="py-1 pr-3">Status</th>
                  <th className="py-1 pr-3">Model</th>
                  <th className="py-1">Configure with</th>
                </tr>
              </thead>
              <tbody>
                {settings.providers.map((p) => (
                  <tr key={p.name} className="border-t border-slate-100">
                    <td className="py-2 pr-3 font-medium">{p.name}</td>
                    <td className="py-2 pr-3">{p.kind === "local" ? "on your infrastructure" : "provider cloud"}</td>
                    <td className="py-2 pr-3">
                      {p.available ? (
                        <span className="pill bg-emerald-50 text-emerald-700">available</span>
                      ) : p.configured ? (
                        <span className="pill bg-amber-50 text-amber-800">{p.blocked_reason === "local_only_mode" ? "blocked by local-only mode" : "blocked"}</span>
                      ) : (
                        <span className="pill bg-slate-100 text-slate-600">not configured</span>
                      )}
                    </td>
                    <td className="py-2 pr-3 font-mono text-xs">{p.model ?? "—"}</td>
                    <td className="py-2 font-mono text-xs text-slate-500">{ENV_HINTS[p.name]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-3">
              <Notice>
                Ollama shows as available when a base URL is set; whether the server is actually running is checked when a job starts.
              </Notice>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
