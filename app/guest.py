"""Guest-facing portal routes: method picker, password, token, OIDC callback."""
import logging

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import branding, models, state
from app import unifi
from app.auth import oidc, password, token as token_auth
from app.ratelimit import RateLimiter

logger = logging.getLogger(__name__)
router = APIRouter()

# Per-MAC guest attempt limiter for password/token entry.
LIMITER = RateLimiter(max_attempts=5, window_s=300)

_CAPTIVE_DEFAULT = "http://captive.apple.com/hotspot-detect.html"


def _render(request, name, status_code=200, **ctx):
    # Always resolve branding for guest-facing pages (global default if no site).
    if "branding" not in ctx:
        site = ctx.get("site")
        site_id = site.id if site is not None and hasattr(site, "id") else ""
        ctx["branding"] = branding.resolve(request.app.state.conn, site_id)
    tmpl = request.app.state.templates.env.get_template(name)
    return HTMLResponse(tmpl.render(request=request, **ctx), status_code=status_code)


def render_error(request, message, status_code=400):
    """Render the branded error page. Uses the ?site= branding if present,
    otherwise the global default. Safe to call from exception handlers."""
    site_id = request.query_params.get("site", "") or ""
    b = branding.resolve(request.app.state.conn, site_id)
    tmpl = request.app.state.templates.env.get_template("error.html")
    return HTMLResponse(tmpl.render(request=request, message=message, branding=b),
                        status_code=status_code)


def _error(request, message, status_code=400):
    return render_error(request, message, status_code)


