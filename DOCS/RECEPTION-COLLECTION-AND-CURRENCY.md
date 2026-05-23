# Reception payment collection & currency rates

Guide for **Receptionist Payments** summary (zero-conversion totals) and **Accounting Head** currency configuration (including PKR-style quotes).

---

## Payment collection summary (`PaymentCollectionTable`)

**Where:** [Receptionist Payments](../frontend/src/pages/ReceptionistPaymentsPage.tsx) — top card.

**API:** `GET /api/transactions/collection-stats/`  
**Implementation:** [`core/reception_services.py`](../core/reception_services.py) → `payment_collection_stats()`.

### Zero-conversion rule

Period totals use **stored transaction `amount` only** — no FX multiplication in the summary UI. Legacy fields (`collected_amount_egp`, cash EGP totals) remain for backward compatibility; new UI reads **`currency_buckets`** and **`method_buckets`**.

| Field | Meaning |
|-------|---------|
| `currency_buckets[]` | `{ currency_code, total, count }` — all methods, raw amounts |
| `method_buckets` | `Instapay` / `Visa` / `Other` — raw `total`, `currency_code`, `count` |
| `egp_collected_raw` | Sum of EGP-denominated payments in the selected period |
| `egp_paid_on_active_stays` | EGP paid toward in-house stay invoices (all time on ledger) |
| `target_amount` | Remaining EGP due on active in-house stays |
| `progress_percent` | `egp_paid_on_active_stays ÷ invoiced_amount_egp × 100` (capped at 100) |

**Important:** Progress is **not** `period EGP collected ÷ still due`. That ratio could exceed 100% and incorrectly show a full bar while balance remains.

### Real-time refresh

React Query key: `["collection-stats", deskDate, rangeType, …]`.

Invalidated after:

- Reception desk payment save — [`ReceptionistDashboard.tsx`](../frontend/src/pages/ReceptionistDashboard.tsx)
- Payment edit/delete on payments page — [`ReceptionistPaymentsPage.tsx`](../frontend/src/pages/ReceptionistPaymentsPage.tsx)

### Frontend modules

| File | Role |
|------|------|
| [`paymentCollectionAggregate.ts`](../frontend/src/lib/paymentCollectionAggregate.ts) | Row ordering, `Intl` formatting, method/currency rows |
| [`PaymentCollectionTable.tsx`](../frontend/src/components/PaymentCollectionTable.tsx) | Vertical UI, Framer Motion, progress card |

---

## Currency rates (`core_currency`)

**Where:** Accounting Head → **Currencies** tab — [`HeadDashboard.tsx`](../frontend/src/pages/HeadDashboard.tsx).

### Stored field: `conversion_rate_to_egp`

**Meaning:** How many **EGP** one **unit** of the foreign currency is worth.

```text
EGP amount = foreign amount × conversion_rate_to_egp
```

Used in:

- [`core/services.py`](../core/services.py) — `create_receptionist_transaction`
- [`core/reception_services.py`](../core/reception_services.py) — `transaction_amount_egp`
- [`reservationBalance.ts`](../frontend/src/lib/reservationBalance.ts) — `paymentAmountToEgp`

### Market quote → stored rate

| You see (market) | Enter in Head UI | Stored `conversion_rate_to_egp` |
|------------------|------------------|----------------------------------|
| 1 USD = 48 EGP | Rate to EGP: `48` | `48.0000` |
| 1 EGP = 5.3 PKR | **1 EGP equals:** `5.3` | `0.1887` (auto: 1÷5.3) |
| 1 EGP = 5.25 PKR | **1 EGP equals:** `5.25` | `0.1905` |

**Wrong for PKR:** storing `5.3` in Rate to EGP — 100 PKR would count as 530 EGP.

### Head drawer (create & edit)

- **No currency code field** on edit (same as create); code is auto-generated on create and shown in the table only.
- **Rate to EGP** — direct multiplier (EGP row locked at `1`).
- **1 EGP equals (CODE)** — bidirectional helper; updates Rate to EGP.
- Live preview, e.g. `100 PKR ≈ 18.87 EGP`.
- Table subtitle: `1 EGP ≈ 5.3 PKR` for non-EGP rows.

**Helper library:** [`currencyRate.ts`](../frontend/src/lib/currencyRate.ts).

### API

| Method | Path | Notes |
|--------|------|-------|
| `POST` | `/api/config/currencies/` | Body: `name`, `arabic_name`, `conversion_rate_to_egp` — code generated from name |
| `PUT` | `/api/config/currencies/<id>/` | `name`, `arabic_name`, `rate`, `is_active` — not `code` |
| EGP | — | Rate and fixed flag cannot be changed |

---

## Verification checklist

1. Add PKR with **1 EGP equals = 5.3** → list shows rate **0.1887** and hint **1 EGP ≈ 5.3 PKR**.
2. Record **530 PKR** at reception → reservation balance increases ~**100 EGP**.
3. Payment collection: currency rows show raw PKR/EGP; progress moves with stay payment, not inflated by period totals alone.
4. Save payment on desk → payments page summary updates without manual refresh.
