# Security testing before deployment

Professional checklist and procedures to validate authentication, rate limits, IP blocking, audit logging, and role access **before production go-live**.

Related docs: [SECURITY-GUIDE.md](../SECURITY-GUIDE.md) · [MONITORING.md](MONITORING.md) · [ROLES-AND-PERMISSIONS.md](../ROLES-AND-PERMISSIONS.md)

---

## 1. Pre-deployment checklist (must pass)

| # | Check | How to verify | Pass criteria |
|---|--------|----------------|---------------|
| 1 | Migrations applied | `manage.py migrate --check` | No pending migrations |
| 2 | Cache table exists | `manage.py ensure_cache_table` | `django_cache` table present; self-test passes |
| 3 | `core_ipblock` table | DB or migrate | Table exists after `0024_ipblock` |
| 4 | Health endpoint | `GET /api/health/` | HTTP 200, `database=connected`, **`cache=ok`** (503 in prod if cache broken) |
| 5 | `DEBUG=False` in prod | `.env` | No stack traces to clients |
| 6 | HTTPS / secure cookies | Browser devtools → Application → Cookies | `Secure`, `HttpOnly` on session/JWT cookies |
| 7 | CSRF trusted origins | `.env` `CSRF_TRUSTED_ORIGINS` | Matches your frontend origin |
| 8 | Secrets not in git | `git status` | No `.env` committed |

---

## 2. Automated tests (run every release)

From project root (Windows batch wrapper if path has apostrophe):

```powershell
cmd /c C:\Users\sures\run_finance_cmd.bat manage.py test core.tests.test_invoices core.tests.test_security core.tests.test_admin_security -v 1
cmd /c C:\Users\sures\run_finance_frontend.bat exec npx tsc --noEmit
cmd /c C:\Users\sures\run_finance_frontend.bat test
cmd /c C:\Users\sures\run_finance_frontend.bat build
```

**Expected:** all Django security tests OK, TypeScript clean, Vitest green, build succeeds.

---

## 3. Manual security tests (staging)

Use a **staging database**, not production. Record results in a simple table (date, tester, pass/fail).

### 3.1 Authentication and lockout

1. Open `/login` in a private window.
2. Enter a **valid email** with **wrong password** 5 times.
3. On the 6th attempt, expect **429** or lockout message (“Too many failed attempts…”).
4. Log in with **correct password** from another browser (or after lockout window in dev with lowered thresholds).
5. **Admin → Security Center → Audit log:** filter `auth.login_fail` — failed attempts appear with IP.

**Pass:** lockout triggers; successful login clears account lockout; audit rows exist.

### 3.2 IP auto-block (optional in staging)

Lower thresholds temporarily in `.env` (staging only):

```env
IP_BLOCK_FAIL_THRESHOLD=5
IP_BLOCK_FAIL_WINDOW_SECONDS=300
```

1. From one machine/IP, fail login 5 times.
2. Expect **403** with `ip_blocked` on subsequent API calls (including `/api/health/` if middleware applies).
3. **Admin → Security Center → IP blocks:** entry shows `is_auto: true`.
4. **Unblock** the IP; API works again.

**Pass:** middleware blocks; admin can unblock; audit shows `security.ip_block` and `security.ip_block_denied`.

### 3.3 Rate limiting (429)

1. Log in as accounting user.
2. Rapidly refresh a heavy list (e.g. invoices) or run a script:

```powershell
# Example: 10 rapid export requests (should hit ExportThrottle 5/min)
1..8 | ForEach-Object { Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/invoices/export.csv" -WebSession $session }
```

3. UI should show toast: “Too many requests…”

**Pass:** HTTP 429 after limit; no server crash.

### 3.4 Role-based access (RBAC)

| Action | User role | Expected |
|--------|-----------|----------|
| Open `/dashboard/accounting-team/invoices` | receptionist | Redirect / denied |
| Same URL | admin | Access OK (super user) |
| `GET /api/admin/security/audit-logs/` | accounting_team | 403 |
| Same | admin | 200 |
| Create invoice API | receptionist | 403 |

**Pass:** server returns 403 (never rely on UI hide alone); admin reaches all modules.

### 3.5 Financial audit trail

1. Create or update an invoice (accounting user).
2. Export invoices CSV.
3. Receive a customer payment.
4. **Admin → Security Center → Audit log:** filter `financial.mutation` and export entries.

**Pass:** rows for invoice create/update, `export downloaded: invoices.csv`, receive payment.

### 3.6 Permission denied logging

1. As **receptionist**, call `POST /api/invoices/` (via browser network tab or API client).
2. Audit log should include `auth.permission_denied` for financial path.

**Pass:** 403 response + audit row (no PII in detail body).

### 3.7 Session and logout

1. Log in; confirm `skyline_access` / refresh cookies (httpOnly).
2. Log out; cookies cleared; `/dashboard/*` redirects to login.
3. Replay old JWT in Postman without cookies → 401.
4. Stay idle (no mouse/keyboard) for **`VITE_SESSION_IDLE_MINUTES`** (default 15) → auto redirect to `/login`.

**Pass:** no access after logout; refresh rotation works; idle timeout logs out.

---

## 4. Production environment variables

| Variable | Purpose | Recommended prod |
|----------|---------|------------------|
| `DJANGO_DEBUG` | Debug mode | `false` |
| `DJANGO_SECRET_KEY` | Signing | Long random secret |
| `CACHE_BACKEND` | Throttle + lockout | `database` (default) |
| `IP_BLOCK_FAIL_THRESHOLD` | Auto IP block | `20` |
| `IP_BLOCK_FAIL_WINDOW_SECONDS` | Fail window | `900` |
| `JWT_ACCESS_MINUTES` | Access token TTL | `15` |
| `CORS_ALLOWED_ORIGINS` | SPA origin | Exact production URL |
| `CSRF_TRUSTED_ORIGINS` | CSRF | Same as CORS + API host |

---

## 5. Post-deploy smoke test (5 minutes)

1. `GET /api/health/` → healthy.
2. Login as each role once (receptionist, accounting, admin).
3. Admin opens **Overview** and **Security Center**.
4. Create one test transaction or invoice in staging copy; verify audit.
5. Configure external uptime ping (see [MONITORING.md](MONITORING.md)).

---

## 6. What to do if a test fails

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Lockout not working across workers | Missing `django_cache` table | `ensure_cache_table`; `CACHE_BACKEND=database` |
| 429 never appears | Throttle not on view | Check view `throttle_classes` / mixin |
| IP block not applied | Migration missing | `migrate`; check `core_ipblock` |
| Admin Security 500 | DB / permissions | Check logs; verify admin role in `users_profile` |
| CSRF 403 on POST | Origin mismatch | Update `CSRF_TRUSTED_ORIGINS` |

---

## 7. Sign-off template

Copy for release notes:

```text
Security pre-deploy sign-off
Date:
Environment: staging / production
Tester:
Automated tests: PASS / FAIL
Manual RBAC: PASS / FAIL
Lockout + IP block: PASS / FAIL / N/A
Audit log verified: PASS / FAIL
Health + monitoring: PASS / FAIL
Approved for deploy: YES / NO
```

---

*Last updated: security hardening release (IP block + audit expansion + admin Security Center).*