def register_error_handlers(app):
    """Route HTTP errors, validation errors and unhandled exceptions through the
    branded error page so no page is ever served unbranded."""
    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            msg = "Page not found."
        elif isinstance(exc.detail, str) and exc.detail:
            msg = exc.detail
        else:
            msg = "Something went wrong."
        return render_error(request, msg, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        return render_error(
            request, "Missing required information. Please reconnect to the guest WiFi.", 400)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s", request.url.path)
        return render_error(request, "Something went wrong. Please try again.", 500)


@router.get("/branding/{site_id}/{which}")
async def branding_blob(request: Request, site_id: str, which: str):
    if which not in ("logo", "hero"):
        raise HTTPException(status_code=404)
    sid = "" if site_id == "_global" else site_id
    res = branding.get_blob(request.app.state.conn, sid, which)
    if res is None:
        raise HTTPException(status_code=404)
    blob, ctype = res
    return Response(content=bytes(blob), media_type=ctype or "application/octet-stream",
                    headers={"Cache-Control": "public, max-age=300"})


def _resolve_site(request, site_id=None, ssid=None):
    conn, cipher = request.app.state.conn, request.app.state.cipher
    if site_id:
        s = models.get_site(conn, cipher, site_id)
        if s:
            return s
    if ssid:
        s = models.find_site_by_ssid(conn, cipher, ssid)
        if s:
            return s
    sites = models.list_sites(conn, cipher)
    return sites[0] if sites else None


def _enabled_methods(site) -> dict:
    return {
        "oidc": site.oidc_enabled,
        "password": site.password_enabled,
        "token": site.token_enabled,
    }


def _new_state(request, site, mac, ap="", url=""):
    return state.dump_state(request.app.state.settings.secret_key,
                            {"site": site.id, "mac": mac, "ap": ap, "url": url})


def _load_state(request, tok):
    return state.load_state(request.app.state.settings.secret_key, tok)


def _state_url(data: dict) -> str:
    return state.safe_redirect(data.get("url"), _CAPTIVE_DEFAULT)


def _authorize(request, site, mac, minutes, method, username, user_agent):
    ok = unifi.authorize_guest(site, mac, minutes)
    if ok:
        try:
            unifi.set_guest_name(site, mac, username, user_agent)
        except Exception as e:  # naming is best-effort
            logger.warning("set_guest_name failed: %s", e)
        models.add_audit(request.app.state.conn, username or "guest",
                         f"guest.authorize.{method}", site.id, f"{minutes}min mac={mac}")
    return ok


def _success(request, site, minutes, original_url, user_agent):
    b = branding.resolve(request.app.state.conn, site.id)
    custom = state.safe_redirect(b.get("success_redirect_url"), "") or ""
    return _render(request, "success.html",
                   site={"id": site.id, "name": site.name}, branding=b,
                   duration_hours=max(1, minutes // 60), original_url=original_url,
                   success_redirect_url=custom, user_agent=user_agent)


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return _error(request,
                  "No guest session found. Please connect to the guest WiFi first.")


@router.get("/portal", response_class=HTMLResponse)
async def portal(request: Request, site: str, mac: str, ap: str = "", url: str = ""):
    site_obj = _resolve_site(request, site_id=site)
    if site_obj is None:
        return render_error(request, "Unknown network. Please reconnect to the guest WiFi.", 400)
    st = _new_state(request, site_obj, mac, ap, url)
    return _render(request, "portal.html", site=site_obj,
                   methods=_enabled_methods(site_obj), state=st)


@router.get("/guest/s/{site_id}/", response_class=HTMLResponse)
async def unifi_portal(request: Request, site_id: str, ap: str = "", id: str = "",
                       t: str = "", url: str = "", ssid: str = ""):
    site_obj = _resolve_site(request, site_id=site_id, ssid=ssid)
    if site_obj is None:
        return _error(request, "No sites configured.")
    st = _new_state(request, site_obj, id, ap, url)
    return _render(request, "portal.html", site=site_obj,
                   methods=_enabled_methods(site_obj), state=st)


@router.get("/portal/oidc")
async def portal_oidc(request: Request, state: str):  # noqa: A002
    conn, cipher = request.app.state.conn, request.app.state.cipher
    try:
        data = _load_state(request, state)
    except Exception:
        return _error(request, "Your session expired. Please reconnect to the WiFi.")
    site = _resolve_site(request, site_id=data["site"])
    if not site or not site.oidc_enabled:
        return _error(request, "This login method is not available.", 403)
    oidc_cfg = models.get_oidc(conn, cipher)
    if not (oidc_cfg and oidc_cfg.authentik_host):
        return _error(request, "OIDC is not configured.", 500)
    base = request.app.state.settings.portal_base_url
    url = oidc.get_authorization_url(oidc_cfg, base, state, redirect_path="/callback")
    return RedirectResponse(url, status_code=303)


@router.post("/portal/password")
async def portal_password(request: Request, state: str = Form(...), password: str = Form("")):  # noqa: A002
    try:
        data = _load_state(request, state)
    except Exception:
        return _error(request, "Your session expired. Please reconnect to the WiFi.")
    site = _resolve_site(request, site_id=data["site"])
    if not site or not site.password_enabled:
        return _error(request, "This login method is not available.", 403)
    mac = data["mac"]
    if not LIMITER.check(mac):
        return _error(request, "Too many attempts. Please wait a few minutes and try again.", 429)
    from app.auth import password as pw_mod
    if not pw_mod.verify(site, password):
        return _error(request, "Incorrect password. Please try again.", 401)
    LIMITER.reset(mac)
    minutes = pw_mod.resolve_duration("password", site)
    ua = request.headers.get("user-agent", "")
    if not _authorize(request, site, mac, minutes, "password", "Guest", ua):
        return _error(request, "Failed to authorize your device. Please try again.", 502)
    return _success(request, site, minutes, _state_url(data), ua)


@router.post("/portal/token")
async def portal_token(request: Request, state: str = Form(...), code: str = Form("")):  # noqa: A002
    try:
        data = _load_state(request, state)
    except Exception:
        return _error(request, "Your session expired. Please reconnect to the WiFi.")
    site = _resolve_site(request, site_id=data["site"])
    if not site or not site.token_enabled:
        return _error(request, "This login method is not available.", 403)
    mac = data["mac"]
    if not LIMITER.check(mac):
        return _error(request, "Too many attempts. Please wait a few minutes and try again.", 429)
    ua = request.headers.get("user-agent", "")
    result = token_auth.validate_and_consume(request.app.state.conn, code.strip().upper(),
                                             site.id, mac, ua)
    if not result.ok:
        return _error(request, "That access code is not valid.", 401)
    LIMITER.reset(mac)
    minutes = password.resolve_duration("token", site, token_duration=result.duration_minutes)
    if not _authorize(request, site, mac, minutes, "token", "Guest", ua):
        return _error(request, "Failed to authorize your device. Please try again.", 502)
    return _success(request, site, minutes, _state_url(data), ua)


@router.get("/callback")
async def callback(request: Request, code: str, state: str):  # noqa: A002
    conn, cipher = request.app.state.conn, request.app.state.cipher
    try:
        data = _load_state(request, state)
    except Exception:
        return _error(request, "Your session expired. Please reconnect to the WiFi.")
    site = _resolve_site(request, site_id=data["site"])
    if not site or not site.oidc_enabled:
        return _error(request, "This login method is not available.", 403)
    oidc_cfg = models.get_oidc(conn, cipher)
    try:
        tok = await oidc.exchange_code_for_token(
            oidc_cfg, request.app.state.settings.portal_base_url, code)
        userinfo = await oidc.get_userinfo(oidc_cfg, tok["access_token"])
    except Exception as e:
        logger.error("OIDC error: %s", e)
        return _error(request, "Authentication failed. Please try again.", 502)
    minutes = password.resolve_duration("oidc", site, userinfo=userinfo)
    mac = data["mac"]
    ua = request.headers.get("user-agent", "")
    username = userinfo.get("preferred_username", "Guest")
    if not _authorize(request, site, mac, minutes, "oidc", username, ua):
        return _error(request, "Failed to authorize your device. Please try again.", 502)
    return _success(request, site, minutes, _state_url(data), ua)


@router.get("/enroll-success", response_class=HTMLResponse)
async def enroll_success(request: Request, username: str = ""):
    return _render(request, "enroll-success.html", username=username)
