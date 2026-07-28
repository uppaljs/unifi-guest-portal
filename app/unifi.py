"""UniFi controller integration: guest authorization and client management.

`site` is any object exposing unifi_host / unifi_api_key / unifi_site / id
(an app.models.Site). TLS verification is disabled for self-signed gateways.
All functions are defensive: failures are logged and returned as False / []
rather than raised, so a controller hiccup never 500s the portal.
"""
import functools
import logging

import urllib3
from unifi_utils import UnifiAPI, UnifiEndpointSymbolics, UnifiUtils

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
logger = logging.getLogger(__name__)

# (connect, read) seconds — keeps the admin/guest pages responsive when a
# controller is slow or unreachable instead of hanging indefinitely.
_TIMEOUT = (3.05, 8)

# Optional in-process simulator backend (app.unifi_sim.SimulatedController).
# When set, all controller operations are served by it instead of the real API.
_SIM = None


def use_simulator(sim) -> None:
    """Route all UniFi operations through a simulator (or None for real)."""
    global _SIM
    _SIM = sim


def get_simulator():
    return _SIM


def _client(site):
    u = UnifiUtils(endpoint=site.unifi_host, api_key=site.unifi_api_key, site=site.unifi_site)
    u.session.verify = False
    # Inject a default timeout into every request made via this session so an
    # unreachable controller fails fast instead of hanging.
    if hasattr(u.session, "request"):
        u.session.request = functools.partial(u.session.request, timeout=_TIMEOUT)
    return u


def _cmd(site, endpoint, body) -> bool:
    try:
        _client(site).make_api_call(endpoint, json_body=body)
        return True
    except Exception as e:
        logger.error("UniFi call %s failed on %s: %s", getattr(endpoint, "name", endpoint), site.id, e)
        return False


def authorize_guest(site, mac: str, duration_minutes: int) -> bool:
    if _SIM is not None:
        return _SIM.authorize_guest(site, mac, duration_minutes)
    ok = _cmd(site, UnifiAPI.ClientAuthorizeGuestPost,
              {"cmd": "authorize-guest", "mac": mac, "minutes": duration_minutes})
    if ok:
        logger.info("Authorized %s on %s for %d min", mac, site.id, duration_minutes)
    return ok


# Extending a session is just re-issuing authorize-guest with the new window.
def extend_session(site, mac: str, minutes: int) -> bool:
    if _SIM is not None:
        return _SIM.extend_session(site, mac, minutes)
    return authorize_guest(site, mac, minutes)


def unauthorize_guest(site, mac: str) -> bool:
    if _SIM is not None:
        return _SIM.unauthorize_guest(site, mac)
    return _cmd(site, UnifiAPI.ClientUnauthorizeGuestPost,
                {"cmd": "unauthorize-guest", "mac": mac})


def disconnect_client(site, mac: str) -> bool:
    """Kick a client off the network (does not ban)."""
    if _SIM is not None:
        return _SIM.disconnect_client(site, mac)
    return _cmd(site, UnifiAPI.ClientKickPost, {"cmd": "kick-sta", "mac": mac})


def ban_client(site, mac: str) -> bool:
    if _SIM is not None:
        return _SIM.ban_client(site, mac)
    return _cmd(site, UnifiAPI.ClientBlockPost, {"cmd": "block-sta", "mac": mac})


def unban_client(site, mac: str) -> bool:
    if _SIM is not None:
        return _SIM.unban_client(site, mac)
    return _cmd(site, UnifiAPI.ClientUnblockPost, {"cmd": "unblock-sta", "mac": mac})


def _normalize(c: dict) -> dict:
    return {
        "mac": c.get("mac", ""),
        "name": c.get("name") or c.get("hostname") or "",
        "hostname": c.get("hostname", ""),
        "ip": c.get("ip", ""),
        "ap_mac": c.get("ap_mac", ""),
        "essid": c.get("essid", ""),
        "uptime": c.get("uptime", 0),
        "tx_bytes": c.get("tx_bytes", 0),
        "rx_bytes": c.get("rx_bytes", 0),
        "signal": c.get("signal"),
        "_id": c.get("_id"),
    }


def list_clients(site, ssid: str = None) -> list[dict]:
    """Active clients on a site, optionally filtered to one SSID (essid)."""
    if _SIM is not None:
        return _SIM.list_clients(site, ssid)
    try:
        resp = _client(site).make_api_call(UnifiAPI.ActiveClientsGet)
        data = resp.get("data", []) if isinstance(resp, dict) else []
        clients = [_normalize(c) for c in data]
        if ssid:
            clients = [c for c in clients if c["essid"] == ssid]
        return clients
    except Exception as e:
        logger.error("list_clients failed on %s: %s", site.id, e)
        return []


def _find_client_id(unifi, mac: str):
    resp = unifi.make_api_call(UnifiAPI.ActiveClientsGet)
    mac = (mac or "").lower()
    for c in resp.get("data", []):
        if (c.get("mac") or "").lower() == mac:
            return c.get("_id")
    return None


def rename_client(site, mac: str, name: str) -> bool:
    if _SIM is not None:
        return _SIM.rename_client(site, mac, name)
    try:
        unifi = _client(site)
        client_id = _find_client_id(unifi, mac)
        if client_id is None:
            logger.warning("rename_client: %s not found on %s", mac, site.id)
            return False
        unifi.make_api_call(
            UnifiAPI.ClientModifyPut, json_body={"name": name},
            added_substitutions={UnifiEndpointSymbolics.ID: client_id})
        return True
    except Exception as e:
        logger.error("rename_client failed for %s on %s: %s", mac, site.id, e)
        return False


def _device_type(user_agent: str) -> str:
    ua = (user_agent or "").lower()
    for needle, label in (("iphone", "iPhone"), ("ipad", "iPad"), ("android", "Android"),
                          ("windows", "Windows"), ("mac", "Mac")):
        if needle in ua:
            return label
    return "Device"


def set_guest_name(site, mac: str, username: str, user_agent: str) -> None:
    """Best-effort friendly device name, e.g. 'alice iPhone'."""
    if _SIM is not None:
        _SIM.set_guest_name(site, mac, username, user_agent)
        return
    rename_client(site, mac, f"{username} {_device_type(user_agent)}")
