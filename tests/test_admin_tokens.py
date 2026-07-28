import pytest
from fastapi.testclient import TestClient

from app import models
from app.auth import token as tok
from app.main import create_app


@pytest.fixture
def authed(test_settings):
    app = create_app(test_settings)
    c = TestClient(app, follow_redirects=False)
    r = c.post("/admin/login", data={"password": "adminpw"})
    c.cookies.set("admin_sid", r.cookies.get("admin_sid"))
    return app, c


def test_generate_batch(authed):
    app, c = authed
    r = c.post("/admin/tokens", data={
        "quantity": "3", "site_id": "jfmt", "max_uses": "1",
        "duration_minutes": "120", "label": "event"})
    assert r.status_code == 303
    toks = models.list_tokens(app.state.conn)
    assert len(toks) == 3
    assert all(t.duration_minutes == 120 and t.site_id == "jfmt" for t in toks)
    actions = [a["action"] for a in models.list_audit(app.state.conn)]
    assert "token.create" in actions


def test_list_shows_tokens(authed):
    app, c = authed
    models.create_token(app.state.conn, duration_minutes=60, max_uses=5, label="staff")
    r = c.get("/admin/tokens")
    assert r.status_code == 200
    assert "staff" in r.text


def test_revoke_disables_token(authed):
    app, c = authed
    t = models.create_token(app.state.conn, duration_minutes=60, max_uses=1, site_id="jfmt")
    c.post(f"/admin/tokens/{t.id}/revoke")
    assert models.get_token(app.state.conn, t.id).revoked is True
    # guest validation now fails
    assert tok.validate_and_consume(app.state.conn, t.code, "jfmt", "aa", "ua").ok is False


def test_tokens_requires_auth(test_settings):
    c = TestClient(create_app(test_settings), follow_redirects=False)
    assert c.get("/admin/tokens").status_code == 303
