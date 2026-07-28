# Guest Portal: Multi-method Auth, Admin Panel & Branding — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add per-site multi-method guest auth (OIDC/password/token), a web admin panel, and admin-editable per-site branding to the UniFi guest portal, backed by SQLite.

**Architecture:** Single FastAPI service, single instance, SQLite on a Docker volume as source of truth. Env vars seed the DB once on first boot. Secrets encrypted at rest (Fernet); passwords bcrypt-hashed. Guest sessions carried in signed state tokens (stateless). Modules split by responsibility under `app/`.

**Tech Stack:** FastAPI, SQLite (stdlib `sqlite3`), cryptography (Fernet), bcrypt, itsdangerous (signed state), Jinja2, httpx, unifi-utils-python, pytest.

## Global Constraints

- Python 3.12 target (Docker `python:3.12-alpine`); code must also run on 3.14 (local venv).
- No real production calls: all UniFi/Authentik interactions mocked in tests; dummy `.env` for local runs.
- Secrets (`unifi_api_key`, OIDC `client_secret`) Fernet-encrypted at rest; fixed passwords bcrypt-hashed.
- DB is source of truth after first-boot seed; only `PORTAL_SECRET_KEY`, `PORTAL_ENCRYPTION_KEY`, `ADMIN_PASSWORD` read from env thereafter.
- All guest text Jinja-autoescaped; no raw HTML editing.
- Maintain `CHANGELOG.md` (Keep a Changelog format); update it per task.
- Commit per task; work on branch `feature/auth-admin-branding`.
- Spec: `docs/superpowers/specs/2026-07-27-guest-portal-auth-admin-branding-design.md`.

## Test strategy

- Run: `.venv/bin/pytest` from repo root. `tests/` mirrors `app/`.
- FastAPI `TestClient` for routes; `respx`/monkeypatch for httpx (Authentik); monkeypatch `unifi_utils.UnifiUtils` for UniFi.
- Each task: write failing test → confirm fail → implement → confirm pass → update CHANGELOG → commit.

## File structure

```
app/
  config.py      # env bootstrap (rewritten): secret key, encryption key, admin password, seed source
  crypto.py      # NEW: Fernet enc/dec, bcrypt hash/verify
  db.py          # NEW: connection, schema, migrations, seed
  models.py      # NEW: dataclasses + query fns for sites, branding, oidc, tokens, audit, sessions
  state.py       # NEW: signed state token encode/decode; url validation
  branding.py    # NEW: resolve per-site branding over global; blob helpers
  auth/oidc.py   # moved from auth.py
  auth/password.py  # NEW
  auth/token.py     # NEW
  admin/session.py  # NEW: admin login + guard
  admin/routes.py   # NEW: /admin/* router
  unifi.py       # extended: list_clients, kick, block, unblock, extend, rename (MAC-normalized)
  main.py        # rewritten wiring + guest routes + branding serving
  templates/...  # portal.html NEW; base/success data-driven; admin/*.html
tests/...        # mirrors app/
```

---

## PHASE 1 — Foundation + Admin (DB, crypto, seed, admin auth, sites CRUD, toggles, limits)

### Task 1: Crypto helpers (Fernet + bcrypt)

**Files:** Create `app/crypto.py`, `tests/test_crypto.py`

**Interfaces — Produces:**
- `make_cipher(key: str) -> Fernet`
- `encrypt(cipher, plaintext: str) -> bytes`
- `decrypt(cipher, token: bytes) -> str`
- `hash_password(pw: str) -> str`
- `verify_password(pw: str, hashed: str) -> bool`
- `generate_key() -> str` (urlsafe Fernet key)

- [ ] Step 1: Write `tests/test_crypto.py` — round-trip encrypt/decrypt returns original; wrong key raises; `verify_password` true for correct, false for wrong; `hash_password` output differs each call (salt).
- [ ] Step 2: Run `.venv/bin/pytest tests/test_crypto.py -v` → FAIL (module missing).
- [ ] Step 3: Implement `app/crypto.py` using `cryptography.fernet.Fernet` and `bcrypt`.
- [ ] Step 4: Run tests → PASS.
- [ ] Step 5: Update CHANGELOG (`Added: crypto helpers`); commit.

