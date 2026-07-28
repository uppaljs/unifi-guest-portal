"""Fixed-password verification and per-method session-duration resolution."""
from app import crypto
from app.auth import oidc


def verify(site, pw: str) -> bool:
    return crypto.verify_password(pw or "", site.fixed_password_hash or "")


def resolve_duration(method: str, site, token_duration: int = None, userinfo: dict = None) -> int:
    """Minutes to authorize for, by auth method.

    - oidc: per-user Authentik attribute override, else site limit
    - password: site limit
    - token: the token's own duration
    """
    if method == "token":
        return int(token_duration if token_duration is not None else site.session_limit_minutes)
    if method == "oidc":
        return oidc.get_guest_duration(userinfo or {}, site.session_limit_minutes)
    return site.session_limit_minutes
