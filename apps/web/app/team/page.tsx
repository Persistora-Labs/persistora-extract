"use client";

import { useState } from "react";

import { ErrorBox, Notice, PageHeader, Spinner } from "@/components/ui";
import { can, ROLE_LABEL, useAccess } from "@/lib/access";
import { api, errorText } from "@/lib/api";
import { timeAgo, useAsync } from "@/lib/hooks";
import type { Client, StaffMember, StaffRole } from "@/lib/types";

const ROLES: { value: StaffRole; label: string; help: string }[] = [
  { value: "preparer", label: "Preparer", help: "uploads, checks the evidence and corrects; cannot approve or export" },
  { value: "approver", label: "Approver", help: "everything a preparer does, plus approve bills and export for import" },
  { value: "owner", label: "Owner", help: "everything, plus this Team page" },
];

const STATE: Record<StaffMember["state"], [string, string]> = {
  active: ["Signed up", "bg-emerald-50 text-emerald-700"],
  invited: ["Invited", "bg-sky-50 text-sky-700"],
  invitation_expired: ["Invitation expired", "bg-amber-50 text-amber-800"],
  disabled: ["Disabled", "bg-slate-100 text-slate-600"],
};

/** The link to pass on, with this server's address when the server does not know its own. */
function fullLink(inv: NonNullable<StaffMember["invitation"]>): string {
  return inv.url ?? `${window.location.origin}${inv.path}`;
}

function ClientPicker({
  clients,
  all,
  ids,
  onChange,
  testid,
}: {
  clients: Client[];
  all: boolean;
  ids: string[];
  onChange: (all: boolean, ids: string[]) => void;
  testid: string;
}) {
  return (
    <fieldset className="space-y-1 text-sm" data-testid={testid}>
      <legend className="label">Clients</legend>
      <label className="flex items-center gap-2">
        <input type="radio" checked={all} onChange={() => onChange(true, ids)} data-testid={`${testid}-all`} />
        Every client (and work without a client)
      </label>
      <label className="flex items-center gap-2">
        <input type="radio" checked={!all} onChange={() => onChange(false, ids)} disabled={!clients.length} data-testid={`${testid}-some`} />
        Only these clients{!clients.length && " (add clients first)"}
      </label>
      {!all && (
        <div className="ml-6 flex flex-wrap gap-x-4 gap-y-1">
          {clients.map((c) => (
            <label key={c.id} className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={ids.includes(c.id)}
                onChange={(e) => onChange(false, e.target.checked ? [...ids, c.id] : ids.filter((i) => i !== c.id))}
                data-testid={`${testid}-client`}
                data-client={c.name}
              />
              {c.name}
            </label>
          ))}
        </div>
      )}
    </fieldset>
  );
}

function InvitationLink({ member, onDone }: { member: StaffMember; onDone: () => void }) {
  const inv = member.invitation!;
  const link = fullLink(inv);
  const [copied, setCopied] = useState(false);
  return (
    <div className="card space-y-2 border-emerald-200 bg-emerald-50 p-4" data-testid="invitation-link" role="status">
      <p className="text-sm text-slate-800">
        Send this link to <span className="font-medium">{member.display_name}</span> ({member.email}) yourself, in a direct message or a
        password-manager share. Anyone with the link can set the password. It works once, until {new Date(inv.expires_at).toLocaleString()}, and
        is not shown again: if it is lost, make a new one.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <input className="input flex-1 font-mono text-xs" readOnly value={link} data-testid="invitation-url" onFocus={(e) => e.target.select()} />
        <button
          className="btn-secondary"
          onClick={() => {
            void navigator.clipboard?.writeText(link).then(() => setCopied(true));
          }}
          data-testid="invitation-copy"
        >
          {copied ? "Copied" : "Copy link"}
        </button>
        <button className="btn-secondary" onClick={onDone}>
          Done
        </button>
      </div>
    </div>
  );
}

