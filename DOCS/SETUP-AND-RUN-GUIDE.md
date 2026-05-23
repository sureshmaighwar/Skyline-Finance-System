# Setup and run guide — Skyline Finance

This guide walks through environment preparation, database alignment, migrations, frontend build, and how to run in **development** vs **production-style** (single Django process + Whitenoise).

---

## Prerequisites

| Requirement | Notes |
|-------------|--------|
| Python **3.10+** | Used by Django 5.0 |
| Node.js **18+** and npm | For Vite/React build |
| PostgreSQL **14+** | Existing schema with legacy tables; app adds **two** new tables only |
| Git | Standard clone workflow |

---

## 1. Clone and enter the project

```bash
cd Finance
```

*(Replace with your actual clone path, e.g. `Sky-Line-Tours/Finance-System/Finance`.)*

---

## 2. Python virtual environment (recommended)

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

> **Windows pip self-upgrade:** If `pip install --upgrade pip` fails with *“To modify pip, please run … python.exe -m pip …”*, always use **`python -m pip install --upgrade pip`** (after activating `.venv`). That is the supported way to replace pip inside the virtual environment.

> **Python 3.13 on Windows:** `requirements.txt` pins **`psycopg2-binary` 2.9.12** so pip can install a **prebuilt wheel** for CPython 3.13. Older pins (for example **2.9.9**) often have **no** cp313 wheel and try to compile from source, which can fail at link time with **`unresolved external symbol _PyInterpreterState_Get`** (incompatible C API usage). After `pip install -r requirements.txt` succeeds, verify: `python -c "import django; import psycopg2"`.

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
pip install -r requirements.txt
```

---

## 3. Environment variables

Copy the example file and edit values:

```bash
copy .env.example .env
```

*(Linux/macOS: `cp .env.example .env`.)*

### Variables (reference)

| Variable | Purpose |
|----------|---------|
| `DJANGO_SECRET_KEY` | Secret key; **must** be strong in production |
| `DJANGO_DEBUG` | `true` / `false` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames |
| `POSTGRES_*` | Database connection |
| `CORS_ALLOWED_ORIGINS` | Frontend origins (e.g. Vite on port 3000) |

See root `.env.example` for the full list.

---

## 4. Align models with your real database

Reflected models in `core/models.py` assume typical column names for legacy tables (`users`, `users_profile`, `reservations`, `transactions_log`, etc.). **Your database may differ.**

```bash
python manage.py inspectdb
```

Optionally filter tables:

```bash
python manage.py inspectdb users users_profile reservations transactions_log
```

Reconcile field names and types in `core/models.py` while keeping:

- `managed = False`
- `db_table = 'public.<table_name>'`

for every legacy table. **Do not** add migrations that alter legacy tables.

---

## 5. Apply Django migrations (new tables only)

```bash
python manage.py migrate
```

This creates the **managed** tables (e.g. **`core_currency`**, **`core_detailedtransactionlog`**, **`core_paymentclearance`**) — names follow `Meta.db_table` in `core/models.py`.

### Seed EGP currency row

```bash
python manage.py skyline_seed_egp
```

### Optional: CEO review user

If you use the **CEO** dashboard (`/dashboard/ceo`), create/update the seeded CEO account:

```bash
python manage.py ensure_ceo_user
```

Credentials are defined in `core/management/commands/ensure_ceo_user.py` (change defaults for production).

---

## 6. Frontend install and production build

```bash
cd frontend
npm install
npm run build
cd ..
```

Build output is written under `frontend/build/` (including `frontend/build/static/` for Whitenoise).

Optional: copy `frontend/.env.example` to `frontend/.env` — usually empty for dev (Vite proxies `/api` to Django).

---

## 7. Collect static files (production-style)

```bash
python manage.py collectstatic --noinput
```

Static files are collected into `staticfiles/` and served via Whitenoise when `DEBUG=false` or when using the provided start scripts after build.

---

## 8. Run modes

### A) Development (recommended daily workflow)

**Terminal 1 — Django API**

```bash
python manage.py runserver 0.0.0.0:8000
```

**Terminal 2 — Vite dev server (hot reload)**

```bash
cd frontend
npm run dev
```

Open **http://localhost:3000**. Vite proxies `/api` to **http://127.0.0.1:8000** (see `frontend/vite.config.ts`).

### B) Single command (API + built SPA on port 8000)

Requires a successful `npm run build` first (so `frontend/build/static/js/main.js` exists).

**Windows**

```bat
start.bat
```

**Linux / macOS**

```bash
chmod +x start.sh
./start.sh
```

Then open **http://127.0.0.1:8000/**.

---

## 9. Smoke checks

| Check | Command / URL |
|--------|----------------|
| API health | `GET http://127.0.0.1:8000/api/health/` |
| Django admin | `http://127.0.0.1:8000/admin/` (needs staff-capable user in legacy DB) |
| Login API | `POST /api/auth/login/` with JSON `{"email":"...","password":"..."}` |

Most JSON APIs return:

```json
{
  "success": true,
  "data": { },
  "error": null,
  "message": "OK"
}
```

---

## 10. Common issues

| Symptom | What to check |
|---------|----------------|
| `django.db.utils.OperationalError` | PostgreSQL running, `.env` credentials, database name |
| `ProgrammingError` / missing column | Run `inspectdb` and align `core/models.py` with real column names |
| Blank white page on port 8000 | Run `npm run build`, confirm `frontend/build/static/js/main.js` exists, run `collectstatic` |
| CORS errors from browser | Add your frontend origin to `CORS_ALLOWED_ORIGINS` |
| 401 on all APIs | Send `Authorization: Bearer <access>` after login |

---

## 11. Where to read next

- [Architecture and file map](ARCHITECTURE-AND-FILE-MAP.md)
- [API reference](API-REFERENCE.md)
- [Reception collection & currency rates (PKR)](RECEPTION-COLLECTION-AND-CURRENCY.md)
- [Commands runbook](COMMANDS_RUNBOOK.md)
- [Documentation portal (HTML)](index.html)

---

## 12. اردو میں مختصر راہنمائی

1. **Python:** `python -m venv .venv` بنا کر `pip install -r requirements.txt` چلائیں۔  
2. **`.env`:** `.env.example` کو کاپی کر کے ڈیٹابیس (`POSTGRES_*`) اور `DJANGO_SECRET_KEY` بھریں۔  
3. **ماڈلز:** اصل ڈیٹابیس کے ساتھ ملانے کے لیے `python manage.py inspectdb` چلائیں اور `core/models.py` درست کریں (پرانی ٹیبلز پر migration نہ بنائیں)۔  
4. **Migration:** `python manage.py migrate` پھر `python manage.py skyline_seed_egp`۔  
5. **Frontend:** `cd frontend` → `npm install` → `npm run build` → واپس روٹ فولڈر۔  
6. **چلانا:** ڈویلپمنٹ کے لیے ایک ٹرمینل میں `runserver` اور دوسری میں `npm run dev`؛ یا build کے بعد `start.bat` / `./start.sh`۔

تفصیل اور API کے لیے اوپر والے انگریزی سیکشنز اور [API reference](API-REFERENCE.md) استعمال کریں۔
