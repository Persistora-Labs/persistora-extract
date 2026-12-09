"""Staff sign-in, attribution of approvals and exports, firm isolation, and export history.

Two fictional firms on one server (each its own tenant), two staff accounts at the first firm and
one at the second, plus each firm's API key for automation.
"""

from datetime import timedelta

import pytest
from sqlalchemy import update

from persistora_extract import staff
from persistora_extract.config import Settings
from persistora_extract.db import ExportRecord, StaffAccount, StaffSession, utcnow
from tests.conftest import fresh_test_database, make_client
from tests.integration.test_batches import add, by_name, wait_batch

DEMO = "invoice_review_demo.pdf"  # read in full: approvable as is
MISSED = "invoice_missed_tax.pdf"  # approvable once the tax is entered
PASSWORD = "correct horse battery staple"


@pytest.fixture
def firms(tmp_path):
    s = Settings(
        data_dir=tmp_path,
        database_url=fresh_test_database(),
        auth_enabled=True,
        api_keys="firm-a:key-firm-a-123456,firm-b:key-firm-b-123456",
        isolation="thread",
        worker_threads=1,
        poll_interval_seconds=0.05,
        rate_limit_per_minute=10_000,
        auth_failures_per_minute=0,
        cors_origins="",
        _env_file=None,
    )
    with make_client(s) as client:
        yield client


def sessions(client):
    return client.app.state.persistora.Session


