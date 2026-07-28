# UniFi Guest Portal

A captive portal for UniFi guest WiFi with multiple guest auth methods, a web
admin panel, and per-site branding. Built with FastAPI + SQLite.

## Overview

This portal replaces the built-in UniFi captive portal with a custom web app that:

- **Authenticates guests** via any combination (per site) of:
  - **Authentik OIDC** (password + optional MFA), toggleable on/off
  - **Fixed password** (a shared per-site WiFi password)
  - **Access tokens / vouchers** generated in the admin panel
- **Authorizes** guest MAC addresses via the UniFi API for a configurable session length
- **Admin panel** (`/admin`) to manage sites, generate/revoke tokens, edit branding,
  and view/control connected clients (disconnect, ban/unban, extend, rename)
- **Per-site branding** — logo, hero image, company name, colors, portal/success copy,
  success redirect — all editable from the admin panel with a global default

State lives in **SQLite** (a mounted Docker volume). Secrets (UniFi API keys, the OIDC
client secret) are **encrypted at rest** (Fernet); fixed passwords are bcrypt-hashed.

## Architecture
```
Guest connects to WiFi
  → UniFi redirects to portal (/portal?site=...&mac=... or /guest/s/<site>/...)
  → Portal shows the site's enabled methods (OIDC / password / token)
  → Guest authenticates
  → Portal calls the UniFi API to authorize the guest MAC for the resolved duration
  → Guest sees a branded success page and is redirected onward
```

## Setup

### 1. Environment
```bash
cp .env.example .env
```
Set at minimum:
- `PORTAL_ENCRYPTION_KEY` — `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- `PORTAL_SECRET_KEY` — any long random string
- `ADMIN_PASSWORD` — break-glass admin login

On **first boot** the DB is seeded from `SITES` / `AUTHENTIK_*` in `.env`. After that the
DB is the source of truth and those variables are ignored — manage everything in `/admin`.

### 2. Run
```bash
docker compose -f docker-compose.portal.yml up -d --build
```

### 3. Configure UniFi
In the UniFi Hotspot Portal: enable **External Portal Server** and point it at
`https://portal.example.com/portal` (or the site's `/guest/s/<site>/` path).

### 4. Configure Authentik (optional)
Create an OIDC provider with redirect URIs `https://portal.example.com/callback`
(guests) and `https://portal.example.com/admin/callback` (admin). Admin access is
limited to members of `ADMIN_GROUP`.

## Admin panel

Visit `/admin` and sign in with Authentik (admin group) or the `ADMIN_PASSWORD`.

- **Sites** — hosts, API key, SSID, session limit, per-method toggles, fixed password
- **Tokens** — batch-generate codes (single/multi-use, expiry, duration, label), revoke
- **Branding** — global defaults + per-site overrides, logo/hero upload, live preview
- **Clients** — live per-site view with stats and disconnect/ban/extend/rename
- **Audit** — log of admin and guest-authorization actions

## Per-user session duration (OIDC)

Set the Authentik user attribute `guest_wifi_duration_minutes` to override the site's
default session length for that user.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/pytest
```

## Dependencies

- [FastAPI](https://fastapi.tiangolo.com/) · [unifi-utils-python](https://pypi.org/project/unifi-utils-python/) · [Authentik](https://goauthentik.io/)
- SQLite (stdlib), cryptography (Fernet), bcrypt, itsdangerous, Jinja2

## License

Apache License 2.0
