"""SQLite connection, schema and lightweight migration bookkeeping."""
import sqlite3

SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS sites (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    unifi_host TEXT NOT NULL,
    unifi_api_key_enc BLOB,
    unifi_site TEXT NOT NULL DEFAULT 'default',
    ssid TEXT,
    session_limit_minutes INTEGER NOT NULL DEFAULT 1440,
    oidc_enabled INTEGER NOT NULL DEFAULT 1,
    password_enabled INTEGER NOT NULL DEFAULT 0,
    token_enabled INTEGER NOT NULL DEFAULT 0,
    fixed_password_hash TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS oidc_config (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    authentik_host TEXT,
    client_id TEXT,
    client_secret_enc BLOB,
    admin_group TEXT
);

CREATE TABLE IF NOT EXISTS site_branding (
    site_id TEXT PRIMARY KEY,
    company_name TEXT,
    show_site_name INTEGER,
    primary_color TEXT,
    logo_blob BLOB,
    logo_type TEXT,
    hero_blob BLOB,
    hero_type TEXT,
    footer_text TEXT,
    landing_headline TEXT,
    landing_message TEXT,
    success_headline TEXT,
    success_message TEXT,
    success_redirect_url TEXT,
    success_countdown_seconds INTEGER
);

CREATE TABLE IF NOT EXISTS tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    site_id TEXT,
    max_uses INTEGER,
    uses INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT,
    duration_minutes INTEGER NOT NULL,
    label TEXT,
    revoked INTEGER NOT NULL DEFAULT 0,
    created_by TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS token_redemptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_id INTEGER NOT NULL REFERENCES tokens(id) ON DELETE CASCADE,
    mac TEXT NOT NULL,
    user_agent TEXT,
    redeemed_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS admin_sessions (
    sid TEXT PRIMARY KEY,
    subject TEXT,
    method TEXT,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT DEFAULT (datetime('now')),
    actor TEXT,
    action TEXT,
    target TEXT,
    detail TEXT
);

CREATE TABLE IF NOT EXISTS sim_clients (
    site_id TEXT NOT NULL,
    mac TEXT NOT NULL,
    name TEXT,
    hostname TEXT,
    ip TEXT,
    ap_mac TEXT,
    essid TEXT,
    connected_at REAL,
    expires_at REAL,
    base_tx INTEGER,
    base_rx INTEGER,
    tx_rate INTEGER,
    rx_rate INTEGER,
    signal_base INTEGER,
    blocked INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (site_id, mac)
);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()