function Member({
  m,
  clients,
  self,
  onChanged,
  onLink,
}: {
  m: StaffMember;
  clients: Client[];
  self: boolean;
  onChanged: () => void;
  onLink: (m: StaffMember) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [role, setRole] = useState<StaffRole>(m.role);
  const [all, setAll] = useState(m.all_clients);
  const [ids, setIds] = useState(m.clients.map((c) => c.id));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [label, tone] = STATE[m.state];

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setEditing(false);
      onChanged();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="space-y-2 px-4 py-3" data-testid="team-member" data-email={m.email}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <span className="font-medium text-slate-900">{m.display_name}</span> <span className="text-sm text-slate-500">{m.email}</span>
          {self && <span className="ml-1 text-xs text-slate-500">(you)</span>}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="pill bg-slate-100 text-slate-800" data-testid="team-role">
            {ROLE_LABEL[m.role]}
          </span>
          <span className="text-slate-600" data-testid="team-clients">
            {m.all_clients ? "Every client" : m.clients.map((c) => c.name ?? c.id).join(", ")}
          </span>
          <span className={`pill ${tone}`} data-testid="team-state">
            {label}
          </span>
        </div>
      </div>
      <div className="flex flex-wrap gap-3 text-xs text-slate-500">
        {m.last_sign_in_at ? <span>Last sign-in {timeAgo(m.last_sign_in_at)}</span> : <span>Not signed in yet</span>}
        {m.state === "invited" && m.invite_expires_at && <span>Link works until {new Date(m.invite_expires_at).toLocaleDateString()}</span>}
      </div>
      <div className="flex flex-wrap gap-2">
        {m.state !== "disabled" && (
          <button
            className={m.state === "invitation_expired" ? "btn-primary" : "btn-secondary"}
            disabled={busy}
            onClick={() => act(async () => onLink(await api.newInvitation(m.id)))}
            data-testid="team-new-link"
            title={m.state === "active" ? "For a forgotten password: the current password works until the new link is used" : undefined}
          >
            {m.state === "active" ? "New link (password reset)" : "New invitation link"}
          </button>
        )}
        {!self && (
          <button className="btn-secondary" disabled={busy} onClick={() => setEditing(!editing)} data-testid="team-edit">
            Change role or clients
          </button>
        )}
        {!self &&
          (m.state === "disabled" ? (
            <button className="btn-secondary" disabled={busy} onClick={() => act(() => api.updateStaff(m.id, { disabled: false }))}>
              Enable
            </button>
          ) : (
            <button
              className="btn-secondary text-red-700"
              disabled={busy}
              onClick={() => {
                if (window.confirm(`Disable ${m.display_name}? Their sign-in ends now. Their approvals and exports stay in the history.`))
                  void act(() => api.updateStaff(m.id, { disabled: true }));
              }}
              data-testid="team-disable"
            >
              Disable
            </button>
          ))}
      </div>
      {editing && (
        <div className="space-y-2 rounded-md border border-slate-200 p-3" data-testid="team-edit-form">
          <label className="block w-56">
            <span className="label">Role</span>
            <select className="input" value={role} onChange={(e) => setRole(e.target.value as StaffRole)} data-testid="team-edit-role">
              {ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
          <ClientPicker clients={clients} all={all} ids={ids} onChange={(a, i) => (setAll(a), setIds(i))} testid="team-edit-clients" />
          <button
            className="btn-primary"
            disabled={busy || (!all && !ids.length)}
            onClick={() => act(() => api.updateStaff(m.id, all ? { role, all_clients: true } : { role, all_clients: false, client_ids: ids }))}
            data-testid="team-edit-save"
          >
            Save
          </button>
        </div>
      )}
      <ErrorBox>{error}</ErrorBox>
    </li>
  );
}

function TeamPage() {
  const { identity, access } = useAccess();
  const owner = can(identity, "staff.manage");
  const team = useAsync(() => (owner ? api.team() : Promise.resolve([] as StaffMember[])), [owner]);
  const clients = useAsync(() => (owner ? api.clients() : Promise.resolve([] as Client[])), [owner]);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<StaffRole>("preparer");
  const [all, setAll] = useState(true);
  const [ids, setIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [link, setLink] = useState<StaffMember | null>(null);

  if (access === "checking") return <Spinner label="Loading…" />;
  if (!owner) {
    return (
      <div className="space-y-4">
        <PageHeader title="Team" />
        <Notice>
          Only your firm&apos;s owner manages the team: invitations, roles and clients. Ask your owner for a new invitation link, another role or
          access to another client.
        </Notice>
      </div>
    );
  }

  async function invite(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const m = await api.inviteStaff({ email: email.trim(), display_name: name.trim(), role, ...(all ? {} : { client_ids: ids }) });
      setLink(m);
      setEmail("");
      setName("");
      team.reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const sortedClients = [...(clients.data ?? [])].sort((a, b) => a.name.localeCompare(b.name));
  return (
    <div className="space-y-4" data-testid="team-page">
      <PageHeader title="Team" />
      <p className="text-sm text-slate-600">
        Invite the people who work on your clients&apos; invoices. Each person signs in with their own e-mail and password, and their corrections,
        approvals and exports are recorded under their name. Persistora sends no e-mail: you pass the invitation link on yourself.
      </p>
      {link && <InvitationLink member={link} onDone={() => setLink(null)} />}
      <form className="card space-y-3 p-4" onSubmit={invite} data-testid="invite-form">
        <h2 className="text-sm font-semibold text-slate-700">Invite a colleague</h2>
        <div className="flex flex-wrap gap-2">
          <label className="min-w-56 flex-1">
            <span className="label">Name</span>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} data-testid="invite-name" />
          </label>
          <label className="min-w-56 flex-1">
            <span className="label">E-mail (their sign-in)</span>
            <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={254} data-testid="invite-email" />
          </label>
          <label className="w-56">
            <span className="label">Role</span>
            <select className="input" value={role} onChange={(e) => setRole(e.target.value as StaffRole)} data-testid="invite-role">
              {ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className="text-xs text-slate-500">{ROLES.find((r) => r.value === role)?.help}.</p>
        <ClientPicker clients={sortedClients} all={all} ids={ids} onChange={(a, i) => (setAll(a), setIds(i))} testid="invite-clients" />
        <button className="btn-primary" disabled={busy || !email.trim() || !name.trim() || (!all && !ids.length)} data-testid="invite-submit-team">
          {busy ? "Inviting…" : "Create invitation link"}
        </button>
        <ErrorBox>{error}</ErrorBox>
      </form>
      <ErrorBox>{team.error}</ErrorBox>
      {team.loading && !team.data ? (
        <Spinner label="Loading the team…" />
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="team-list">
          {(team.data ?? []).map((m) => (
            <Member key={m.id} m={m} clients={sortedClients} self={m.id === identity?.staff?.id} onChanged={team.reload} onLink={setLink} />
          ))}
        </ul>
      )}
      <details className="text-sm text-slate-600">
        <summary className="cursor-pointer">What each role can do</summary>
        <ul className="mt-2 list-inside list-disc space-y-1">
          {ROLES.map((r) => (
            <li key={r.value}>
              <span className="font-medium">{r.label}</span>: {r.help}.
            </li>
          ))}
          <li>A person limited to some clients sees nothing of the other clients, and no batch or file without a client.</li>
          <li>Changes apply at the person&apos;s next click; they do not need to sign in again.</li>
        </ul>
      </details>
    </div>
  );
}

export default function Page() {
  return <TeamPage />;
}
