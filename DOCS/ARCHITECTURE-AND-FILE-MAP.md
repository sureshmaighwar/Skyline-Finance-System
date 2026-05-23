# Architecture and file map

Structured overview of the Finance service: how requests flow, which files connect, and where to change behavior.

---

## System diagram

```mermaid
flowchart TB
  subgraph client [Browser]
    SPA[React SPA Vite]
  end
  subgraph django [Django]
    WH[WhiteNoise static]
    URLS[finance_backend.urls]
    API[core.urls REST]
    SVC[services.py]
    ORM[core.models]
  end
  subgraph db [PostgreSQL]
    LEG["Legacy tables managed=False"]
    NEW["Managed: core_currency, core_detailedtransactionlog, core_paymentclearance"]
  end
  SPA -->|JWT Bearer| API
  URLS --> WH
  URLS --> API
  API --> ORM
  API --> SVC
  ORM --> LEG
  ORM --> NEW
```

---

## Root

| File / folder | Role |
|---------------|------|
| `manage.py` | Django CLI entry |
| `requirements.txt` | Pinned Python dependencies |
| `LICENSE` | MIT license (Sky-Line Tours) |
| `.env.example` | Template for secrets and DB (no real secrets) |
| `start.bat` / `start.sh` | `collectstatic` + `runserver` for built SPA |
| `README.md` | Short pointer into `DOCS/` + badges |

---

## `finance_backend/`

| File | Role |
|------|------|
| `settings.py` | DB, `INSTALLED_APPS`, DRF, SimpleJWT, CORS, Whitenoise, `AUTH_USER_MODEL`, `STATIC_*`, report column prefs directory |
| `urls.py` | `/admin/`, `/api/…` include, **SPA fallback** non-API paths → `templates/index.html` |
| `wsgi.py` / `asgi.py` | Standard Django entrypoints |

---

## `core/` — main application

| File | Role |
|------|------|
| `models.py` | **Legacy:** `User`, `Reservation`, `TransactionsLog`, … `managed=False`, `db_table` explicit. **Managed (migrations allowed):** `Currency` → `core_currency`, `DetailedTransactionLog` → `core_detailedtransactionlog`, `PaymentClearance` → `core_paymentclearance`. |
| `views.py` | APIViews: health, JWT, reservations search, transactions, **payment clearance** (queues, CSV, bulk), splits, admin users, PDF, payment totals, column config, **CEO review/history/bulk/resubmit** |
| `urls.py` | All routes under `/api/` (explicit paths + router for currencies + admin users) |
| `serializers.py` | DRF serializers, JWT claims, CEO/clearance payloads |
| `permissions.py` | Role gates: receptionist / accounting team / head / **CEO** / admin |
| `auth_backends.py` | Email + password against legacy `users` storage |
| `services.py` | Transactions, splits, clearance **workflow**, CEO actions, PDF (ReportLab), EGP seed, totals, column prefs |
| `utils.py` | `ok()` / `fail()` JSON envelope |
| `exceptions.py` | DRF exception handler → same envelope |
| `admin.py` | Registers **managed** models only |
| `migrations/` | **Only** for `core_currency`, `core_detailedtransactionlog`, `core_paymentclearance` |

**Management commands (examples):** `skyline_seed_egp`, `ensure_ceo_user` (see `core/management/commands/`).

---

## `frontend/`

| Path | Role |
|------|------|
| `package.json` | React 18, Vite 5, axios, react-router-dom, react-hook-form, TanStack Query, Tailwind, etc. |
| `vite.config.ts` | `base` `/static/` for production; dev proxy `/api` → Django |
| `src/main.tsx` | React root + router |
| `src/App.tsx` | Routes, auth gate, **role → dashboard** (receptionist, accounting-team, accounting-head, **ceo**, admin) |
| `src/api.ts` | Axios + JWT |
| `src/envelope.ts` | Unwrap `{ success, data }` |
| `src/pages/LoginPage.tsx` | JWT login |
| `src/pages/ReceptionistDashboard.tsx` | Search + transactions; invalidates `collection-stats` on save |
| `src/pages/ReceptionistPaymentsPage.tsx` | Payment list + `PaymentCollectionTable`; edit/delete invalidates stats |
| `src/pages/TeamDashboard.tsx` | Clearance queue `team_pending`, splits, CSV |
| `src/pages/HeadDashboard.tsx` | Clearance queues, currencies (dual-rate drawer), PDF, payments |
| `src/components/PaymentCollectionTable.tsx` | Reception collection summary UI |
| `src/lib/paymentCollectionAggregate.ts` | Collection stats aggregation/formatting |
| `src/lib/currencyRate.ts` | EGP ↔ foreign unit conversion helpers |
| `src/pages/CEODashboard.tsx` | CEO review and history |
| `src/pages/AdminDashboard.tsx` | Users |
| `src/components/` | Shared: layout, payment clearance UI, forms |

---

## `templates/`

| File | Role |
|------|------|
| `index.html` | Production shell loading `/static/...` after `collectstatic` |

---

## `DOCS/`

Canonical documentation. **New guides** live here per project rules.

| Doc | Purpose |
|-----|---------|
| [README.md](README.md) | Hub index |
| [PROJECT-DEEP-DIVE.md](PROJECT-DEEP-DIVE.md) | Full explanation: stack, flows, file links, why |
| [SETUP-AND-RUN-GUIDE.md](SETUP-AND-RUN-GUIDE.md) | Install, env, migrate, build |
| [API-REFERENCE.md](API-REFERENCE.md) | HTTP API |
| [ROLES-AND-PERMISSIONS.md](ROLES-AND-PERMISSIONS.md) | RBAC matrix |
| [COMMANDS_RUNBOOK.md](COMMANDS_RUNBOOK.md) | Command history |
| [index.html](index.html) | Animated browser portal to open local docs |
| [RECEPTION-COLLECTION-AND-CURRENCY.md](RECEPTION-COLLECTION-AND-CURRENCY.md) | Collection stats + currency rate semantics |

---

## Data rules (non-negotiable)

1. **Legacy tables:** use ORM only; **never** ship migrations that `ALTER` legacy tables.
2. **Managed tables only:** `core_currency`, `core_detailedtransactionlog`, `core_paymentclearance`.
3. **Money:** `Decimal` / `DecimalField` — not float.
4. **Timestamps:** store UTC-aware; display rules in UI as needed.

---

## Extension points

- New endpoint → `core/views.py` + `core/urls.py` + serializer + permission.
- New business logic → `core/services.py`.
- Legacy column drift → update reflected models **without** migrations on legacy DDL.
