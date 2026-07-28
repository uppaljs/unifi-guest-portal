from app import db
from app.admin import session as adm
from app.config import Settings


def _conn(tmp_path):
    c = db.connect(str(tmp_path / "t.db"))
    db.init_schema(c)
    return c


def _settings(pw="adminpw"):
    return Settings(db_path=":memory:", secret_key="sk", encryption_key="ek",
                    admin_password=pw, portal_base_url="http://localhost:8000")


def test_create_and_get_session(tmp_path):
    conn = _conn(tmp_path)
    sid = adm.create_session(conn, "alice", "env")
    row = adm.get_session(conn, sid)
    assert row["subject"] == "alice" and row["method"] == "env"


def test_expired_session_returns_none(tmp_path):
    conn = _conn(tmp_path)
    sid = adm.create_session(conn, "alice", "env")
    conn.execute("UPDATE admin_sessions SET expires_at=datetime('now','-1 hour') WHERE sid=?", (sid,))
    conn.commit()
    assert adm.get_session(conn, sid) is None


def test_delete_session(tmp_path):
    conn = _conn(tmp_path)
    sid = adm.create_session(conn, "alice", "env")
    adm.delete_session(conn, sid)
    assert adm.get_session(conn, sid) is None


def test_unknown_sid_returns_none(tmp_path):
    conn = _conn(tmp_path)
    assert adm.get_session(conn, "nope") is None


def test_verify_env_password():
    assert adm.verify_env_password(_settings("s3cret"), "s3cret") is True
    assert adm.verify_env_password(_settings("s3cret"), "wrong") is False
    # empty configured password never matches (feature effectively disabled)
    assert adm.verify_env_password(_settings(""), "") is False