### Task 2: DB connection + schema init

**Files:** Create `app/db.py`, `tests/test_db.py`

**Interfaces — Produces:**
- `connect(path: str) -> sqlite3.Connection` (row_factory=Row, `PRAGMA foreign_keys=ON`)
- `init_schema(conn)` — creates all tables from §4 (sites, oidc_config, site_branding, tokens, token_redemptions, admin_sessions, audit_log) idempotently.
- `SCHEMA_VERSION` constant + `meta` table for future migrations.

- [ ] Step 1: `tests/test_db.py` — after `init_schema`, all expected tables exist (query `sqlite_master`); calling twice is idempotent; foreign_keys pragma on.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement `app/db.py` with `CREATE TABLE IF NOT EXISTS` statements matching spec §4.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG (`Added: SQLite schema`); commit.

### Task 3: Models — Site + OidcConfig CRUD

**Files:** Create `app/models.py`, `tests/test_models_site.py`

**Interfaces — Produces (site):**
- `Site` dataclass (all `sites` columns; `unifi_api_key` decrypted in memory).
- `create_site(conn, cipher, site: Site)`, `get_site(conn, cipher, id) -> Site|None`, `list_sites(conn, cipher) -> list[Site]`, `update_site(conn, cipher, site)`, `delete_site(conn, id)`.
- `OidcConfig` dataclass + `get_oidc(conn, cipher)`, `set_oidc(conn, cipher, cfg)`.
- API keys/secrets stored via `crypto.encrypt`, returned decrypted.

- [ ] Step 1: `tests/test_models_site.py` — create→get returns equal Site with decrypted key; api key stored encrypted (raw column != plaintext); update persists; list returns all; oidc set/get round-trips secret.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement site + oidc functions in `app/models.py`.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 4: Config bootstrap (env → settings) + first-boot seed

**Files:** Rewrite `app/config.py`, Create `tests/test_config_seed.py`

**Interfaces — Produces:**
- `Settings` dataclass: `db_path, secret_key, encryption_key, admin_password, admin_group_default`.
- `load_settings() -> Settings` (reads env; generates/derives nothing secret silently — requires `PORTAL_ENCRYPTION_KEY`).
- `seed_if_empty(conn, cipher, settings)` — if `sites` empty: import `SITES` json + `AUTHENTIK_*` env into DB; create global-default branding row from current hardcoded values; import `app/static/pup.jpg` + `jfmt-pdx-logo.svg` into global blobs. Returns bool seeded.

- [ ] Step 1: `tests/test_config_seed.py` — with a temp DB + fake env (SITES json, AUTHENTIK_*), `seed_if_empty` creates 2 sites + oidc + global branding row; second call returns False (no dup).
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement `config.py` + seed (branding/blob import guarded if files missing).
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 5: Signed state tokens + URL validation

**Files:** Create `app/state.py`, `tests/test_state.py`

**Interfaces — Produces:**
- `dump_state(secret, data: dict) -> str`, `load_state(secret, token: str, max_age=600) -> dict` (raises on tamper/expiry).
- `safe_redirect(url: str, fallback: str) -> str` — returns url only if absolute http/https, else fallback.

- [ ] Step 1: `tests/test_state.py` — round-trip dict; tampered token raises; expired (max_age=-1) raises; `safe_redirect` passes https URL, rejects `javascript:` and relative to fallback.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement with `itsdangerous.URLSafeTimedSerializer` + urllib.parse validation.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 6: Admin session (env password + guard)

**Files:** Create `app/admin/session.py`, `app/admin/__init__.py`, `tests/test_admin_session.py`

**Interfaces — Produces:**
- `create_session(conn, subject, method) -> str` (sid), `get_session(conn, sid) -> row|None` (None if expired), `delete_session(conn, sid)`.
- `verify_env_password(settings, pw) -> bool` (constant-time).
- `require_admin` FastAPI dependency reading `admin_sid` cookie → 303 redirect to `/admin/login` if invalid.

- [ ] Step 1: `tests/test_admin_session.py` — create→get returns subject; expired session (manually set past `expires_at`) returns None; `verify_env_password` true/false; wrong sid → None.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement session store + password verify (`hmac.compare_digest`).
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 7: App wiring + lifespan (DB init/seed on startup)

