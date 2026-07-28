import pytest

from app import branding, config, crypto, db


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("SITES", "[]")
    c = db.connect(str(tmp_path / "t.db"))
    db.init_schema(c)
    cipher = crypto.make_cipher(crypto.generate_key())
    config.seed_if_empty(c, cipher)  # creates global-default branding row
    return c


def test_resolve_returns_global_defaults(conn):
    r = branding.resolve(conn, "jfmt")
    assert r["primary_color"] == "#005ED9"
    assert r["company_name"] == "JFMT-PDX"
    assert r["success_countdown_seconds"] == 15


def test_per_site_override_wins(conn):
    branding.upsert_branding(conn, "jfmt", company_name="Joys Cafe", primary_color="#111111")
    r = branding.resolve(conn, "jfmt")
    assert r["company_name"] == "Joys Cafe"
    assert r["primary_color"] == "#111111"
    # unset field inherits global
    assert r["success_headline"] == "You're connected!"


def test_null_fields_inherit(conn):
    branding.upsert_branding(conn, "jfmt", landing_headline="Hi")
    r = branding.resolve(conn, "jfmt")
    assert r["landing_headline"] == "Hi"
    assert r["footer_text"] == "Brought to you by JFMT-PDX"  # inherited


def test_blob_fallback_to_global(conn):
    # global has seeded logo/hero from static; a site without its own inherits
    blob, ctype = branding.get_blob(conn, "jfmt", "logo")
    assert blob is not None and ctype is not None


def test_set_blob_site_override(conn):
    branding.set_blob(conn, "jfmt", "logo", b"PNGDATA", "image/png")
    blob, ctype = branding.get_blob(conn, "jfmt", "logo")
    assert bytes(blob) == b"PNGDATA" and ctype == "image/png"


def test_get_blob_none_when_absent(tmp_path):
    c = db.connect(str(tmp_path / "empty.db"))
    db.init_schema(c)
    assert branding.get_blob(c, "jfmt", "logo") is None
