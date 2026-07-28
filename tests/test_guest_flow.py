import pytest
from fastapi.testclient import TestClient

from app import crypto, models
from app import guest as guest_mod
from app.main import create_app


@pytest.fixture(autouse=True)
def stub_unifi(monkeypatch):
    calls = {"authorize": [], "name": []}
    monkeypatch.setattr(guest_mod.unifi, "authorize_guest",
                        lambda site, mac, minutes: calls["authorize"].append((site.id, mac, minutes)) or True)
    monkeypatch.setattr(guest_mod.unifi, "set_guest_name",
                        lambda *a, **k: calls["name"].append(a))
    guest_mod.LIMITER.reset("aa:bb:cc:dd:ee:ff")
    return calls


def _app(test_settings, **site_over):
    app = create_app(test_settings)
    s = models.get_site(app.state.conn, app.state.cipher, "jfmt")
    for k, v in site_over.items():
        setattr(s, k, v)
    models.update_site(app.state.conn, app.state.cipher, s)
    return app


def _state(app, mac="aa:bb:cc:dd:ee:ff"):
    from app import state
    return state.dump_state(app.state.settings.secret_key,
                            {"site": "jfmt", "mac": mac, "ap": "", "url": "http://x.com"})


def test_portal_shows_only_enabled_methods(test_settings):
    app = _app(test_settings, oidc_enabled=True, password_enabled=True, token_enabled=False)
    c = TestClient(app)
    r = c.get("/portal", params={"site": "jfmt", "mac": "aa:bb:cc:dd:ee:ff"})
    assert r.status_code == 200
    assert "password" in r.text.lower()
    assert "Sign in" in r.text  # oidc button
    assert "access code" not in r.text.lower()  # token disabled


def test_password_success_authorizes(test_settings, stub_unifi):
    app = _app(test_settings, password_enabled=True,
               fixed_password_hash=crypto.hash_password("letmein"),
               session_limit_minutes=480)
    c = TestClient(app, follow_redirects=False)
    r = c.post("/portal/password", data={"state": _state(app), "password": "letmein"})
    assert r.status_code == 200
    assert "connected" in r.text.lower()
    assert stub_unifi["authorize"] == [("jfmt", "aa:bb:cc:dd:ee:ff", 480)]


def test_password_wrong_does_not_authorize(test_settings, stub_unifi):
    app = _app(test_settings, password_enabled=True,
               fixed_password_hash=crypto.hash_password("letmein"))
    c = TestClient(app)
    r = c.post("/portal/password", data={"state": _state(app), "password": "nope"})
    assert r.status_code == 401
    assert stub_unifi["authorize"] == []


def test_disabled_method_rejected(test_settings, stub_unifi):
    app = _app(test_settings, password_enabled=False)
    c = TestClient(app)
    r = c.post("/portal/password", data={"state": _state(app), "password": "x"})
    assert r.status_code == 403
    assert stub_unifi["authorize"] == []


def test_token_success(test_settings, stub_unifi):
    app = _app(test_settings, token_enabled=True)
    t = models.create_token(app.state.conn, duration_minutes=120, max_uses=1, site_id="jfmt")
    c = TestClient(app)
    r = c.post("/portal/token", data={"state": _state(app), "code": t.code})
    assert r.status_code == 200
    assert stub_unifi["authorize"] == [("jfmt", "aa:bb:cc:dd:ee:ff", 120)]


def test_rate_limit_blocks(test_settings, stub_unifi):
    app = _app(test_settings, password_enabled=True,
               fixed_password_hash=crypto.hash_password("letmein"))
    c = TestClient(app)
    for _ in range(guest_mod.LIMITER.max_attempts):
        c.post("/portal/password", data={"state": _state(app), "password": "wrong"})
    r = c.post("/portal/password", data={"state": _state(app), "password": "wrong"})
    assert r.status_code == 429
