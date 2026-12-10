"""The public home page's server facts (GET /v1/public-info): the pilot contact, and nothing a
visitor without an API key should not see."""

from __future__ import annotations

import pytest

from persistora_extract.config import Settings, pilot_contact_href
from tests.conftest import make_client

KEY = "acme-key-0123456789abcdef"


def settings(tmp_path, **kw) -> Settings:
    values = dict(
        data_dir=tmp_path / "data",
        isolation="thread",
        rate_limit_per_minute=10_000,
        cors_origins="",
        _env_file=None,
    )
    values.update(kw)
    return Settings(**values)


@pytest.mark.parametrize(
    ("value", "href"),
    [
        ("pilots@example.com", "mailto:pilots@example.com"),
        ("  mailto:pilots@example.com ", "mailto:pilots@example.com"),
        ("https://forms.example.com/pilot?src=site", "https://forms.example.com/pilot?src=site"),
        ("", None),
        ("http://forms.example.com/pilot", None),  # not https
        ("javascript:alert(1)", None),
        ("https://user:pw@forms.example.com/", None),  # credentials in the link
        ("https:///no-host", None),
        ("pilots@example", None),
        ("pilots @example.com", None),
        ("mailto:pilots@example.com?bcc=x@example.com", None),  # extra headers are not an address
    ],
)
def test_pilot_contact_becomes_a_safe_link_or_nothing(value, href):
    assert pilot_contact_href(value) == href


def test_an_unusable_pilot_contact_logs_a_warning():
    s = Settings(pilot_contact="call us", _env_file=None)
    assert s.pilot_contact_href is None
    assert any("PERSISTORA_PILOT_CONTACT" in w for w in s.security_warnings())
    assert not any(
        "PILOT" in w for w in Settings(pilot_contact="a@example.com", _env_file=None).security_warnings()
    )


def test_public_info_needs_no_key_and_shows_no_secrets(tmp_path):
    s = settings(tmp_path, api_keys=f"acme:{KEY}", pilot_contact="pilots@example.com", retention_hours=720)
    with make_client(s, start_worker=False) as c:
        assert c.get("/v1/settings").status_code == 401  # the workspace still needs a key
        r = c.get("/v1/public-info")
        assert r.status_code == 200
        assert r.json() == {
            "pilot_contact": "mailto:pilots@example.com",
            "support_contact": "mailto:pilots@example.com",  # falls back to the pilot contact
            "auth_enabled": True,
            "retention_hours": 720,
            "local_only": True,
        }
        assert KEY not in r.text and "acme" not in r.text


def test_public_info_without_a_contact(tmp_path):
    with make_client(settings(tmp_path), start_worker=False) as c:
        body = c.get("/v1/public-info").json()
        assert body["pilot_contact"] is None and body["auth_enabled"] is False


def test_a_separate_support_contact(tmp_path):
    s = settings(
        tmp_path, pilot_contact="pilots@example.com", support_contact="https://help.example.com/form"
    )
    with make_client(s, start_worker=False) as c:
        body = c.get("/v1/public-info").json()
        assert body["pilot_contact"] == "mailto:pilots@example.com"
        assert body["support_contact"] == "https://help.example.com/form"
    bad = Settings(support_contact="javascript:alert(1)", _env_file=None)
    assert bad.support_contact_href is None
    assert any("PERSISTORA_SUPPORT_CONTACT" in w for w in bad.security_warnings())
