"""deploy/aws-lightsail/server/opscheck.py against a real server process: the checks update.sh
and restore.sh run inside the container (revision, sample extraction, restore verification,
queue and disk status). Fed on stdin, as the scripts do."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from tests.conftest import load_fixture

ROOT = Path(__file__).resolve().parents[2]
OPSCHECK = ROOT / "deploy" / "aws-lightsail" / "server" / "opscheck.py"
KEY = "ops-key-1234567890abcdef"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def opscheck(command: str, env: dict[str, str], **extra: str) -> tuple[int, str]:
    with OPSCHECK.open("rb") as script:
        p = subprocess.run(
            [sys.executable, "-", command],
            stdin=script,
            env={**env, **extra},
            capture_output=True,
            timeout=300,
        )
    return p.returncode, p.stdout.decode()


@pytest.mark.slow
def test_opscheck_on_a_real_server(tmp_path):
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("PERSISTORA_")}
    env.update(
        PERSISTORA_DATA_DIR=str(tmp_path / "data"),
        PERSISTORA_API_KEYS=f"firm:{KEY}",
        OPSCHECK_URL=f"http://127.0.0.1:{port}",
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "persistora_extract.cli", "serve", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=tmp_path,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            try:
                if httpx.get(f"{base}/ready", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            assert proc.poll() is None, "server exited"
            time.sleep(0.2)
        else:
            raise AssertionError("server did not become ready")

        code, text = opscheck("revision", env)
        assert code == 0 and text.strip().startswith("0005"), text

        # The sample extraction leaves nothing behind: no document, a revoked key.
        code, text = opscheck("smoke", env)
        report = json.loads(text)
        assert code == 0 and report["ok"], report
        assert report["steps"]["result"] == {"invoice_number": "A70786", "total_amount": 3273.58}
        assert report["steps"]["cleanup"] == 204
        assert KEY not in text
        code, text = opscheck("verify", env)
        assert json.loads(text)["counts"]["documents"] == 0
        from sqlalchemy import create_engine
        from sqlalchemy import text as sql

        engine = create_engine(f"sqlite:///{(tmp_path / 'data' / 'persistora.db').as_posix()}")
        with engine.connect() as conn:
            keys = conn.execute(sql("SELECT tenant_id, revoked_at FROM api_keys")).all()
        engine.dispose()
        assert len(keys) == 1 and keys[0][0] == "deploy-smoke" and keys[0][1] is not None

        # A customer's approved invoice: verify finds the file, the result and the approval.
        h = {"Authorization": f"Bearer {KEY}"}
        with httpx.Client(base_url=base, headers=h, timeout=60) as api:
            doc = api.post(
                "/v1/documents", files={"file": ("invoice.pdf", load_fixture("invoice.pdf"))}
            ).json()
            ext = api.post("/v1/extractions", json={"document_id": doc["id"], "template": "invoice"}).json()
            for _ in range(600):
                if api.get(f"/v1/extractions/{ext['id']}").json()["status"] == "succeeded":
                    break
                time.sleep(0.2)
            r = api.post(
                f"/v1/extractions/{ext['id']}/review/approve",
                json={"reviewer": "Ops test", "acknowledge_issues": True},
            )
            assert r.status_code == 200, r.text
        code, text = opscheck("verify", env)
        counts = json.loads(text)["counts"]
        assert code == 0, text
        assert counts["documents"] == 1 and counts["approvals"] == 1 and counts["source_files_missing"] == 0
        assert counts["extractions"] == {"succeeded": 1}
        assert "invoice.pdf" not in text  # counts only, never names

        code, text = opscheck("status", env)
        assert code == 0 and json.loads(text)["queued"] == 0, text
        code, text = opscheck("status", env, STATUS_MIN_FREE_PERCENT="101")
        assert code == 1 and "low disk space" in text

        # A changed source file is reported.
        stored = next((tmp_path / "data" / "files").rglob("original*"))
        stored.write_bytes(b"not the original")
        code, text = opscheck("verify", env)
        assert code == 1 and json.loads(text)["counts"]["source_files_changed"] == 1
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
