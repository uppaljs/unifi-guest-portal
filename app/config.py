"""Environment bootstrap + one-time seed of the DB from legacy env config.

After the first boot seeds the DB, the DB is the source of truth. Only
PORTAL_SECRET_KEY, PORTAL_ENCRYPTION_KEY, ADMIN_PASSWORD (and PORTAL_DB_PATH /
PORTAL_BASE_URL) are read from the environment thereafter.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path

from app import models

GLOBAL_BRANDING_ID = ""  # site_id sentinel for the global-default branding row

# Current hardcoded portal defaults, moved into the seeded global-default row.
_DEFAULT_BRANDING = dict(
    company_name="JFMT-PDX",
    show_site_name=1,
    primary_color="#005ED9",
    footer_text="Brought to you by JFMT-PDX",
    landing_headline="Welcome to Guest WiFi",
    landing_message="Please choose how you'd like to connect.",
    success_headline="You're connected!",
    success_message="Enjoy the guest WiFi.",
    success_redirect_url=None,
    success_countdown_seconds=15,
)

_STATIC_DIR = Path(__file__).parent / "static"


@dataclass
class Settings:
    db_path: str
    secret_key: str
    encryption_key: str
    admin_password: str
    portal_base_url: str
    simulate: bool = False
    sim_churn_seconds: int = 20
    guest_port: int = 8000
    admin_port: int = 8001
    guest_bind: str = "0.0.0.0"
    admin_bind: str = "127.0.0.1"  # admin listens on loopback by default
    log_dir: str = "logs"


def load_settings() -> Settings:
    return Settings(
        db_path=os.environ.get("PORTAL_DB_PATH", "app/data/portal.db"),
        log_dir=os.environ.get("LOG_DIR", "logs"),
        secret_key=os.environ["PORTAL_SECRET_KEY"],
        encryption_key=os.environ["PORTAL_ENCRYPTION_KEY"],
        admin_password=os.environ.get("ADMIN_PASSWORD", ""),
        portal_base_url=os.environ.get("PORTAL_BASE_URL", "http://localhost:8000"),
        simulate=os.environ.get("UNIFI_SIMULATE", "").lower() in ("1", "true", "yes"),
        sim_churn_seconds=int(os.environ.get("UNIFI_SIM_CHURN_SECONDS", "20")),
        guest_port=int(os.environ.get("GUEST_PORT", "8000")),
        admin_port=int(os.environ.get("ADMIN_PORT", "8001")),
        guest_bind=os.environ.get("GUEST_BIND", "0.0.0.0"),
        admin_bind=os.environ.get("ADMIN_BIND", "127.0.0.1"),
    )


def _load_blob(name: str):
    p = _STATIC_DIR / name
    if not p.exists():
        return None, None
    ctype = "image/svg+xml" if name.endswith(".svg") else "image/jpeg"
    return p.read_bytes(), ctype


def seed_if_empty(conn, cipher) -> bool:
    """Import legacy SITES/AUTHENTIK_* env into the DB if no sites exist yet.

    Returns True if seeding happened, False if the DB already had sites.
    """
    if conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0] > 0:
        return False

    sites_raw = json.loads(os.environ.get("SITES", "[]"))
    for s in sites_raw:
        models.create_site(conn, cipher, models.Site(
            id=s["id"], name=s["name"], unifi_host=s["unifi_host"],
            unifi_api_key=s.get("unifi_api_key"), unifi_site=s.get("unifi_site", "default"),
            ssid=s.get("ssid"),
            session_limit_minutes=int(s.get("default_duration_minutes", 1440)),
            oidc_enabled=True, password_enabled=False, token_enabled=False,
        ))

    if os.environ.get("AUTHENTIK_HOST"):
        models.set_oidc(conn, cipher, models.OidcConfig(
            authentik_host=os.environ.get("AUTHENTIK_HOST"),
            client_id=os.environ.get("AUTHENTIK_CLIENT_ID"),
            client_secret=os.environ.get("AUTHENTIK_CLIENT_SECRET"),
            admin_group=os.environ.get("ADMIN_GROUP", "wifi-admins"),
        ))

    # Global-default branding row (site_id = '') from current hardcoded values.
    logo_blob, logo_type = _load_blob("jfmt-pdx-logo.svg")
    hero_blob, hero_type = _load_blob("pup.jpg")
    conn.execute(
        """INSERT INTO site_branding
             (site_id, company_name, show_site_name, primary_color, footer_text,
              landing_headline, landing_message, success_headline, success_message,
              success_redirect_url, success_countdown_seconds,
              logo_blob, logo_type, hero_blob, hero_type)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (GLOBAL_BRANDING_ID, _DEFAULT_BRANDING["company_name"],
         _DEFAULT_BRANDING["show_site_name"], _DEFAULT_BRANDING["primary_color"],
         _DEFAULT_BRANDING["footer_text"], _DEFAULT_BRANDING["landing_headline"],
         _DEFAULT_BRANDING["landing_message"], _DEFAULT_BRANDING["success_headline"],
         _DEFAULT_BRANDING["success_message"], _DEFAULT_BRANDING["success_redirect_url"],
         _DEFAULT_BRANDING["success_countdown_seconds"],
         logo_blob, logo_type, hero_blob, hero_type),
    )
    conn.commit()
    return True
