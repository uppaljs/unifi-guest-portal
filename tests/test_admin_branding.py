import pytest
from fastapi.testclient import TestClient

from app import branding
from app.main import create_app

# 1x1 PNG
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
       b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05"
       b"\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")


@pytest.fixture
def authed(test_settings):
    app = create_app(test_settings)
    c = TestClient(app, follow_redirects=False)
    r = c.post("/admin/login", data={"password": "adminpw"})
    c.cookies.set("admin_sid", r.cookies.get("admin_sid"))
    return app, c


def test_save_site_branding_fields(authed):
    app, c = authed
    r = c.post("/admin/sites/jfmt/branding", data={
        "company_name": "Joys Cafe", "primary_color": "#abcdef",
        "landing_headline": "Hi there", "success_countdown_seconds": "10"})
    assert r.status_code == 303
    res = branding.resolve(app.state.conn, "jfmt")
    assert res["company_name"] == "Joys Cafe"
    assert res["primary_color"] == "#abcdef"
    assert res["success_countdown_seconds"] == 10


def test_upload_logo_stored_and_served(authed):
    app, c = authed
    r = c.post("/admin/sites/jfmt/branding/upload",
               files={"image": ("logo.png", PNG, "image/png")}, data={"which": "logo"})
    assert r.status_code == 303
    got = TestClient(app).get("/branding/jfmt/logo")
    assert got.status_code == 200 and got.content == PNG


def test_upload_rejects_bad_mime(authed):
    app, c = authed
    r = c.post("/admin/sites/jfmt/branding/upload",
               files={"image": ("x.exe", b"MZ", "application/octet-stream")},
               data={"which": "logo"})
    assert r.status_code == 400


def test_upload_rejects_oversized(authed):
    app, c = authed
    big = b"\x89PNG" + b"0" * (600 * 1024)
    r = c.post("/admin/sites/jfmt/branding/upload",
               files={"image": ("big.png", big, "image/png")}, data={"which": "logo"})
    assert r.status_code == 400


def test_global_branding_editor(authed):
    app, c = authed
    r = c.post("/admin/branding", data={"company_name": "Global Co"})
    assert r.status_code == 303
    assert branding.resolve(app.state.conn, "nonexistent-site")["company_name"] == "Global Co"


def test_preview_renders(authed):
    app, c = authed
    r = c.get("/admin/sites/jfmt/preview")
    assert r.status_code == 200
    assert "Guest WiFi" in r.text
