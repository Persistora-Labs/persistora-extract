"""Invite-only staff accounts: invitations, passwords and sign-in sessions.

A staff account is a named person at a firm (one tenant). An operator invites them; the
invitation is a one-time token the person opens to choose a password. Signing in returns a
session token that the browser sends exactly like an API key (``Authorization: Bearer``), so
every workspace endpoint works the same for staff and for API-key callers. Only SHA-256 hashes of
invitation and session tokens are stored, and passwords are hashed with scrypt.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .db import StaffAccount, StaffSession, as_utc, utcnow
from .errors import Conflict, InvalidRequest, NotFound, Unauthorized
from .storage import validate_tenant

INVITE_PREFIX = "pinv_"
SESSION_PREFIX = "pss_"
MIN_PASSWORD = 12
MAX_PASSWORD = 256
INVITE_DAYS = 7
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")

# scrypt: 32 MiB of memory and about 50-100 ms per hash on a small server.
_N, _R, _P = 2**15, 8, 1
_MAXMEM = 64 * 1024 * 1024


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, maxmem=_MAXMEM, dklen=32)
    b64 = base64.b64encode
    return f"scrypt${_N}${_R}${_P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        # Same work as a real check, so a missing account cannot be told apart by timing.
        hashlib.scrypt(b"x", salt=b"0" * 16, n=_N, r=_R, p=_P, maxmem=_MAXMEM, dklen=32)
        return False
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(
            password.encode("utf-8"),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=_MAXMEM,
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


def normalize_email(email: str) -> str:
    value = (email or "").strip().lower()
    if len(value) > 254 or not _EMAIL.match(value):
        raise InvalidRequest("Enter a valid e-mail address", code="invalid_email")
    return value


def check_password(password: str, email: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise InvalidRequest(f"Choose a password of at least {MIN_PASSWORD} characters", code="weak_password")
    if len(password) > MAX_PASSWORD:
        raise InvalidRequest(f"Passwords are at most {MAX_PASSWORD} characters", code="weak_password")
    if password.strip().lower() == email.lower():
        raise InvalidRequest("The password cannot be your e-mail address", code="weak_password")


def _display_name(name: str) -> str:
    value = " ".join((name or "").split())
    if not value or len(value) > 100:
        raise InvalidRequest("A name of 1-100 characters is required", code="invalid_name")
    return value


@dataclass
class Invitation:
    staff: StaffAccount
    token: str
    expires_at: datetime


def _issue_invite(acct: StaffAccount, days: int) -> tuple[str, datetime]:
    token = INVITE_PREFIX + secrets.token_urlsafe(32)
    expires = utcnow() + timedelta(days=max(1, days))
    acct.invite_hash = hash_token(token)
    acct.invite_expires_at = expires
    return token, expires


def invite(Session: sessionmaker, tenant: str, email: str, name: str, days: int = INVITE_DAYS) -> Invitation:
    """Create a staff account for ``tenant`` with a pending invitation. 409 if the e-mail exists."""
    validate_tenant(tenant)
    email = normalize_email(email)
    name = _display_name(name)
    with Session() as s:
        if s.scalar(select(StaffAccount).where(StaffAccount.email == email)) is not None:
            raise Conflict(
                "A staff account with this e-mail already exists; use 'staff reinvite' to send a new link",
                code="staff_exists",
            )
        acct = StaffAccount(tenant_id=tenant, email=email, display_name=name)
        token, expires = _issue_invite(acct, days)
        s.add(acct)
        try:
            s.commit()
        except IntegrityError as exc:  # a concurrent invite of the same address
            raise Conflict("A staff account with this e-mail already exists", code="staff_exists") from exc
        return Invitation(acct, token, expires)


def reinvite(Session: sessionmaker, staff_id_or_email: str, days: int = INVITE_DAYS) -> Invitation:
    """A new invitation link (the old one stops working). Also the way to reset a forgotten
    password: the current password keeps working until the new link is used."""
    with Session() as s:
        acct = _find(s, staff_id_or_email)
        if acct.disabled_at is not None:
            raise Conflict("This staff account is disabled; enable it first", code="staff_disabled")
        token, expires = _issue_invite(acct, days)
        s.commit()
        return Invitation(acct, token, expires)


def _find(s: Session, staff_id_or_email: str) -> StaffAccount:
    ref = (staff_id_or_email or "").strip()
    acct = s.get(StaffAccount, ref) or s.scalar(select(StaffAccount).where(StaffAccount.email == ref.lower()))
    if acct is None:
        raise NotFound("No staff account with that id or e-mail")
    return acct


def set_disabled(Session: sessionmaker, staff_id_or_email: str, disabled: bool) -> StaffAccount:
    """Disable (every session ends, sign-in and invitations stop working) or enable again."""
    with Session() as s:
        acct = _find(s, staff_id_or_email)
        now = utcnow()
        if disabled:
            acct.disabled_at = acct.disabled_at or now
            acct.invite_hash = None
            acct.invite_expires_at = None
            s.execute(
                update(StaffSession)
                .where(StaffSession.staff_id == acct.id, StaffSession.revoked_at.is_(None))
                .values(revoked_at=now)
            )
        else:
            acct.disabled_at = None
        s.commit()
        return acct


def list_staff(Session: sessionmaker, tenant: str | None = None) -> list[StaffAccount]:
    with Session() as s:
        q = select(StaffAccount).order_by(StaffAccount.tenant_id, StaffAccount.created_at)
        if tenant:
            q = q.where(StaffAccount.tenant_id == tenant)
        return list(s.scalars(q).all())


def _pending_invite(s: Session, token: str) -> StaffAccount:
    if not token.startswith(INVITE_PREFIX):
        raise NotFound("This invitation link is not valid", code="invitation_invalid")
    acct = s.scalar(select(StaffAccount).where(StaffAccount.invite_hash == hash_token(token)))
    if acct is None or acct.disabled_at is not None:
        raise NotFound(
            "This invitation link is not valid or was already used. Ask your Persistora contact for a new one.",
            code="invitation_invalid",
        )
    if as_utc(acct.invite_expires_at) is None or as_utc(acct.invite_expires_at) < utcnow():  # type: ignore[operator]
        raise NotFound(
            "This invitation link has expired. Ask your Persistora contact for a new one.",
            code="invitation_expired",
        )
    return acct


def describe_invite(Session: sessionmaker, token: str) -> StaffAccount:
    with Session() as s:
        return _pending_invite(s, token)


@dataclass
class SignedIn:
    staff: StaffAccount
    token: str
    session: StaffSession


def _new_session(s: Session, acct: StaffAccount, hours: int) -> SignedIn:
    token = SESSION_PREFIX + secrets.token_urlsafe(32)
    now = utcnow()
    sess = StaffSession(
        staff_id=acct.id,
        tenant_id=acct.tenant_id,
        token_hash=hash_token(token),
        created_at=now,
        expires_at=now + timedelta(hours=max(1, hours)),
        last_seen_at=now,
    )
    s.add(sess)
    acct.last_sign_in_at = now
    return SignedIn(acct, token, sess)


def accept_invite(
    Session: sessionmaker, token: str, password: str, hours: int, name: str | None = None
) -> SignedIn:
    """Set the password from an invitation (once) and sign in. Every earlier session ends."""
    with Session() as s:
        acct = _pending_invite(s, token)
        check_password(password, acct.email)
        if name is not None and name.strip():
            acct.display_name = _display_name(name)
        now = utcnow()
        acct.password_hash = hash_password(password)
        acct.invite_hash = None
        acct.invite_expires_at = None
        acct.activated_at = acct.activated_at or now
        s.execute(
            update(StaffSession)
            .where(StaffSession.staff_id == acct.id, StaffSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        out = _new_session(s, acct, hours)
        s.commit()
        return out


BAD_SIGN_IN = "That e-mail and password do not match an active account"


def sign_in(Session: sessionmaker, email: str, password: str, hours: int) -> SignedIn:
    try:
        email = normalize_email(email)
    except InvalidRequest:
        verify_password(password, None)
        raise Unauthorized(BAD_SIGN_IN) from None
    with Session() as s:
        acct = s.scalar(select(StaffAccount).where(StaffAccount.email == email))
        ok = verify_password(password, acct.password_hash if acct else None)
        if not ok or acct is None or acct.disabled_at is not None:
            raise Unauthorized(BAD_SIGN_IN)
        out = _new_session(s, acct, hours)
        s.commit()
        return out


def session_for(Session: sessionmaker, token: str) -> tuple[StaffAccount, StaffSession] | None:
    """The live session for a token (not revoked or expired, account enabled), or None."""
    now = utcnow()
    with Session() as s:
        sess = s.scalar(
            select(StaffSession).where(
                StaffSession.token_hash == hash_token(token), StaffSession.revoked_at.is_(None)
            )
        )
        if sess is None or as_utc(sess.expires_at) < now:  # type: ignore[operator]
            return None
        acct = s.get(StaffAccount, sess.staff_id)
        if acct is None or acct.disabled_at is not None:
            return None
        last = as_utc(sess.last_seen_at)
        if last is None or now - last > timedelta(minutes=1):  # at most one write a minute
            sess.last_seen_at = now
            s.commit()
        return acct, sess


def sign_out(Session: sessionmaker, session_id: str) -> None:
    with Session() as s:
        sess = s.get(StaffSession, session_id)
        if sess is not None and sess.revoked_at is None:
            sess.revoked_at = utcnow()
            s.commit()
