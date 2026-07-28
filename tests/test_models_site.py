import pytest

from app import crypto, db, models


@pytest.fixture
def ctx(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    db.init_schema(conn)
    cipher = crypto.make_cipher(crypto.generate_key())
    return conn, cipher


def _site(**kw):
    base = dict(
        id="jfmt", name="JFMT-PDX", unifi_host="https://192.168.1.1",
        unifi_api_key="secret-key", unifi_site="default", ssid="jfmt_guest",
        session_limit_minutes=1440, oidc_enabled=True, password_enabled=False,
        token_enabled=False, fixed_password_hash=None,
    )
    base.update(kw)
    return models.Site(**base)


def test_create_and_get_roundtrip(ctx):
    conn, cipher = ctx
    models.create_site(conn, cipher, _site())
    got = models.get_site(conn, cipher, "jfmt")
    assert got.name == "JFMT-PDX"
    assert got.unifi_api_key == "secret-key"  # decrypted


def test_api_key_stored_encrypted(ctx):
    conn, cipher = ctx
    models.create_site(conn, cipher, _site())
    raw = conn.execute("SELECT unifi_api_key_enc FROM sites WHERE id='jfmt'").fetchone()[0]
    assert b"secret-key" not in bytes(raw)


def test_update_site(ctx):
    conn, cipher = ctx
    models.create_site(conn, cipher, _site())
    s = models.get_site(conn, cipher, "jfmt")
    s.oidc_enabled = False
    s.password_enabled = True
    s.session_limit_minutes = 480
    models.update_site(conn, cipher, s)
    got = models.get_site(conn, cipher, "jfmt")
    assert got.oidc_enabled is False and got.password_enabled is True
    assert got.session_limit_minutes == 480


def test_list_and_delete(ctx):
    conn, cipher = ctx
    models.create_site(conn, cipher, _site())
    models.create_site(conn, cipher, _site(id="jfhr", name="JFHR"))
    assert {s.id for s in models.list_sites(conn, cipher)} == {"jfmt", "jfhr"}
    models.delete_site(conn, "jfhr")
    assert models.get_site(conn, cipher, "jfhr") is None


def test_oidc_config_roundtrip(ctx):
    conn, cipher = ctx
    models.set_oidc(conn, cipher, models.OidcConfig(
        authentik_host="https://auth.x", client_id="cid",
        client_secret="topsecret", admin_group="wifi-admins"))
    cfg = models.get_oidc(conn, cipher)
    assert cfg.client_id == "cid"
    assert cfg.client_secret == "topsecret"
    assert cfg.admin_group == "wifi-admins"
    raw = conn.execute("SELECT client_secret_enc FROM oidc_config WHERE id=1").fetchone()[0]
    assert b"topsecret" not in bytes(raw)
