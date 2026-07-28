# UniFi Guest Portal — Multi-method Auth, Admin Panel & Branding

**Status:** Approved design (pending spec review)
**Date:** 2026-07-27

## 1. Summary

Extend the existing stateless FastAPI captive portal with:

1. **Multiple guest auth methods** per site — Authentik OIDC (existing, now toggleable), a per-site **fixed password**, and admin-generated **access tokens/vouchers**.
2. A **web admin panel** to manage sites, generate/revoke tokens, edit per-site config and session limits, view/control live clients, and customize portal branding.
3. **Per-site, admin-editable branding** replacing today's fully-hardcoded templates (logo, company name, colors, landing/success copy, success redirect, countdown).

The app remains a **single FastAPI service, single instance**, now backed by a **SQLite** file on a Docker volume. SQLite becomes the **full source of truth**; env vars are used only for bootstrap secrets and a one-time seed from the current `SITES`/`AUTHENTIK_*` config.

## 2. Decisions (locked)

| Area | Decision |
|---|---|
| Storage | SQLite file on a mounted Docker volume |
| Admin auth | **Both**: Authentik OIDC (admin group) primary + env `ADMIN_PASSWORD` break-glass |
| Guest auth methods | Per-site toggles, any combination of {oidc, password, token} |
| Access tokens | Configurable per token: single/multi-use, max-uses, expiry, duration, label, optional site scope |
| Session limits | Per-site (one guest SSID per site today) |
| Config source of truth | **DB is authoritative** (incl. secrets); env seeds it once on first boot |
| Live client view | View + **full control**: disconnect, extend, ban/unban, rename |
| Branding images | Stored as **BLOBs in SQLite**, served via a route |
| Landing page editing | **Structured fields only** (no raw HTML); Jinja autoescape |
| Branding scope | **Global default row + per-site override** (site inherits unset fields) |

## 3. Module layout

The currently-flat `app/` is split into focused modules; no file does too much.

```
app/
  main.py          # app wiring + guest-facing routes
  config.py        # env bootstrap only: PORTAL_SECRET_KEY, PORTAL_ENCRYPTION_KEY,
                   #   ADMIN_PASSWORD, first-run seed source (SITES/AUTHENTIK_*)
  db.py            # SQLite connection + schema init/migrations
  models.py        # Site, Branding, Token, OidcConfig, AuditEntry — queries here
  crypto.py        # Fernet (secrets at rest) + bcrypt (fixed passwords)
  state.py         # signed state tokens (replaces in-memory state_store)
  branding.py      # resolve per-site branding over global default; serve BLOBs
  auth/
    oidc.py        # Authentik OIDC (moved from auth.py)
    password.py    # fixed-password verify
    token.py       # token/voucher validate + consume
  admin/
    session.py     # admin login: OIDC-group check + env break-glass; session guard
    routes.py      # /admin/* routes (guarded)
  unifi.py         # existing + list/stats/kick/block/unblock/extend/rename
  templates/
    portal.html          # guest method picker + forms (NEW)
    success.html         # data-driven from branding
    error.html
    enroll-success.html
    base.html            # data-driven from branding
    admin/               # dashboard, sites, branding, tokens, clients, audit, login
```

**Side-benefit fixes** delivered by this refactor:
- The in-memory `state_store` is replaced by **signed, TTL'd state tokens** (`state.py`), fixing today's "restart drops pending logins" bug.
- `original_url` / `success_redirect_url` are **validated** (absolute http(s) only) before use, closing the current open-redirect.

## 4. Data model (SQLite)

```
sites
  id TEXT PK                 -- slug, e.g. 'jfmt'
  name TEXT
  unifi_host TEXT
  unifi_api_key_enc BLOB     -- Fernet-encrypted
  unifi_site TEXT            -- e.g. 'default'
  ssid TEXT
  session_limit_minutes INT  -- default guest duration
  oidc_enabled INT           -- bool
  password_enabled INT       -- bool
  token_enabled INT          -- bool
  fixed_password_hash TEXT   -- bcrypt, null if unset
  created_at, updated_at

oidc_config                  -- single row (global)
  authentik_host TEXT
  client_id TEXT
  client_secret_enc BLOB     -- Fernet-encrypted
  admin_group TEXT           -- group required for admin OIDC login

site_branding
  site_id TEXT PK NULL       -- NULL row = global default; others FK -> sites.id
  company_name TEXT
  show_site_name INT         -- bool
  primary_color TEXT         -- hex, e.g. '#005ED9'
  logo_blob BLOB, logo_type TEXT
  hero_blob BLOB, hero_type TEXT
  footer_text TEXT
  landing_headline TEXT, landing_message TEXT
  success_headline TEXT, success_message TEXT
  success_redirect_url TEXT
  success_countdown_seconds INT
  -- any NULL field on a per-site row inherits from the global-default row

tokens
  id INTEGER PK
  code TEXT UNIQUE           -- bearer credential (see §8 security note)
  site_id TEXT NULL          -- null = valid at any site
  max_uses INT NULL          -- null = unlimited; single-use = 1
  uses INT DEFAULT 0
  expires_at TEXT NULL       -- null = never
  duration_minutes INT
  label TEXT
  revoked INT DEFAULT 0
  created_by TEXT, created_at

token_redemptions            -- enforces single-use per device; feeds usage view
  token_id INT FK
  mac TEXT
  user_agent TEXT
  redeemed_at TEXT

admin_sessions               -- server-side, revocable
  sid TEXT PK
  subject TEXT
  method TEXT                -- 'oidc' | 'env'
  expires_at TEXT

audit_log
  id INTEGER PK
  ts TEXT
  actor TEXT
  action TEXT                -- token.create, site.update, client.kick, client.ban, ...
  target TEXT
  detail TEXT
```

