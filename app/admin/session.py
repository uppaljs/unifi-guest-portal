"""Admin sessions (server-side, revocable) and env break-glass password auth."""
import hmac
import secrets

from fastapi import Request
from fastapi.responses import RedirectResponse

SESSION_TTL_HOURS = 12
COOKIE_NAME = "admin_sid"


def create_session(conn, subject: str, method: str) -> str:
    sid = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO admin_sessions (sid, subject, method, expires_at) "
        "VALUES (?,?,?, datetime('now', ?))",
        (sid, subject, method, f"+{SESSION_TTL_HOURS} hours"),
    )
    conn.commit()
    return sid


def get_session(conn, sid: str):
    if not sid:
        return None
    return conn.execute(
        "SELECT * FROM admin_sessions WHERE sid=? AND expires_at > datetime('now')",
        (sid,),
    ).fetchone()


def delete_session(conn, sid: str) -> None:
    conn.execute("DELETE FROM admin_sessions WHERE sid=?", (sid,))
    conn.commit()


def verify_env_password(settings, pw: str) -> bool:
    configured = settings.admin_password or ""
    if not configured:
        return False
    return hmac.compare_digest(configured, pw or "")


class AdminAuthRedirect(Exception):
    """Raised by require_admin dependency to signal a redirect to login."""


def require_admin(request: Request):
    """FastAPI dependency: return the admin session row or redirect to login."""
    conn = request.app.state.conn
    sid = request.cookies.get(COOKIE_NAME, "")
    row = get_session(conn, sid)
    if row is None:
        raise AdminAuthRedirect()
    return row


def login_redirect() -> RedirectResponse:
    return RedirectResponse("/admin/login", status_code=303)
