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

### Admin security (`IsAdmin`)

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/admin/system/overview/` | Dashboard counts + recent audit |
| `GET` | `/api/admin/security/audit-logs/` | Paginated audit log (filters: action, email, dates) |
| `GET` | `/api/admin/security/audit-logs/export.csv` | CSV export (`ExportThrottle`) |
| `GET` | `/api/admin/security/ip-blocks/` | List active IP blocks |
| `POST` | `/api/admin/security/ip-blocks/` | Manual block `{ ip_address, reason, duration_hours }` |
| `DELETE` | `/api/admin/security/ip-blocks/<id>/` | Unblock |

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

### Bank accounts & register

| Resource | Base path |
|----------|-----------|
| Bank accounts | `/api/bank-accounts/` |
| Bank accounts CSV export | `/api/bank-accounts/export.csv` |
| Account register | `/api/bank-accounts/{id}/register/` |
| Register CSV export | `/api/bank-accounts/{id}/register/export.csv` |
| Transaction types (register) | `/api/bank-register/transaction-types/` |
| Product/service (register) | `/api/bank-register/product-services/` |

Register list merges manual entries with receptionist clearance rows when `receptionist_register=true` on the account (seed account `11107`).

**Bank account list query params:** `include_balance` (default `true`). Set `include_balance=false` for fast dropdown/chart loads without balance computation. `search`, `account_type`, `is_active`, `ordering`, `page`, `limit`.

**Register entry POST body:**

```json
{
  "entry_date": "2026-05-20",
  "transaction_type_id": 1,
  "unit_room_id": 8,
  "unit_label": "",
  "memo": "دفع نقدي",
  "chart_account_id": 3,
  "category_id": null,
  "side": "debit",
  "amount": "800.00",
  "product_service_id": 1
}
```

**Register entry fields:** `chart_account_id` preferred over legacy `category_id`. `unit_label` for static rental units (no room id). `name` is derived as `Cash customer EGP: {unit}` when a unit is selected.

### Accounting documents

| Resource | Base path |
|----------|-----------|
| Journal entries | `/api/journal-entries/` |
| Next journal number | `/api/journal-entries/next-number/` |
| Journal CSV import | `POST /api/journal-entries/import/` |
| Transfers | `/api/transfers/` |
| Suppliers | `/api/suppliers/` |
| Supplier dropdown | `/api/suppliers/dropdown/` |
| Supplier CSV export | `/api/suppliers/export.csv` |
| Customers | `/api/customers/` |
| Bill payment terms | `/api/bill-payment-terms/` |
| Bills | `/api/bills/` |
| Pay bills (list/create) | `/api/pay-bills/` |
| Pay bills summary | `/api/pay-bills/summary/` |

Journal entries **post to bank register** on save (one `BankRegisterEntry` per line, `source_type=journal`). Transfers create paired credit/debit register rows. Bill payments debit the payment account and reduce bill `balance_due`.

**Bill payment terms** (`/api/bill-payment-terms/`): `name`, `days` (0 = due on receipt), `is_active`. Seeded: Due on receipt, Net 15/30/60.

**Pay bills list** (`GET /api/pay-bills/`): requires `currency_id`. Returns rows with `supplier_label`, `ref_no`, `open_balance`, `payment` (default = balance), `status` (`open` | `overdue`), `due_date`, `bill_date`. Filters: `search`, `date_from`, `date_to`, `payment_account_id`, `ordering`, `page`, `limit`.

**Bills** accept `payment_term_id` (alias for `term_id`). Bill lines support `line_memo` on category and item lines.

**Expense line fields (updated):** `chart_account_id`, `line_memo` (replaces project column in UI).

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

**Payment account (migration 0022):** `payment_account_id` on expenses now references **`core_bank_account`** (chart-of-accounts bank register), not the legacy `core_expense_payment_account` table. The API field name is unchanged; list/create/update payloads still use `payment_account_id`. Dropdowns should load from `/api/bank-accounts/?include_balance=false` for performance.

**Ordering (list):** `payment_date`, `ref_no`, `total`, `created_at`, `payee_room__room_number` (prefix `-` for descending).

### Unified tax flow (creation forms)

Bill, Expense, and Journal Entry forms share the same client-side tax preview pattern. Shared frontend utilities:

| Module | Role |
|--------|------|
| `frontend/src/lib/taxTotals.ts` | `buildTaxRatesById`, `computeBillLiveTotals`, `computeJournalTaxSummary` — live subtotal / tax / total |
| `QbTaxModeSelect` | Tax mode dropdown (`exclusive`, `inclusive`, `out_of_scope`) with help text |
| `QbDocumentTaxSummary` | Footer or sidebar breakdown (subtotal, sales tax, total, EGP equivalent) |

**Preview vs authority:** Line grids update totals in real time on the client. On save, the **backend** recomputes amounts (`expense_services.compute_line_totals`, `accounting_docs_services` for bills). Treat API response totals as authoritative if preview and server differ (rounding).

| Form | Tax control | Persisted to API | Live summary |
|------|-------------|------------------|--------------|
| **Expense** | Header `tax_mode` | Yes — `tax_mode` on create/update | `QbDocumentTaxSummary` (footer) |
| **Bill** | Header `amounts_are` (`exclusive` \| `inclusive`) | Yes — `amounts_are`; per-line `tax_rate_id` | Sidebar **Balance due** includes tax via `computeBillLiveTotals` |
| **Journal entry** | `tax_mode` in UI only | No header field — lines carry `tax_rate_id`; debits must equal credits | Informational **Implied total (with tax)**; does not affect journal balance |

**Bill:** Category and item lines each support `tax_rate_id`. Item lines with zero `amount` derive amount from `qty × rate` in the live preview.

**Journal entry:** Tax mode and per-line tax rates are for operator guidance and reporting context; posting still requires balanced debits and credits. Tax summary uses the non-zero side of each line (debit or credit).

**Tests:** `frontend/src/lib/taxTotals.test.ts` (Vitest) covers exclusive/inclusive bill lines, item qty×rate, and journal debit tax derivation.

---

## Invoices & receive payments (accounting team)

QuickBooks-style **customer invoices** (rooms + rental units) and **Receive Payment** (apply to open invoices, unapplied credit, bank register debit).

| Method | Path | Notes | Permission |
|--------|------|-------|------------|
| `GET` | `/api/invoices/` | Paginated list. Query: `search`, `invoice_no`, `date_from`, `date_to`, `due_before`, `status`, `customer_room_id`, `customer_unit_label`, `currency_id`, `overdue_only`, `ordering`, `page`, `limit` | Accounting team+ |
| `POST` | `/api/invoices/` | Create invoice with lines, discount, tax mode | Accounting team+ |
| `GET` | `/api/invoices/<id>/` | Invoice detail (lines, attachments, totals) | Accounting team+ |
| `PUT` | `/api/invoices/<id>/` | Update open invoice | Accounting team+ |
| `DELETE` | `/api/invoices/<id>/` | Delete invoice | Accounting team+ |
| `GET` | `/api/invoices/next-number/` | Next sequential `invoice_no` | Accounting team+ |
| `GET` | `/api/invoices/export/` | CSV export (same filters as list) | Accounting team+ |
| `GET` | `/api/invoices/<id>/pdf/` | ReportLab PDF download | Accounting team+ |
| `POST` | `/api/invoices/<id>/attachments/` | Multipart upload (max 20 MB; PDF/JPEG/PNG) | Accounting team+ |
| `DELETE` | `/api/invoices/attachments/<id>/` | Remove attachment | Accounting team+ |

**Customer encoding:** `customer_room_id` (reflected `rooms` row) and/or `customer_unit_label` (static rental unit from register dropdown). Display label: `Cash customer EGP: {room|unit}`.

**Invoice totals:** Server computes subtotal, tax (per-line `tax_rate_id` + header `amounts_are`), discount (`discount_type` = `percent` \| `amount`), and `total`. `balance_due` starts at `total`; receive payments reduce it.

**Create body (abbreviated):**

```json
{
  "customer_room_id": 12,
  "customer_unit_label": "",
  "customer_email": "guest@example.com",
  "invoice_date": "2026-06-12",
  "term_id": 1,
  "currency_id": 1,
  "amounts_are": "exclusive",
  "discount_type": "percent",
  "discount_value": "20",
  "lines": [
    {
      "service_date": "2026-06-12",
      "description": "Room stay",
      "qty": "1",
      "rate": "8999.00",
      "amount": "8999.00",
      "tax_rate_id": null
    }
  ]
}
```

### Receive payment

| Method | Path | Notes | Permission |
|--------|------|-------|------------|
| `GET` | `/api/receive-payments/open-invoices/` | Outstanding table for customer. Requires `customer_room_id` and/or `customer_unit_label`. Filters: `search`, `invoice_no`, `date_from`, `date_to`, `due_before`, `overdue_only`, `ordering`, `page`, `limit` | Accounting team+ |
| `GET` | `/api/receive-payments/customer-balance/` | Sum of `balance_due` for matching open/partial invoices | Accounting team+ |
| `GET` | `/api/receive-payments/find-invoice/` | Query `invoice_no` (+ optional customer filters) for popover lookup | Accounting team+ |
| `POST` | `/api/receive-payments/` | Save payment; apply lines; store unapplied credit | Accounting team+ |
| `GET` | `/api/receive-payments/<id>/` | Saved payment detail | Accounting team+ |
| `POST` | `/api/receive-payments/<id>/attachments/` | Memo attachments | Accounting team+ |
| `DELETE` | `/api/receive-payments/attachments/<id>/` | Remove attachment | Accounting team+ |

**Open invoice row shape:** `id`, `invoice_no`, `description`, `due_date`, `original_amount`, `open_balance`, `payment` (default = balance), `currency_code`, `status` (`open` \| `partial` \| `overdue`).

**Receive payment POST body:**

```json
{
  "customer_room_id": 12,
  "customer_unit_label": "",
  "customer_email": "",
  "send_later": false,
  "payment_date": "2026-06-12",
  "payment_method_id": 1,
  "reference_no": "CHQ-100",
  "deposit_account_id": 3,
  "amount_received": "7199.20",
  "currency_id": 1,
  "memo": "",
  "lines": [
    { "invoice_id": 42, "payment_amount": "7199.20", "credit_applied": "0" }
  ]
}
```

**Validation:** `amount_applied` (sum of line `payment_amount`) must not exceed `amount_received`. Each line `payment_amount` must not exceed invoice `balance_due`. `amount_credit = max(0, amount_received - amount_applied)` (unapplied credit when overpaying or no lines).

**Bank register:** Creates `BankRegisterEntry` with `source_type=invoice_payment`, `side=debit` on `deposit_account` for full `amount_received` (cash in).

**Frontend lib:** `frontend/src/lib/invoices.ts`, `invoiceTotals.ts`, `receivePaymentTotals.ts`; Vitest in `invoiceTotals.test.ts`.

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
