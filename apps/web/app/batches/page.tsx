"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { BatchExport } from "@/components/BatchExport";
import { BatchScreen } from "@/components/BatchScreen";
import { GettingStarted } from "@/components/GettingStarted";
import { ErrorBox, Notice, PageHeader, Spinner } from "@/components/ui";
import { useAccess } from "@/lib/access";
import { api, errorText } from "@/lib/api";
import { timeAgo, useAsync } from "@/lib/hooks";

function BatchList({ preselect }: { preselect: string | null }) {
  const router = useRouter();
  const list = useAsync(() => api.batches(), []);
  const clients = useAsync(() => api.clients(), []);
  const [name, setName] = useState("");
  const [clientId, setClientId] = useState(preselect ?? "");
  const [picked, setPicked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Staff limited to some clients make batches for those clients only (no "No client" batch).
  // A firm with a single client gets it preselected too: a batch left under "No client" loses the
  // client's currency and its duplicate checks. With several clients nobody's choice is guessed.
  const limited = useAccess().identity?.all_clients === false;
  useEffect(() => {
    if (picked || clientId || !clients.data?.length) return;
    if (limited || clients.data.length === 1) setClientId([...clients.data].sort((a, b) => a.name.localeCompare(b.name))[0].id);
  }, [limited, picked, clientId, clients.data]);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const b = await api.createBatch(name.trim(), clientId || null);
      router.push(`/batches/?id=${b.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Batches" />
      <GettingStarted />
      <form className="card flex flex-wrap items-end gap-2 p-4" onSubmit={create}>
        <label className="w-64">
          <span className="label">Client</span>
          <select className="input" value={clientId} onChange={(e) => (setPicked(true), setClientId(e.target.value))} data-testid="batch-client">
            {!limited && <option value="">No client</option>}
            {[...(clients.data ?? [])]
              .sort((a, b) => a.name.localeCompare(b.name))
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
          </select>
        </label>
        <label className="min-w-64 flex-1">
          <span className="label">New batch</span>
          <input
            className="input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={clientId ? "The period, e.g. November 2026 bills" : "Client and period, e.g. Juniper Street Bakery, November bills"}
            maxLength={200}
            data-testid="batch-name"
          />
        </label>
        <button className="btn-primary" type="submit" disabled={!name.trim() || busy} data-testid="create-batch">
          Create batch
        </button>
      </form>
      {!clients.loading && !clients.data?.length && (
        <p className="text-sm text-slate-600">
          Tip: <Link className="underline" href="/clients/">add your clients</Link> first. A client&apos;s batches are checked together for invoices
          uploaded twice.
        </p>
      )}
      <ErrorBox>{error ?? list.error}</ErrorBox>
      {list.loading && !list.data ? (
        <Spinner label="Loading batches…" />
      ) : !list.data?.length ? (
        <Notice>No batches yet. Create one for a client&apos;s invoices, then add the files.</Notice>
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="batch-list">
          {list.data.map((b) => (
            <li key={b.id}>
              <Link href={`/batches/?id=${b.id}`} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 hover:bg-slate-50">
                <span className="font-medium text-slate-800">
                  {b.name}
                  {b.client && <span className="ml-2 text-sm font-normal text-slate-500">{b.client.name}</span>}
                </span>
                <span className="text-xs text-slate-500">
                  {b.files} file{b.files === 1 ? "" : "s"} · updated {timeAgo(b.updated_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** The batch's client, with a way to put a batch made without one under a client. */
function BatchClient({ id, onChange }: { id: string; onChange: () => void }) {
  const batch = useAsync(() => api.batch(id), [id]);
  const clients = useAsync(() => api.clients(), []);
  const [choice, setChoice] = useState("");
  const [error, setError] = useState<string | null>(null);
  const b = batch.data;
  useEffect(() => setChoice(b?.client_id ?? ""), [b?.client_id]);
  if (!b) return null;
  if (b.client) {
    return (
      <p className="-mt-4 mb-4 text-sm text-slate-600" data-testid="batch-client-name">
        Client: <Link className="underline" href={`/clients/?id=${b.client.id}`}>{b.client.name}</Link>
      </p>
    );
  }
  async function assign() {
    setError(null);
    try {
      batch.setData(await api.updateBatch(id, { client_id: choice || null }));
      // The client decides which other batches are searched for duplicates and what the
      // accounting export says: the queue and the export below must load again.
      onChange();
    } catch (e) {
      setError(errorText(e));
    }
  }
  return (
    <div className="-mt-4 mb-4 flex flex-wrap items-center gap-2 text-sm text-slate-600">
      <span>No client.</span>
      {!!clients.data?.length && (
        <>
          <select className="input w-56" value={choice} onChange={(e) => setChoice(e.target.value)} aria-label="Client for this batch" data-testid="assign-client">
            <option value="">Choose a client…</option>
            {clients.data.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <button className="btn-secondary" onClick={assign} disabled={!choice} data-testid="assign-client-save">
            Put under this client
          </button>
        </>
      )}
      <ErrorBox>{error}</ErrorBox>
    </div>
  );
}

function BatchDetail({ id, item }: { id: string; item: string | null }) {
  const router = useRouter();
  const batch = useAsync(() => api.batch(id), [id]);
  const [changes, setChanges] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  async function remove() {
    const files = batch.data?.counts.files ?? 0;
    const what = files ? ` and its ${files} file${files === 1 ? "" : "s"}, with every review and approval` : "";
    if (!window.confirm(`Delete the batch "${batch.data?.name ?? id}"${what}? This cannot be undone.`)) return;
    setDeleting(true);
    setError(null);
    try {
      await api.deleteBatch(id);
      router.push(batch.data?.client_id ? `/clients/?id=${batch.data.client_id}` : "/batches/");
    } catch (e) {
      setError(errorText(e));
      setDeleting(false);
    }
  }

  return (
    <div>
      <PageHeader title={batch.data?.name ?? "Batch"}>
        <Link className="btn-secondary" href="/batches/">
          All batches
        </Link>
        <button className="btn-secondary text-red-700" onClick={remove} disabled={deleting || !batch.data} data-testid="delete-batch">
          Delete batch
        </button>
      </PageHeader>
      <ErrorBox>{error}</ErrorBox>
      <BatchClient id={id} onChange={() => setChanges((n) => n + 1)} />
      <BatchScreen id={id} focusItem={item} refresh={changes}>
        {(b) => <BatchExport batch={b} />}
      </BatchScreen>
    </div>
  );
}

function Batches() {
  const params = useSearchParams();
  const id = params.get("id");
  return id ? <BatchDetail id={id} item={params.get("item")} /> : <BatchList preselect={params.get("client")} />;
}

export default function BatchesPage() {
  return (
    <Suspense>
      <Batches />
    </Suspense>
  );
}
