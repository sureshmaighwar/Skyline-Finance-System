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

| Method | Path | Query / body | Permission |
|--------|------|--------------|------------|
| `GET` | `/api/reservations/search/` | At least one of: `email`, `phone`, `reservation_id` | Receptionist+ |
| `GET` | `/api/reservations/current-stay/` | `page`, `limit`, optional `q` (name/phone/reservation id) | Receptionist+ |
| `POST` | `/api/reservations/create/` | `{ firstname, lastname, room_id, platform_id, check_in, check_out, currency, total_amount, phone_country_code?, phone_number?, guest_email?, notes? }` | Receptionist+ |
| `GET` | `/api/rooms/dropdown/` | Optional `q` or `search` — room search; labels like `102 · Standard Double Room` | Receptionist+ |
| `GET` | `/api/platforms/dropdown/` | Active booking sources (chips in new reservation modal) | Receptionist+ |

**Current stay:** `check_in <= today` and `check_out >= today`.

---

## Transactions

| Method | Path | Notes | Permission |
|--------|------|-------|--------------|
| `POST` | `/api/transactions/receptionist/` | Create payment against reservation | Receptionist+ |
| `PATCH` | `/api/transactions/<id>/` | Edit payment (receptionist: within 30 minutes) | Receptionist+ / accounting |
| `PATCH` | `/api/transactions/<id>/hide/` | Body: `{ reason }` — soft-hide via `core_receptionisttransactionmeta` (receptionist, 30 min) | Receptionist+ |
| `DELETE` | `/api/transactions/<id>/` | Receptionist: same soft-hide; accounting: marks legacy row deleted | Receptionist+ / accounting |
| `GET` | `/api/transactions/collection-stats/` | Query: `range_type` (`daily` \| `weekly` \| `monthly` \| `yearly` \| `custom`), optional `start_date`, `end_date` | Receptionist+ |
| `GET` | `/api/transactions/` | Paginated list (`page`, `limit`, optional `date_from`, `date_to`, `reservation_id`) | Accounting team+ |
| `GET` | `/api/transactions/mine/` | Own created transactions (hidden rows excluded for receptionist) | Receptionist+ |
| `GET` | `/api/transactions/export.csv` | CSV download | Accounting team+ |

**Reception payment rules:** Instapay and Visa require currency `EGP`. Other requires non-empty `notes`. Negative amounts are allowed for balancing; zero is rejected.

**Collection stats** (`GET /api/transactions/collection-stats/`):

Query: `desk_date`, `range_type` (`daily` | `weekly` | `monthly` | `yearly` | `custom`), optional `start_date`, `end_date` for custom.

| Field | Description |
|-------|-------------|
| `currency_buckets[]` | `{ currency_code, total, count }` — raw `amount` sums, all methods, no FX in buckets |
| `method_buckets` | `Instapay`, `Visa`, `Other` — each `{ total, currency_code, count }` (raw amounts) |
| `egp_collected_raw` | Sum of EGP-denominated payment amounts in the period |
| `egp_paid_on_active_stays` | Total EGP paid on ledger for current in-house stays |
| `target_amount` | Remaining EGP due on active in-house stays |
| `invoiced_amount_egp` | Sum of invoice totals for those stays |
| `progress_percent` | `egp_paid_on_active_stays / invoiced_amount_egp × 100` (max 100) |
| `cash_by_currency`, `instapay_egp`, `visa_egp`, … | Legacy fields retained for older clients |

See [Reception collection & currency](RECEPTION-COLLECTION-AND-CURRENCY.md).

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

**`conversion_rate_to_egp`:** EGP value of **one unit** of the currency — `egp_amount = foreign_amount × rate`.

| Market quote | Example stored rate |
|--------------|---------------------|
| 1 USD = 48 EGP | `48.0000` |
| 1 EGP = 5.3 PKR | `0.1887` (not `5.3`) |

Create body: `{ name, arabic_name, conversion_rate_to_egp }` — `code` is auto-generated from `name`. Update does not accept `code`.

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

## Expenses (accounting team)

QuickBooks-style expense transactions — money already paid from a payment account.

| Method | Path | Notes | Permission |
|--------|------|-------|------------|
| `GET` | `/api/expenses/` | Paginated list. Query: `search`, `date_from`, `date_to`, `payee_room_id`, `category_id`, `payment_account_id`, `currency`, `billable`, `ordering`, `page`, `limit` | Accounting team+ |
| `POST` | `/api/expenses/` | Create expense with header + line items | Accounting team+ |
| `GET` | `/api/expenses/<id>/` | Expense detail (lines, attachments, totals) | Accounting team+ |
| `PUT` | `/api/expenses/<id>/` | Update expense | Accounting team+ |
| `DELETE` | `/api/expenses/<id>/` | Hard delete | Accounting team+ |
| `POST` | `/api/expenses/bulk-delete/` | Body: `{ "ids": [1, 2] }` | Accounting team+ |
| `PATCH` | `/api/expenses/<id>/listing-category/` | Body: `{ "category_id" }` — inline list category patch | Accounting team+ |
| `GET` | `/api/expenses/export.csv` | CSV export (same filters as list) | Accounting team+ |
| `POST` | `/api/expenses/<id>/attachments/` | Multipart file upload (max 20 MB; PDF/JPEG/PNG) | Accounting team+ |
| `DELETE` | `/api/expenses/attachments/<id>/` | Remove attachment | Accounting team+ |

**Master data** (CRUD via DRF router; optional `?search=` and `?is_active=true|false`):

| Resource | Base path |
|----------|-----------|
| Payment accounts | `/api/expenses/payment-accounts/` |
| Categories | `/api/expenses/categories/` |
| Tax rates | `/api/expenses/tax-rates/` |
| Payment methods | `/api/expenses/payment-methods/` |

**Create body (summary):**

```json
{
  "payee_room_id": 12,
  "payment_account_id": 1,
  "payment_date": "2026-05-20",
  "payment_method_id": 1,
  "currency_id": 1,
  "tax_mode": "exclusive",
  "memo": "",
  "lines": [
    {
      "category_id": 3,
      "description": "",
      "amount": "1000.00",
      "tax_rate_id": 1,
      "billable": false,
      "project_room_id": null,
      "sort_order": 0
    }
  ]
}
```

**Validation:** `payee_room_id` required; at least one line with `category_id`; at least one line with `amount > 0`.

**Tax modes:** `exclusive` (amount before VAT), `inclusive` (gross/receipt total), `out_of_scope` (no VAT).

**Ordering (list):** `payment_date`, `ref_no`, `total`, `created_at`, `payee_room__room_number` (prefix `-` for descending).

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
