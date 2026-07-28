import json

from app import config, crypto, db, models


def test_load_settings(monkeypatch):
    key = crypto.generate_key()
    monkeypatch.setenv("PORTAL_SECRET_KEY", "sk")
    monkeypatch.setenv("PORTAL_ENCRYPTION_KEY", key)
    monkeypatch.setenv("ADMIN_PASSWORD", "adminpw")
    monkeypatch.setenv("PORTAL_DB_PATH", "/tmp/x.db")
    s = config.load_settings()
    assert s.secret_key == "sk"
    assert s.encryption_key == key
    assert s.admin_password == "adminpw"


def _seed_env(monkeypatch):
    monkeypatch.setenv("AUTHENTIK_HOST", "https://auth.x")
    monkeypatch.setenv("AUTHENTIK_CLIENT_ID", "cid")
    monkeypatch.setenv("AUTHENTIK_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("SITES", json.dumps([
        {"id": "jfmt", "name": "JFMT-PDX", "unifi_host": "https://192.168.1.1",
         "unifi_api_key": "k1", "unifi_site": "default", "ssid": "jfmt_guest",
         "default_duration_minutes": 1440},
        {"id": "jfhr", "name": "JFHR", "unifi_host": "https://192.168.10.1",
         "unifi_api_key": "k2", "unifi_site": "default", "ssid": "jfhr_guest",
         "default_duration_minutes": 1440},
    ]))


def test_seed_if_empty_imports_sites_oidc_branding(tmp_path, monkeypatch):
    _seed_env(monkeypatch)
    conn = db.connect(str(tmp_path / "t.db"))
    db.init_schema(conn)
    cipher = crypto.make_cipher(crypto.generate_key())

    seeded = config.seed_if_empty(conn, cipher)
    assert seeded is True
    sites = models.list_sites(conn, cipher)
    assert {s.id for s in sites} == {"jfmt", "jfhr"}
    assert models.get_site(conn, cipher, "jfmt").oidc_enabled is True
    cfg = models.get_oidc(conn, cipher)
    assert cfg.client_secret == "csecret"
    # global-default branding row exists (site_id IS NULL stored as sentinel '')
    row = conn.execute("SELECT * FROM site_branding WHERE site_id=''").fetchone()
    assert row is not None
    assert row["primary_color"] == "#005ED9"


def test_seed_is_idempotent(tmp_path, monkeypatch):
    _seed_env(monkeypatch)
    conn = db.connect(str(tmp_path / "t.db"))
    db.init_schema(conn)
    cipher = crypto.make_cipher(crypto.generate_key())
    assert config.seed_if_empty(conn, cipher) is True
    assert config.seed_if_empty(conn, cipher) is False
    assert len(models.list_sites(conn, cipher)) == 2
