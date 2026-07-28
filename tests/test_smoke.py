"""End-to-end: boot → admin login → generate token → guest redeems → success."""
from fastapi.testclient import TestClient

from app import guest as guest_mod
from app import models, state
from app.main import create_app


def test_end_to_end_token_flow(test_settings, monkeypatch):
    monkeypatch.setattr(guest_mod.unifi, "authorize_guest", lambda *a, **k: True)
    monkeypatch.setattr(guest_mod.unifi, "set_guest_name", lambda *a, **k: None)

    app = create_app(test_settings)
    admin = TestClient(app, follow_redirects=False)

    # enable token method on the seeded site
    s = models.get_site(app.state.conn, app.state.cipher, "jfmt")
    s.token_enabled = True
    models.update_site(app.state.conn, app.state.cipher, s)

    # admin logs in and generates a token
    r = admin.post("/admin/login", data={"password": "adminpw"})
    admin.cookies.set("admin_sid", r.cookies.get("admin_sid"))
    admin.post("/admin/tokens", data={"quantity": "1", "site_id": "jfmt",
                                      "max_uses": "1", "duration_minutes": "120"})
    code = models.list_tokens(app.state.conn)[0].code

    # guest redeems it
    guest = TestClient(app)
    st = state.dump_state(app.state.settings.secret_key,
                          {"site": "jfmt", "mac": "de:ad:be:ef:00:01", "ap": "", "url": ""})
    resp = guest.post("/portal/token", data={"state": st, "code": code})
    assert resp.status_code == 200
    assert "connected" in resp.text.lower()

    # token is now consumed
    assert models.list_tokens(app.state.conn)[0].uses == 1


def test_healthz_and_seed(test_settings):
    app = create_app(test_settings)
    assert TestClient(app).get("/healthz").json()["status"] == "ok"
    assert models.list_sites(app.state.conn, app.state.cipher)
