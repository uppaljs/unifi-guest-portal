import json

import pytest

from app import crypto


@pytest.fixture
def test_settings(tmp_path, monkeypatch):
    """A Settings pointing at a temp DB with seed env populated."""
    from app.config import Settings
    monkeypatch.setenv("AUTHENTIK_HOST", "https://auth.example.com")
    monkeypatch.setenv("AUTHENTIK_CLIENT_ID", "cid")
    monkeypatch.setenv("AUTHENTIK_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("SITES", json.dumps([
        {"id": "jfmt", "name": "JFMT-PDX", "unifi_host": "https://192.168.1.1",
         "unifi_api_key": "k1", "unifi_site": "default", "ssid": "jfmt_guest",
         "default_duration_minutes": 1440},
    ]))
    return Settings(
        db_path=str(tmp_path / "portal.db"),
        secret_key="test-secret",
        encryption_key=crypto.generate_key(),
        admin_password="adminpw",
        portal_base_url="http://localhost:8000",
    )
