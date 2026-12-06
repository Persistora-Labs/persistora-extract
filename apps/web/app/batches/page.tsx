"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { BatchExport } from "@/components/BatchExport";
import { BatchScreen } from "@/components/BatchScreen";
import { ErrorBox, Notice, PageHeader, Spinner } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { timeAgo, useAsync } from "@/lib/hooks";

function BatchList() {
  const router = useRouter();
  const list = useAsync(() => api.batches(), []);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const b = await api.createBatch(name.trim());
      router.push(`/batches/?id=${b.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Batches" />
      <form className="card flex flex-wrap items-end gap-2 p-4" onSubmit={create}>
        <label className="min-w-64 flex-1">
          <span className="label">New batch</span>
          <input
            className="input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Client and period, e.g. Juniper Street Bakery, November bills"
            maxLength={200}
            data-testid="batch-name"
          />
        </label>
        <button className="btn-primary" type="submit" disabled={!name.trim() || busy} data-testid="create-batch">
          Create batch
        </button>
      </form>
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
  );
}

function BatchDetail({ id, item }: { id: string; item: string | null }) {
  const batch = useAsync(() => api.batch(id), [id]);
  return (
    <div>
      <PageHeader title={batch.data?.name ?? "Batch"}>
        <Link className="btn-secondary" href="/batches/">
          All batches
        </Link>
      </PageHeader>
      <BatchScreen id={id} focusItem={item}>
        {(b) => <BatchExport batch={b} />}
      </BatchScreen>
    </div>
  );
}

function Batches() {
  const params = useSearchParams();
  const id = params.get("id");
  return id ? <BatchDetail id={id} item={params.get("item")} /> : <BatchList />;
}

export default function BatchesPage() {
  return (
    <Suspense>
      <Batches />
    </Suspense>
  );
}
