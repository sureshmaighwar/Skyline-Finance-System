# Security guide — Skyline Finance System

This document summarizes **defence-in-depth** controls implemented for the Finance stack (Django REST + React). It is **not** a substitute for periodic penetration testing and code review.

---

## 1. Authentication & session

| Control | Implementation |
|--------|------------------|
| JWT lifetime | Access **15 minutes** (env `JWT_ACCESS_MINUTES`), refresh **7 days** (`JWT_REFRESH_DAYS`). |
| Idle logout | Frontend **`useSessionIdleTimeout`** — logs out after `VITE_SESSION_IDLE_MINUTES` (default 15) with no user activity. |
| Storage | Access + refresh tokens in **httpOnly** cookies (`JWT_*_COOKIE_NAME`), **Secure** when `DEBUG=False`, **SameSite** `Lax` (dev) / configurable `Strict` (prod via `JWT_COOKIE_SAMESITE`). |
| Rotation | `ROTATE_REFRESH_TOKENS` + `BLACKLIST_AFTER_ROTATION` (SimpleJWT blacklist app). |
| Header fallback | `JWTCookieAuthentication` still accepts `Authorization: Bearer` for tooling. |
| Optional body tokens | Set `EXPOSE_JWT_IN_LOGIN_JSON=true` only for legacy clients (default **off**). |

**Operational:** After deploy, run `python manage.py migrate` so **`token_blacklist`**and **`core_securityauditlog`** tables exist.

---

## 2. CSRF

- `CsrfViewMiddleware` enabled.
- `CSRF_TRUSTED_ORIGINS` / `CORS_ALLOWED_ORIGINS` must list every browser origin (including Vite `http://localhost:3000`).
- Frontend: `axios` uses **`withCredentials: true`** and **`X-CSRFToken`** from the `csrftoken` cookie.
- **Bootstrap:** `GET /api/auth/csrf/` (`CsrfCookieView`) runs before login/refresh POSTs.

---

## 3. Brute-force lockout (login)

Progressive lockout via **Django cache** (**DatabaseCache** by default — multi-worker safe; set `CACHE_BACKEND=file` for single-process dev only):

- After **5** failures → 15 minutes.
- After **10** → 1 hour.
- After **15** → 7 days.

Cleared on successful login.

**Production requirement:** Run `python manage.py ensure_cache_table` after every fresh install or before first Gunicorn start. The VPS deploy script (`scripts/vps-deploy.sh`) and local `start.sh` / `start.bat` do this automatically. Without the `django_cache` table, lockout and throttles **silently fail** on live multi-worker hosts.

See **[Live deployment security](guides/LIVE-DEPLOYMENT-SECURITY.md)** for the full production checklist.

**IP auto-block (no CAPTCHA):** After **20** failed logins from the same IP within **15 minutes** (`IP_BLOCK_FAIL_THRESHOLD`, `IP_BLOCK_FAIL_WINDOW_SECONDS`), the IP is blocked via **`core_ipblock`**. Admins can unblock in **Admin → Security Center**.

---

## 4. Password policy (new / reset)

- Django validators + **`ComplexityValidator`** (10+ chars, upper, lower, digit, special).
- Applies to **admin-created users** and **admin password reset** (`ResetPasswordSerializer`, `AdminUserCreateSerializer`).
- **Login** still allows legacy short passwords (validated only against stored hash).

Hashers: **Argon2** preferred (`argon2-cffi`), with PBKDF2 fallbacks (`PASSWORD_HASHERS`).

---

## 5. Rate limiting (DRF)

| Scope | Rate | Applied to |
|-------|------|------------|
| `user` | 120/min | Default authenticated reads |
| `anon` | 10/min | Login, CSRF cookie |
| `auth_refresh` | 30/min | Token refresh |
| `financial_writes` | 30/min | POST/PUT/DELETE on money endpoints |
| `exports` | 5/min | CSV/PDF exports |
| `search` | 60/min | Dropdown/search endpoints |

Implementation: `core/throttles.py` (`SearchThrottle`, `ExportThrottle`, `FinancialWriteMixin`, etc.).

Frontend shows a toast on **429** and **403** (including `ip_blocked`).

---

## 6. Transport & headers (production)

When `DEBUG=False`:

- `SECURE_SSL_REDIRECT`, HSTS, `X_FRAME_OPTIONS=DENY`, `SECURE_CONTENT_TYPE_NOSNIFF`, etc.
- **`SecurityHeadersMiddleware`**: Referrer-Policy, Permissions-Policy, **Content-Security-Policy** (API + SPA static).

---

## 7. Input hygiene

- Notes / reasons on key serializers pass through **`strip_html_tags`** to reduce stored XSS.
- **Zod** on the login form (client); **server** remains authoritative.
- `DATA_UPLOAD_MAX_MEMORY_SIZE` capped (default **1 MB** body threshold).

---

## 8. Audit trail

**`core_securityauditlog`** (append-only via application rule; no Django admin add/change/delete):

- Login success/failure, lockout, logout, IP block/unblock.
- Financial mutations: invoice create/update/delete, receive payment create (`financial.mutation`).
- Admin audit CSV export (`security.audit_export`).

Never log passwords or full JWT strings.

---

## 9. Incident checklist

1. Rotate `DJANGO_SECRET_KEY` and redeploy (invalidates sessions/tokens depending on usage).
2. Force logout users (blacklist outstanding refresh tokens if compromise suspected — DB `token_blacklist_*` tables).
3. Review `core_securityauditlog` and reverse proxy logs.
4. Patch dependencies (`pip install -r requirements.txt`, review CVEs).

---

## 10. Out of scope / follow-ups

- **CAPTCHA** on login — intentionally skipped; lockout + IP block + throttles used instead.
- **Device binding** / IP pinning to JWT (trade-offs with mobile/NAT).
- **django-redis** for distributed throttle + lockout (not used — aligns with no-Redis constraint).

Monitoring: see **`DOCS/runbooks/MONITORING.md`**.

Pre-deployment security testing: see **`DOCS/runbooks/SECURITY-TESTING.md`** (checklist, manual tests, sign-off).

---

*See also `.env.example` for tunable security-related variables.*
