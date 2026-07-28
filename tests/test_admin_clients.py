import pytest
from fastapi.testclient import TestClient

from app import models
from app.admin import routes as admin_routes
from app.main import create_app


@pytest.fixture
def authed(test_settings, monkeypatch):
    app = create_app(test_settings)
    monkeypatch.setattr(admin_routes.unifi, "list_clients", lambda site, ssid=None: [
        {"mac": "aa:bb", "name": "phone", "ip": "10.0.0.5", "ap_mac": "ap1",
         "essid": "jfmt_guest", "uptime": 3600, "tx_bytes": 1000, "rx_bytes": 2000,
         "signal": -55, "_id": "id1"},
    ])
    calls = {}
    for op in ("disconnect_client", "ban_client", "unban_client", "extend_session", "rename_client"):
        monkeypatch.setattr(admin_routes.unifi, op,
                            (lambda name: (lambda *a, **k: calls.__setitem__(name, a) or True))(op))
    c = TestClient(app, follow_redirects=False)
    r = c.post("/admin/login", data={"password": "adminpw"})
    c.cookies.set("admin_sid", r.cookies.get("admin_sid"))
    return app, c, calls


def test_clients_list_renders(authed):
    app, c, _ = authed
    r = c.get("/admin/clients?site=jfmt")
    assert r.status_code == 200
    assert "phone" in r.text
    assert "10.0.0.5" in r.text


def test_kick_action_calls_unifi_and_audits(authed):
    app, c, calls = authed
    r = c.post("/admin/clients/jfmt/aa:bb/kick")
    assert r.status_code == 303
    assert "disconnect_client" in calls
    actions = [a["action"] for a in models.list_audit(app.state.conn)]
    assert "client.kick" in actions


def test_ban_action(authed):
    app, c, calls = authed
    c.post("/admin/clients/jfmt/aa:bb/ban")
    assert "ban_client" in calls


def test_extend_action_passes_minutes(authed):
    app, c, calls = authed
    c.post("/admin/clients/jfmt/aa:bb/extend", data={"minutes": "90"})
    assert calls["extend_session"][2] == 90  # (site, mac, minutes)


def test_rename_action(authed):
    app, c, calls = authed
    c.post("/admin/clients/jfmt/aa:bb/rename", data={"name": "VIP"})
    assert calls["rename_client"][2] == "VIP"


def test_invalid_action_400(authed):
    app, c, _ = authed
    assert c.post("/admin/clients/jfmt/aa:bb/frobnicate").status_code == 400


def test_audit_page(authed):
    app, c, _ = authed
    models.add_audit(app.state.conn, "admin", "test.action", "x")
    r = c.get("/admin/audit")
    assert r.status_code == 200
    assert "test.action" in r.text


def test_clients_requires_auth(test_settings):
    c = TestClient(create_app(test_settings), follow_redirects=False)
    assert c.get("/admin/clients").status_code == 303
