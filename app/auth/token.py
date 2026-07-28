"""Access-token / voucher validation and consumption."""
from dataclasses import dataclass
from typing import Optional

from app import models


@dataclass
class Result:
    ok: bool
    duration_minutes: Optional[int] = None
    reason: Optional[str] = None


def validate_and_consume(conn, code: str, site_id: str, mac: str, user_agent: str) -> Result:
    """Validate a token for (site, mac) and, if valid, record a redemption.

    Reasons: not_found, revoked, expired, wrong_site, exhausted.
    A device that already redeemed this token re-validates idempotently
    (no extra use consumed) so a reconnect within the token's life works.
    """
    row = conn.execute(
        """SELECT *,
                  (expires_at IS NOT NULL AND expires_at <= datetime('now')) AS is_expired
             FROM tokens WHERE code=?""",
        (code,),
    ).fetchone()
    if row is None:
        return Result(False, reason="not_found")
    if row["revoked"]:
        return Result(False, reason="revoked")
    if row["is_expired"]:
        return Result(False, reason="expired")
    if row["site_id"] and row["site_id"] != site_id:
        return Result(False, reason="wrong_site")

    mac = (mac or "").lower()
    already = conn.execute(
        "SELECT 1 FROM token_redemptions WHERE token_id=? AND lower(mac)=?",
        (row["id"], mac),
    ).fetchone()
    if already:
        return Result(True, duration_minutes=row["duration_minutes"])

    if row["max_uses"] is not None and row["uses"] >= row["max_uses"]:
        return Result(False, reason="exhausted")

    conn.execute(
        "INSERT INTO token_redemptions (token_id, mac, user_agent) VALUES (?,?,?)",
        (row["id"], mac, user_agent),
    )
    conn.execute("UPDATE tokens SET uses = uses + 1 WHERE id=?", (row["id"],))
    conn.commit()
    return Result(True, duration_minutes=row["duration_minutes"])
