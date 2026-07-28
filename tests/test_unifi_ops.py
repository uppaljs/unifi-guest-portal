import pytest

from app import unifi


class FakeSession:
    def __init__(self):
        self.verify = True


class FakeUnifi:
    last = None

    def __init__(self, endpoint=None, api_key=None, site=None):
        self.endpoint = endpoint
        self.api_key = api_key
        self.site = site
        self.session = FakeSession()
        self.calls = []
        FakeUnifi.last = self

    def make_api_call(self, endpoint, json_body=None, added_substitutions=None):
        member = str(endpoint).split(".")[-1]  # e.g. "ClientKickPost"
        self.calls.append((member, json_body, added_substitutions))
        if member == "ActiveClientsGet":
            return {"data": [
                {"mac": "AA:BB:CC:00:00:01", "essid": "jfmt_guest", "ip": "10.0.0.5",
                 "hostname": "phone", "name": "", "ap_mac": "ap1", "uptime": 3600,
                 "tx_bytes": 1000, "rx_bytes": 2000, "signal": -55, "_id": "id-1"},
                {"mac": "AA:BB:CC:00:00:02", "essid": "other", "ip": "10.0.0.6",
                 "hostname": "laptop", "uptime": 60, "_id": "id-2"},
            ]}
        return {"meta": {"rc": "ok"}}


class Site:
    id = "jfmt"
    unifi_host = "https://192.168.1.1"
    unifi_api_key = "k"
    unifi_site = "default"


@pytest.fixture(autouse=True)
def patch_unifi(monkeypatch):
    monkeypatch.setattr(unifi, "UnifiUtils", FakeUnifi)


def test_list_clients_all():
    clients = unifi.list_clients(Site())
    assert len(clients) == 2
    assert clients[0]["mac"] == "AA:BB:CC:00:00:01"
    assert clients[0]["tx_bytes"] == 1000


def test_list_clients_filtered_by_ssid():
    clients = unifi.list_clients(Site(), ssid="jfmt_guest")
    assert len(clients) == 1
    assert clients[0]["hostname"] == "phone"


def test_disconnect_calls_kick():
    assert unifi.disconnect_client(Site(), "aa:bb:cc:00:00:01") is True
    name, body, _ = FakeUnifi.last.calls[-1]
    assert name == "ClientKickPost"
    assert body["mac"] == "aa:bb:cc:00:00:01"


def test_ban_and_unban():
    unifi.ban_client(Site(), "mac1")
    assert FakeUnifi.last.calls[-1][0] == "ClientBlockPost"
    unifi.unban_client(Site(), "mac1")
    assert FakeUnifi.last.calls[-1][0] == "ClientUnblockPost"


def test_extend_session():
    assert unifi.extend_session(Site(), "mac1", 60) is True
    name, body, _ = FakeUnifi.last.calls[-1]
    assert name == "ClientAuthorizeGuestPost"
    assert body["minutes"] == 60


def test_rename_resolves_id_case_insensitively():
    assert unifi.rename_client(Site(), "aa:bb:cc:00:00:01", "Alice iPhone") is True
    # last call is the modify PUT with the resolved _id
    name, body, subs = FakeUnifi.last.calls[-1]
    assert name == "ClientModifyPut"
    assert body["name"] == "Alice iPhone"
    assert subs is not None


def test_failure_returns_false(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("network")
    monkeypatch.setattr(FakeUnifi, "make_api_call", boom)
    assert unifi.disconnect_client(Site(), "mac1") is False
    assert unifi.list_clients(Site()) == []
