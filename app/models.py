"""Data access: sites, OIDC config, tokens, branding, audit. Secrets encrypted at rest."""
from dataclasses import dataclass
from typing import Optional


@dataclass
class Site:
    id: str
    name: str
    unifi_host: str
    unifi_api_key: Optional[str]  # decrypted in memory
    unifi_site: str
    ssid: Optional[str]
    session_limit_minutes: int
    oidc_enabled: bool
    password_enabled: bool
    token_enabled: bool
    fixed_password_hash: Optional[str] = None


@dataclass
class OidcConfig:
    authentik_host: Optional[str]
    client_id: Optional[str]
    client_secret: Optional[str]
    admin_group: Optional[str]


def _enc(cipher, value):
    return cipher.encrypt(value.encode()) if value else None


def _dec(cipher, blob):
    if blob is None:
        return None
    return cipher.decrypt(bytes(blob)).decode()


def _row_to_site(cipher, r) -> Site:
    return Site(
        id=r["id"], name=r["name"], unifi_host=r["unifi_host"],
        unifi_api_key=_dec(cipher, r["unifi_api_key_enc"]),
        unifi_site=r["unifi_site"], ssid=r["ssid"],
        session_limit_minutes=r["session_limit_minutes"],
        oidc_enabled=bool(r["oidc_enabled"]),
        password_enabled=bool(r["password_enabled"]),
        token_enabled=bool(r["token_enabled"]),
        fixed_password_hash=r["fixed_password_hash"],
    )


def create_site(conn, cipher, site: Site) -> None:
    conn.execute(
        """INSERT INTO sites (id, name, unifi_host, unifi_api_key_enc, unifi_site,
               ssid, session_limit_minutes, oidc_enabled, password_enabled,
               token_enabled, fixed_password_hash)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (site.id, site.name, site.unifi_host, _enc(cipher, site.unifi_api_key),
         site.unifi_site, site.ssid, site.session_limit_minutes,
         int(site.oidc_enabled), int(site.password_enabled),
         int(site.token_enabled), site.fixed_password_hash),
    )
    conn.commit()


def get_site(conn, cipher, site_id: str) -> Optional[Site]:
    r = conn.execute("SELECT * FROM sites WHERE id=?", (site_id,)).fetchone()
    return _row_to_site(cipher, r) if r else None


def list_sites(conn, cipher) -> list[Site]:
    rows = conn.execute("SELECT * FROM sites ORDER BY id").fetchall()
    return [_row_to_site(cipher, r) for r in rows]


def find_site_by_ssid(conn, cipher, ssid: str) -> Optional[Site]:
    r = conn.execute("SELECT * FROM sites WHERE ssid=?", (ssid,)).fetchone()
    return _row_to_site(cipher, r) if r else None


def update_site(conn, cipher, site: Site) -> None:
    conn.execute(
        """UPDATE sites SET name=?, unifi_host=?, unifi_api_key_enc=?, unifi_site=?,
               ssid=?, session_limit_minutes=?, oidc_enabled=?, password_enabled=?,
               token_enabled=?, fixed_password_hash=?, updated_at=datetime('now')
           WHERE id=?""",
        (site.name, site.unifi_host, _enc(cipher, site.unifi_api_key),
         site.unifi_site, site.ssid, site.session_limit_minutes,
         int(site.oidc_enabled), int(site.password_enabled),
         int(site.token_enabled), site.fixed_password_hash, site.id),
    )
    conn.commit()


def delete_site(conn, site_id: str) -> None:
    conn.execute("DELETE FROM sites WHERE id=?", (site_id,))
    conn.commit()


def get_oidc(conn, cipher) -> Optional[OidcConfig]:
    r = conn.execute("SELECT * FROM oidc_config WHERE id=1").fetchone()
    if not r:
        return None
    return OidcConfig(
        authentik_host=r["authentik_host"], client_id=r["client_id"],
        client_secret=_dec(cipher, r["client_secret_enc"]),
        admin_group=r["admin_group"],
    )


def set_oidc(conn, cipher, cfg: OidcConfig) -> None:
    conn.execute(
        """INSERT INTO oidc_config (id, authentik_host, client_id, client_secret_enc, admin_group)
           VALUES (1,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
               authentik_host=excluded.authentik_host,
               client_id=excluded.client_id,
               client_secret_enc=excluded.client_secret_enc,
               admin_group=excluded.admin_group""",
        (cfg.authentik_host, cfg.client_id, _enc(cipher, cfg.client_secret), cfg.admin_group),
    )
    conn.commit()


# --- tokens ---
import secrets as _secrets


@dataclass
class Token:
    id: int
    code: str
    site_id: Optional[str]
    max_uses: Optional[int]
    uses: int
    expires_at: Optional[str]
    duration_minutes: int
    label: Optional[str]
    revoked: bool


def _row_to_token(r) -> Token:
    return Token(
        id=r["id"], code=r["code"], site_id=r["site_id"], max_uses=r["max_uses"],
        uses=r["uses"], expires_at=r["expires_at"], duration_minutes=r["duration_minutes"],
        label=r["label"], revoked=bool(r["revoked"]),
    )


def _gen_code() -> str:
    # Human-friendly, unambiguous alphabet.
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(_secrets.choice(alphabet) for _ in range(8))


def create_token(conn, duration_minutes: int, max_uses=None, site_id=None,
                 expires_at=None, label=None, created_by="") -> Token:
    code = _gen_code()
    while conn.execute("SELECT 1 FROM tokens WHERE code=?", (code,)).fetchone():
        code = _gen_code()
    cur = conn.execute(
        """INSERT INTO tokens (code, site_id, max_uses, uses, expires_at,
               duration_minutes, label, created_by)
           VALUES (?,?,?,0,?,?,?,?)""",
        (code, site_id, max_uses, expires_at, duration_minutes, label, created_by),
    )
    conn.commit()
    return get_token(conn, cur.lastrowid)


def get_token(conn, token_id) -> Optional[Token]:
    r = conn.execute("SELECT * FROM tokens WHERE id=?", (token_id,)).fetchone()
    return _row_to_token(r) if r else None


def get_token_by_code(conn, code: str) -> Optional[Token]:
    r = conn.execute("SELECT * FROM tokens WHERE code=?", (code,)).fetchone()
    return _row_to_token(r) if r else None


def list_tokens(conn) -> list[Token]:
    rows = conn.execute("SELECT * FROM tokens ORDER BY id DESC").fetchall()
    return [_row_to_token(r) for r in rows]


def revoke_token(conn, token_id) -> None:
    conn.execute("UPDATE tokens SET revoked=1 WHERE id=?", (token_id,))
    conn.commit()


# --- audit ---
def add_audit(conn, actor, action, target="", detail="") -> None:
    conn.execute(
        "INSERT INTO audit_log (actor, action, target, detail) VALUES (?,?,?,?)",
        (actor, action, target, detail),
    )
    conn.commit()


def list_audit(conn, limit=200) -> list:
    return conn.execute(
        "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