**Files:** Rewrite `app/main.py` (minimal: app, lifespan, DB in `app.state`), Create `tests/test_app_boot.py`

**Interfaces — Produces:**
- `create_app(settings=None) -> FastAPI` factory; startup runs `init_schema` + `seed_if_empty`; `app.state.conn`, `app.state.cipher`, `app.state.settings`.
- `GET /healthz` → `{"status":"ok"}`.

- [ ] Step 1: `tests/test_app_boot.py` — `TestClient(create_app(test_settings))` with temp DB + monkeypatched env; `/healthz` 200; DB has seeded sites.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement factory + lifespan. Keep existing guest routes temporarily importable (move OIDC to `auth/oidc.py` in Task 8).
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 8: Move OIDC to auth/oidc.py; admin login routes

**Files:** Create `app/auth/oidc.py` (from `auth.py`), `app/auth/__init__.py`, `app/admin/routes.py`, `app/templates/admin/login.html`; Modify `app/main.py` (mount admin router); `tests/test_admin_login.py`

**Interfaces — Produces:**
- `oidc.get_authorization_url(oidc_cfg, base_url, state, scope=...)`, `exchange_code_for_token`, `get_userinfo` (now take `OidcConfig` not `AppConfig`).
- Admin routes: `GET /admin/login`, `POST /admin/login` (env password), `GET /admin/logout`, `GET /admin` (dashboard, guarded).

- [ ] Step 1: `tests/test_admin_login.py` — GET `/admin` unauthenticated → 303 to login; POST correct env password → sets cookie, `/admin` 200; wrong password → 401/re-render; logout clears session.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement oidc move + admin login (env path first; OIDC admin path in Task 9).
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 9: Admin OIDC login (group check)

**Files:** Modify `app/admin/routes.py`, `app/auth/oidc.py`; `tests/test_admin_oidc.py`

**Interfaces — Produces:**
- `GET /admin/login/oidc` → redirect to Authentik with admin state; `GET /admin/callback` → exchange, check `admin_group` in userinfo groups → create session or 403.

- [ ] Step 1: `tests/test_admin_oidc.py` (httpx mocked) — callback with user in admin group → session created; not in group → 403.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement OIDC admin flow (reuse signed state with `kind=admin`).
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 10: Sites CRUD admin UI + audit log

**Files:** Modify `app/models.py` (audit helpers), `app/admin/routes.py`; Create `app/templates/admin/sites.html`, `app/templates/admin/site_edit.html`; `tests/test_admin_sites.py`

**Interfaces — Produces:**
- `add_audit(conn, actor, action, target, detail)`, `list_audit(conn, limit)`.
- Routes: `GET /admin/sites`, `GET /admin/sites/new`, `POST /admin/sites`, `GET /admin/sites/{id}`, `POST /admin/sites/{id}` (edit incl. toggles, session limit, set fixed password), `POST /admin/sites/{id}/delete`, `POST /admin/sites/{id}/test` (UniFi test conn, mocked).

- [ ] Step 1: `tests/test_admin_sites.py` (authed client) — create site persists + audit row; edit toggles oidc off persists; set fixed password stores bcrypt hash (not plaintext); delete removes.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement routes + templates + audit.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit. **End Phase 1.**

---

## PHASE 2 — Guest auth methods (portal picker, password, token)

### Task 11: Token model (generate/validate/consume)

**Files:** Modify `app/models.py`, Create `app/auth/token.py`, `tests/test_token.py`

**Interfaces — Produces:**
- `Token` dataclass; `create_token(conn, **fields) -> Token` (random `code` via secrets); `get_token_by_code(conn, code) -> Token|None`; `list_tokens(conn)`; `revoke_token(conn, id)`.
- `token.validate_and_consume(conn, code, site_id, mac, ua) -> Result(ok, duration_minutes, reason)` — checks revoked/expiry/uses/site scope/single-use-per-mac; on ok records redemption + increments uses (transaction).

