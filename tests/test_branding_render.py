import pytest
from fastapi.testclient import TestClient

from app import branding
from app import guest as guest_mod
from app import crypto, models
from app.main import create_app


@pytest.fixture(autouse=True)
def stub_unifi(monkeypatch):
    monkeypatch.setattr(guest_mod.unifi, "authorize_guest", lambda *a, **k: True)
    monkeypatch.setattr(guest_mod.unifi, "set_guest_name", lambda *a, **k: None)


def _state(app, mac="aa:bb:cc:dd:ee:ff"):
    from app import state
    return state.dump_state(app.state.settings.secret_key,
                            {"site": "jfmt", "mac": mac, "ap": "", "url": ""})


def test_portal_uses_custom_company_name_and_color(test_settings):
    app = create_app(test_settings)
    branding.upsert_branding(app.state.conn, "jfmt",
                             company_name="Joys Cafe", primary_color="#123456")
    c = TestClient(app)
    r = c.get("/portal", params={"site": "jfmt", "mac": "aa:bb:cc:dd:ee:ff"})
    assert "Joys Cafe" in r.text
    assert "#123456" in r.text


def test_logo_blob_served(test_settings):
    app = create_app(test_settings)
    c = TestClient(app)
    r = c.get("/branding/jfmt/logo")
    assert r.status_code == 200
    assert r.content  # seeded global logo inherited


def test_logo_404_when_absent(test_settings):
    app = create_app(test_settings)
    # wipe global + site blobs
    app.state.conn.execute("UPDATE site_branding SET logo_blob=NULL")
    app.state.conn.commit()
    c = TestClient(app)
    assert c.get("/branding/jfmt/logo").status_code == 404


def test_success_uses_custom_redirect(test_settings):
    app = create_app(test_settings)
    s = models.get_site(app.state.conn, app.state.cipher, "jfmt")
    s.password_enabled = True
    s.fixed_password_hash = crypto.hash_password("pw")
    models.update_site(app.state.conn, app.state.cipher, s)
    branding.upsert_branding(app.state.conn, "jfmt",
                             success_redirect_url="https://welcome.example.com")
    c = TestClient(app)
    r = c.post("/portal/password", data={"state": _state(app), "password": "pw"})
    assert r.status_code == 200
    assert "https://welcome.example.com" in r.text
