from __future__ import annotations

import json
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


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        isolation="thread",
        worker_threads=1,
        poll_interval_seconds=0.05,
        rate_limit_per_minute=10_000,
        cors_origins="",
        _env_file=None,
    )


def make_client(settings: Settings, start_worker: bool = True) -> TestClient:
    from persistora_extract.api.app import create_app

    return TestClient(create_app(settings, start_worker=start_worker))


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
