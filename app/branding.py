"""Per-site branding resolved over a global-default row; BLOB image helpers.

The global-default branding row uses site_id = '' (empty string). A per-site
row inherits any column left NULL from the global default.
"""
GLOBAL_ID = ""

# Text/scalar fields that participate in inheritance (blobs handled separately).
FIELDS = [
    "company_name", "show_site_name", "primary_color", "footer_text",
    "landing_headline", "landing_message", "success_headline",
    "success_message", "success_redirect_url", "success_countdown_seconds",
]


def _row(conn, site_id):
    return conn.execute(
        "SELECT * FROM site_branding WHERE site_id=?", (site_id,)
    ).fetchone()


def get_global(conn):
    return _row(conn, GLOBAL_ID)


def get_branding(conn, site_id):
    return _row(conn, site_id)


def resolve(conn, site_id) -> dict:
    """Merge a site's branding over the global default (NULL inherits)."""
    g = _row(conn, GLOBAL_ID)
    s = _row(conn, site_id)
    out = {}
    for f in FIELDS:
        val = None
        if s is not None and s[f] is not None:
            val = s[f]
        elif g is not None:
            val = g[f]
        out[f] = val
    out["has_logo"] = get_blob(conn, site_id, "logo") is not None
    out["has_hero"] = get_blob(conn, site_id, "hero") is not None
    return out


def _ensure_row(conn, site_id):
    if _row(conn, site_id) is None:
        conn.execute("INSERT INTO site_branding (site_id) VALUES (?)", (site_id,))


def upsert_branding(conn, site_id, **fields) -> None:
    valid = {k: v for k, v in fields.items() if k in FIELDS}
    if not valid:
        return
    _ensure_row(conn, site_id)
    cols = ", ".join(f"{k}=?" for k in valid)
    conn.execute(f"UPDATE site_branding SET {cols} WHERE site_id=?",
                 (*valid.values(), site_id))
    conn.commit()


def set_blob(conn, site_id, which: str, blob: bytes, ctype: str) -> None:
    assert which in ("logo", "hero")
    _ensure_row(conn, site_id)
    conn.execute(
        f"UPDATE site_branding SET {which}_blob=?, {which}_type=? WHERE site_id=?",
        (blob, ctype, site_id),
    )
    conn.commit()


def get_blob(conn, site_id, which: str):
    """Return (blob, content_type) for a site, falling back to the global row."""
    assert which in ("logo", "hero")
    for sid in (site_id, GLOBAL_ID):
        r = _row(conn, sid)
        if r is not None and r[f"{which}_blob"] is not None:
            return r[f"{which}_blob"], r[f"{which}_type"]
    return None
