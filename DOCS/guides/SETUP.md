# Setup guide — Skyline Finance

Canonical installation, environment, migrations, cache setup, frontend build, and run modes for **development** and **production**.

Production security checklist: [Live deployment security](LIVE-DEPLOYMENT-SECURITY.md)

---

## Prerequisites

| Requirement | Notes |
|-------------|--------|
| Python **3.10+** | Used by Django 5.0 |
| Node.js **18+** and npm | For Vite/React build |
| PostgreSQL **14+** | Existing schema with legacy tables; app adds managed tables only |
| Git | Standard clone workflow |

---

## 1. Clone and enter the project

```bash
cd Finance
```

*(Replace with your clone path, e.g. `Sky-Line-Tours/Finance-System/Finance`.)*

---

## 2. Python virtual environment

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
pip install -r requirements.txt
```

> **Python 3.13 on Windows:** `requirements.txt` pins `psycopg2-binary` 2.9.12 for prebuilt wheels.

---

## 3. Environment variables

```bash
cp .env.example .env   # Linux/macOS
copy .env.example .env # Windows
```

Edit `.env` — see root `.env.example` for the full list. **Production-critical:**

| Variable | Purpose |
|----------|---------|
| `DJANGO_DEBUG` | Must be `false` on live VPS |
| `CACHE_BACKEND` | Use `database` (default) for throttles + lockout across Gunicorn workers |
| `CORS_ALLOWED_ORIGINS` / `CSRF_TRUSTED_ORIGINS` | Exact browser origin (HTTPS in prod) |
| `JWT_ACCESS_MINUTES` | Access token TTL (default 15) |
| `IP_BLOCK_*` | Auto IP block thresholds |

Optional frontend `.env` (copy `frontend/.env.example`):

| Variable | Purpose |
|----------|---------|
| `VITE_SESSION_IDLE_MINUTES` | Idle auto-logout (default 15, match JWT) |

---

## 4. Align models with your database

```bash
python manage.py inspectdb
```

Keep legacy models as `managed = False` with explicit `db_table`. **Do not** migrate legacy tables.

---

## 5. Migrations and seed data

```bash
python manage.py migrate
python manage.py ensure_cache_table
python manage.py skyline_seed_egp
```

`ensure_cache_table` creates the PostgreSQL `django_cache` table and verifies read/write. **Required** for rate limits, login lockout, and IP auto-block.

Optional:

```bash
python manage.py ensure_ceo_user
```

---

## 6. Frontend build

```bash
cd frontend
npm install
npm run build
cd ..
python manage.py collectstatic --noinput
```

---

## 7. Run modes

### Development (hot reload)

| Terminal | Command | URL |
|----------|---------|-----|
| API | `python manage.py runserver 0.0.0.0:8000` | http://127.0.0.1:8000 |
| UI | `cd frontend && npm run dev` | http://localhost:3000 |

### Single port (API + built SPA)

After build:

- **Windows:** `start.bat`
- **Linux/macOS:** `./start.sh`

Both scripts run `migrate`, **`ensure_cache_table`**, seed EGP, build, collectstatic, and start Django on port 8000.

---

## 8. Smoke checks

| Check | Expected |
|--------|----------|
| `GET /api/health/` | HTTP 200, `"cache":"ok"`, `"database":"connected"` |
| Login | `POST /api/auth/login/` with email/password |
| Lockout (staging) | 5 wrong passwords → 429 on 6th attempt |

---

## 9. Production VPS deploy

Automated: push to `main` → GitHub Actions → `scripts/vps-deploy.sh` on the VPS.

The deploy script runs `ensure_cache_table`, validates health JSON (`cache=ok`), and restarts Gunicorn.

Manual one-time on VPS if cache was never initialized:

```bash
cd /var/www/stayline/skyline-finance
sudo -u stayline .venv/bin/python manage.py ensure_cache_table
sudo systemctl restart skyline-finance-gunicorn
```

Full checklist: [Live deployment security](LIVE-DEPLOYMENT-SECURITY.md)

---

## 10. Common issues

| Symptom | Fix |
|---------|-----|
| Lockout / 429 never on live | Run `ensure_cache_table`; set `CACHE_BACKEND=database` |
| Health shows `cache=error` | Same; deploy now fails if cache broken |
| CORS / CSRF 403 | Match `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` to site URL |
| Session never ends | Set `VITE_SESSION_IDLE_MINUTES` in frontend build env |
| Blank page on :8000 | `npm run build` + `collectstatic` |

---

## 11. Next steps

- [Security guide](../SECURITY-GUIDE.md)
- [Security testing runbook](../runbooks/SECURITY-TESTING.md)
- [API reference](../API-REFERENCE.md)
- [Commands runbook](../COMMANDS_RUNBOOK.md)

---

## 12. اردو میں مختصر راہنمائی

1. `.venv` بنا کر `pip install -r requirements.txt`  
2. `.env.example` سے `.env` بنائیں  
3. `migrate` → **`ensure_cache_table`** → `skyline_seed_egp`  
4. Frontend build + `collectstatic`  
5. Dev: `runserver` + `npm run dev`؛ production-style: `start.bat` / `./start.sh`

---

*Canonical setup path. Legacy filename `SETUP-AND-RUN-GUIDE.md` redirects here.*
