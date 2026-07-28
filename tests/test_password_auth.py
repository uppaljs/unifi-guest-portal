from app import crypto, models
from app.auth import password as pw


def _site(**kw):
    base = dict(id="jfmt", name="J", unifi_host="h", unifi_api_key=None,
                unifi_site="default", ssid="s", session_limit_minutes=1440,
                oidc_enabled=True, password_enabled=True, token_enabled=False,
                fixed_password_hash=crypto.hash_password("secret"))
    base.update(kw)
    return models.Site(**base)


def test_verify_correct_password():
    assert pw.verify(_site(), "secret") is True


def test_verify_wrong_password():
    assert pw.verify(_site(), "nope") is False


def test_verify_unset_password():
    assert pw.verify(_site(fixed_password_hash=None), "anything") is False


def test_resolve_duration_password():
    assert pw.resolve_duration("password", _site(session_limit_minutes=480)) == 480


def test_resolve_duration_token():
    assert pw.resolve_duration("token", _site(), token_duration=120) == 120


def test_resolve_duration_oidc_default():
    assert pw.resolve_duration("oidc", _site(session_limit_minutes=1440),
                               userinfo={}) == 1440


def test_resolve_duration_oidc_attribute_override():
    ui = {"attributes": {"guest_wifi_duration_minutes": 90}}
    assert pw.resolve_duration("oidc", _site(session_limit_minutes=1440),
                               userinfo=ui) == 90
