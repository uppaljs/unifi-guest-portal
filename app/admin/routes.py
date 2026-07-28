"""Admin panel routes."""
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import branding, crypto, models, state, unifi
from app.admin import session as adm
from app.auth import oidc

_ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/svg+xml", "image/webp"}
_MAX_IMAGE_BYTES = 512 * 1024
_INT_BRANDING_FIELDS = {"show_site_name", "success_countdown_seconds"}

router = APIRouter(prefix="/admin")


def _render(request, name, status_code=200, **ctx):
    tmpl = request.app.state.templates.env.get_template(name)
    return HTMLResponse(tmpl.render(request=request, **ctx), status_code=status_code)


def _current_session(request: Request):
    sid = request.cookies.get(adm.COOKIE_NAME, "")
    return adm.get_session(request.app.state.conn, sid)


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    oidc = models.get_oidc(request.app.state.conn, request.app.state.cipher)
    oidc_enabled = bool(oidc and oidc.authentik_host and oidc.client_id)
    return _render(request, "admin/login.html", session=None, oidc_enabled=oidc_enabled)


@router.post("/login")
async def login_submit(request: Request, password: str = Form("")):
    settings = request.app.state.settings
    if adm.verify_env_password(settings, password):
        sid = adm.create_session(request.app.state.conn, "admin (env)", "env")
        resp = RedirectResponse("/admin", status_code=303)
        resp.set_cookie(adm.COOKIE_NAME, sid, httponly=True, samesite="lax")
        return resp
    return _render(request, "admin/login.html", status_code=401, session=None,
                   oidc_enabled=False, error="Invalid password.")


@router.get("/login/oidc")
async def login_oidc(request: Request):
    conn, cipher = request.app.state.conn, request.app.state.cipher
    oidc_cfg = models.get_oidc(conn, cipher)
    if not (oidc_cfg and oidc_cfg.authentik_host and oidc_cfg.client_id):
        return _render(request, "admin/login.html", status_code=400, session=None,
                       oidc_enabled=False, error="OIDC is not configured.")
    st = state.dump_state(request.app.state.settings.secret_key, {"kind": "admin"})
    base = request.app.state.settings.portal_base_url
    url = oidc.get_authorization_url(oidc_cfg, base, st, redirect_path="/admin/callback")
    return RedirectResponse(url, status_code=303)


@router.get("/callback")
async def admin_callback(request: Request, code: str = "", state_: str = ""):
    # FastAPI maps the ?state= query param; alias handled below.
    st = request.query_params.get("state", "")
    conn, cipher = request.app.state.conn, request.app.state.cipher
    settings = request.app.state.settings
    try:
        data = state.load_state(settings.secret_key, st)
        assert data.get("kind") == "admin"
    except Exception:
        return _render(request, "admin/login.html", status_code=400, session=None,
                       oidc_enabled=True, error="Invalid or expired login state.")

    oidc_cfg = models.get_oidc(conn, cipher)
    try:
        token = await oidc.exchange_code_for_token(
            oidc_cfg, settings.portal_base_url, code, redirect_path="/admin/callback")
        userinfo = await oidc.get_userinfo(oidc_cfg, token["access_token"])
    except Exception:
        return _render(request, "admin/login.html", status_code=502, session=None,
                       oidc_enabled=True, error="Authentication failed.")

    if not oidc.user_in_group(userinfo, oidc_cfg.admin_group or ""):
        return _render(request, "admin/login.html", status_code=403, session=None,
                       oidc_enabled=True,
                       error="Your account is not authorized for admin access.")

    subject = userinfo.get("preferred_username", "admin")
    sid = adm.create_session(conn, subject, "oidc")
    models.add_audit(conn, subject, "admin.login", detail="oidc")
    resp = RedirectResponse("/admin", status_code=303)
    resp.set_cookie(adm.COOKIE_NAME, sid, httponly=True, samesite="lax")
    return resp


@router.get("/logout")
async def logout(request: Request):
    sid = request.cookies.get(adm.COOKIE_NAME, "")
    if sid:
        adm.delete_session(request.app.state.conn, sid)
    resp = RedirectResponse("/admin/login", status_code=303)
    resp.delete_cookie(adm.COOKIE_NAME)
    return resp


