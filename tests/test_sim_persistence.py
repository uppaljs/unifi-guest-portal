import pytest

from app import db
from app.unifi_sim import SimulatedController, SqliteSimStore


class Site:
    def __init__(self, sid="jfmt", ssid="jfmt_guest"):
        self.id = sid
        self.ssid = ssid


@pytest.fixture
def conn(tmp_path):
    c = db.connect(str(tmp_path / "t.db"))
    db.init_schema(c)
    return c


def test_authorized_client_persists_across_instances(conn):
    sim = SimulatedController(now=lambda: 1000.0, store=SqliteSimStore(conn))
    sim.authorize_guest(Site(), "aa:bb:cc:00:00:01", 60)

    # a fresh controller backed by the same DB sees the client
    sim2 = SimulatedController(now=lambda: 1000.0, store=SqliteSimStore(conn))
    macs = [c["mac"] for c in sim2.list_clients(Site())]
    assert "aa:bb:cc:00:00:01" in macs


def test_kick_persists(conn):
    sim = SimulatedController(now=lambda: 1000.0, store=SqliteSimStore(conn))
    sim.authorize_guest(Site(), "m1", 60)
    sim.disconnect_client(Site(), "m1")
    sim2 = SimulatedController(now=lambda: 1000.0, store=SqliteSimStore(conn))
    assert sim2.list_clients(Site()) == []


def test_rename_and_ban_persist(conn):
    sim = SimulatedController(now=lambda: 1000.0, store=SqliteSimStore(conn))
    sim.authorize_guest(Site(), "m1", 60)
    sim.rename_client(Site(), "m1", "VIP")
    sim.ban_client(Site(), "m1")
    sim2 = SimulatedController(now=lambda: 1000.0, store=SqliteSimStore(conn))
    c = sim2.list_clients(Site())[0]
    assert c["name"] == "VIP" and c["blocked"] is True


def test_clear_persists(conn):
    sim = SimulatedController(now=lambda: 1000.0, store=SqliteSimStore(conn))
    sim.seed([Site()], per_site=3)
    sim.clear(Site())
    sim2 = SimulatedController(now=lambda: 1000.0, store=SqliteSimStore(conn))
    assert sim2.list_clients(Site()) == []


def test_is_empty(conn):
    sim = SimulatedController(now=lambda: 1000.0, store=SqliteSimStore(conn))
    assert sim.is_empty() is True
    sim.spawn_random(Site())
    assert sim.is_empty() is False
