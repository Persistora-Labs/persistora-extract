"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { ErrorBox, Notice, PageHeader, Spinner } from "@/components/ui";
import { can, useAccess } from "@/lib/access";
import { api, errorText } from "@/lib/api";
import { timeAgo, useAsync } from "@/lib/hooks";
import type { Client } from "@/lib/types";

/** The fields of a client a bookkeeper fills in, shared by the create and edit forms. */
function ClientFields({
  name,
  system,
  currency,
  onName,
  onSystem,
  onCurrency,
}: {
  name: string;
  system: string;
  currency: string;
  onName: (v: string) => void;
  onSystem: (v: string) => void;
  onCurrency: (v: string) => void;
}) {
  return (
    <>
      <label className="min-w-56 flex-1">
        <span className="label">Client name</span>
        <input className="input" value={name} onChange={(e) => onName(e.target.value)} maxLength={200} placeholder="e.g. Juniper Street Bakery" data-testid="client-name" />
      </label>
      <label className="w-56">
        <span className="label">Accounting system (optional)</span>
        <input
          className="input"
          value={system}
          onChange={(e) => onSystem(e.target.value)}
          maxLength={100}
          placeholder="e.g. QuickBooks Online, Xero"
          data-testid="client-system"
        />
      </label>
      <label className="w-40">
        <span className="label">Default currency (optional)</span>
        <input
          className="input uppercase"
          value={currency}
          onChange={(e) => onCurrency(e.target.value.toUpperCase())}
          maxLength={3}
          placeholder="e.g. USD"
          data-testid="client-currency"
        />
      </label>
    </>
  );
}

