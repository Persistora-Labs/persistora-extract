"""Staff roles (owner, approver, preparer) and client-level access, enforced by the server.

Two fictional firms on one server. Firm A has two clients (Juniper Street Bakery and Harbor
Dental), a batch for each, a batch without a client and a file uploaded outside any batch. Its
team: an owner with every client, an approver and a preparer limited to the bakery, and a
preparer with every client. Firm B has one client and its own owner. Each firm also has an API
key, used as an existing integration would.
"""

from datetime import timedelta

import pytest
from sqlalchemy import create_engine, text, update

from persistora_extract import staff
from persistora_extract.config import Settings
from persistora_extract.db import StaffAccount, migrate, utcnow
from tests.conftest import fresh_test_database, load_fixture, make_client
from tests.integration.test_batches import add, by_name, wait_batch

DEMO = "invoice_review_demo.pdf"  # approvable as is
MISSED = "invoice_missed_tax.pdf"
PASSWORD = "correct horse battery staple"
KEY_A = {"Authorization": "Bearer key-firm-a-123456"}
KEY_B = {"Authorization": "Bearer key-firm-b-123456"}


def _settings(tmp_path) -> Settings:
    return Settings(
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
        public_url="https://extract.example.test",
        _env_file=None,
    )


def accept(client, token: str) -> dict:
    r = client.post("/v1/auth/accept-invite", json={"token": token, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def operator_invite(client, tenant: str, email: str, name: str, role: str) -> dict:
    """The operator's `staff invite` for a firm's first owner."""
    inv = staff.invite(client.app.state.persistora.Session, tenant, email, name, role=role)
    return accept(client, inv.token)


def team_invite(client, owner: dict, email: str, name: str, role: str, client_ids=None) -> tuple[dict, dict]:
    """The owner invites a colleague from the Team page; the colleague opens the link."""
    body = {"email": email, "display_name": name, "role": role}
    if client_ids is not None:
        body["client_ids"] = client_ids
    r = client.post("/v1/staff", json=body, headers=owner)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["invitation"]["url"].startswith("https://extract.example.test/invite/#token=pinv_")
    return out, accept(client, out["invitation"]["token"])


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("roles")
    with make_client(_settings(tmp)) as client:
        w: dict = {"client": client}
        bakery = client.post("/v1/clients", json={"name": "Juniper Street Bakery"}, headers=KEY_A).json()
        dental = client.post("/v1/clients", json={"name": "Harbor Dental"}, headers=KEY_A).json()
        other = client.post("/v1/clients", json={"name": "Firm B client"}, headers=KEY_B).json()
        w.update(bakery=bakery["id"], dental=dental["id"], other_client=other["id"])

        def batch(name, client_id, files, headers=KEY_A):
            bid = client.post(
                "/v1/batches", json={"name": name, "client_id": client_id}, headers=headers
            ).json()["id"]
            for f in files:
                assert add(client, bid, f, headers=headers).status_code == 201
            return bid, by_name(wait_batch(client, bid, headers=headers))

        w["bakery_batch"], w["bakery_items"] = batch("Bakery November", bakery["id"], [DEMO, MISSED])
        w["dental_batch"], w["dental_items"] = batch("Dental November", dental["id"], [DEMO])
        w["loose_batch"], _ = batch("No client", None, [DEMO])
        w["b_batch"], w["b_items"] = batch("Firm B November", other["id"], [DEMO], headers=KEY_B)
        w["loose_doc"] = client.post(
            "/v1/documents", files={"file": ("loose.pdf", load_fixture(DEMO))}, headers=KEY_A
        ).json()["id"]

        # Approve and export one invoice per client, so each client has export history.
        for bid, items in ((w["bakery_batch"], w["bakery_items"]), (w["dental_batch"], w["dental_items"])):
            r = client.post(
                f"/v1/extractions/{items[DEMO]['extraction_id']}/review/approve",
                json={"reviewer": "Setup", "acknowledge_issues": True},
                headers=KEY_A,
            )
            assert r.status_code == 200, r.text
            r = client.post(f"/v1/batches/{bid}/exports", json={}, headers=KEY_A)
            assert r.status_code == 201, r.text
            w.setdefault("exports", {})[bid] = r.json()["id"]

        w["owner"] = operator_invite(client, "firm-a", "olivia@firm-a.example.test", "Olivia Owner", "owner")
        w["b_owner"] = operator_invite(client, "firm-b", "bo@firm-b.example.test", "Bo Owner", "owner")
        _, w["ari"] = team_invite(
            client, w["owner"], "ari@firm-a.example.test", "Ari Approver", "approver", [bakery["id"]]
        )
        _, w["pat"] = team_invite(
            client, w["owner"], "pat@firm-a.example.test", "Pat Preparer", "preparer", [bakery["id"]]
        )
        w["pia_acct"], w["pia"] = team_invite(
            client, w["owner"], "pia@firm-a.example.test", "Pia Preparer", "preparer"
        )
        yield w


# --- the owner's team --------------------------------------------------------------------------


def test_identity_reports_role_permissions_and_clients(world):
    c = world["client"]
    me = c.get("/v1/auth/me", headers=world["owner"]).json()
    assert (me["role"], me["all_clients"]) == ("owner", True)
    assert "staff.manage" in me["permissions"] and "review.approve" in me["permissions"]

    me = c.get("/v1/auth/me", headers=world["pat"]).json()
    assert (me["role"], me["all_clients"]) == ("preparer", False)
    assert me["clients"] == [{"id": world["bakery"], "name": "Juniper Street Bakery"}]
    assert me["permissions"] == []

    me = c.get("/v1/auth/me", headers=KEY_A).json()
    assert me["role"] == "api_key" and me["all_clients"] is True
    assert "staff.manage" not in me["permissions"] and "export.create" in me["permissions"]


def test_owner_sees_the_team_with_roles_and_states(world):
    c = world["client"]
    team = c.get("/v1/staff", headers=world["owner"]).json()["data"]
    by_email = {t["email"]: t for t in team}
    assert set(by_email) == {
        "olivia@firm-a.example.test",
        "ari@firm-a.example.test",
        "pat@firm-a.example.test",
        "pia@firm-a.example.test",
    }  # firm B's owner is not listed
    assert by_email["ari@firm-a.example.test"]["role"] == "approver"
    assert by_email["ari@firm-a.example.test"]["clients"] == [
        {"id": world["bakery"], "name": "Juniper Street Bakery"}
    ]
    assert by_email["pia@firm-a.example.test"]["all_clients"] is True
    assert all(t["state"] == "active" for t in team)
    assert "token" not in str(team) and "password" not in str(team)


@pytest.mark.parametrize("who", ["ari", "pat", "pia"])
def test_only_owners_manage_the_team(world, who):
    c = world["client"]
    h = world[who]
    assert c.get("/v1/staff", headers=h).status_code == 403
    r = c.post(
        "/v1/staff", json={"email": "x@firm-a.example.test", "display_name": "X", "role": "owner"}, headers=h
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "permission_denied"
    assert "owner" in r.json()["error"]["message"]


def test_api_keys_cannot_manage_staff(world):
    assert world["client"].get("/v1/staff", headers=KEY_A).status_code == 403


def test_another_firms_owner_cannot_touch_this_team(world):
    c = world["client"]
    pia_id = world["pia_acct"]["id"]
    assert c.patch(f"/v1/staff/{pia_id}", json={"role": "owner"}, headers=world["b_owner"]).status_code == 404
    assert c.post(f"/v1/staff/{pia_id}/invitation", json={}, headers=world["b_owner"]).status_code == 404
    r = c.post(
        "/v1/staff",
        json={
            "email": "q@firm-b.example.test",
            "display_name": "Q",
            "role": "preparer",
            "client_ids": [world["bakery"]],
        },
        headers=world["b_owner"],
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_client"


def test_invite_validation(world):
    c = world["client"]
    r = c.post(
        "/v1/staff",
        json={"email": "z@firm-a.example.test", "display_name": "Z", "role": "admin"},
        headers=world["owner"],
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_role"
    r = c.post(
        "/v1/staff",
        json={"email": "ari@firm-a.example.test", "display_name": "Ari", "role": "approver"},
        headers=world["owner"],
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "staff_exists"


def test_the_last_owner_stays(world):
    c = world["client"]
    me = c.get("/v1/auth/me", headers=world["owner"]).json()["staff"]["id"]
    r = c.patch(f"/v1/staff/{me}", json={"role": "approver"}, headers=world["owner"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "last_owner"
    r = c.patch(f"/v1/staff/{me}", json={"disabled": True}, headers=world["owner"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "cannot_disable_self"
    assert c.get("/v1/auth/me", headers=world["owner"]).json()["role"] == "owner"


def test_expired_invitation_is_recovered_by_the_owner(world):
    c = world["client"]
    out = c.post(
        "/v1/staff",
        json={"email": "late@firm-a.example.test", "display_name": "Late Larkin", "role": "preparer"},
        headers=world["owner"],
    ).json()
    old = out["invitation"]["token"]
    Session = c.app.state.persistora.Session
    with Session() as s:
        s.execute(
            update(StaffAccount)
            .where(StaffAccount.id == out["id"])
            .values(invite_expires_at=utcnow() - timedelta(minutes=1))
        )
        s.commit()
    r = c.post("/v1/auth/invitation", json={"token": old})
    assert r.status_code == 404 and r.json()["error"]["code"] == "invitation_expired"
    assert "owner" in r.json()["error"]["message"] and "Team page" in r.json()["error"]["message"]
    team = {t["email"]: t for t in c.get("/v1/staff", headers=world["owner"]).json()["data"]}
    assert team["late@firm-a.example.test"]["state"] == "invitation_expired"

    again = c.post(f"/v1/staff/{out['id']}/invitation", json={}, headers=world["owner"])
    assert again.status_code == 201
    new = again.json()["invitation"]["token"]
    assert c.post("/v1/auth/invitation", json={"token": old}).status_code == 404
    info = c.post("/v1/auth/invitation", json={"token": new}).json()
    assert (info["role"], info["tenant"]) == ("preparer", "firm-a")
    accept(c, new)


# --- roles -------------------------------------------------------------------------------------


def test_a_preparer_corrects_but_cannot_approve_export_or_delete(world):
    c, pat = world["client"], world["pat"]
    bid = world["bakery_batch"]
    ext = world["bakery_items"][MISSED]["extraction_id"]
    r = c.post(f"/v1/extractions/{ext}/review/corrections", json={"changes": {"tax": "8.00"}}, headers=pat)
    assert r.status_code == 200, r.text
    assert r.json()["history"][-1]["reviewer"] == "Pat Preparer"

    r = c.post(f"/v1/extractions/{ext}/review/approve", json={"acknowledge_issues": True}, headers=pat)
    assert r.status_code == 403
    err = r.json()["error"]
    assert err["code"] == "permission_denied" and "approver" in err["message"]
    assert err["details"] == {"role": "preparer", "permission": "review.approve"}

    assert c.post(f"/v1/batches/{bid}/exports", json={}, headers=pat).status_code == 403
    assert c.get(f"/v1/batches/{bid}/export", headers=pat).status_code == 403
    assert c.get(f"/v1/exports/{world['exports'][bid]}/download", headers=pat).status_code == 403
    assert c.get(f"/v1/extractions/{ext}/review/export", headers=pat).status_code == 403
    assert c.delete(f"/v1/batches/{bid}", headers=pat).status_code == 403
    assert c.delete(f"/v1/extractions/{ext}", headers=pat).status_code == 403
    assert c.post("/v1/clients", json={"name": "New"}, headers=pat).status_code == 403
    assert c.patch(f"/v1/clients/{world['bakery']}", json={"name": "X"}, headers=pat).status_code == 403

    # ...but sees what is ready to export and the export history of its client
    assert c.get(f"/v1/batches/{bid}/export/summary", headers=pat).status_code == 200
    hist = c.get("/v1/exports", headers=pat).json()["data"]
    assert [h["batch_id"] for h in hist] == [bid]
    # and uploads to its client's batch
    assert add(c, bid, "invoice_review_demo.pdf", headers=pat).status_code in (200, 201)


def test_an_approver_approves_and_exports_inside_its_client(world):
    c, ari = world["client"], world["ari"]
    bid = world["bakery_batch"]
    ext = world["bakery_items"][MISSED]["extraction_id"]
    r = c.post(f"/v1/extractions/{ext}/review/approve", json={"acknowledge_issues": True}, headers=ari)
    assert r.status_code == 200, r.text
    assert r.json()["approval"]["reviewer"] == "Ari Approver" and r.json()["approval"]["reviewer_verified"]
    r = c.post(f"/v1/batches/{bid}/exports", json={"allow_repeat": True}, headers=ari)
    assert r.status_code == 201, r.text
    assert r.json()["client_id"] == world["bakery"]
    d = c.get(r.json()["download_url"], headers=ari)
    assert d.status_code == 200 and d.content.count(b"\n") >= 2
    # an approver may not manage the team, nor create clients when limited to some clients
    assert c.get("/v1/staff", headers=ari).status_code == 403
    r = c.post("/v1/clients", json={"name": "Approver's new client"}, headers=ari)
    assert r.status_code == 403 and r.json()["error"]["code"] == "client_access_required"


# --- client-level access -----------------------------------------------------------------------


def test_client_limited_staff_see_only_their_clients(world):
    c, ari = world["client"], world["ari"]
    dental_ext = world["dental_items"][DEMO]["extraction_id"]
    dental_doc = world["dental_items"][DEMO]["document_id"]
    bakery_doc = world["bakery_items"][DEMO]["document_id"]

    assert [x["id"] for x in c.get("/v1/clients", headers=ari).json()["data"]] == [world["bakery"]]
    assert [b["id"] for b in c.get("/v1/batches", headers=ari).json()["data"]] == [world["bakery_batch"]]
    docs = {d["id"] for d in c.get("/v1/documents?limit=100", headers=ari).json()["data"]}
    assert bakery_doc in docs and dental_doc not in docs and world["loose_doc"] not in docs
    exts = {e["document_id"] for e in c.get("/v1/extractions?limit=100", headers=ari).json()["data"]}
    assert exts <= docs

    hidden = [
        ("GET", f"/v1/clients/{world['dental']}"),
        ("GET", f"/v1/batches?client_id={world['dental']}"),
        ("GET", f"/v1/batches/{world['dental_batch']}"),
        ("GET", f"/v1/batches/{world['loose_batch']}"),
        ("GET", f"/v1/batches/{world['dental_batch']}/export/summary"),
        ("GET", f"/v1/documents/{dental_doc}"),
        ("GET", f"/v1/documents/{dental_doc}/content"),
        ("GET", f"/v1/documents/{dental_doc}/pages/1/image"),
        ("GET", f"/v1/documents/{world['loose_doc']}"),
        ("GET", f"/v1/extractions/{dental_ext}"),
        ("GET", f"/v1/extractions/{dental_ext}/result"),
        ("GET", f"/v1/extractions/{dental_ext}/review"),
        ("GET", f"/v1/exports/{world['exports'][world['dental_batch']]}"),
        ("GET", f"/v1/exports/{world['exports'][world['dental_batch']]}/download"),
    ]
    for method, path in hidden:
        r = c.request(method, path, headers=ari)
        assert r.status_code == 404, (path, r.status_code)
        # the same request from the firm's owner works: the 404 comes from the client limit
        assert c.request(method, path, headers=world["owner"]).status_code == 200, path
    r = c.post(f"/v1/extractions/{dental_ext}/review/approve", json={"acknowledge_issues": True}, headers=ari)
    assert r.status_code == 404
    r = c.post(
        f"/v1/extractions/{dental_ext}/review/corrections", json={"changes": {"tax": "1"}}, headers=ari
    )
    assert r.status_code == 404
    assert c.post(f"/v1/batches/{world['dental_batch']}/exports", json={}, headers=ari).status_code == 404
    assert add(c, world["dental_batch"], MISSED, headers=ari).status_code == 404
    assert (
        c.post("/v1/batches", json={"name": "x", "client_id": world["dental"]}, headers=ari).status_code
        == 404
    )
    r = c.post("/v1/batches", json={"name": "x"}, headers=ari)
    assert r.status_code == 403 and r.json()["error"]["code"] == "client_access_required"
    r = c.post("/v1/documents", files={"file": ("x.pdf", load_fixture(DEMO))}, headers=ari)
    assert r.status_code == 403
    r = c.patch(f"/v1/batches/{world['bakery_batch']}", json={"client_id": world["dental"]}, headers=ari)
    assert r.status_code == 404  # cannot move its batch to a client it does not see
    hist = {h["client_id"] for h in c.get("/v1/exports?limit=100", headers=ari).json()["data"]}
    assert hist == {world["bakery"]}
    steps = {s["id"]: s for s in c.get("/v1/onboarding", headers=ari).json()["steps"]}
    assert steps["add_client"]["detail"] == "1 client(s)"


def test_staff_with_every_client_see_the_whole_firm_and_nothing_of_another(world):
    c, pia = world["client"], world["pia"]
    ids = {b["id"] for b in c.get("/v1/batches?limit=100", headers=pia).json()["data"]}
    assert {world["bakery_batch"], world["dental_batch"], world["loose_batch"]} <= ids
    assert world["b_batch"] not in ids
    assert c.get(f"/v1/batches/{world['b_batch']}", headers=pia).status_code == 404
    assert c.get(f"/v1/clients/{world['other_client']}", headers=world["owner"]).status_code == 404
    b_ext = world["b_items"][DEMO]["extraction_id"]
    assert c.get(f"/v1/extractions/{b_ext}/review", headers=world["owner"]).status_code == 404


def test_access_changes_apply_on_the_next_request(world):
    c, owner = world["client"], world["owner"]
    pia_id = world["pia_acct"]["id"]
    r = c.patch(f"/v1/staff/{pia_id}", json={"client_ids": [world["dental"]]}, headers=owner)
    assert r.status_code == 200 and r.json()["all_clients"] is False
    ids = [b["id"] for b in c.get("/v1/batches", headers=world["pia"]).json()["data"]]
    assert ids == [world["dental_batch"]]
    r = c.patch(f"/v1/staff/{pia_id}", json={"role": "approver", "all_clients": True}, headers=owner)
    assert r.json()["role"] == "approver" and r.json()["all_clients"] is True
    assert "review.approve" in c.get("/v1/auth/me", headers=world["pia"]).json()["permissions"]
    r = c.patch(f"/v1/staff/{pia_id}", json={"all_clients": False, "client_ids": []}, headers=owner)
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_clients"
    r = c.patch(f"/v1/staff/{pia_id}", json={"disabled": True}, headers=owner)
    assert r.json()["state"] == "disabled"
    assert c.get("/v1/auth/me", headers=world["pia"]).status_code == 401


def test_api_keys_keep_full_access(world):
    c = world["client"]
    ids = {b["id"] for b in c.get("/v1/batches?limit=100", headers=KEY_A).json()["data"]}
    assert {world["bakery_batch"], world["dental_batch"], world["loose_batch"]} <= ids
    r = c.get(f"/v1/batches/{world['dental_batch']}/export", headers=KEY_A)
    assert r.status_code == 200
    assert len(c.get("/v1/exports?limit=100", headers=KEY_A).json()["data"]) >= 3


def test_onboarding_checklist_for_the_owner(world):
    out = world["client"].get("/v1/onboarding", headers=world["owner"]).json()
    steps = {s["id"]: s["done"] for s in out["steps"]}
    assert steps == {
        "invite_team": True,
        "add_client": True,
        "upload_batch": True,
        "review": True,
        "approve": True,
        "export": True,
    }


# --- upgrade from Phase 2 (migration 0006) -------------------------------------------------------


def test_upgrade_keeps_existing_staff_able_to_do_what_they_did(tmp_path):
    """Staff and export records made by the Phase 2 schema (0006): after 0007 every account is an
    approver with every client, and each export record knows its batch's client."""
    from alembic import command
    from alembic.config import Config

    import persistora_extract.db as dbmod

    url = f"sqlite:///{(tmp_path / 'up.db').as_posix()}"
    cfg = Config()
    cfg.set_main_option("script_location", str(dbmod.Path(dbmod.__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0006")
    eng = create_engine(url)
    now = "2026-12-01 10:00:00"
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO staff_accounts (id, tenant_id, email, display_name, password_hash, created_at) "
                "VALUES ('stf_old', 'firm-a', 'dana@firm-a.example.test', 'Dana', 'scrypt$x', :now)"
            ),
            {"now": now},
        )
        conn.execute(
            text(
                "INSERT INTO clients (id, tenant_id, name, name_key, created_at, updated_at) "
                "VALUES ('cli_a', 'firm-a', 'Bakery', 'bakery', :now, :now)"
            ),
            {"now": now},
        )
        conn.execute(
            text(
                "INSERT INTO batches (id, tenant_id, client_id, name, template, created_at, updated_at) "
                "VALUES ('bat_a', 'firm-a', 'cli_a', 'Nov', 'invoice', :now, :now)"
            ),
            {"now": now},
        )
        for rid, batch in (("exp_kept", "'bat_a'"), ("exp_gone", "NULL")):
            conn.execute(
                text(
                    "INSERT INTO export_records (id, tenant_id, batch_id, batch_name, profile, filename, rows, "
                    "excluded, sha256, size_bytes, items, repeated, source, downloads, created_at) "
                    f"VALUES ('{rid}', 'firm-a', {batch}, 'Nov', 'approved', 'f.csv', 1, 0, 'x', 1, '[]', '[]', "
                    "'export', 1, :now)"
                ),
                {"now": now},
            )
    migrate(url)
    with eng.connect() as conn:
        row = conn.execute(text("SELECT role, all_clients, invited_by FROM staff_accounts")).one()
        assert (row[0], bool(row[1]), row[2]) == ("approver", True, None)
        clients = dict(conn.execute(text("SELECT id, client_id FROM export_records")).all())
        assert clients == {"exp_kept": "cli_a", "exp_gone": None}
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0007"
    eng.dispose()
