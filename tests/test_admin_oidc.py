import pytest
from fastapi.testclient import TestClient

from app import state as state_mod
from app.admin import routes as admin_routes
from app.main import create_app


def _oidc_state(app):
    # Build a valid admin-kind state token like /admin/login/oidc issues.
    return state_mod.dump_state(app.state.settings.secret_key, {"kind": "admin"})


def test_login_oidc_redirects_to_authentik(test_settings):
    app = create_app(test_settings)
    c = TestClient(app, follow_redirects=False)
    r = c.get("/admin/login/oidc")
    assert r.status_code in (302, 303, 307)
    assert "auth.example.com" in r.headers["location"]


def test_callback_admin_group_creates_session(test_settings, monkeypatch):
    app = create_app(test_settings)

    async def fake_token(*a, **k):
        return {"access_token": "tok"}

    async def fake_userinfo(*a, **k):
        return {"preferred_username": "alice", "groups": ["wifi-admins"]}

    monkeypatch.setattr(admin_routes.oidc, "exchange_code_for_token", fake_token)
    monkeypatch.setattr(admin_routes.oidc, "get_userinfo", fake_userinfo)

    c = TestClient(app, follow_redirects=False)
    r = c.get(f"/admin/callback?code=abc&state={_oidc_state(app)}")
    assert r.status_code == 303
    assert r.cookies.get("admin_sid")


def test_callback_non_admin_group_forbidden(test_settings, monkeypatch):
    app = create_app(test_settings)

    async def fake_token(*a, **k):
        return {"access_token": "tok"}

    async def fake_userinfo(*a, **k):
        return {"preferred_username": "bob", "groups": ["guests"]}

    monkeypatch.setattr(admin_routes.oidc, "exchange_code_for_token", fake_token)
    monkeypatch.setattr(admin_routes.oidc, "get_userinfo", fake_userinfo)

    c = TestClient(app, follow_redirects=False)
    r = c.get(f"/admin/callback?code=abc&state={_oidc_state(app)}")
    assert r.status_code == 403
