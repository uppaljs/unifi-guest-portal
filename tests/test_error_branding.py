from fastapi.testclient import TestClient

from app import branding
from app.main import create_app, create_split_apps


def _is_branded_html(resp):
    ct = resp.headers.get("content-type", "")
    return "text/html" in ct and "#005ED9" in resp.text and "Brought to you by" in resp.text


def test_portal_error_is_branded_when_no_site(test_settings):
    app = create_app(test_settings)
    app.state.conn.execute("DELETE FROM sites")
    app.state.conn.commit()
    r = TestClient(app).get("/portal", params={"site": "x", "mac": "aa:bb"})
    assert r.status_code == 400
    assert _is_branded_html(r)


def test_expired_session_error_is_branded(test_settings):
    # tampered/expired state on a password POST -> branded error via _error
    c = TestClient(create_app(test_settings))
    r = c.post("/portal/password", data={"state": "not-a-valid-token", "password": "x"})
    assert r.status_code == 400
    assert _is_branded_html(r)


def test_404_is_branded(test_settings):
    c = TestClient(create_app(test_settings))
    r = c.get("/no/such/path")
    assert r.status_code == 404
    assert _is_branded_html(r)


def test_missing_required_param_is_branded(test_settings):
    # /portal without mac -> validation error, still branded (not raw JSON)
    c = TestClient(create_app(test_settings))
    r = c.get("/portal", params={"site": "jfmt"})
    assert r.status_code in (400, 422)
    assert "text/html" in r.headers.get("content-type", "")
    assert "Brought to you by" in r.text


def test_error_reflects_custom_branding(test_settings):
    app = create_app(test_settings)
    branding.upsert_branding(app.state.conn, "", company_name="Joys Cafe",
                             footer_text="Powered by Joys")
    c = TestClient(app)
    r = c.get("/no/such/path")
    assert "Powered by Joys" in r.text


def test_error_branded_on_guest_split_app(test_settings):
    guest_app, _ = create_split_apps(test_settings)
    c = TestClient(guest_app)
    # /admin is a 404 on the guest port — and it should be a branded 404
    r = c.get("/admin/login")
    assert r.status_code == 404
    assert "Brought to you by" in r.text
