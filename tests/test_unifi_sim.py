from app.unifi_sim import SimulatedController


class Site:
    def __init__(self, sid="jfmt", ssid="jfmt_guest"):
        self.id = sid
        self.ssid = ssid
        self.unifi_host = "https://sim"
        self.unifi_api_key = "k"
        self.unifi_site = "default"


def test_authorize_creates_visible_client():
    clock = [1000.0]
    sim = SimulatedController(now=lambda: clock[0])
    assert sim.authorize_guest(Site(), "aa:bb:cc:00:00:01", 60) is True
    clients = sim.list_clients(Site())
    macs = [c["mac"] for c in clients]
    assert "aa:bb:cc:00:00:01" in macs
    c = next(c for c in clients if c["mac"] == "aa:bb:cc:00:00:01")
    assert c["essid"] == "jfmt_guest"
    assert c["ip"]


def test_stats_evolve_over_time():
    clock = [1000.0]
    sim = SimulatedController(now=lambda: clock[0])
    sim.authorize_guest(Site(), "aa:bb", 60)
    first = sim.list_clients(Site())[0]
    clock[0] += 120  # 2 minutes later
    later = sim.list_clients(Site())[0]
    assert later["uptime"] >= first["uptime"] + 120
    assert later["tx_bytes"] > first["tx_bytes"]
    assert later["rx_bytes"] > first["rx_bytes"]


def test_ssid_filter():
    sim = SimulatedController(now=lambda: 1000.0)
    sim.authorize_guest(Site(sid="jfmt", ssid="jfmt_guest"), "m1", 60)
    assert len(sim.list_clients(Site(), ssid="jfmt_guest")) >= 1
    assert sim.list_clients(Site(), ssid="other") == []


def test_kick_removes_client():
    sim = SimulatedController(now=lambda: 1000.0)
    sim.authorize_guest(Site(), "m1", 60)
    assert sim.disconnect_client(Site(), "m1") is True
    assert sim.list_clients(Site()) == []


def test_ban_marks_blocked():
    sim = SimulatedController(now=lambda: 1000.0)
    sim.authorize_guest(Site(), "m1", 60)
    sim.ban_client(Site(), "m1")
    c = sim.list_clients(Site())[0]
    assert c["blocked"] is True
    sim.unban_client(Site(), "m1")
    assert sim.list_clients(Site())[0]["blocked"] is False


def test_extend_updates_expiry():
    clock = [1000.0]
    sim = SimulatedController(now=lambda: clock[0])
    sim.authorize_guest(Site(), "m1", 10)
    before = sim.list_clients(Site())[0]["expires_in"]
    sim.extend_session(Site(), "m1", 120)
    after = sim.list_clients(Site())[0]["expires_in"]
    assert after > before


def test_rename_and_set_guest_name():
    sim = SimulatedController(now=lambda: 1000.0)
    sim.authorize_guest(Site(), "m1", 60)
    sim.rename_client(Site(), "m1", "VIP Guest")
    assert sim.list_clients(Site())[0]["name"] == "VIP Guest"
    sim.set_guest_name(Site(), "m1", "alice", "iPhone Safari")
    assert "alice" in sim.list_clients(Site())[0]["name"]


def test_seed_populates_sites():
    sim = SimulatedController(now=lambda: 1000.0)
    sim.seed([Site(sid="jfmt", ssid="jfmt_guest"), Site(sid="jfhr", ssid="jfhr_guest")], per_site=3)
    assert len(sim.list_clients(Site(sid="jfmt", ssid="jfmt_guest"))) == 3
    assert len(sim.list_clients(Site(sid="jfhr", ssid="jfhr_guest"))) == 3


def test_spawn_random_guest():
    sim = SimulatedController(now=lambda: 1000.0)
    mac = sim.spawn_random(Site())
    assert mac in [c["mac"] for c in sim.list_clients(Site())]
