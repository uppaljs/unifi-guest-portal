# Changelog

All notable changes to this project are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [Unreleased]

### Added
- Dedicated **`logs/unifi.log`** (daily → `unifi-YYYY-MM-DD.log`) for UniFi traffic only, alongside the full `portal.log`.
- **Daily nginx log rotation** via a `logrotate` sidecar (copytruncate) → `nginx-access.log-YYYY-MM-DD` / `nginx-error.log-YYYY-MM-DD`. The sidecar (now `rotate-logs.sh`) gzips rotated archives older than 7 days — nginx **and** the Python-rotated `portal-`/`unifi-` app logs — while active `*.log` files and recent archives stay plain text.
- `ADMIN_HOST` env (default `127.0.0.1`) controls the host interface the admin port is published on in docker-compose; admin is unreachable from the guest LAN by default. `ADMIN_BIND` default is now `127.0.0.1` for non-Docker runs.

### Changed
- Renamed `docker-compose.portal.yml` → **`docker-compose.yml`** (`docker compose up` needs no `-f`).

### Added
- **Full request/response logging for UniFi** (`app.unifi` logger): every operation logs the call + result, and real controller calls log the raw request payload and response. Output goes to the console and to daily-rotated files via `app/logging_setup.py` (`LOG_DIR`, default `logs/`): active `portal.log`, archived `portal-YYYY-MM-DD.log`. nginx access/error logs are written to the same host `./logs` folder (mounted in docker-compose).

### Fixed
- **All error pages are now branded.** HTTP errors, 404s, validation errors and unhandled exceptions render the branded `error.html` (per-site branding via `?site=`, else global) instead of raw FastAPI JSON. Registered on the guest, admin and combined apps.

### Added
- **Admin on a separate port**: guest and admin are served on two ports in one process (`GUEST_PORT`/`ADMIN_PORT`, default 8000/8001) via `app/serve.py` + `create_split_apps`. The guest port has no `/admin` routes mounted (guests get 404); the admin port serves the full app. Both share one DB + simulator. Firewall the admin port to isolate it from the guest LAN (compose binds it to 127.0.0.1 by default).
- **UniFi simulator** (`UNIFI_SIMULATE=true`): an in-process `SimulatedController` serving all controller calls with stateful, time-evolving client stats (uptime/throughput/signal). Seeds fake clients per site; guest authorizations and admin actions (kick/ban/extend/rename) mutate the simulation live. Includes an admin **Simulator** page (spawn/clear), a **SIMULATION** badge, and a spawn button on the Clients view — so the whole system runs and is demoable with no real UniFi hardware. Swappable backend seam in `app/unifi.py` (real by default).
- **Simulator persistence**: simulated clients are stored in a `sim_clients` table (`SqliteSimStore`) and survive restarts; a fresh simulation seeds, an existing one reloads.
- **Auto-churn**: a background timer (`UNIFI_SIM_CHURN_SECONDS`, default 20s) makes simulated clients join/leave on their own and expires timed-out sessions, keeping each site between a min/max — the admin view stays lively without manual spawning. Churn logic is a pure `churn_tick`; the timer runs in the app lifespan only under a real server.

## [1.0.0] - 2026-07-28

Multi-method guest auth, web admin panel, and per-site branding. SQLite-backed;
DB seeded once from the previous env config, then authoritative.

### Added
- Design spec and implementation plan under `docs/superpowers/`.
- `app/crypto.py`: Fernet encryption-at-rest + bcrypt password hashing helpers.
- `app/db.py`: SQLite connection, full schema (sites, oidc_config, site_branding, tokens, token_redemptions, admin_sessions, audit_log, meta) and idempotent init.
- `app/models.py`: Site/OidcConfig dataclasses + CRUD with encrypted secrets, plus audit helpers.
- `app/config.py`: rewritten as env-bootstrap `Settings` + one-time `seed_if_empty` (imports legacy SITES/AUTHENTIK_* + global-default branding, incl. current static logo/hero).
- `app/state.py`: signed TTL state tokens (replaces in-memory store) + `safe_redirect` URL validation.
- `app/admin/session.py`: server-side revocable admin sessions + constant-time env break-glass password + `require_admin` dependency.
- `app/main.py`: rewritten as `create_app()` factory (DB init/seed on boot, cipher, templates, `/healthz`, router wiring).
- `app/auth/oidc.py`: OIDC moved into an `auth/` package, now driven by `OidcConfig` (+ `user_in_group`).
- `app/admin/routes.py` + templates: admin login (env password), logout, dashboard listing sites.
- Admin OIDC login (`/admin/login/oidc`, `/admin/callback`) with Authentik admin-group enforcement + audit.
- Sites CRUD admin UI (create/edit/delete) with method toggles, session limit, fixed-password set, and audit logging. **Phase 1 complete.**
- `app/models.py` tokens: `Token` + create (random 8-char code)/get/list/revoke.
- `app/auth/token.py`: `validate_and_consume` state machine (not_found/revoked/expired/wrong_site/exhausted; idempotent per-MAC re-redeem).
- `app/auth/password.py`: fixed-password verify + per-method `resolve_duration`.
- `app/ratelimit.py`: in-memory sliding-window `RateLimiter`.
- `app/guest.py`: rewritten guest flow — method-picker portal (`/portal`, `/guest/s/{id}/`), fixed-password + access-token POSTs, OIDC via signed state, per-MAC rate limiting, validated success redirect.
- `app/templates/portal.html`: guest method picker showing only a site's enabled methods.
- Token admin UI: generate (batch), list with usage, revoke; audit logged. **Phase 2 complete.**
- `app/branding.py`: per-site branding resolved over a global-default row (NULL inherits) + BLOB logo/hero helpers with global fallback.
- Guest templates (`base.html`, `success.html`) are now data-driven from resolved branding (color, company name, logo/hero, copy, countdown, custom success redirect).
- `GET /branding/{site}/{logo|hero}` serves BLOB images with cache headers and global fallback.
- Branding admin editor: global defaults + per-site override screens (text/color fields, logo/hero upload with MIME+size validation, live preview).
- `app/unifi.py` rewritten: `list_clients` (SSID filter + normalized stats), `disconnect_client`/`ban_client`/`unban_client`/`extend_session`/`rename_client`; MAC-normalized lookup; failures return safe defaults.
- Live clients admin UI (per-site stats: IP, AP, uptime, throughput, signal) with kick/ban/unban/extend/rename actions + audit; audit-log viewer.
- End-to-end smoke test; DB volume in docker-compose; `PORTAL_ENCRYPTION_KEY`/`ADMIN_PASSWORD` env; README rewrite.

### Fixed
- UniFi client requests now use a (3s connect, 8s read) timeout so an unreachable controller fails fast instead of hanging the admin/guest pages.
- Guest MAC name lookup is now case-insensitive.
- `original_url`/success-redirect are validated (absolute http(s)) before use, closing the previous open-redirect; guest sessions use signed state tokens instead of the in-memory store (survives restarts).
