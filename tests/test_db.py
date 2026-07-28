from app import db


def _tables(conn):
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    return {r["name"] for r in rows}


def test_init_schema_creates_all_tables(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    db.init_schema(conn)
    expected = {
        "sites", "oidc_config", "site_branding", "tokens",
        "token_redemptions", "admin_sessions", "audit_log", "meta",
    }
    assert expected <= _tables(conn)


def test_init_schema_is_idempotent(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    db.init_schema(conn)
    db.init_schema(conn)  # must not raise
    assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone() is not None


def test_foreign_keys_enabled(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_row_factory_returns_mapping(tmp_path):
    conn = db.connect(str(tmp_path / "t.db"))
    db.init_schema(conn)
    conn.execute("INSERT INTO sites (id, name, unifi_host, unifi_site, ssid, session_limit_minutes) "
                 "VALUES ('x','X','h','default','s',1440)")
    row = conn.execute("SELECT * FROM sites WHERE id='x'").fetchone()
    assert row["name"] == "X"