- [ ] Step 1: `tests/test_token.py` — valid single-use consumes once, second use for new mac fails (max_uses=1); expired fails; revoked fails; site-scoped mismatch fails; multi-use decrements remaining; same mac re-redeem of multi-use allowed/blocked per rule (blocked for single-use).
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement token model + validate/consume with a DB transaction.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 12: Password auth + duration resolution

**Files:** Create `app/auth/password.py`, `tests/test_password_auth.py`

**Interfaces — Produces:**
- `password.verify(site, pw) -> bool` (bcrypt against `site.fixed_password_hash`).
- `resolve_duration(method, site, token=None, userinfo=None) -> int` (oidc: attr or site limit; password: site limit; token: token.duration).

- [ ] Step 1: `tests/test_password_auth.py` — correct pw true, wrong false, unset hash false; `resolve_duration` returns site limit for password, attr override for oidc, token duration for token.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 13: Rate limiter

**Files:** Create `app/ratelimit.py`, `tests/test_ratelimit.py`

**Interfaces — Produces:**
- `RateLimiter(max_attempts, window_s)` with `.check(key) -> bool` (True=allowed) and `.reset(key)`; in-memory sliding window; monotonic clock injectable for tests.

- [ ] Step 1: `tests/test_ratelimit.py` — allows up to N, blocks N+1 within window, allows again after window (injected clock).
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 14: Guest portal picker + method POSTs

**Files:** Rewrite guest routes in `app/main.py`; Create `app/templates/portal.html`; Modify `app/unifi.py` usage; `tests/test_guest_flow.py`

**Interfaces — Produces:**
- `GET /portal` + `GET /guest/s/{site_id}/` → render `portal.html` with enabled methods + signed state (no immediate redirect unless only OIDC and auto-redirect desired; show picker).
- `POST /portal/password` (state, password) → verify + authorize (UniFi mocked) → success page.
- `POST /portal/token` (state, code) → validate_and_consume → authorize → success.
- `GET /callback` → OIDC path unchanged, uses resolved duration.
- CSRF token in forms; rate limiter on password/token.

- [ ] Step 1: `tests/test_guest_flow.py` (UniFi mocked) — portal shows only enabled methods; correct password authorizes + success; wrong password re-renders error + no authorize; valid token authorizes; disabled method POST → 403; rate limit blocks after N wrong.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement routes + template + CSRF + wiring.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 15: Token admin UI (generate/list/revoke)

**Files:** Modify `app/admin/routes.py`; Create `app/templates/admin/tokens.html`; `tests/test_admin_tokens.py`

**Interfaces — Produces:**
- Routes: `GET /admin/tokens`, `POST /admin/tokens` (batch quantity, site, max_uses, expiry, duration, label), `POST /admin/tokens/{id}/revoke`.

- [ ] Step 1: `tests/test_admin_tokens.py` — generate qty=3 creates 3 codes + audit; list shows usage; revoke sets revoked and token then fails guest validation.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit. **End Phase 2.**

---

## PHASE 3 — Branding + live clients

### Task 16: Branding model + resolver

**Files:** Modify `app/models.py`; Create `app/branding.py`, `tests/test_branding.py`

**Interfaces — Produces:**
- `Branding` dataclass (fields §7); `get_branding(conn, site_id) -> row`, `get_global_branding(conn)`, `upsert_branding(conn, site_id, **fields)`, `set_blob(conn, site_id, which, blob, ctype)`, `get_blob(conn, site_id, which) -> (blob, ctype)|None` (falls back to global).
- `resolve(conn, site_id) -> dict` — per-site fields over global defaults (None inherits).

- [ ] Step 1: `tests/test_branding.py` — global defaults returned when site row absent; per-site override wins for set fields, inherits None fields; blob fallback to global; upsert persists.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 17: Data-driven templates + blob serving

**Files:** Rewrite `app/templates/base.html`, `success.html`; Modify `app/main.py` (pass resolved branding; add `GET /branding/{site}/{which}`); `tests/test_branding_render.py`

**Interfaces — Produces:**
- `GET /branding/{site_id}/logo` and `/hero` → bytes with content-type + cache header, 404 if none.
- Guest pages render `primary_color`, `company_name`, copy, countdown, `success_redirect_url` from resolved branding.

