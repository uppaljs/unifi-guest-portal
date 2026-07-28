import pytest

from app import state


def test_state_roundtrip():
    tok = state.dump_state("secret", {"site": "jfmt", "mac": "aa:bb"})
    data = state.load_state("secret", tok)
    assert data["site"] == "jfmt" and data["mac"] == "aa:bb"


def test_tampered_state_rejected():
    tok = state.dump_state("secret", {"site": "jfmt"})
    with pytest.raises(Exception):
        state.load_state("secret", tok + "x")


def test_wrong_secret_rejected():
    tok = state.dump_state("secret", {"site": "jfmt"})
    with pytest.raises(Exception):
        state.load_state("other", tok)


def test_expired_state_rejected():
    tok = state.dump_state("secret", {"site": "jfmt"})
    with pytest.raises(Exception):
        state.load_state("secret", tok, max_age=-1)


def test_safe_redirect_allows_http_https():
    assert state.safe_redirect("https://jfmt.net/welcome", "fb") == "https://jfmt.net/welcome"
    assert state.safe_redirect("http://example.com", "fb") == "http://example.com"


def test_safe_redirect_rejects_dangerous():
    assert state.safe_redirect("javascript:alert(1)", "fb") == "fb"
    assert state.safe_redirect("/relative/path", "fb") == "fb"
    assert state.safe_redirect("", "fb") == "fb"
    assert state.safe_redirect(None, "fb") == "fb"