def invite_and_accept(client, tenant: str, email: str, name: str) -> dict:
    inv = staff.invite(sessions(client), tenant, email, name)
    r = client.post("/v1/auth/accept-invite", json={"token": inv.token, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def approved_batch(client, headers: dict, name: str = "November") -> tuple[str, dict]:
    bid = client.post("/v1/batches", json={"name": name}, headers=headers).json()["id"]
    for f in (DEMO, MISSED):
        assert add(client, bid, f, headers=headers).status_code == 201
    return bid, by_name(wait_batch(client, bid, headers=headers))


def approve(client, headers, extraction_id, reviewer=None, changes=None):
    if changes:
        r = client.post(
            f"/v1/extractions/{extraction_id}/review/corrections", json={"changes": changes}, headers=headers
        )
        assert r.status_code == 200, r.text
    body = {"acknowledge_issues": True}
    if reviewer is not None:
        body["reviewer"] = reviewer
    return client.post(f"/v1/extractions/{extraction_id}/review/approve", json=body, headers=headers)


# --- invitations and sign-in -----------------------------------------------------------------


def test_an_invitation_sets_a_password_once_and_signs_in(firms):
    client = firms
    inv = staff.invite(sessions(client), "firm-a", " Dana@Example.test ", "Dana  Reyes")
    assert inv.token.startswith("pinv_")
    with sessions(client)() as s:  # only a hash of the token is stored
        acct = s.get(StaffAccount, inv.staff.id)
        assert acct.email == "dana@example.test" and acct.display_name == "Dana Reyes"
        assert acct.invite_hash and inv.token not in acct.invite_hash and acct.password_hash is None

    r = client.post("/v1/auth/invitation", json={"token": inv.token})
    assert r.status_code == 200
    assert r.json()["email"] == "dana@example.test" and r.json()["tenant"] == "firm-a"
    assert client.post("/v1/auth/invitation", json={"token": "pinv_nope"}).status_code == 404

    for weak in ("short", "dana@example.test"):
        r = client.post("/v1/auth/accept-invite", json={"token": inv.token, "password": weak})
        assert r.status_code == 422 and r.json()["error"]["code"] == "weak_password"
    r = client.post("/v1/auth/accept-invite", json={"token": inv.token, "password": PASSWORD})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    assert token.startswith("pss_") and r.json()["staff"]["display_name"] == "Dana Reyes"
    # The link works once.
    r = client.post("/v1/auth/accept-invite", json={"token": inv.token, "password": PASSWORD + "x"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "invitation_invalid"

    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["type"] == "staff" and me["tenant"] == "firm-a" and me["staff"]["email"] == "dana@example.test"
    key_me = client.get("/v1/auth/me", headers={"Authorization": "Bearer key-firm-a-123456"}).json()
    assert key_me["type"] == "api_key" and key_me["tenant"] == "firm-a"
    # A session token is read from Authorization: Bearer only; X-API-Key carries API keys.
    assert client.get("/v1/auth/me", headers={"X-API-Key": "key-firm-a-123456"}).json()["type"] == "api_key"
    r = client.get("/v1/auth/me", headers={"X-API-Key": token})
    assert r.status_code == 401 and r.json()["error"]["code"] != "session_expired"

    # Sign in with the password; a wrong password or unknown address gets the same answer.
    bad = client.post("/v1/auth/sign-in", json={"email": "dana@example.test", "password": "wrong password!!"})
    unknown = client.post("/v1/auth/sign-in", json={"email": "nobody@example.test", "password": PASSWORD})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json()["error"]["message"] == unknown.json()["error"]["message"]
    r = client.post("/v1/auth/sign-in", json={"email": "DANA@example.test", "password": PASSWORD})
    assert r.status_code == 200
    second = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/v1/batches", headers=second).status_code == 200

    # Signing out ends that sign-in only.
    assert client.post("/v1/auth/sign-out", headers=second).status_code == 204
    r = client.get("/v1/batches", headers=second)
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_expired"
    assert client.get("/v1/batches", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_expired_disabled_and_reinvited_accounts(firms):
    client = firms
    Session = sessions(client)
    first = invite_and_accept(client, "firm-a", "sam@example.test", "Sam Okafor")

    # An expired sign-in is refused.
    with Session() as s:
        s.execute(update(StaffSession).values(expires_at=utcnow() - timedelta(minutes=1)))
        s.commit()
    assert client.get("/v1/batches", headers=first).status_code == 401

    # Reinvite = password reset: the old password works until the new link is used.
    inv = staff.reinvite(Session, "sam@example.test")
    assert (
        client.post("/v1/auth/sign-in", json={"email": "sam@example.test", "password": PASSWORD}).status_code
        == 200
    )
    new_password = "a different long passphrase"
    r = client.post("/v1/auth/accept-invite", json={"token": inv.token, "password": new_password})
    assert r.status_code == 200
    current = {"Authorization": f"Bearer {r.json()['token']}"}
    assert (
        client.post("/v1/auth/sign-in", json={"email": "sam@example.test", "password": PASSWORD}).status_code
        == 401
    )

    # An expired invitation is refused with its own code.
    late = staff.invite(Session, "firm-a", "late@example.test", "Late Person")
    with Session() as s:
        s.execute(
            update(StaffAccount)
            .where(StaffAccount.id == late.staff.id)
            .values(invite_expires_at=utcnow() - timedelta(days=1))
        )
        s.commit()
    r = client.post("/v1/auth/accept-invite", json={"token": late.token, "password": PASSWORD})
    assert r.status_code == 404 and r.json()["error"]["code"] == "invitation_expired"

    # Disabling ends every sign-in and blocks new ones.
    staff.set_disabled(Session, "sam@example.test", True)
    assert client.get("/v1/batches", headers=current).status_code == 401
    r = client.post("/v1/auth/sign-in", json={"email": "sam@example.test", "password": new_password})
    assert r.status_code == 401
    staff.set_disabled(Session, "sam@example.test", False)
    r = client.post("/v1/auth/sign-in", json={"email": "sam@example.test", "password": new_password})
    assert r.status_code == 200


def test_sign_in_is_refused_without_authentication(settings):
    with make_client(settings, start_worker=False) as client:
        r = client.post("/v1/auth/sign-in", json={"email": "a@example.test", "password": PASSWORD})
        assert r.status_code == 422 and r.json()["error"]["code"] == "auth_disabled"
        assert client.get("/v1/auth/me").json()["type"] == "local"


# --- attribution ---------------------------------------------------------------------------------


def test_approvals_are_recorded_under_the_signed_in_account(firms):
    client = firms
    dana = invite_and_accept(client, "firm-a", "dana@example.test", "Dana Reyes")
    key = {"Authorization": "Bearer key-firm-a-123456"}
    bid, items = approved_batch(client, dana)
    demo, missed = items[DEMO]["extraction_id"], items[MISSED]["extraction_id"]

    # A staff account cannot approve under another name: its own is recorded, as verified.
    r = approve(client, dana, demo, reviewer="Somebody Else")
    assert r.status_code == 200, r.text
    approval = r.json()["approval"]
    assert approval["reviewer"] == "Dana Reyes" and approval["reviewer_verified"] is True
    assert approval["actor"]["type"] == "staff"

    # An API-key caller must name the reviewer, and that name is marked as not verified.
    r = approve(client, key, missed, changes={"tax": 52.0})
    assert r.status_code == 422 and r.json()["error"]["code"] == "reviewer_required"
    r = approve(client, key, missed, reviewer="Bookkeeping script")
    assert r.status_code == 200, r.text
    approval = r.json()["approval"]
    assert approval["reviewer"] == "Bookkeeping script" and approval["reviewer_verified"] is False
    assert approval["actor"]["type"] == "api_key"
    history = client.get(f"/v1/extractions/{missed}/review", headers=key).json()["history"]
    correction = next(e for e in history if e["kind"] == "correction")
    assert correction["actor"]["type"] == "api_key" and correction["reviewer"] is None

    # The approved CSV names who approved.
    csv = client.get(f"/v1/batches/{bid}/export", headers=dana).text
    assert "Dana Reyes" in csv and "Bookkeeping script" in csv


def test_local_installs_keep_typed_names_as_unverified(settings):
    with make_client(settings) as client:
        bid = client.post("/v1/batches", json={"name": "Local"}).json()["id"]
        assert add(client, bid, DEMO).status_code == 201
        ext = by_name(wait_batch(client, bid))[DEMO]["extraction_id"]
        approval = approve(client, {}, ext, reviewer="Dana").json()["approval"]
        assert approval["reviewer"] == "Dana" and approval["reviewer_verified"] is False
        assert approval["actor"] is None


# --- isolation ------------------------------------------------------------------------------


def test_staff_see_only_their_firm(firms):
    client = firms
    dana = invite_and_accept(client, "firm-a", "dana@example.test", "Dana Reyes")
    sam = invite_and_accept(client, "firm-a", "sam@example.test", "Sam Okafor")
    lee = invite_and_accept(client, "firm-b", "lee@example.test", "Lee Park")
    bid, items = approved_batch(client, dana)
    item = items[DEMO]
    assert approve(client, dana, item["extraction_id"]).status_code == 200
    exp = client.post(f"/v1/batches/{bid}/exports", json={}, headers=dana).json()

    owned = [
        f"/v1/batches/{bid}",
        f"/v1/batches/{bid}/items/{item['id']}",
        f"/v1/documents/{item['document_id']}",
        f"/v1/documents/{item['document_id']}/pages/1/image",
        f"/v1/extractions/{item['extraction_id']}/review",
        f"/v1/batches/{bid}/export/summary",
        f"/v1/batches/{bid}/export",
        f"/v1/exports/{exp['id']}",
        f"/v1/exports/{exp['id']}/download",
    ]
    for path in owned:  # a colleague at the same firm sees it all
        assert client.get(path, headers=sam).status_code == 200, path
    for path in owned:  # the other firm's staff see none of it
        assert client.get(path, headers=lee).status_code == 404, path
    r = client.post(f"/v1/batches/{bid}/exports", json={"allow_repeat": True}, headers=lee)
    assert r.status_code == 404
    assert client.get("/v1/batches", headers=lee).json()["data"] == []
    assert client.get("/v1/exports", headers=lee).json()["data"] == []
    assert client.get(f"/v1/exports?batch_id={bid}", headers=lee).json()["data"] == []
    assert client.get("/v1/auth/me", headers=lee).json()["tenant"] == "firm-b"


# --- export history ---------------------------------------------------------------------------


def test_export_history_warns_before_a_repeat_and_keeps_retries_single(firms):
    client = firms
    dana = invite_and_accept(client, "firm-a", "dana@example.test", "Dana Reyes")
    sam = invite_and_accept(client, "firm-a", "sam@example.test", "Sam Okafor")
    bid, items = approved_batch(client, dana)
    demo, missed = items[DEMO]["extraction_id"], items[MISSED]["extraction_id"]

    r = client.post(f"/v1/batches/{bid}/exports", json={}, headers=dana)
    assert r.status_code == 409 and r.json()["error"]["code"] == "nothing_approved"
    assert approve(client, dana, demo).status_code == 200

    summary = client.get(f"/v1/batches/{bid}/export/summary", headers=dana).json()
    assert summary["rows"] == 1 and summary["already_exported"] == []
    r = client.post(f"/v1/batches/{bid}/exports", json={}, headers={**dana, "Idempotency-Key": "click-1"})
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["exported_by"] == {
        "type": "staff",
        "id": first["exported_by"]["id"],
        "name": "Dana Reyes",
        "verified": True,
    }
    assert [i["extraction_id"] for i in first["items"]] == [demo] and first["items"][0]["approval_id"]
    assert first["rows"] == 1 and first["excluded"] == 1 and first["downloads"] == 0

    # A network retry (same Idempotency-Key) and a refresh-and-click again (same person, same
    # file, minutes later) return the same record.
    r = client.post(f"/v1/batches/{bid}/exports", json={}, headers={**dana, "Idempotency-Key": "click-1"})
    assert r.status_code == 200 and r.json()["id"] == first["id"]
    r = client.post(f"/v1/batches/{bid}/exports", json={}, headers=dana)
    assert r.status_code == 200 and r.json()["id"] == first["id"]

    file1 = client.get(first["download_url"], headers=dana)
    assert file1.status_code == 200 and file1.headers["Export-Id"] == first["id"]
    assert "Dana Reyes" in file1.text
    again = client.get(first["download_url"], headers=sam)
    assert again.content == file1.content  # an exact re-download
    rec = client.get(f"/v1/exports/{first['id']}", headers=dana).json()
    assert rec["downloads"] == 2 and rec["last_downloaded_by"] == "Sam Okafor"

    # Someone else exporting the same approved invoice is warned, with who and when.
    summary = client.get(f"/v1/batches/{bid}/export/summary", headers=sam).json()
    assert [x["export_id"] for x in summary["already_exported"]] == [first["id"]]
    r = client.post(f"/v1/batches/{bid}/exports", json={}, headers=sam)
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_exported"
    warned = r.json()["error"]["details"]["already_exported"]
    assert warned[0]["extraction_id"] == demo and warned[0]["exported_by"]["name"] == "Dana Reyes"

    # Approving one more invoice: the next export still repeats the first, so it needs allow_repeat.
    assert approve(client, sam, missed, changes={"tax": 52.0}).status_code == 200
    r = client.post(f"/v1/batches/{bid}/exports", json={}, headers=sam)
    assert r.status_code == 409
    r = client.post(f"/v1/batches/{bid}/exports", json={"allow_repeat": True}, headers=sam)
    assert r.status_code == 201
    second = r.json()
    assert second["repeated"] == [demo] and second["rows"] == 2
    assert second["exported_by"]["name"] == "Sam Okafor"

    # Scripts using GET .../export are recorded too (no warning there).
    legacy = client.get(f"/v1/batches/{bid}/export", headers={"Authorization": "Bearer key-firm-a-123456"})
    assert legacy.status_code == 200
    history = client.get(f"/v1/exports?batch_id={bid}", headers=dana).json()["data"]
    assert [h["id"] for h in history][1:] == [second["id"], first["id"]]
    assert history[0]["id"] == legacy.headers["Export-Id"] and history[0]["exported_by"]["type"] == "api_key"
    assert history[0]["source"] == "download" and history[0]["downloads"] == 1


def test_deleting_the_batch_removes_export_files_but_keeps_the_history(firms):
    client = firms
    dana = invite_and_accept(client, "firm-a", "dana@example.test", "Dana Reyes")
    bid, items = approved_batch(client, dana, name="To delete")
    assert approve(client, dana, items[DEMO]["extraction_id"]).status_code == 200
    exp = client.post(f"/v1/batches/{bid}/exports", json={}, headers=dana).json()
    assert client.delete(f"/v1/batches/{bid}", headers=dana).status_code == 204

    rec = client.get(f"/v1/exports/{exp['id']}", headers=dana).json()
    assert rec["batch_id"] is None and rec["batch_name"] == "To delete"
    assert rec["file_available"] is False and rec["exported_by"]["name"] == "Dana Reyes"
    r = client.get(exp["download_url"], headers=dana)
    assert r.status_code == 410 and r.json()["error"]["code"] == "export_file_removed"
    assert [h["id"] for h in client.get("/v1/exports", headers=dana).json()["data"]] == [exp["id"]]


def test_retention_removes_old_export_files_and_keeps_records(firms):
    client = firms
    dana = invite_and_accept(client, "firm-a", "dana@example.test", "Dana Reyes")
    bid, items = approved_batch(client, dana)
    assert approve(client, dana, items[DEMO]["extraction_id"]).status_code == 200
    exp = client.post(f"/v1/batches/{bid}/exports", json={}, headers=dana).json()
    st = client.app.state.persistora
    with st.Session() as s:
        s.execute(update(ExportRecord).values(created_at=utcnow() - timedelta(hours=48)))
        s.commit()
    st.settings.retention_hours = 24
    st.worker.apply_retention()
    rec = client.get(f"/v1/exports/{exp['id']}", headers=dana).json()
    assert rec["file_available"] is False and rec["file_purged_at"]
    assert rec["items"][0]["extraction_id"] == items[DEMO]["extraction_id"]
    assert client.get(exp["download_url"], headers=dana).status_code == 410