**Secrets at rest:** `unifi_api_key` and OIDC `client_secret` are Fernet-encrypted using `PORTAL_ENCRYPTION_KEY` (new env). Fixed passwords are bcrypt-hashed. Token `code` storage: see §8.

## 5. Guest auth flow (multi-method)

`/portal` and the UniFi-native `/guest/s/{site_id}/` no longer redirect immediately. They:

1. Resolve the site (by `site` param, or by matching `ssid`, falling back to first site).
2. Build a **signed state token** carrying `{site, mac, ap, url}` (TTL ~10 min) — replaces `state_store`.
3. Render `portal.html` showing **only the methods enabled for that site**, branded per §7.

Method handling:

- **Authentik OIDC** — "Sign in" → existing authorize redirect → `/callback` exchanges code, reads userinfo, resolves duration (user attribute `guest_wifi_duration_minutes` or site limit), authorizes MAC.
- **Fixed password** — POST password → bcrypt verify against `sites.fixed_password_hash` → authorize for `session_limit_minutes`.
- **Access token** — POST code → validate: exists, not revoked, not expired, `uses < max_uses` (or unlimited), site scope matches, and (for single-use) this MAC not already in `token_redemptions` → record redemption, increment `uses` → authorize for `tokens.duration_minutes`.

All methods converge on the existing `authorize_guest` + `set_guest_name`, then render the branded success page. Guest POSTs carry the signed state + a **CSRF token**. Password/token attempts are **rate-limited per MAC/IP** (in-memory sliding window; e.g. 5 / 5 min) to block brute force.

## 6. Admin panel (`/admin/*`)

All routes behind an admin-session guard (`admin/session.py`).

**Login** (`/admin/login`) offers **both**:
- **Authentik OIDC** — primary; allowed only if userinfo groups include `oidc_config.admin_group`.
- **Env password** — break-glass; constant-time compare against `ADMIN_PASSWORD`, works when Authentik is off/down.

On success, create an `admin_sessions` row and set a signed session cookie (`HttpOnly`, `Secure`, `SameSite=Lax`). Logout deletes the row.

**Screens:**
- **Dashboard** — sites list with live client counts.
- **Sites** — CRUD: name, unifi_host, api_key, unifi_site, ssid, session limit, the three method toggles, set/change fixed password. "Test connection" button issues a read-only UniFi call. Editing api_key re-encrypts.
- **Branding** — per-site tab + a "Global defaults" screen (§7): color picker, logo/hero upload with live preview, all text fields, "Preview portal" button.
- **Tokens** — generate (single or batch/quantity) with site scope, max-uses, expiry, duration, label; list with live usage (`uses`/`max_uses`, redemptions); revoke.
- **Clients (live)** — per site/SSID from `ActiveClientsGet`: name, MAC, IP, AP, uptime, tx/rx bytes, signal. Actions: **disconnect / extend / ban / unban / rename**.
- **Audit log** — read-only `audit_log` view.

## 7. Portal branding & customization

Global-default row + per-site overrides in `site_branding`; a site inherits every `NULL` field from the global-default (`site_id IS NULL`) row. `branding.py` resolves the merged dict per request and hands it to templates.

**Fields → hardcoded elements they replace:**

| Field | Replaces | Pages |
|---|---|---|
| `company_name` | "JFMT-PDX" title + footer | all |
| `show_site_name` | — | site-name display |
| `primary_color` | `#005ED9` background + button | all |
| `logo_blob` | `jfmt-pdx-logo.svg` | footer |
| `hero_blob` | `pup.jpg` | hero (hidden if unset) |
| `footer_text` | "Brought to you by JFMT-PDX" | footer |
| `landing_headline` / `landing_message` | landing copy | `/portal` |
| `success_headline` / `success_message` | "You're connected!" + body | success |
| `success_redirect_url` | captive-portal OS-sniff default | success |
| `success_countdown_seconds` | hardcoded `15` | success |

