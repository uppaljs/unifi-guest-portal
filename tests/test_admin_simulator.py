import dataclasses

import pytest
from fastapi.testclient import TestClient

from app import models
from app.main import create_app


@pytest.fixture
def sim_settings(test_settings):
    return dataclasses.replace(test_settings, simulate=True)


@pytest.fixture
def authed(sim_settings):
    app = create_app(sim_settings)
    c = TestClient(app, follow_redirects=False)
    r = c.post("/admin/login", data={"password": "adminpw"})
    c.cookies.set("admin_sid", r.cookies.get("admin_sid"))
    return app, c


def teardown_module(module):
    # ensure global simulator is cleared for other test modules
    from app import unifi
    unifi.use_simulator(None)


def test_seeded_clients_visible_in_admin(authed):
    app, c = authed
    r = c.get("/admin/clients?site=jfmt")
    assert r.status_code == 200
    # 3 seeded clients render (look for the sim MAC prefix)
    assert r.text.count("sim:") >= 3


def test_badge_shows_in_simulation(authed):
    app, c = authed
    r = c.get("/admin")
    assert "SIMULATION" in r.text


def test_spawn_guest_appears(authed):
    app, c = authed
    before = len(app.state.sim.list_clients(models.get_site(app.state.conn, app.state.cipher, "jfmt")))
    c.post("/admin/simulator/spawn", data={"site": "jfmt"})
    after = len(app.state.sim.list_clients(models.get_site(app.state.conn, app.state.cipher, "jfmt")))
    assert after == before + 1


def test_clear_removes_clients(authed):
    app, c = authed
    c.post("/admin/simulator/clear", data={"site": "jfmt"})
    site = models.get_site(app.state.conn, app.state.cipher, "jfmt")
    assert app.state.sim.list_clients(site) == []


def test_guest_auth_shows_in_admin(authed):
    app, c = authed
    from app import state
    st = state.dump_state(app.state.settings.secret_key,
                          {"site": "jfmt", "mac": "de:ad:be:ef:11:22", "ap": "", "url": ""})
    # enable password method + set pw
    from app import crypto
    s = models.get_site(app.state.conn, app.state.cipher, "jfmt")
    s.password_enabled = True
    s.fixed_password_hash = crypto.hash_password("pw")
    models.update_site(app.state.conn, app.state.cipher, s)
    guest = TestClient(app)
    guest.post("/portal/password", data={"state": st, "password": "pw"})
    macs = [cl["mac"] for cl in app.state.sim.list_clients(s)]
    assert "de:ad:be:ef:11:22" in macs
