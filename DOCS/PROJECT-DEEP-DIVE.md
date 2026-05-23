# Skyline Finance — Complete project guide

This document explains **what** each part of the system does, **which technologies** are used, **why** they were chosen, and **how files connect**. It complements [Architecture and file map](ARCHITECTURE-AND-FILE-MAP.md) with workflow and request-flow detail.

---

## 1. What this application is

**Skyline Finance** is an internal **role-based financial operations** tool for a hotel / tour business:

- **Receptionists** capture guest payments linked to reservations.
- **Accounting team** clears payments, manages transaction **splits**, and exports data.
- **Accounting head** manages **currencies**, **PDF** reports, **column configuration**, and **Head approval** on payment clearance.
- **CEO** (optional role) reviews Head-approved clearance rows in a dedicated queue.
- **Admin** manages users and full configuration.

All dashboards are a **single React SPA**; the **Django** layer exposes a **JSON REST API** and serves the built SPA in production via **Whitenoise**.

---

## 2. Technology stack and why

| Layer | Choice | Why |
|-------|--------|-----|
| API | **Django 5.x + DRF** | Mature ORM for PostgreSQL, serializers, permissions, one deployable process. |
| Auth | **JWT (SimpleJWT)** | Stateless API auth; role embedded in token for quick checks. |
| Database | **PostgreSQL** | Existing production schema; app **does not migrate legacy tables**. |
| Money | **Decimal / DecimalField** | Avoids float rounding bugs in financial totals. |
| Frontend | **React 18 + Vite 5** | Fast dev experience; tree-shakeable bundles. |
| HTTP client | **Axios** | Interceptors for JWT refresh patterns. |
| Forms | **React Hook Form** | Performance and validation hooks. |
| Server UI polish | **Tailwind CSS** | Utility-first layout shared across dashboards. |
| PDF | **ReportLab** | Server-generated daily transaction PDFs per product requirement. |
| Static files | **Whitenoise** | Serves `collectstatic` output without nginx in simple deployments. |

**Explicitly not used** (by design for this variant): Docker, Celery, Redis — **single-command** ops.

---

## 3. Repository layout and links

```text
Finance/
├── manage.py                 → Django CLI
├── requirements.txt          → Python deps
├── .env.example              → Copy to .env (never commit secrets)
├── LICENSE                   → MIT (see file)
├── start.bat / start.sh      → collectstatic + runserver
├── finance_backend/          → Project package: settings, root urls, WSGI
├── core/                     → All business API, models (legacy + new), services
├── frontend/                 → Vite React app; build → static for Django
├── templates/index.html      → SPA shell in production
└── DOCS/                     → All human documentation (this file)
```

**Link chain (production request):**

1. Browser opens `/` → `finance_backend/urls.py` → `TemplateView` → `templates/index.html`
2. `index.html` loads JS from `/static/...` (Whitenoise + `collectstatic` after `npm run build`)
3. React app calls `/api/...` → `core/urls.py` → `core/views.py` → `core/services.py` / `core/models.py`

---

## 4. Django project (`finance_backend/`)

| File | Purpose |
|------|---------|
| `settings.py` | `INSTALLED_APPS`, DB, `REST_FRAMEWORK`, SimpleJWT, CORS, Whitenoise, `AUTH_USER_MODEL`, static roots. |
| `urls.py` | Routes: `/admin/`, `/api/` → `core.urls`, then **catch-all** SPA fallback (excludes `api/` and `admin/`). |

The SPA fallback is why React Router paths work **without** 404 from Django for client routes.

---

## 5. Core app (`core/`) — files and responsibilities

### 5.1 Models (`core/models.py`)

- **Legacy tables** (e.g. `users`, `users_profile`, `reservations`, `transactions_log`): `Meta.managed = False`, explicit `db_table = "public.<name>"` (or table name as in DB). **No migrations** alter these.
- **Managed tables** (Django creates/migrates only these):
  - `core_currency` — `conversion_rate_to_egp` = EGP per one foreign unit (`egp = amount × rate`); EGP seeded at `1`. Head UI supports “1 EGP = X PKR” entry — see [RECEPTION-COLLECTION-AND-CURRENCY.md](RECEPTION-COLLECTION-AND-CURRENCY.md).
  - `core_detailedtransactionlog` — split lines for accounting reconciliation.
  - `core_paymentclearance` — team/head/CEO approval workflow per transaction.

**Why three managed tables:** product evolved to need clearance and CEO steps without touching legacy `transactions_log` DDL.

### 5.2 API surface (`core/views.py`, `core/urls.py`)

