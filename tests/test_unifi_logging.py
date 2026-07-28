import logging

from app import unifi


class FakeSession:
    def __init__(self):
        self.verify = True


class FakeUnifi:
    def __init__(self, **kw):
        self.session = FakeSession()

    def make_api_call(self, endpoint, json_body=None, added_substitutions=None):
        return {"meta": {"rc": "ok"}, "data": []}


class Site:
    id = "jfmt"
    unifi_host = "https://192.168.1.1"
    unifi_api_key = "k"
    unifi_site = "default"
    ssid = "jfmt_guest"


def test_call_and_response_logged(monkeypatch, caplog):
    monkeypatch.setattr(unifi, "UnifiUtils", FakeUnifi)
    monkeypatch.setattr(unifi, "_SIM", None)
    with caplog.at_level(logging.INFO, logger="app.unifi"):
        assert unifi.disconnect_client(Site(), "aa:bb") is True
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "disconnect_client" in text          # the call is logged
    assert "ClientKickPost" in text             # the endpoint
    assert "response" in text.lower()           # the response is logged


def test_failure_is_logged(monkeypatch, caplog):
    def boom(*a, **k):
        raise RuntimeError("unreachable")
    monkeypatch.setattr(unifi, "UnifiUtils", FakeUnifi)
    monkeypatch.setattr(unifi, "_SIM", None)
    monkeypatch.setattr(FakeUnifi, "make_api_call", boom)
    with caplog.at_level(logging.INFO, logger="app.unifi"):
        assert unifi.ban_client(Site(), "aa:bb") is False
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "error" in text.lower()


def test_logging_setup_creates_daily_file(tmp_path):
    from app.logging_setup import configure_logging
    log_dir = tmp_path / "logs"
    configure_logging(str(log_dir))
    logging.getLogger("app.unifi").info("hello unifi")
    for h in logging.getLogger().handlers:
        h.flush()
    assert (log_dir / "portal.log").exists()
    assert "hello unifi" in (log_dir / "portal.log").read_text()
    # reset root handlers so we don't leak into other tests
    logging.getLogger().handlers.clear()