- [ ] Step 1: `tests/test_branding_render.py` — portal page contains custom company_name + color; logo route returns seeded bytes/type; success uses `success_redirect_url` when set (validated).
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement templates + route.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 18: Branding admin editor (fields + uploads + preview)

**Files:** Modify `app/admin/routes.py`; Create `app/templates/admin/branding.html`; `tests/test_admin_branding.py`

**Interfaces — Produces:**
- Routes: `GET /admin/branding` (global) + `GET /admin/sites/{id}/branding`, `POST` (text fields), `POST .../upload` (logo/hero, MIME+size validated ≤512KB), `GET /admin/sites/{id}/preview`.

- [ ] Step 1: `tests/test_admin_branding.py` — POST fields persists + reflected on portal; upload valid png stored, served; oversized/invalid MIME rejected 400; preview renders.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement with `python-multipart` upload + validation.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 19: UniFi client ops (list/stats/kick/block/unblock/extend/rename)

**Files:** Rewrite `app/unifi.py`; `tests/test_unifi_ops.py`

**Interfaces — Produces:**
- `list_clients(site, ssid=None) -> list[dict]` (ActiveClientsGet, filter essid, normalized fields: name, mac, ip, ap_mac, uptime, tx_bytes, rx_bytes, signal).
- `disconnect_client(site, mac)` (ClientKickPost), `ban_client`/`unban_client` (ClientBlock/Unblock), `extend_session(site, mac, minutes)` (ClientAuthorizeGuestPost), `rename_client(site, mac, name)` (ClientModifyPut, MAC-normalized lookup).

- [ ] Step 1: `tests/test_unifi_ops.py` (UnifiUtils monkeypatched) — list filters by ssid + normalizes; kick/ban/unban call correct UnifiAPI symbol with mac; rename resolves `_id` case-insensitively; failures return False/[] not raise.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement using verified symbols (`ClientKickPost`, `ClientBlockPost`, `ClientUnblockPost`, `ClientAuthorizeGuestPost`, `ClientModifyPut`, `ActiveClientsGet`).
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 20: Live clients admin UI + actions + audit

**Files:** Modify `app/admin/routes.py`; Create `app/templates/admin/clients.html`, `app/templates/admin/audit.html`; `tests/test_admin_clients.py`

**Interfaces — Produces:**
- Routes: `GET /admin/clients` (per-site, live list), `POST /admin/clients/{site}/{mac}/{action}` (action ∈ kick|ban|unban|extend|rename) → calls unifi + audit; `GET /admin/audit`.

- [ ] Step 1: `tests/test_admin_clients.py` (unifi mocked) — clients list renders stats; kick action calls unifi + writes audit; invalid action 400; audit page lists entries.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: CHANGELOG; commit.

### Task 21: Compose volume + docs + full smoke

**Files:** Modify `docker-compose.portal.yml` (named volume for DB), `.env.example` (add `PORTAL_ENCRYPTION_KEY`, `ADMIN_PASSWORD`), `README.md`, `requirements.txt` (bcrypt, itsdangerous); `tests/test_smoke.py`

- [ ] Step 1: `tests/test_smoke.py` — end-to-end with TestClient: boot→seed→admin login→create token→guest redeems→success; all green.
- [ ] Step 2: Run full suite `.venv/bin/pytest` → PASS.
- [ ] Step 3: Update compose/env/README/requirements.
- [ ] Step 4: Docker build + boot + curl drive (manual smoke as in review).
- [ ] Step 5: CHANGELOG (`1.0.0` section); commit. **End Phase 3.**

---

## Self-review notes

- **Spec coverage:** §2 decisions → Tasks across phases; §4 schema → T2; §5 guest flow → T14; §6 admin → T8-10,15,18,20; §7 branding → T16-18; §8 security (crypto T1, state T5, ratelimit T13, CSRF T14, uploads T18); §9 unifi → T19; §10 testing → every task; §11 seed → T4; §12 phasing → phase headers. No gaps.
- **Placeholder scan:** none; each task has concrete interfaces + test intent.
- **Type consistency:** `validate_and_consume` Result used T11→T14; `resolve` branding dict T16→T17; unifi symbols verified against library in T19.