@router.get("/", response_class=HTMLResponse)
@router.get("", response_class=HTMLResponse)
async def dashboard(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    sites = models.list_sites(request.app.state.conn, request.app.state.cipher)
    return _render(request, "admin/dashboard.html", session=session, sites=sites)


# --- Sites CRUD ---
def _checkbox(v) -> bool:
    return str(v).lower() in ("on", "true", "1", "yes")


@router.get("/sites", response_class=HTMLResponse)
async def sites_list(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    sites = models.list_sites(request.app.state.conn, request.app.state.cipher)
    return _render(request, "admin/sites.html", session=session, sites=sites)


@router.get("/sites/new", response_class=HTMLResponse)
async def site_new(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    return _render(request, "admin/site_edit.html", session=session, site=None)


@router.get("/sites/{site_id}", response_class=HTMLResponse)
async def site_edit_page(request: Request, site_id: str):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    site = models.get_site(request.app.state.conn, request.app.state.cipher, site_id)
    if site is None:
        return RedirectResponse("/admin/sites", status_code=303)
    return _render(request, "admin/site_edit.html", session=session, site=site)


@router.post("/sites")
async def site_create(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    conn, cipher = request.app.state.conn, request.app.state.cipher
    f = await request.form()
    fixed_pw = f.get("fixed_password", "").strip()
    site = models.Site(
        id=f["id"].strip(), name=f.get("name", "").strip(),
        unifi_host=f.get("unifi_host", "").strip(),
        unifi_api_key=f.get("unifi_api_key", "").strip() or None,
        unifi_site=f.get("unifi_site", "default").strip() or "default",
        ssid=f.get("ssid", "").strip() or None,
        session_limit_minutes=int(f.get("session_limit_minutes") or 1440),
        oidc_enabled=_checkbox(f.get("oidc_enabled")),
        password_enabled=_checkbox(f.get("password_enabled")),
        token_enabled=_checkbox(f.get("token_enabled")),
        fixed_password_hash=crypto.hash_password(fixed_pw) if fixed_pw else None,
    )
    models.create_site(conn, cipher, site)
    models.add_audit(conn, session["subject"], "site.create", site.id)
    return RedirectResponse("/admin/sites", status_code=303)


@router.post("/sites/{site_id}")
async def site_update(request: Request, site_id: str):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    conn, cipher = request.app.state.conn, request.app.state.cipher
    site = models.get_site(conn, cipher, site_id)
    if site is None:
        return RedirectResponse("/admin/sites", status_code=303)
    f = await request.form()
    site.name = f.get("name", site.name).strip()
    site.unifi_host = f.get("unifi_host", site.unifi_host).strip()
    api_key = f.get("unifi_api_key", "").strip()
    if api_key:
        site.unifi_api_key = api_key
    site.unifi_site = f.get("unifi_site", site.unifi_site).strip() or "default"
    site.ssid = f.get("ssid", site.ssid or "").strip() or None
    site.session_limit_minutes = int(f.get("session_limit_minutes") or site.session_limit_minutes)
    site.oidc_enabled = _checkbox(f.get("oidc_enabled"))
    site.password_enabled = _checkbox(f.get("password_enabled"))
    site.token_enabled = _checkbox(f.get("token_enabled"))
    fixed_pw = f.get("fixed_password", "").strip()
    if fixed_pw:
        site.fixed_password_hash = crypto.hash_password(fixed_pw)
    models.update_site(conn, cipher, site)
    models.add_audit(conn, session["subject"], "site.update", site_id)
    return RedirectResponse(f"/admin/sites/{site_id}", status_code=303)


@router.post("/sites/{site_id}/delete")
async def site_delete(request: Request, site_id: str):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    models.delete_site(request.app.state.conn, site_id)
    models.add_audit(request.app.state.conn, session["subject"], "site.delete", site_id)
    return RedirectResponse("/admin/sites", status_code=303)


# --- Tokens ---
@router.get("/tokens", response_class=HTMLResponse)
async def tokens_list(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    conn, cipher = request.app.state.conn, request.app.state.cipher
    return _render(request, "admin/tokens.html", session=session,
                   tokens=models.list_tokens(conn),
                   sites=models.list_sites(conn, cipher))


@router.post("/tokens")
async def tokens_generate(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    conn = request.app.state.conn
    f = await request.form()
    quantity = max(1, min(500, int(f.get("quantity") or 1)))
    site_id = (f.get("site_id") or "").strip() or None
    max_uses = f.get("max_uses", "").strip()
    max_uses = int(max_uses) if max_uses else None
    expires_at = (f.get("expires_at") or "").strip() or None
    duration = int(f.get("duration_minutes") or 1440)
    label = (f.get("label") or "").strip() or None
    for _ in range(quantity):
        models.create_token(conn, duration_minutes=duration, max_uses=max_uses,
                            site_id=site_id, expires_at=expires_at, label=label,
                            created_by=session["subject"])
    models.add_audit(conn, session["subject"], "token.create", site_id or "any",
                     f"qty={quantity} dur={duration}")
    return RedirectResponse("/admin/tokens", status_code=303)


@router.post("/tokens/{token_id}/revoke")
async def tokens_revoke(request: Request, token_id: int):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    conn = request.app.state.conn
    models.revoke_token(conn, token_id)
    models.add_audit(conn, session["subject"], "token.revoke", str(token_id))
    return RedirectResponse("/admin/tokens", status_code=303)


# --- Branding ---
def _branding_form_to_fields(form) -> dict:
    fields = {}
    for f in branding.FIELDS:
        if f == "show_site_name":
            fields[f] = 1 if _checkbox(form.get(f)) else 0
            continue
        if f not in form:
            continue
        val = (form.get(f) or "").strip()
        if f in _INT_BRANDING_FIELDS:
            fields[f] = int(val) if val else None
        else:
            fields[f] = val or None
    return fields


def _render_branding_editor(request, session, site_id, title):
    conn, cipher = request.app.state.conn, request.app.state.cipher
    site = models.get_site(conn, cipher, site_id) if site_id else None
    return _render(request, "admin/branding.html", session=session,
                   site=site, is_global=(site_id == ""),
                   values=branding.resolve(conn, site_id or ""), title=title,
                   post_url=("/admin/branding" if not site_id else f"/admin/sites/{site_id}/branding"))


async def _save_branding(request, site_id, redirect):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    form = await request.form()
    branding.upsert_branding(request.app.state.conn, site_id, **_branding_form_to_fields(form))
    models.add_audit(request.app.state.conn, session["subject"], "branding.update", site_id or "global")
    return RedirectResponse(redirect, status_code=303)


async def _upload_branding(request, site_id, redirect):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    form = await request.form()
    which = form.get("which")
    upload = form.get("image")
    if which not in ("logo", "hero") or upload is None or not hasattr(upload, "read"):
        return HTMLResponse("Bad upload request.", status_code=400)
    if (upload.content_type or "") not in _ALLOWED_IMAGE_TYPES:
        return HTMLResponse("Unsupported image type.", status_code=400)
    data = await upload.read()
    if len(data) > _MAX_IMAGE_BYTES:
        return HTMLResponse("Image too large (max 512 KB).", status_code=400)
    branding.set_blob(request.app.state.conn, site_id, which, data, upload.content_type)
    models.add_audit(request.app.state.conn, session["subject"],
                     "branding.upload", site_id or "global", which)
    return RedirectResponse(redirect, status_code=303)


@router.get("/branding", response_class=HTMLResponse)
async def branding_global(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    return _render_branding_editor(request, session, "", "Global default branding")


@router.post("/branding")
async def branding_global_save(request: Request):
    return await _save_branding(request, "", "/admin/branding")


@router.post("/branding/upload")
async def branding_global_upload(request: Request):
    return await _upload_branding(request, "", "/admin/branding")


@router.get("/sites/{site_id}/branding", response_class=HTMLResponse)
async def branding_site(request: Request, site_id: str):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    return _render_branding_editor(request, session, site_id, f"Branding · {site_id}")


@router.post("/sites/{site_id}/branding")
async def branding_site_save(request: Request, site_id: str):
    return await _save_branding(request, site_id, f"/admin/sites/{site_id}/branding")


@router.post("/sites/{site_id}/branding/upload")
async def branding_site_upload(request: Request, site_id: str):
    return await _upload_branding(request, site_id, f"/admin/sites/{site_id}/branding")


# --- Live clients ---
@router.get("/clients", response_class=HTMLResponse)
async def clients_list(request: Request, site: str = ""):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    conn, cipher = request.app.state.conn, request.app.state.cipher
    sites = models.list_sites(conn, cipher)
    selected = models.get_site(conn, cipher, site) if site else (sites[0] if sites else None)
    clients = unifi.list_clients(selected, ssid=selected.ssid) if selected else []
    return _render(request, "admin/clients.html", session=session, sites=sites,
                   selected=selected, clients=clients)


_CLIENT_ACTIONS = {
    "kick": lambda site, mac, f: unifi.disconnect_client(site, mac),
    "ban": lambda site, mac, f: unifi.ban_client(site, mac),
    "unban": lambda site, mac, f: unifi.unban_client(site, mac),
    "extend": lambda site, mac, f: unifi.extend_session(site, mac, int(f.get("minutes") or 60)),
    "rename": lambda site, mac, f: unifi.rename_client(site, mac, (f.get("name") or "").strip()),
}


@router.post("/clients/{site_id}/{mac}/{action}")
async def clients_action(request: Request, site_id: str, mac: str, action: str):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    if action not in _CLIENT_ACTIONS:
        return HTMLResponse("Unknown action.", status_code=400)
    conn, cipher = request.app.state.conn, request.app.state.cipher
    site = models.get_site(conn, cipher, site_id)
    if site is None:
        return HTMLResponse("Unknown site.", status_code=400)
    form = await request.form()
    _CLIENT_ACTIONS[action](site, mac, form)
    models.add_audit(conn, session["subject"], f"client.{action}", site_id, f"mac={mac}")
    return RedirectResponse(f"/admin/clients?site={site_id}", status_code=303)


# --- Simulator (only meaningful when UNIFI_SIMULATE=true) ---
@router.get("/simulator", response_class=HTMLResponse)
async def simulator_page(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    conn, cipher = request.app.state.conn, request.app.state.cipher
    sites = models.list_sites(conn, cipher)
    sim = getattr(request.app.state, "sim", None)
    counts = {s.id: len(sim.list_clients(s)) for s in sites} if sim else {}
    return _render(request, "admin/simulator.html", session=session,
                   sites=sites, enabled=sim is not None, counts=counts)


@router.post("/simulator/spawn")
async def simulator_spawn(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    sim = getattr(request.app.state, "sim", None)
    f = await request.form()
    site = models.get_site(request.app.state.conn, request.app.state.cipher, f.get("site", ""))
    if sim and site:
        sim.spawn_random(site)
        models.add_audit(request.app.state.conn, session["subject"], "sim.spawn", site.id)
    return RedirectResponse(f"/admin/clients?site={site.id if site else ''}", status_code=303)


@router.post("/simulator/clear")
async def simulator_clear(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    sim = getattr(request.app.state, "sim", None)
    f = await request.form()
    site = models.get_site(request.app.state.conn, request.app.state.cipher, f.get("site", ""))
    if sim and site:
        sim.clear(site)
        models.add_audit(request.app.state.conn, session["subject"], "sim.clear", site.id)
    return RedirectResponse(f"/admin/clients?site={site.id if site else ''}", status_code=303)


@router.get("/audit", response_class=HTMLResponse)
async def audit_view(request: Request):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    return _render(request, "admin/audit.html", session=session,
                   entries=models.list_audit(request.app.state.conn))


@router.get("/sites/{site_id}/preview", response_class=HTMLResponse)
async def branding_preview(request: Request, site_id: str):
    session = _current_session(request)
    if session is None:
        return RedirectResponse("/admin/login", status_code=303)
    conn, cipher = request.app.state.conn, request.app.state.cipher
    site = models.get_site(conn, cipher, site_id)
    if site is None:
        return RedirectResponse("/admin/sites", status_code=303)
    b = branding.resolve(conn, site_id)
    methods = {"oidc": site.oidc_enabled, "password": site.password_enabled,
               "token": site.token_enabled}
    tmpl = request.app.state.templates.env.get_template("portal.html")
    return HTMLResponse(tmpl.render(request=request, site=site, methods=methods,
                                    branding=b, state="preview"))
