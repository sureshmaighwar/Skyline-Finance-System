# API reference

Base URL (local): `http://127.0.0.1:8000`  
API prefix: **`/api/`**

Unless noted, requests use header:

```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

---

## Response envelope

Most DRF views use `core.utils.ok` / `fail`:

| Field | Type | Meaning |
|-------|------|---------|
| `success` | boolean | Operation outcome |
| `data` | object / array / null | Payload |
| `error` | object / null | `{ code, message, details }` on failure |
| `message` | string | Human-readable summary |

**Exceptions:** `GET /api/transactions/export.csv` returns raw CSV. `POST /api/reports/daily-transactions/` returns a **PDF** (`application/pdf`) binary stream.

---

## Auth

| Method | Path | Body | Permission |
|--------|------|------|------------|
| `POST` | `/api/auth/login/` | `{ "email", "password" }` | Public |
| `POST` | `/api/auth/refresh/` | `{ "refresh": "<token>" }` | Public |

Login success `data` includes `access`, `refresh`, and `user` (id, names, email, role, user_type).

---

## Health

| Method | Path | Permission |
|--------|------|------------|
| `GET` | `/api/health/` | Public |

---

## Reservations

| Method | Path | Query | Permission |
|--------|------|-------|------------|
| `GET` | `/api/reservations/search/` | At least one of: `email`, `phone`, `reservation_id` | Receptionist+ |

---

## Transactions

| Method | Path | Notes | Permission |
|--------|------|-------|--------------|
| `POST` | `/api/transactions/receptionist/` | Create payment against reservation | Receptionist+ |
| `GET` | `/api/transactions/` | Paginated list (`page`, `limit`, optional `date_from`, `date_to`, `reservation_id`) | Accounting team+ |
| `GET` | `/api/transactions/mine/` | Own created transactions | Receptionist+ |
| `GET` | `/api/transactions/export.csv` | CSV download | Accounting team+ |

---

## Splits (`core_detailedtransactionlog`)

| Method | Path | Permission |
|--------|------|------------|
| `GET` | `/api/transactions/<transaction_id>/splits/` | Accounting team+ |
| `POST` | `/api/transactions/<transaction_id>/splits/` | Body: JSON **array** of split rows | Accounting team+ |
| `PATCH` | `/api/transactions/splits/<split_id>/settle/` | Mark settled | Accounting team+ |
| `GET` | `/api/transactions/splits/unsettled/` | List unsettled | Accounting team+ |

---

## Currencies (`core_currency`)

Router base: **`/api/config/currencies/`**

| Method | Path | Permission |
|--------|------|--------------|
| `GET` | `/api/config/currencies/` | Authenticated |
| `POST` | `/api/config/currencies/` | Accounting head+ |
| `PUT` | `/api/config/currencies/<id>/` | Accounting head+ |
| `DELETE` | `/api/config/currencies/<id>/` | Soft delete (`is_active=false`); EGP protected | Accounting head+ |

---

## Admin users

Router base: **`/api/admin/users/`**

| Method | Path | Permission |
|--------|------|--------------|
| `GET` | `/api/admin/users/` | Admin |
| `POST` | `/api/admin/users/` | Admin |
| `PUT` | `/api/admin/users/<id>/` | Admin |
| `DELETE` | `/api/admin/users/<id>/` | Soft delete (`is_active=false`) | Admin |
| `POST` | `/api/admin/users/<user_id>/reset-password/` | Body `{ "new_password" }` | Admin |

---

## Reports

| Method | Path | Permission |
|--------|------|--------------|
| `POST` | `/api/reports/daily-transactions/` | Body: `date`, `include_settled_only`, optional `column_selection` — returns **PDF file** | Accounting head+ |
| `GET` | `/api/reports/column-config/` | Accounting head+ |
| `PUT` | `/api/reports/column-config/` | Body `{ "columns": ["id", ...] }` | Accounting head+ |

Column preferences are stored on disk under `var/report_column_prefs/` (see `REPORT_COLUMN_PREFS_DIR` in settings).

---

## HTTP status codes (typical)

| Code | When |
|------|------|
| `200` | Success |
| `201` | Created |
| `400` | Validation |
| `401` | Auth missing/invalid |
| `403` | Permission denied |
| `404` | Not found |
| `409` | Conflict (e.g. duplicate email) |
| `500` | Server error |

---

## Related docs

- [Roles and permissions](ROLES-AND-PERMISSIONS.md)
- [Setup and run](SETUP-AND-RUN-GUIDE.md)
