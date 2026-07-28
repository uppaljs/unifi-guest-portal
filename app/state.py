"""Signed, TTL'd state tokens (stateless guest sessions) and redirect-URL safety."""
from urllib.parse import urlparse

from itsdangerous import URLSafeTimedSerializer

_SALT = "guest-portal-state"


def _serializer(secret: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret, salt=_SALT)


def dump_state(secret: str, data: dict) -> str:
    return _serializer(secret).dumps(data)


def load_state(secret: str, token: str, max_age: int = 600) -> dict:
    """Decode a state token. Raises itsdangerous.BadSignature / SignatureExpired
    on tamper or expiry."""
    return _serializer(secret).loads(token, max_age=max_age)


def safe_redirect(url, fallback: str) -> str:
    """Return url only if it is an absolute http(s) URL; otherwise fallback."""
    if not url:
        return fallback
    try:
        parsed = urlparse(url)
    except (ValueError, TypeError):
        return fallback
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return url
    return fallback
