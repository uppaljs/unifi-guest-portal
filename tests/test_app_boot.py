from fastapi.testclient import TestClient

from app import models
from app.main import create_app


def test_healthz(test_settings):
    app = create_app(test_settings)
    client = TestClient(app)
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_boot_seeds_db(test_settings):
    app = create_app(test_settings)
    sites = models.list_sites(app.state.conn, app.state.cipher)
    assert {s.id for s in sites} == {"jfmt"}
