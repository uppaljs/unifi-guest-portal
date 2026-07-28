"""Authentik OIDC: authorization URL, code exchange, userinfo, duration."""
import logging

import httpx

logger = logging.getLogger(__name__)

SCOPES = "openid email profile attributes"


def get_authorization_url(oidc, base_url: str, state: str,
                          redirect_path: str = "/callback", scope: str = SCOPES) -> str:
    from urllib.parse import urlencode
    params = {
        "client_id": oidc.client_id,
        "redirect_uri": f"{base_url}{redirect_path}",
        "response_type": "code",
        "scope": scope,
        "state": state,
    }
    url = f"{oidc.authentik_host}/application/o/authorize/?{urlencode(params)}"
    logger.info("Authorization URL: %s", url)
    return url


async def exchange_code_for_token(oidc, base_url: str, code: str,
                                  redirect_path: str = "/callback") -> dict:
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{oidc.authentik_host}/application/o/token/",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": f"{base_url}{redirect_path}",
                "client_id": oidc.client_id,
                "client_secret": oidc.client_secret,
            },
        )
        response.raise_for_status()
        return response.json()


async def get_userinfo(oidc, access_token: str) -> dict:
    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{oidc.authentik_host}/application/o/userinfo/",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        response.raise_for_status()
        return response.json()


def get_guest_duration(userinfo: dict, site_default: int) -> int:
    """Custom per-user override from Authentik attributes, else site default."""
    attributes = userinfo.get("attributes", {}) or {}
    return int(attributes.get("guest_wifi_duration_minutes", site_default))


def user_in_group(userinfo: dict, group: str) -> bool:
    groups = userinfo.get("groups", []) or []
    return group in groups
