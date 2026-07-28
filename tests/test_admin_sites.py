import pytest
from fastapi.testclient import TestClient

from app import crypto, models
from app.main import create_app


@pytest.fixture
def authed(test_settings):
    app = create_app(test_settings)
    c = TestClient(app, follow_redirects=False)
    r = c.post("/admin/login", data={"password": "adminpw"})
    c.cookies.set("admin_sid", r.cookies.get("admin_sid"))
    return app, c


def test_create_site_persists_and_audits(authed):
    app, c = authed
    r = c.post("/admin/sites", data={
        "id": "new", "name": "New Site", "unifi_host": "https://10.0.0.1",
        "unifi_api_key": "apikey", "unifi_site": "default", "ssid": "new_guest",
        "session_limit_minutes": "720",
        "oidc_enabled": "on", "password_enabled": "", "token_enabled": "",
    })
    assert r.status_code == 303
    site = models.get_site(app.state.conn, app.state.cipher, "new")
    assert site.name == "New Site" and site.session_limit_minutes == 720
    assert site.unifi_api_key == "apikey"
    actions = [a["action"] for a in models.list_audit(app.state.conn)]
    assert "site.create" in actions


def test_edit_toggles_and_limit(authed):
    app, c = authed
    c.post("/admin/sites/jfmt", data={
        "name": "JFMT-PDX", "unifi_host": "https://192.168.1.1",
        "unifi_api_key": "k1", "unifi_site": "default", "ssid": "jfmt_guest",
        "session_limit_minutes": "480",
        "oidc_enabled": "", "password_enabled": "on", "token_enabled": "on",
    })
    s = models.get_site(app.state.conn, app.state.cipher, "jfmt")
    assert s.oidc_enabled is False and s.password_enabled is True and s.token_enabled is True
    assert s.session_limit_minutes == 480


def test_set_fixed_password_stores_hash(authed):
    app, c = authed
    c.post("/admin/sites/jfmt", data={
        "name": "JFMT-PDX", "unifi_host": "https://192.168.1.1",
        "unifi_api_key": "k1", "unifi_site": "default", "ssid": "jfmt_guest",
        "session_limit_minutes": "1440", "password_enabled": "on",
        "fixed_password": "guestpass",
    })
    s = models.get_site(app.state.conn, app.state.cipher, "jfmt")
    assert s.fixed_password_hash and s.fixed_password_hash != "guestpass"
    assert crypto.verify_password("guestpass", s.fixed_password_hash)


def test_delete_site(authed):
    app, c = authed
    c.post("/admin/sites/jfmt/delete")
    assert models.get_site(app.state.conn, app.state.cipher, "jfmt") is None


def test_sites_list_requires_auth(test_settings):
    c = TestClient(create_app(test_settings), follow_redirects=False)
    assert c.get("/admin/sites").status_code == 303
