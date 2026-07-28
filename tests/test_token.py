import pytest

from app import db, models
from app.auth import token as tok


@pytest.fixture
def conn(tmp_path):
    c = db.connect(str(tmp_path / "t.db"))
    db.init_schema(c)
    return c


def test_create_token_generates_code(conn):
    t = models.create_token(conn, duration_minutes=60, max_uses=1, site_id="jfmt", label="e")
    assert t.code and len(t.code) >= 6
    assert models.get_token_by_code(conn, t.code).id == t.id


def test_single_use_consumes_once(conn):
    t = models.create_token(conn, duration_minutes=60, max_uses=1)
    r1 = tok.validate_and_consume(conn, t.code, "jfmt", "aa:bb", "ua")
    assert r1.ok and r1.duration_minutes == 60
    r2 = tok.validate_and_consume(conn, t.code, "jfmt", "cc:dd", "ua")
    assert not r2.ok and r2.reason == "exhausted"


def test_single_use_same_mac_reconnect_allowed(conn):
    t = models.create_token(conn, duration_minutes=60, max_uses=1)
    tok.validate_and_consume(conn, t.code, "jfmt", "aa:bb", "ua")
    # same device re-presenting the code within its life is allowed (idempotent)
    r = tok.validate_and_consume(conn, t.code, "jfmt", "aa:bb", "ua")
    assert r.ok


def test_multi_use_counts_down(conn):
    t = models.create_token(conn, duration_minutes=30, max_uses=2)
    assert tok.validate_and_consume(conn, t.code, "jfmt", "m1", "ua").ok
    assert tok.validate_and_consume(conn, t.code, "jfmt", "m2", "ua").ok
    assert not tok.validate_and_consume(conn, t.code, "jfmt", "m3", "ua").ok


def test_unlimited_uses(conn):
    t = models.create_token(conn, duration_minutes=30, max_uses=None)
    for i in range(5):
        assert tok.validate_and_consume(conn, t.code, "jfmt", f"m{i}", "ua").ok


def test_expired_token(conn):
    t = models.create_token(conn, duration_minutes=30, max_uses=1,
                            expires_at="2000-01-01 00:00:00")
    r = tok.validate_and_consume(conn, t.code, "jfmt", "aa", "ua")
    assert not r.ok and r.reason == "expired"


def test_revoked_token(conn):
    t = models.create_token(conn, duration_minutes=30, max_uses=1)
    models.revoke_token(conn, t.id)
    assert not tok.validate_and_consume(conn, t.code, "jfmt", "aa", "ua").ok


def test_site_scope_mismatch(conn):
    t = models.create_token(conn, duration_minutes=30, max_uses=1, site_id="jfhr")
    r = tok.validate_and_consume(conn, t.code, "jfmt", "aa", "ua")
    assert not r.ok and r.reason == "wrong_site"


def test_unknown_code(conn):
    r = tok.validate_and_consume(conn, "nope", "jfmt", "aa", "ua")
    assert not r.ok and r.reason == "not_found"
