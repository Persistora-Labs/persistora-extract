"""Who may do what in a firm's workspace: staff roles and client-level access.

Three roles, one per staff account (docs/ROLES_AND_ACCESS.md has the table for customers):

- **owner**: everything an approver can, plus the team: invite people, change their role and
  their clients, send a new invitation link, disable an account.
- **approver**: upload, review and correct, approve invoices, export and re-download the
  accounting file, manage clients, delete batches.
- **preparer**: upload, review and correct (accounting fields and duplicate decisions included).
  No approval, no export or export download, no deletion, no client management.

Client-level access: an account either works on **every client** of the firm, or only on the
clients it is given. A limited account sees nothing of the other clients (they answer 404, as
another firm's data does), and nothing that belongs to no client: batches without a client,
files uploaded outside a batch, and changes to saved schemas. Its role applies inside its clients.

API keys are firm-wide integration credentials: they keep full workspace access as before
(every client, approval and export), but cannot manage staff. A local install without
authentication has full access and no staff.

The server enforces all of this (api/scope.py); the web UI only hides what a role cannot do.
"""

from __future__ import annotations

from dataclasses import dataclass

ROLES = ("owner", "approver", "preparer")

# permission -> the staff roles that have it. Reading, uploading, correcting and duplicate
# decisions are open to every role and need no entry.
PERMISSIONS: dict[str, frozenset[str]] = {
    "review.approve": frozenset({"owner", "approver"}),
    "export.create": frozenset({"owner", "approver"}),  # export, download and re-download
    "delete": frozenset({"owner", "approver"}),  # batches, documents, extractions
    "client.manage": frozenset({"owner", "approver"}),  # create, edit, delete, move batches
    "configure": frozenset({"owner", "approver"}),  # saved schemas
    "staff.manage": frozenset({"owner"}),
}

# What the person is told when their role lacks a permission: what they cannot do, and what to do.
DENIED: dict[str, str] = {
    "review.approve": "approve invoices. Save your corrections and ask an approver or your firm's owner to approve it",
    "export.create": "export or download the accounting file. Ask an approver or your firm's owner to export the batch",
    "delete": "delete batches or files. Ask an approver or your firm's owner",
    "client.manage": "create, edit or delete clients, or move a batch to another client. Ask your firm's owner",
    "configure": "change saved schemas. Ask your firm's owner",
    "staff.manage": "manage the team. Only your firm's owner can invite people or change their access",
}

ROLE_LABELS = {"owner": "Owner", "approver": "Approver", "preparer": "Preparer"}


def check_role(role: str) -> str:
    value = (role or "").strip().lower()
    if value not in ROLES:
        from .errors import InvalidRequest

        raise InvalidRequest(
            f"Role must be one of: {', '.join(ROLES)}", code="invalid_role", details={"roles": list(ROLES)}
        )
    return value


@dataclass(frozen=True)
class Access:
    """What the caller of one request may do.

    ``role`` is a staff role, or "api_key" / "local" (full workspace access, no staff
    management). ``client_ids`` is None for every client, else the clients the account may work on.
    """

    role: str
    client_ids: frozenset[str] | None = None

    @property
    def is_staff(self) -> bool:
        return self.role in ROLES

    @property
    def all_clients(self) -> bool:
        return self.client_ids is None

    def can(self, permission: str) -> bool:
        if not self.is_staff:
            return permission != "staff.manage"
        allowed = PERMISSIONS.get(permission)
        return True if allowed is None else self.role in allowed

    def sees_client(self, client_id: str | None) -> bool:
        """Whether a batch, export or client with this client id is visible. Work that belongs
        to no client is visible only with every client."""
        if self.client_ids is None:
            return True
        return client_id is not None and client_id in self.client_ids

    def permissions(self) -> list[str]:
        return sorted(p for p in PERMISSIONS if self.can(p))


FULL = Access("api_key")
LOCAL = Access("local")
