"""UniFi controller integration: guest authorization and client management.

`site` is any object exposing unifi_host / unifi_api_key / unifi_site / id
(an app.models.Site). TLS verification is disabled for self-signed gateways.

Every operation is logged (call + result) on the `app.unifi` logger, and the raw
request payload + controller response are logged for real (non-simulated) calls,
so all controller traffic shows on the console and in the daily log file.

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
_SIM = None


def use_simulator(sim) -> None:
    global _SIM
    _SIM = sim


def get_simulator():
    return _SIM


def _logged(op):
    """Log every public operation: the call, and its result (or exception)."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(site, *args, **kwargs):
            sid = getattr(site, "id", site)
            backend = "sim" if _SIM is not None else "real"
            logger.info("unifi.%s [%s] site=%s args=%s", op, backend, sid, args + tuple(kwargs.values()))
            try:
                result = fn(site, *args, **kwargs)
            except Exception as e:
                logger.exception("unifi.%s site=%s raised: %s", op, sid, e)
                raise
            summary = f"{len(result)} clients" if isinstance(result, list) else result
            logger.info("unifi.%s site=%s -> %s", op, sid, summary)
            return result
        return wrapper
    return deco


def _client(site):
    u = UnifiUtils(endpoint=site.unifi_host, api_key=site.unifi_api_key, site=site.unifi_site)
    u.session.verify = False
    if hasattr(u.session, "request"):
        u.session.request = functools.partial(u.session.request, timeout=_TIMEOUT)
    return u


def _endpoint_name(endpoint) -> str:
    return str(endpoint).split(".")[-1]


def _cmd(site, endpoint, body) -> bool:
    name = _endpoint_name(endpoint)
    logger.info("UniFi request → site=%s %s payload=%s", site.id, name, body)
    try:
        resp = _client(site).make_api_call(endpoint, json_body=body)
        logger.info("UniFi response ← site=%s %s response=%s", site.id, name, resp)
        return True
    except Exception as e:
        logger.error("UniFi error ✗ site=%s %s error=%s", site.id, name, e)
        return False


@_logged("authorize_guest")
def authorize_guest(site, mac: str, duration_minutes: int) -> bool:
    if _SIM is not None:
        return _SIM.authorize_guest(site, mac, duration_minutes)
    return _cmd(site, UnifiAPI.ClientAuthorizeGuestPost,
                {"cmd": "authorize-guest", "mac": mac, "minutes": duration_minutes})


@_logged("extend_session")
def extend_session(site, mac: str, minutes: int) -> bool:
    if _SIM is not None:
        return _SIM.extend_session(site, mac, minutes)
    # Re-issuing authorize-guest with the new window; call _cmd directly to avoid
    # double-logging through authorize_guest's wrapper.
    return _cmd(site, UnifiAPI.ClientAuthorizeGuestPost,
                {"cmd": "authorize-guest", "mac": mac, "minutes": minutes})


@_logged("unauthorize_guest")
def unauthorize_guest(site, mac: str) -> bool:
    if _SIM is not None:
        return _SIM.unauthorize_guest(site, mac)
    return _cmd(site, UnifiAPI.ClientUnauthorizeGuestPost,
                {"cmd": "unauthorize-guest", "mac": mac})


@_logged("disconnect_client")
def disconnect_client(site, mac: str) -> bool:
    """Kick a client off the network (does not ban)."""
    if _SIM is not None:
        return _SIM.disconnect_client(site, mac)
    return _cmd(site, UnifiAPI.ClientKickPost, {"cmd": "kick-sta", "mac": mac})


@_logged("ban_client")
def ban_client(site, mac: str) -> bool:
    if _SIM is not None:
        return _SIM.ban_client(site, mac)
    return _cmd(site, UnifiAPI.ClientBlockPost, {"cmd": "block-sta", "mac": mac})


@_logged("unban_client")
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


@_logged("list_clients")
def list_clients(site, ssid: str = None) -> list[dict]:
    """Active clients on a site, optionally filtered to one SSID (essid)."""
    if _SIM is not None:
        return _SIM.list_clients(site, ssid)
    try:
        logger.info("UniFi request → site=%s ActiveClientsGet ssid=%s", site.id, ssid)
        resp = _client(site).make_api_call(UnifiAPI.ActiveClientsGet)
        data = resp.get("data", []) if isinstance(resp, dict) else []
        logger.info("UniFi response ← site=%s ActiveClientsGet count=%d", site.id, len(data))
        clients = [_normalize(c) for c in data]
        if ssid:
            clients = [c for c in clients if c["essid"] == ssid]
        return clients
    except Exception as e:
        logger.error("UniFi error ✗ site=%s ActiveClientsGet error=%s", site.id, e)
        return []


def _find_client_id(unifi, mac: str):
    resp = unifi.make_api_call(UnifiAPI.ActiveClientsGet)
    mac = (mac or "").lower()
    for c in resp.get("data", []):
        if (c.get("mac") or "").lower() == mac:
            return c.get("_id")
    return None


@_logged("rename_client")
def rename_client(site, mac: str, name: str) -> bool:
    if _SIM is not None:
        return _SIM.rename_client(site, mac, name)
    try:
        unifi = _client(site)
        client_id = _find_client_id(unifi, mac)
        if client_id is None:
            logger.warning("rename_client: %s not found on %s", mac, site.id)
            return False
        logger.info("UniFi request → site=%s ClientModifyPut mac=%s name=%s", site.id, mac, name)
        resp = unifi.make_api_call(
            UnifiAPI.ClientModifyPut, json_body={"name": name},
            added_substitutions={UnifiEndpointSymbolics.ID: client_id})
        logger.info("UniFi response ← site=%s ClientModifyPut response=%s", site.id, resp)
        return True
    except Exception as e:
        logger.error("UniFi error ✗ site=%s ClientModifyPut error=%s", site.id, e)
        return False


def _device_type(user_agent: str) -> str:
    ua = (user_agent or "").lower()
    for needle, label in (("iphone", "iPhone"), ("ipad", "iPad"), ("android", "Android"),
                          ("windows", "Windows"), ("mac", "Mac")):
        if needle in ua:
            return label
    return "Device"


@_logged("set_guest_name")
def set_guest_name(site, mac: str, username: str, user_agent: str) -> None:
    """Best-effort friendly device name, e.g. 'alice iPhone'."""
    if _SIM is not None:
        _SIM.set_guest_name(site, mac, username, user_agent)
        return
    rename_client(site, mac, f"{username} {_device_type(user_agent)}")
