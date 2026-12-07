from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from persistora_extract.config import Settings

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES


def load_fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def expected(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def fresh_test_database() -> str | None:
    """PostgreSQL URL from PERSISTORA_TEST_DATABASE_URL, emptied for this test; None means SQLite.

    CI sets it to run the integration tests against a real PostgreSQL service.
    """
    url = os.environ.get("PERSISTORA_TEST_DATABASE_URL")
    if not url:
        return None
    from persistora_extract.db import downgrade

    downgrade(url, "base")
    return url


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        database_url=fresh_test_database(),
        isolation="thread",
        worker_threads=1,
        poll_interval_seconds=0.05,
        rate_limit_per_minute=10_000,
        cors_origins="",
        _env_file=None,
    )


def make_client(settings: Settings, start_worker: bool = True) -> TestClient:
    from persistora_extract.api.app import create_app

    # Host "localhost": the API answers only to allowed hosts (TestClient would send "testserver").
    return TestClient(create_app(settings, start_worker=start_worker), base_url="http://localhost")


@pytest.fixture
def client(settings: Settings):
    with make_client(settings) as c:
        yield c


@pytest.fixture
def client_no_worker(settings: Settings):
    with make_client(settings, start_worker=False) as c:
        yield c


def upload(client: TestClient, name: str, data: bytes | None = None, headers: dict | None = None):
    data = data if data is not None else load_fixture(name)
    return client.post("/v1/documents", files={"file": (name, data)}, headers=headers or {})


def wait_done(
    client: TestClient, extraction_id: str, timeout: float = 120, headers: dict | None = None
) -> dict:
    end = time.monotonic() + timeout
    while True:
        body = client.get(f"/v1/extractions/{extraction_id}", headers=headers or {}).json()
        if body["status"] in ("succeeded", "failed", "cancelled"):
            return body
        if time.monotonic() > end:
            raise AssertionError(f"extraction did not finish: {body}")
        time.sleep(0.05)