function ClientList() {
  const router = useRouter();
  const { identity } = useAccess();
  // New clients: owners and approvers with every client (the server enforces it).
  const mayCreate = can(identity, "client.manage") && identity?.all_clients !== false;
  const limited = identity?.all_clients === false;
  const list = useAsync(() => api.clients(), []);
  const [name, setName] = useState("");
  const [system, setSystem] = useState("");
  const [currency, setCurrency] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const c = await api.createClient({ name: name.trim(), accounting_system: system.trim() || null, default_currency: currency.trim() || null });
      router.push(`/clients/?id=${c.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  const clients = [...(list.data ?? [])].sort((a, b) => a.name.localeCompare(b.name));
  return (
    <div className="space-y-4">
      <PageHeader title="Clients" />
      <p className="text-sm text-slate-600">
        One workspace per client of the firm: its monthly batches, and the invoices compared for duplicates.{" "}
        {limited
          ? "Your access is limited to the clients below; ask your firm's owner for another client."
          : "Staff can be limited to some clients from the Team page; API keys see every client."}
      </p>
      {mayCreate && (
        <form className="card flex flex-wrap items-end gap-2 p-4" onSubmit={create} data-testid="client-form">
          <ClientFields name={name} system={system} currency={currency} onName={setName} onSystem={setSystem} onCurrency={setCurrency} />
          <button className="btn-primary" type="submit" disabled={!name.trim() || busy} data-testid="create-client">
            Add client
          </button>
        </form>
      )}
      <ErrorBox>{error ?? list.error}</ErrorBox>
      {list.loading && !list.data ? (
        <Spinner label="Loading clients…" />
      ) : !clients.length ? (
        <Notice>
          {mayCreate
            ? "No clients yet. Add the first client above, then create a batch for its invoices."
            : "No clients yet. Your firm's owner adds clients and gives you access to them."}
        </Notice>
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="client-list">
          {clients.map((c) => (
            <li key={c.id}>
              <Link href={`/clients/?id=${c.id}`} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 hover:bg-slate-50" data-testid="client-row">
                <span className="font-medium text-slate-800">{c.name}</span>
                <span className="text-xs text-slate-500">
                  {c.batches} batch{c.batches === 1 ? "" : "es"}
                  {c.accounting_system ? ` · ${c.accounting_system}` : ""}
                  {c.default_currency ? ` · ${c.default_currency}` : ""}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ClientDetail({ id }: { id: string }) {
  const router = useRouter();
  const client = useAsync(() => api.client(id), [id]);
  const mayManage = can(useAccess().identity, "client.manage");
  const batches = useAsync(() => api.batches(id), [id]);
  const [edit, setEdit] = useState<{ name: string; system: string; currency: string } | null>(null);
  const [batchName, setBatchName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const c = client.data;

  useEffect(() => {
    if (c && !edit) setEdit({ name: c.name, system: c.accounting_system ?? "", currency: c.default_currency ?? "" });
  }, [c, edit]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!edit) return;
    setBusy(true);
    setError(null);
    try {
      const updated: Client = await api.updateClient(id, {
        name: edit.name.trim(),
        accounting_system: edit.system.trim() || null,
        default_currency: edit.currency.trim() || null,
      });
      client.setData(updated);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function createBatch(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const b = await api.createBatch(batchName.trim(), id);
      router.push(`/batches/?id=${b.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  async function remove() {
    if (!window.confirm(`Delete the client "${c?.name ?? id}"? This cannot be undone.`)) return;
    setBusy(true);
    setError(null);
    try {
      await api.deleteClient(id);
      router.push("/clients/");
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  if (!c) return client.error ? <ErrorBox>{client.error}</ErrorBox> : <Spinner label="Loading client…" />;
  const hasBatches = (batches.data?.length ?? c.batches) > 0;
  const changed = edit && (edit.name.trim() !== c.name || edit.system.trim() !== (c.accounting_system ?? "") || edit.currency.trim() !== (c.default_currency ?? ""));
  return (
    <div className="space-y-4" data-testid="client-detail">
      <PageHeader title={c.name}>
        <Link className="btn-secondary" href="/clients/">
          All clients
        </Link>
        {mayManage && (
          <button
            className="btn-secondary text-red-700"
            onClick={remove}
            disabled={busy || hasBatches}
            title={hasBatches ? "Delete or move this client's batches first" : undefined}
            data-testid="delete-client"
          >
            Delete client
          </button>
        )}
      </PageHeader>

      <form className="card p-4" onSubmit={createBatch}>
        <h2 className="mb-2 text-sm font-semibold text-slate-700">New batch for {c.name}</h2>
        <div className="flex flex-wrap items-end gap-2">
          <label className="min-w-64 flex-1">
            <span className="label">Batch name</span>
            <input
              className="input"
              value={batchName}
              onChange={(e) => setBatchName(e.target.value)}
              placeholder="The period, e.g. November 2026 bills"
              maxLength={200}
              data-testid="client-batch-name"
            />
          </label>
          <button className="btn-primary" type="submit" disabled={!batchName.trim() || busy} data-testid="create-client-batch">
            Create batch
          </button>
        </div>
      </form>

      <ErrorBox>{error ?? batches.error}</ErrorBox>
      <div className="card overflow-hidden">
        <div className="border-b border-slate-200 px-4 py-2">
          <h2 className="text-sm font-semibold text-slate-700">Batches</h2>
        </div>
        {batches.loading && !batches.data ? (
          <div className="p-4">
            <Spinner label="Loading batches…" />
          </div>
        ) : !batches.data?.length ? (
          <p className="p-4 text-sm text-slate-600">No batches for this client yet.</p>
        ) : (
          <ul className="divide-y divide-slate-100" data-testid="client-batches">
            {batches.data.map((b) => (
              <li key={b.id}>
                <Link href={`/batches/?id=${b.id}`} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 hover:bg-slate-50">
                  <span className="font-medium text-slate-800">{b.name}</span>
                  <span className="text-xs text-slate-500">
                    {b.files} file{b.files === 1 ? "" : "s"} · updated {timeAgo(b.updated_at)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>

      {edit && mayManage && (
        <form className="card p-4" onSubmit={save} data-testid="client-edit">
          <h2 className="mb-2 text-sm font-semibold text-slate-700">Client details</h2>
          <div className="flex flex-wrap items-end gap-2">
            <ClientFields
              name={edit.name}
              system={edit.system}
              currency={edit.currency}
              onName={(v) => setEdit({ ...edit, name: v })}
              onSystem={(v) => setEdit({ ...edit, system: v })}
              onCurrency={(v) => setEdit({ ...edit, currency: v })}
            />
            <button className="btn-secondary" type="submit" disabled={!changed || !edit.name.trim() || busy} data-testid="save-client">
              Save
            </button>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            The default currency is offered on the review screen when an invoice shows none. It is never filled in without the reviewer choosing
            it. The accounting system is a note for the team; it does not change the export format.
          </p>
        </form>
      )}
    </div>
  );
}

function Clients() {
  const params = useSearchParams();
  const id = params.get("id");
  return id ? <ClientDetail id={id} /> : <ClientList />;
}

export default function ClientsPage() {
  return (
    <Suspense>
      <Clients />
    </Suspense>
  );
}
