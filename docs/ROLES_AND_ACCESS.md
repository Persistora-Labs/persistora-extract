# Staff roles and client access

Who may do what in a firm's workspace when staff sign in (authentication on). The server enforces
every rule below on every request (`src/persistora_extract/access.py`, `api/scope.py`); the web
app only hides the buttons a role cannot use. A local install without authentication has no
staff and full access.

## Roles

Each staff account has one role.

| Permission | Owner | Approver | Preparer | API key |
|---|---|---|---|---|
| See batches, invoices, evidence and previews (of its clients) | yes | yes | yes | yes |
| Upload files, retry failed files | yes | yes | yes | yes |
| Correct values, enter account and tax codes, decide possible duplicates | yes | yes | yes | yes |
| Approve invoices (`review.approve`) | yes | yes | no | yes |
| Export, download and re-download the accounting file (`export.create`) | yes | yes | no | yes |
| Delete batches, files and extractions (`delete`) | yes | yes | no | yes |
| Create, edit and delete clients; move a batch to another client (`client.manage`) | yes | yes | no | yes |
| Save and delete custom schemas (`configure`) | yes | yes | no | yes |
| Team: invite, change role and clients, new invitation link, disable (`staff.manage`) | yes | no | no | no |

API keys are firm-wide integration credentials (SDK, scripts, the operator): they keep the full
workspace access they had before roles existed, every client included, but cannot manage staff.

## Client-level access

An account works either on **every client** of the firm, or only on the clients it is given (on
the Team page, or `staff set-clients`). A limited account:

- sees only its clients, their batches, files, previews, reviews, approvals and exports; anything
  of another client answers `404 not_found`, exactly as another firm's data does;
- cannot see or create work that belongs to no client (a batch without a client, a file uploaded
  outside a batch, the built-in samples) or change saved schemas: `403 client_access_required`;
- cannot create clients (that needs every client) and cannot move a batch to a client it does not
  have.

Its role still applies inside its clients: a preparer limited to one client cannot approve there
either.

## What a person is told

| Answer | Code | When | What the message says |
|---|---|---|---|
| 403 | `permission_denied` | The role lacks the permission (`details.role`, `details.permission`) | What the role cannot do and whom to ask, e.g. "Your role (Preparer) cannot approve invoices. Save your corrections and ask an approver or your firm's owner to approve it." |
| 403 | `client_access_required` | A limited account asks for work outside any client | Ask the firm's owner for access to every client |
| 404 | `not_found` | Another client's (or firm's) batch, file, review or export | Not found |
| 409 | `last_owner` | Removing, demoting or disabling the firm's only active owner | Make someone else owner first |
| 409 | `cannot_disable_self` | An owner disables their own account | Ask another owner |
| 422 | `no_clients` | Limiting an account to an empty list of clients | Pick at least one client, or every client |
| 422 | `auth_disabled` | Team routes on a server without sign-in | The server has no team |

A role or client change applies at the person's next request; they do not sign in again. Disabling
an account ends its sign-ins at once; its history stays under its name.

## Upgrading an existing workspace

Migration `0007` (additive) adds `staff_accounts.role`, `all_clients` and `invited_by`, the table
`staff_client_access`, and `export_records.client_id` (filled in from each export's batch).

- **Existing staff accounts become approvers with every client.** They keep everything they could
  do before; nobody loses access by upgrading.
- **Nobody becomes owner automatically.** After the upgrade the operator names the firm's owner:

  ```bash
  persistora-extract staff set-role dana@firm.example owner
  ```

  Until then the Team page is closed to everyone; the workspace otherwise works as before.
- API keys, old batches, approvals (typed names included), corrections and export history are
  unchanged; past exports download byte for byte. Rehearsed by
  `python scripts/beta_rehearsal.py upgrade --release 47c90dd` (Phase 2 data with staff and export
  history) and `upgrade` (v0.1.0-beta.1 data).
- `staff invite` now requires `--role` (no silent default for new people).

## Command line (operator)

```bash
persistora-extract staff invite --tenant <firm> --email olivia@firm.example --name "Olivia Ortiz" --role owner
persistora-extract staff invite --tenant <firm> --email pat@firm.example --name "Pat Lee" --role preparer \
  --client "Juniper Street Bakery"            # repeat --client; a client id or its exact name
persistora-extract staff set-role pat@firm.example approver
persistora-extract staff set-clients pat@firm.example --client "Juniper Street Bakery" --client "Harbor Dental"
persistora-extract staff set-clients pat@firm.example --all
persistora-extract staff list --tenant <firm>  # role, clients, state, last sign-in
```

The owner does the same from the **Team** page; the operator is only needed for the firm's first
owner, and when the only owner has lost access.

## HTTP

| Method and path | Who | Purpose |
|---|---|---|
| `GET /v1/staff` | owner | The firm's team: role, clients, state (`active`, `invited`, `invitation_expired`, `disabled`), last sign-in |
| `POST /v1/staff` | owner | Invite `{"email", "display_name", "role", "client_ids": [] , "days": 7}`; the answer holds the one-time `invitation.url` |
| `PATCH /v1/staff/{id}` | owner | Change `{"role", "all_clients", "client_ids", "disabled"}` |
| `POST /v1/staff/{id}/invitation` | owner | A new invitation link (expired link, forgotten password); the old link stops working |
| `GET /v1/onboarding` | anyone signed in | The getting-started checklist, counted inside what the caller may see |
| `GET /v1/auth/me` | anyone | Adds `role`, `permissions`, `all_clients` and `clients` [{id, name}] |

Tested in `tests/integration/test_roles_and_access.py` (two firms, two clients in one firm, every
role, API keys, the upgrade from 0006) and `apps/web/e2e/team-roles.spec.ts` (the guide's flow in
clean browsers).
