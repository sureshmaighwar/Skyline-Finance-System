# Live deployment security checklist

Why security controls (rate limits, login lockout, IP auto-block) can work **locally** but fail on the **live VPS**, and how to verify production is hardened.

Related: [SECURITY-GUIDE.md](../SECURITY-GUIDE.md) · [SECURITY-TESTING.md](../runbooks/SECURITY-TESTING.md) · [MONITORING.md](../runbooks/MONITORING.md) · [Setup guide](SETUP.md)

---

## Root cause summary (June 2026)

| Symptom on live | Typical cause | Fix |
|-----------------|---------------|-----|
| Login lockout never triggers | `django_cache` table missing; cache writes fail silently | Run `python manage.py ensure_cache_table` on VPS (now in `scripts/vps-deploy.sh`) |
| Rate limit (429) never appears | Same — DRF throttles use Django cache | Same |
| IP auto-block counters reset | File cache on ephemeral disk **or** per-worker LocMem | Use `CACHE_BACKEND=database` (default) + shared PostgreSQL cache table |
| Deploy “healthy” but security broken | Health returned HTTP 200 with `cache=error` | Health now returns **503** when cache/DB degraded in production; deploy script validates JSON |
| Auto-logout feels absent | JWT refresh extended session up to 7 days; no idle timer | Frontend `useSessionIdleTimeout` (default 15 min idle, env `VITE_SESSION_IDLE_MINUTES`) |
| Invoice / Receive Payment blank after login | Lazy chunks requested at `/static/static/js/...` (404) | Vite `base: '/static/'` must **not** duplicate `static/` in Rollup output paths — see **Static assets** below |
| Browser tab has no logo | Missing favicon in SPA template | `frontend/public/favicon.svg` + `<link rel="icon">` in `templates/index.html` |
| Lockout works once then stops | Multiple Gunicorn workers without shared cache | DatabaseCache + `ensure_cache_table` |

**Local dev often “works”** because:

- Single `runserver` process shares one cache backend.
- Developers may have run `createcachetable` manually once.
- File cache under `var/django_cache/` persists on disk between restarts.

**Production failed** because `scripts/vps-deploy.sh` ran `migrate` but **not** `createcachetable` / `ensure_cache_table`, so throttles and lockout had no durable store across Gunicorn workers.

---

## Production `.env` requirements

Set on the VPS at `/var/www/stayline/skyline-finance/.env` (see root `.env.example`):

```env
DJANGO_DEBUG=false
DJANGO_SECRET_KEY=<long-random>
DJANGO_ALLOWED_HOSTS=finance.staylinebooking.com
CACHE_BACKEND=database
CORS_ALLOWED_ORIGINS=https://finance.staylinebooking.com
CSRF_TRUSTED_ORIGINS=https://finance.staylinebooking.com
JWT_ACCESS_MINUTES=15
JWT_REFRESH_DAYS=7
JWT_COOKIE_SAMESITE=Strict
IP_BLOCK_FAIL_THRESHOLD=20
IP_BLOCK_FAIL_WINDOW_SECONDS=900
```

Do **not** set `CACHE_BACKEND=file` on multi-worker Gunicorn unless you accept weaker cross-worker lockout (not recommended).

---

## Deploy pipeline (GitHub Actions → VPS)

1. Push to `main` triggers `.github/workflows/deploy-production.yml`.
2. SSH runs `scripts/vps-deploy.sh` which now:
   - `migrate`
   - **`ensure_cache_table`** (creates `django_cache` if needed + self-test)
   - frontend build + `collectstatic`
   - restart Gunicorn
   - **`GET /api/health/`** must show `"cache":"ok"` and `"status":"healthy"` or deploy **fails**

Manual one-time fix on VPS (if cache was broken before this release):

```bash
cd /var/www/stayline/skyline-finance
sudo -u stayline .venv/bin/python manage.py ensure_cache_table
sudo systemctl restart skyline-finance-gunicorn
curl -s https://finance.staylinebooking.com/api/health/ | jq .
```

---

## Post-deploy verification (5 minutes)

| Step | Command / action | Pass |
|------|------------------|------|
| 1 | `GET /api/health/` | HTTP **200**, `"cache":"ok"`, `"cache_backend":"DatabaseCache"` |
| 2 | Wrong password × 5 on `/login` | 6th attempt → **429** lockout message |
| 3 | Rapid API calls (export) | **429** toast in UI |
| 4 | Admin → Security Center | Audit shows `auth.login_fail` |
| 5 | Idle 15+ min (no mouse/keys) | Redirect to `/login` |
| 6 | Browser cookies | `skyline_access` / refresh: **HttpOnly**, **Secure** |

Full manual matrix: [SECURITY-TESTING.md](../runbooks/SECURITY-TESTING.md).

---

## Middleware order (reference)

Security middleware is active in `finance_backend/settings.py`:

1. `SecurityMiddleware`
2. `WhiteNoiseMiddleware`
3. `IpBlockMiddleware` ← before auth; blocks `/api/*` (not static/media)
4. Session, CORS, CSRF, auth, security headers

No change required if using repo defaults.

---

## Static assets (SPA lazy chunks)

Vite production `base` is `/static/`. Rollup output must use **`js/`** and **`css/`** (not `static/js/`), so browser URLs are:

- Entry: `/static/js/index-<hash>.js` (from `templates/index.html`)
- Lazy routes: `/static/js/InvoicesPage-<hash>.js` (same single prefix)

**Wrong (404):** `/static/static/js/InvoicesPage-*.js`

Django collects from `frontend/build/` (`STATICFILES_DIRS`). Deploy script verifies:

- Entry CSS/JS in `frontend/build/css/` and `frontend/build/js/`
- `InvoicesPage-*.js` exists
- Entry bundle does **not** contain the string `/static/static/`

After deploy, spot-check:

```bash
curl -I "https://finance.staylinebooking.com/static/js/InvoicesPage-<hash>.js"
# Expect HTTP 200
```

---

## Production error UX (console vs UI)

| Console message | App issue? | User-facing handling |
|-----------------|------------|----------------------|
| `GET /api/auth/me/` 401 on `/login` | Expected (no session) | Skipped via `bootstrapSession()` on login route |
| `XHR finished loading` | No — DevTools network log | N/A |
| CSP `blob:` script blocked | Usually **browser extensions** | Document only; do not widen CSP unless app requires it |
| `message channel closed` | Browser extension | Ignore |
| Chunk / CSS preload 404 | **Yes** — static path bug | Fixed by static asset rules above; `AppErrorBoundary` shows retry dialog |
| Server 5xx / network offline | Yes | Sonner toast via axios + React Query global handlers |

Production build strips `console.*` (`vite.config.ts` esbuild drop). User-visible errors use **Sonner toasts** and **`AppErrorDialog`** (critical / chunk load failures).

---

## When things still fail

1. Check Gunicorn logs: `journalctl -u skyline-finance-gunicorn -n 100`
2. Confirm `django_cache` table exists in PostgreSQL (`\dt django_cache`)
3. Confirm production `.env` is loaded by systemd (`EnvironmentFile=` in unit)
4. Confirm reverse proxy forwards `X-Forwarded-For` if IP block tests use client IP
5. Re-run [SECURITY-TESTING.md](../runbooks/SECURITY-TESTING.md) on staging

---

*Last updated: static lazy-chunk path fix, favicon, in-app error dialog, production error UX.*