Views are **class-based** (`APIView`) or **ViewSets** (currencies, admin users). Each applies **`permission_classes`** from `core/permissions.py` so **authorization is server-side**, not UI-only.

**Important route groups:**

- `/api/auth/` — login, refresh, `me`
- `/api/reservations/search/` — guest/reservation lookup
- `/api/transactions/` — listings, CSV, receptionist create, **`collection-stats`** (raw currency/method buckets), detail, **payment clearance** list/toggle/bulk, CEO resubmit
- `/api/reports/` — PDF, payment totals, column config, **CEO review/history/actions**
- `/api/config/currencies/` — ViewSet for CRUD (role-gated)
- `/api/admin/users/` — admin user management

**Queue parameter** on clearance listing (e.g. `team_pending`, `head_pending`, `ceo_returns`, `sent_to_ceo`) scopes which workflow stage appears — frontend tabs map to these.

### 5.3 Serializers (`core/serializers.py`)

Input validation, output shaping, JWT claim serializer. Keeps invalid money/status combinations out of services.

### 5.4 Services (`core/services.py`)

**Business rules** live here: idempotency, clearance toggles, CEO actions, PDF generation, totals, split sum checks. Views stay thin and testable.

### 5.5 Permissions (`core/permissions.py`)

Classes like `IsAccountingTeamOrAbove`, `IsAccountingHeadOrAbove`, `IsCEO`, `IsCEOOrAdmin` gate endpoints. **Role** is read from the legacy user/profile model via `User.effective_role`.

### 5.6 Auth (`core/auth_backends.py`)

Authenticates against legacy `users` / password hash storage (**not** default Django `User` password field unless aligned — see implementation).

### 5.7 Utils / exceptions

- `utils.py` — `ok()` / `fail()` for consistent JSON **envelope**: `success`, `data`, `error`, `message`.
- `exceptions.py` — DRF exception handler returns the same envelope shape.

---

## 6. Frontend (`frontend/`)

| Area | Role |
|------|------|
| `src/main.tsx` | React root |
| `src/App.tsx` | Routes; **role-based** `Navigate` to correct dashboard |
| `src/api.ts` | Axios instance + JWT attach / refresh handling |
| `src/envelope.ts` | Unwrap API envelope |
| `src/pages/*.tsx` | One primary page per role / feature (Receptionist, Team, Head, CEO, Admin, Login) |
| `src/components/` | Shared UI (e.g. payment clearance cards, layout) |
| `vite.config.ts` | Dev proxy `/api` → backend; `base: '/static/'` for production asset paths |

**Why Vite base `/static/`:** Django `collectstatic` places hashed files under `STATIC_ROOT`; template references must match.

---

## 7. End-to-end flows (mental model)

### 7.1 Receptionist payment

1. Search reservation → `GET /api/reservations/search/`
2. Submit transaction → `POST /api/transactions/receptionist/` → inserts legacy `transactions_log` (+ clearance row as per services).

### 7.2 Team clearance

1. List → `GET /api/transactions/clearance/?queue=team_pending` (and filters)
2. Toggle / bulk → dedicated clearance endpoints; state transitions in **services**.

### 7.3 Head → CEO

1. Head approves team-cleared rows → status moves toward CEO queue requirements.
2. CEO uses `/api/reports/ceo-review/` etc.; Head may **resubmit** via `/api/transactions/clearance/<id>/resubmit-ceo/`.

Exact status names and guards are defined in **`PaymentClearance`** constants and **`services.py`** (single source of truth).

---

## 8. Operational commands (abbreviated)

Full numbered history: [COMMANDS_RUNBOOK.md](COMMANDS_RUNBOOK.md).

- Migrate **core** only for new tables: `python manage.py migrate`
- Seed EGP: `python manage.py skyline_seed_egp`
- Seed CEO user (if used): `python manage.py ensure_ceo_user`
- Frontend build: `cd frontend && npm ci && npm run build`
- Production-style serve: `start.bat` / `start.sh` after `collectstatic`

---

## 9. Security and privacy

- Treat as **private / internal** software; repository visibility on GitHub does not change the need for strong `.env`, DB access control, and HTTPS in production.
- Do not commit real `.env` or production DB credentials.

---

## 10. Where to extend

| Goal | Start here |
|------|----------------|
| New API | `core/views.py` + `core/urls.py` + serializer + permission |
| New business rule | `core/services.py` |
| New persisted field (managed table only) | `core/models.py` + migration **only for that table** |
| New UI screen | `frontend/src/pages/` + route in `App.tsx` |

---

*This guide is maintained with the codebase. For a shorter diagram-only overview, see [ARCHITECTURE-AND-FILE-MAP.md](ARCHITECTURE-AND-FILE-MAP.md).*
