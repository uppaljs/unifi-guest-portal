"""The guest port must not expose /admin; both ports share state."""
from fastapi.testclient import TestClient

from app import crypto, models
from app.main import create_split_apps


def test_guest_app_has_no_admin(test_settings):
    guest_app, _ = create_split_apps(test_settings)
    c = TestClient(guest_app, follow_redirects=False)
    # /admin is simply not mounted on the guest interface
    assert c.get("/admin").status_code == 404
    assert c.get("/admin/login").status_code == 404
    assert c.post("/admin/login", data={"password": "adminpw"}).status_code == 404


def test_guest_app_serves_guest_routes(test_settings):
    guest_app, _ = create_split_apps(test_settings)
    c = TestClient(guest_app)
    assert c.get("/healthz").status_code == 200
    assert c.get("/portal", params={"site": "jfmt", "mac": "aa:bb"}).status_code == 200
    assert c.get("/branding/jfmt/logo").status_code == 200


def test_admin_app_serves_admin(test_settings):
    _, admin_app = create_split_apps(test_settings)
    c = TestClient(admin_app, follow_redirects=False)
    assert c.get("/admin/login").status_code == 200
    r = c.post("/admin/login", data={"password": "adminpw"})
    assert r.status_code == 303 and r.cookies.get("admin_sid")


def test_admin_app_also_serves_branding_for_previews(test_settings):
    _, admin_app = create_split_apps(test_settings)
    c = TestClient(admin_app)
    assert c.get("/branding/jfmt/logo").status_code == 200


def test_two_apps_share_state(test_settings):
    guest_app, admin_app = create_split_apps(test_settings)
    # a token created through the admin app is redeemable through the guest app
    admin = TestClient(admin_app, follow_redirects=False)
    r = admin.post("/admin/login", data={"password": "adminpw"})
    admin.cookies.set("admin_sid", r.cookies.get("admin_sid"))
    # enable token method on the shared site
    s = models.get_site(admin_app.state.conn, admin_app.state.cipher, "jfmt")
    s.token_enabled = True
    models.update_site(admin_app.state.conn, admin_app.state.cipher, s)
    admin.post("/admin/tokens", data={"quantity": "1", "site_id": "jfmt",
                                      "max_uses": "1", "duration_minutes": "60"})
    code = models.list_tokens(admin_app.state.conn)[0].code
    # same conn object backs both apps
    assert guest_app.state.conn is admin_app.state.conn


def test_split_apps_share_simulator(sim_split_settings, monkeypatch):
    guest_app, admin_app = create_split_apps(sim_split_settings)
    # authorize a guest via the guest app; it must show in the admin app view
    from app import state
    st = state.dump_state(guest_app.state.settings.secret_key,
                          {"site": "jfmt", "mac": "ca:fe:00:00:00:01", "ap": "", "url": ""})
    s = models.get_site(guest_app.state.conn, guest_app.state.cipher, "jfmt")
    s.password_enabled = True
    s.fixed_password_hash = crypto.hash_password("pw")
    models.update_site(guest_app.state.conn, guest_app.state.cipher, s)
    TestClient(guest_app).post("/portal/password", data={"state": st, "password": "pw"})
    macs = [c["mac"] for c in admin_app.state.sim.list_clients(s)]
    assert "ca:fe:00:00:00:01" in macs
