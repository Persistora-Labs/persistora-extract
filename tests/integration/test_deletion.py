"""Deleting batches and clients, and a batch whose document was deleted."""

from tests.conftest import load_fixture
from tests.integration.test_batches import CLEAN, DEMO, add, by_name, wait_batch
from tests.integration.test_clients import two_tenants  # noqa: F401 - pytest fixture


def test_a_deleted_document_shows_as_removed_not_failed(client):
    bid = client.post("/v1/batches", json={"name": "November"}).json()["id"]
    add(client, bid, CLEAN)
    add(client, bid, DEMO)
    item = by_name(wait_batch(client, bid))[CLEAN]

    assert client.delete(f"/v1/documents/{item['document_id']}").status_code == 204
    b = client.get(f"/v1/batches/{bid}").json()
    assert b["counts"]["failed"] == 0 and b["counts"]["removed"] == 1 and b["counts"]["files"] == 2
    removed = by_name(b)[CLEAN]
    assert removed["state"] == "removed" and removed["queue"] == "removed"
    assert [i["filename"] for i in b["items"]][-1] == CLEAN  # listed last: nothing left to do
    assert b["next_item_id"] == by_name(b)[DEMO]["id"]
    summary = client.get(f"/v1/batches/{bid}/export/summary").json()
    assert {"filename": CLEAN, "reason": "document deleted"}.items() <= next(
        e for e in summary["excluded"] if e["filename"] == CLEAN
    ).items()


def test_delete_a_batch_with_its_files(client):
    bid = client.post("/v1/batches", json={"name": "November"}).json()["id"]
    other = client.post("/v1/batches", json={"name": "December"}).json()["id"]
    add(client, bid, CLEAN)
    add(client, bid, "program.exe")  # refused at upload: an item without a document
    kept = add(client, other, CLEAN).json()
    b = wait_batch(client, bid)
    wait_batch(client, other)
    item = by_name(b)[CLEAN]
    single = client.post("/v1/documents", files={"file": ("single.pdf", load_fixture(DEMO))}).json()

    assert client.delete(f"/v1/batches/{bid}").status_code == 204
    assert client.get(f"/v1/batches/{bid}").status_code == 404
    assert client.get(f"/v1/documents/{item['document_id']}").status_code == 404
    assert client.get(f"/v1/extractions/{item['extraction_id']}").status_code == 404
    assert client.delete(f"/v1/batches/{bid}").status_code == 404

    # Other batches and documents uploaded on their own are not touched.
    assert [x["id"] for x in client.get("/v1/batches").json()["data"]] == [other]
    after = client.get(f"/v1/batches/{other}").json()
    assert after["counts"]["files"] == 1 and after["items"][0]["state"] == "not_reviewed"
    assert client.get(f"/v1/documents/{kept['document_id']}").status_code == 200
    assert client.get(f"/v1/documents/{single['id']}").status_code == 200


def test_delete_a_batch_while_files_are_processing(client_no_worker):
    client = client_no_worker
    bid = client.post("/v1/batches", json={"name": "November"}).json()["id"]
    item = add(client, bid, CLEAN).json()
    assert item["state"] == "processing"
    assert client.delete(f"/v1/batches/{bid}").status_code == 204
    assert client.get(f"/v1/extractions/{item['extraction_id']}").status_code == 404


def test_delete_a_client_only_when_it_has_no_batches(client):
    cid = client.post("/v1/clients", json={"name": "Juniper Street Bakery"}).json()["id"]
    bid = client.post("/v1/batches", json={"name": "November", "client_id": cid}).json()["id"]

    r = client.delete(f"/v1/clients/{cid}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "client_has_batches"
    assert r.json()["error"]["details"] == {"batches": 1}
    assert client.get(f"/v1/clients/{cid}").status_code == 200

    assert client.delete(f"/v1/batches/{bid}").status_code == 204
    assert client.delete(f"/v1/clients/{cid}").status_code == 204
    assert client.get(f"/v1/clients/{cid}").status_code == 404
    assert client.delete(f"/v1/clients/{cid}").status_code == 404
    # The name is free again.
    assert client.post("/v1/clients", json={"name": "Juniper Street Bakery"}).status_code == 201


def test_deletes_stay_inside_their_tenant(two_tenants):  # noqa: F811
    client, acme, globex = two_tenants
    cid = client.post("/v1/clients", json={"name": "Acme client"}, headers=acme).json()["id"]
    bid = client.post("/v1/batches", json={"name": "acme"}, headers=acme).json()["id"]
    assert client.delete(f"/v1/batches/{bid}", headers=globex).status_code == 404
    assert client.delete(f"/v1/clients/{cid}", headers=globex).status_code == 404
    assert client.get(f"/v1/batches/{bid}", headers=acme).status_code == 200
    assert client.get(f"/v1/clients/{cid}", headers=acme).status_code == 200
