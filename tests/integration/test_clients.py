"""Clients over the API: create, list, update, batches per client, and tenant isolation."""

from pathlib import Path

import pytest

from persistora_extract.config import Settings
from tests.conftest import fresh_test_database, make_client
from tests.integration.test_batches import add, wait_batch

ACCEPTANCE = Path(__file__).resolve().parents[1] / "fixtures" / "acceptance"
LARKSPUR = "01_larkspur-print_LPP-2041.pdf"


def file(name: str) -> bytes:
    return (ACCEPTANCE / name).read_bytes()


def test_create_read_list_and_update_a_client(client):
    r = client.post(
        "/v1/clients",
        json={"name": "  Juniper Street Bakery ", "accounting_system": "Xero", "default_currency": "usd"},
    )
    assert r.status_code == 201, r.text
    c = r.json()
    assert r.headers["Location"] == f"/v1/clients/{c['id']}"
    assert c["id"].startswith("cli_") and c["name"] == "Juniper Street Bakery"
    assert c["accounting_system"] == "Xero" and c["default_currency"] == "USD" and c["batches"] == 0

    # Names are unique inside the tenant, ignoring case and extra spaces.
    r = client.post("/v1/clients", json={"name": "juniper  street BAKERY"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "client_exists"
    assert r.json()["error"]["details"]["client_id"] == c["id"]

    for bad in (
        {"name": ""},
        {"name": "   "},
        {"name": "X", "default_currency": "dollars"},
        {"name": "X", "extra": 1},
    ):
        assert client.post("/v1/clients", json=bad).status_code == 422, bad

    other = client.post("/v1/clients", json={"name": "Maple Ridge Cafe"}).json()
    assert other["accounting_system"] is None and other["default_currency"] is None
    listed = client.get("/v1/clients").json()
    assert [x["name"] for x in listed["data"]] == ["Maple Ridge Cafe", "Juniper Street Bakery"]
    page = client.get("/v1/clients?limit=1").json()
    assert page["has_more"] is True
    nxt = client.get(f"/v1/clients?limit=1&cursor={page['next_cursor']}").json()
    assert [x["id"] for x in nxt["data"]] == [c["id"]]

    # PATCH changes only what is sent; null clears an optional field.
    r = client.patch(f"/v1/clients/{c['id']}", json={"default_currency": None})
    assert r.status_code == 200 and r.json()["default_currency"] is None
    assert r.json()["accounting_system"] == "Xero" and r.json()["name"] == "Juniper Street Bakery"
    r = client.patch(f"/v1/clients/{c['id']}", json={"name": "Juniper St. Bakery", "default_currency": "eur"})
    assert r.json()["name"] == "Juniper St. Bakery" and r.json()["default_currency"] == "EUR"
    r = client.patch(f"/v1/clients/{other['id']}", json={"name": "JUNIPER ST. BAKERY"})
    assert r.status_code == 409
    assert client.patch(f"/v1/clients/{c['id']}", json={"name": None}).status_code == 422
    assert client.get(f"/v1/clients/{c['id']}").json()["name"] == "Juniper St. Bakery"
    assert client.get("/v1/clients/cli_000000000000000000000000").status_code == 404


def test_batches_belong_to_a_client_and_old_batches_keep_working(client):
    c = client.post("/v1/clients", json={"name": "Juniper Street Bakery"}).json()
    legacy = client.post("/v1/batches", json={"name": "Before clients"}).json()
    assert legacy["client_id"] is None and legacy["client"] is None
    nov = client.post("/v1/batches", json={"name": "November", "client_id": c["id"]}).json()
    assert nov["client_id"] == c["id"] and nov["client"]["name"] == "Juniper Street Bakery"

    r = client.post("/v1/batches", json={"name": "x", "client_id": "cli_000000000000000000000000"})
    assert r.status_code == 404

    # A batch without a client works as before: upload, process, approve, export.
    item = add(client, legacy["id"], LARKSPUR, file(LARKSPUR)).json()
    b = wait_batch(client, legacy["id"])
    assert b["items"][0]["state"] == "not_reviewed"
    assert b["items"][0]["duplicates"]["likely"] == 0
    r = client.post(
        f"/v1/extractions/{item['extraction_id']}/review/approve",
        json={"reviewer": "Dana", "acknowledge_issues": True},
    )
    assert r.status_code == 200, r.text
    assert client.get(f"/v1/batches/{legacy['id']}/export").status_code == 200

    assert [x["id"] for x in client.get(f"/v1/batches?client_id={c['id']}").json()["data"]] == [nov["id"]]
    assert [x["id"] for x in client.get("/v1/batches?client_id=none").json()["data"]] == [legacy["id"]]
    assert client.get("/v1/batches?client_id=cli_000000000000000000000000").status_code == 404
    assert client.get(f"/v1/clients/{c['id']}").json()["batches"] == 1

    # An old batch can be put under a client later; its files and approvals stay.
    r = client.patch(f"/v1/batches/{legacy['id']}", json={"client_id": c["id"]})
    assert r.status_code == 200 and r.json()["client"]["id"] == c["id"]
    assert r.json()["items"][0]["state"] == "approved"
    assert client.get(f"/v1/clients/{c['id']}").json()["batches"] == 2
    r = client.patch(f"/v1/batches/{legacy['id']}", json={"name": "October", "client_id": None})
    assert r.json()["name"] == "October" and r.json()["client_id"] is None
    assert client.patch(f"/v1/batches/{legacy['id']}", json={"name": " "}).status_code == 422


@pytest.fixture
def two_tenants(tmp_path):
    s = Settings(
        data_dir=tmp_path,
        database_url=fresh_test_database(),
        auth_enabled=True,
        api_keys="acme:key-acme-123456,globex:key-globex-123456",
        isolation="thread",
        worker_threads=1,
        poll_interval_seconds=0.05,
        rate_limit_per_minute=10_000,
        cors_origins="",
        _env_file=None,
    )
    with make_client(s) as client:
        yield (
            client,
            {"Authorization": "Bearer key-acme-123456"},
            {"Authorization": "Bearer key-globex-123456"},
        )


def test_clients_batches_and_duplicates_stay_inside_their_tenant(two_tenants):
    client, acme, globex = two_tenants
    # No key, or a wrong one: nothing is readable.
    assert client.get("/v1/clients").status_code == 401
    assert client.post("/v1/clients", json={"name": "x"}, headers={"X-API-Key": "nope"}).status_code == 401

    ca = client.post("/v1/clients", json={"name": "Juniper Street Bakery"}, headers=acme).json()
    # The same name in another tenant is another client: names are not a boundary or a key.
    cg = client.post("/v1/clients", json={"name": "Juniper Street Bakery"}, headers=globex)
    assert cg.status_code == 201
    cg = cg.json()
    assert cg["id"] != ca["id"]

    assert [c["id"] for c in client.get("/v1/clients", headers=globex).json()["data"]] == [cg["id"]]
    assert client.get(f"/v1/clients/{ca['id']}", headers=globex).status_code == 404
    assert client.patch(f"/v1/clients/{ca['id']}", json={"name": "taken"}, headers=globex).status_code == 404
    assert client.get(f"/v1/batches?client_id={ca['id']}", headers=globex).status_code == 404
    # A batch cannot be created under, or moved to, another tenant's client.
    r = client.post("/v1/batches", json={"name": "x", "client_id": ca["id"]}, headers=globex)
    assert r.status_code == 404
    gb = client.post("/v1/batches", json={"name": "g", "client_id": cg["id"]}, headers=globex).json()
    assert (
        client.patch(f"/v1/batches/{gb['id']}", json={"client_id": ca["id"]}, headers=globex).status_code
        == 404
    )

    # The same invoice in both tenants is never reported as a duplicate across them.
    ab = client.post("/v1/batches", json={"name": "a", "client_id": ca["id"]}, headers=acme).json()
    ai = add(client, ab["id"], LARKSPUR, file(LARKSPUR), headers=acme).json()
    gi = add(client, gb["id"], LARKSPUR, file(LARKSPUR), headers=globex).json()
    wait_batch(client, ab["id"], headers=acme)
    g = wait_batch(client, gb["id"], headers=globex)
    assert g["items"][0]["duplicates"]["likely"] == 0
    rev = client.get(f"/v1/extractions/{gi['extraction_id']}/review", headers=globex).json()
    assert rev["duplicates"] == []
    # Nor can a decision name another tenant's invoice.
    r = client.post(
        f"/v1/extractions/{gi['extraction_id']}/review/duplicates",
        json={
            "other_extraction_id": ai["extraction_id"],
            "decision": "duplicate",
            "reason": "x",
            "reviewer": "Eve",
        },
        headers=globex,
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_a_duplicate_match"
    # Results, reviews and exports of the other tenant answer 404.
    for path in (
        f"/v1/extractions/{ai['extraction_id']}/review",
        f"/v1/extractions/{ai['extraction_id']}/result",
        f"/v1/batches/{ab['id']}/export?profile=accounting",
        f"/v1/batches/{ab['id']}/export/summary?profile=accounting",
        f"/v1/documents/{ai['document_id']}/content",
        f"/v1/documents/{ai['document_id']}/pages/1/image",
        f"/v1/extractions/{ai['extraction_id']}/export?format=csv",
        f"/v1/extractions/{ai['extraction_id']}/review/export?format=csv",
        f"/v1/batches/{ab['id']}/export",
    ):
        assert client.get(path, headers=globex).status_code == 404, path
    # The page preview exists for its own tenant, so the 404 above is the boundary, not a missing file.
    assert client.get(f"/v1/documents/{ai['document_id']}/pages/1/image", headers=acme).status_code == 200
    r = client.post(
        f"/v1/extractions/{ai['extraction_id']}/review/corrections",
        json={"changes": {"account_code": "6100"}},
        headers=globex,
    )
    assert r.status_code == 404
