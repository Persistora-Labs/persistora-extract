import csv
import io
import json
import re

import pytest
from typer.testing import CliRunner

from persistora_extract import __version__
from persistora_extract.cli import app
from persistora_extract.config import get_settings
from tests.conftest import FIXTURES, expected

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for k in list(__import__("os").environ):
        if k.startswith("PERSISTORA_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("PERSISTORA_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_version():
    r = runner.invoke(app, ["version"])
    assert r.exit_code == 0 and __version__ in r.stdout


def test_extract_template_json_data_csv(tmp_path):
    pdf = str(FIXTURES / "invoice.pdf")
    truth = expected("invoice.expected.json")
    r = runner.invoke(app, ["extract", pdf, "--template", "invoice"])
    assert r.exit_code == 0, r.output
    result = json.loads(r.stdout)
    assert result["data"]["invoice_number"] == truth["invoice_number"]
    assert result["validation"]["schema_valid"] is True

    r = runner.invoke(app, ["extract", pdf, "-t", "invoice", "--format", "data"])
    assert json.loads(r.stdout)["total_amount"] == truth["total_amount"]

    out = tmp_path / "out.csv"
    r = runner.invoke(app, ["extract", pdf, "-t", "invoice", "--format", "csv", "-o", str(out)])
    assert r.exit_code == 0
    rows = {row["field"]: row for row in csv.DictReader(io.StringIO(out.read_text(encoding="utf-8-sig")))}
    assert rows["invoice_number"]["value"] == truth["invoice_number"]


def test_extract_custom_schema_and_strict_mode(tmp_path):
    schema = tmp_path / "schema.json"
    schema.write_text(
        json.dumps(
            {
                "type": "object",
                "properties": {"invoice_number": {"type": "string"}, "total_amount": {"type": "number"}},
            }
        )
    )
    rules = tmp_path / "rules.json"
    # An impossible rule (total + total == total) must fail and trigger exit code 3 under --strict.
    rules.write_text(
        json.dumps(
            [
                {
                    "id": "bad",
                    "type": "sum",
                    "terms": [{"field": "total_amount"}, {"field": "total_amount"}],
                    "equals": "total_amount",
                }
            ]
        )
    )
    pdf = str(FIXTURES / "invoice.pdf")
    ok = runner.invoke(app, ["extract", pdf, "--schema", str(schema)])
    assert ok.exit_code == 0, ok.output
    strict = runner.invoke(app, ["extract", pdf, "--schema", str(schema), "--rules", str(rules), "--strict"])
    assert strict.exit_code == 3


def test_parse_text_and_json():
    r = runner.invoke(app, ["parse", str(FIXTURES / "invoice.txt"), "--format", "text"])
    assert r.exit_code == 0 and "MG-3301" in r.stdout
    r = runner.invoke(app, ["parse", str(FIXTURES / "invoice.pdf"), "--layout"])
    out = json.loads(r.stdout)
    assert out["document"]["page_count"] == 1
    assert out["document"]["pages"][0]["lines"][0]["bbox"]


@pytest.mark.parametrize(
    "args,code",
    [
        (["extract", "missing.pdf", "-t", "invoice"], 2),
        (["extract", str(FIXTURES / "invoice.pdf")], 2),
        (["extract", str(FIXTURES / "program.exe"), "-t", "invoice"], 2),
        (["extract", str(FIXTURES / "corrupt.pdf"), "-t", "invoice"], 1),
        (["extract", str(FIXTURES / "invoice.pdf"), "-t", "nope"], 2),
        (["extract", str(FIXTURES / "invoice.pdf"), "-t", "invoice", "-p", "openai"], 2),
    ],
)
def test_error_exit_codes(args, code):
    r = runner.invoke(app, args)
    assert r.exit_code == code, r.output


def test_templates_and_keys_and_db():
    r = runner.invoke(app, ["templates", "list"])
    assert r.exit_code == 0 and "invoice" in r.stdout and "purchase_order" in r.stdout
    r = runner.invoke(app, ["templates", "show", "receipt"])
    assert json.loads(r.stdout)["name"] == "receipt"
    assert runner.invoke(app, ["db", "upgrade"]).exit_code == 0
    r = runner.invoke(app, ["keys", "create", "--tenant", "acme"])
    assert r.exit_code == 0 and r.stdout.strip().startswith("pex_")
    assert runner.invoke(app, ["keys", "create", "--tenant", "../x"]).exit_code == 2


def test_keys_list_and_revoke_blocks_requests():
    from fastapi.testclient import TestClient

    from persistora_extract.api.app import create_app
    from persistora_extract.config import Settings

    key = runner.invoke(app, ["keys", "create", "--tenant", "acme", "--name", "ci"]).stdout.strip()
    listing = runner.invoke(app, ["keys", "list"])
    assert listing.exit_code == 0 and "acme" in listing.stdout and key[:8] in listing.stdout
    assert key not in listing.stdout  # the secret itself is never shown
    key_id = listing.stdout.split("\t", 1)[0]

    settings = Settings(auth_enabled=True, worker_enabled=False)
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        headers = {"Authorization": f"Bearer {key}"}
        assert client.get("/v1/documents", headers=headers).status_code == 200
        r = runner.invoke(app, ["keys", "revoke", key_id])
        assert r.exit_code == 0 and "revoked" in r.stdout
        assert client.get("/v1/documents", headers=headers).status_code == 401
    assert runner.invoke(app, ["keys", "revoke", "key_missing"]).exit_code == 2


def test_staff_roles_from_the_command_line():
    """The operator invites a firm's owner, sets roles after an upgrade and limits clients."""
    from persistora_extract.db import Client, make_engine, make_session_factory

    r = runner.invoke(
        app, ["staff", "invite", "--tenant", "firm-a", "--email", "o@firm-a.example.test", "--name", "Olivia"]
    )
    plain = re.sub(r"\x1b\[[0-9;]*m", "", r.output)  # CI may colour Typer's usage text
    assert r.exit_code == 2 and "--role" in plain  # the role is required
    r = runner.invoke(
        app,
        [
            "staff",
            "invite",
            "--tenant",
            "firm-a",
            "--email",
            "o@firm-a.example.test",
            "--name",
            "Olivia",
            "--role",
            "owner",
        ],
    )
    assert r.exit_code == 0, r.output
    assert "/invite/#token=pinv_" in r.stdout
    r = runner.invoke(
        app,
        [
            "staff",
            "invite",
            "--tenant",
            "firm-a",
            "--email",
            "p@firm-a.example.test",
            "--name",
            "Pat",
            "--role",
            "boss",
        ],
    )
    assert r.exit_code != 0

    settings = get_settings()
    Session = make_session_factory(make_engine(settings.resolved_database_url))
    with Session() as s:
        s.add(
            Client(
                id="cli_bakery",
                tenant_id="firm-a",
                name="Juniper Street Bakery",
                name_key="juniper street bakery",
            )
        )
        s.commit()
    r = runner.invoke(
        app,
        [
            "staff",
            "invite",
            "--tenant",
            "firm-a",
            "--email",
            "p@firm-a.example.test",
            "--name",
            "Pat",
            "--role",
            "preparer",
            "--client",
            "Juniper Street Bakery",
        ],
    )
    assert r.exit_code == 0, r.output
    listing = runner.invoke(app, ["staff", "list"]).stdout
    assert "owner\tall clients" in listing and "preparer\tcli_bakery" in listing

    assert runner.invoke(app, ["staff", "set-role", "p@firm-a.example.test", "approver"]).exit_code == 0
    assert runner.invoke(app, ["staff", "set-clients", "p@firm-a.example.test", "--all"]).exit_code == 0
    assert "approver\tall clients" in runner.invoke(app, ["staff", "list"]).stdout
    r = runner.invoke(app, ["staff", "set-role", "o@firm-a.example.test", "preparer"])
    assert r.exit_code != 0 and "owner" in r.output  # the firm keeps an owner
    assert runner.invoke(app, ["staff", "set-clients", "p@firm-a.example.test"]).exit_code == 2
