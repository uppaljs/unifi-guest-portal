from fastapi.testclient import TestClient

from app.main import create_app


def client(settings):
    return TestClient(create_app(settings), follow_redirects=False)


def test_dashboard_requires_auth(test_settings):
    r = client(test_settings).get("/admin")
    assert r.status_code == 303
    assert r.headers["location"] == "/admin/login"


def test_login_page_renders(test_settings):
    r = client(test_settings).get("/admin/login")
    assert r.status_code == 200
    assert "password" in r.text.lower()


def test_env_password_login_success(test_settings):
    c = client(test_settings)
    r = c.post("/admin/login", data={"password": "adminpw"})
    assert r.status_code == 303
    assert "admin_sid" in r.cookies or any("admin_sid" in v for v in r.headers.get_list("set-cookie"))
    # follow-up authenticated request
    sid = r.cookies.get("admin_sid")
    r2 = c.get("/admin", cookies={"admin_sid": sid})
    assert r2.status_code == 200


def test_env_password_login_failure(test_settings):
    r = client(test_settings).post("/admin/login", data={"password": "wrong"})
    assert r.status_code == 401


def test_logout_clears_session(test_settings):
    c = client(test_settings)
    r = c.post("/admin/login", data={"password": "adminpw"})
    sid = r.cookies.get("admin_sid")
    c.get("/admin/logout", cookies={"admin_sid": sid})
    r2 = c.get("/admin", cookies={"admin_sid": sid})
    assert r2.status_code == 303