**Image storage/serving:** logo + hero are SQLite BLOBs with content-type; validated on upload for MIME (png/jpg/svg/webp) and size (≤512 KB). Served via `GET /branding/{site}/{logo|hero}` with cache headers; falls back to the global default's BLOB when a site hasn't set its own.

**Templates become data-driven:** `base.html`/`success.html` stop hardcoding and render color, images, copy, and countdown from the resolved `branding` dict. If `success_redirect_url` is set (and validates as absolute http(s)), it replaces the OS-sniffing default post-success destination. All text is Jinja-autoescaped — no injection surface.

## 8. Security

- **Secrets at rest:** Fernet-encrypted `unifi_api_key` + OIDC `client_secret` (`PORTAL_ENCRYPTION_KEY`). Bcrypt fixed passwords. Constant-time env-password compare.
- **Token codes:** stored **plaintext** (encrypted-at-rest option via DB-file protection) so the panel can re-display/print them; they are bearer credentials but **revocable + expiring**. (Alternative considered: hash + show-once. Chosen: plaintext for voucher UX.)
- **Admin:** group-restricted OIDC; signed `HttpOnly`/`Secure`/`SameSite` cookies; server-side revocable sessions.
- **CSRF** tokens on all admin + guest POSTs.
- **Rate limiting** on guest password/token attempts (per MAC/IP).
- **Signed state tokens** replace the open in-memory store; `original_url`/`success_redirect_url` validated as absolute http(s) before redirect (closes current open-redirect).
- **Upload validation:** MIME + size limits on logo/hero.
- **DB volume** on a perms-restricted mount.

## 9. UniFi integration (`unifi.py`)

Verified `UnifiAPI` symbols available in `unifi-utils-python` 1.0.0:

| Function | Endpoint / cmd |
|---|---|
| `list_clients(site, ssid=None)` | `ActiveClientsGet` (filter by essid) |
| `client_stats` | derived from `ActiveClientsGet` (rx/tx bytes, uptime, signal, ip, ap) |
| `authorize_guest` / `extend_session` | `ClientAuthorizeGuestPost` (`authorize-guest`) |
| `unauthorize_guest` | `ClientUnauthorizeGuestPost` |
| `disconnect_client` | `ClientKickPost` (`kick-sta`) |
| `ban_client` / `unban_client` | `ClientBlockPost` / `ClientUnblockPost` |
| `set_guest_name` (rename) | `ClientModifyPut` |

TLS verification stays disabled for self-signed gateway certs (`session.verify = False`). Existing MAC-case bug in name lookup is fixed by normalizing MAC comparison.

## 10. Testing

- **Unit:** token state machine (expiry / uses / single-use consumption), password verify, duration resolution per method, signed-state round-trip, Fernet encrypt/decrypt, branding merge (per-site over global).
- **Integration** (FastAPI `TestClient`, UniFi + Authentik mocked via httpx): each guest method end-to-end, admin auth gating (OIDC group + env fallback), token redemption + revocation, DB migration/seed, branding upload + serve, `success_redirect_url` override.
- **Smoke:** Docker boot + curl drive (as run during review), extended to the new routes; live UniFi calls behind an opt-in flag.

## 11. Migration / rollout

On first boot with an empty DB:
1. Init schema.
2. **One-time seed:** import sites from `SITES` env and OIDC from `AUTHENTIK_*` (encrypting secrets); create the global-default `site_branding` row from today's hardcoded values (`#005ED9`, "JFMT-PDX", current copy) and import `app/static/pup.jpg` + `jfmt-pdx-logo.svg` into the global logo/hero BLOBs.
3. Log that seeding occurred.

After seeding, the DB is authoritative and `SITES`/`AUTHENTIK_*` are ignored; only `PORTAL_SECRET_KEY`, `PORTAL_ENCRYPTION_KEY`, and `ADMIN_PASSWORD` are read from env. Existing OIDC-only sites behave exactly as today until edited. `docker-compose.portal.yml` gains a named volume for the DB.

## 12. Phasing (for the implementation plan)

1. **Foundation + admin:** SQLite/`db.py`, `crypto.py`, models, env→DB seed, admin auth (OIDC group + env), Sites CRUD, Authentik on/off toggle, session limits. Signed-state refactor.
2. **Guest methods:** `portal.html` method picker, fixed-password + access-token flows, token generation/revocation UI, rate limiting.
3. **Branding + live clients:** `site_branding` + data-driven templates, branding editor + BLOB serving, live client view with full control (kick/ban/extend/rename), audit log.
