# Roles and permissions

Authorization is enforced in **Django REST Framework** via permission classes in `core/permissions.py`. The effective role is read from **`users_profile.role`** (lowercased), exposed on `User` as `effective_role`.

---

## Role strings (must match database)

Store these exact lowercase values in `public.users_profile.role`:

| Role value | Meaning |
|------------|---------|
| `receptionist` | Front desk: search, create transactions, view own |
| `accounting_team` | Operations: all transactions view, CSV, splits, settle |
| `accounting_head` | Head: team powers + currencies + PDF + column config + clearance queues |
| `ceo` | Executive review: Head-approved clearance pending CEO; CEO history/actions |
| `admin` | Full user admin + security ops + **all UI modules** (super user in frontend via `roleCanAccess`) |

---

## Admin frontend (super user)

- **Overview:** `/dashboard/admin`
- **User Management:** `/dashboard/admin/users`
- **Security Center:** `/dashboard/admin/security` (audit log, IP blocks, health JSON)
- **All accounting / reception / head / CEO routes** accessible via expanded admin sidebar (same audited APIs — no backdoor mutation endpoints).

---

## Permission classes → who passes

| Class | Roles allowed |
|-------|----------------|
| `IsReceptionistOrAbove` | receptionist, accounting_team, accounting_head, admin |
| `IsAccountingTeamOrAbove` | accounting_team, accounting_head, admin |
| `IsAccountingHeadOrAbove` | accounting_head, admin |
| `IsCEO` | ceo |
| `IsCEOOrAdmin` | ceo, admin |
| `IsAdmin` | admin |

---

## Endpoint matrix (summary)

| Area | Receptionist | Accounting team | Accounting head | CEO | Admin |
|------|:------------:|:-----------------:|:-----------------:|:---:|:-----:|
| Health (public) | ✓ | ✓ | ✓ | ✓ | ✓ |
| Login / refresh | ✓ | ✓ | ✓ | ✓ | ✓ |
| Reservation search | ✓ | ✓ | ✓ | — | ✓ |
| Create receptionist txn | ✓ | ✓ | ✓ | — | ✓ |
| My transactions | ✓ | ✓ | ✓ | — | ✓ |
| List all transactions | — | ✓ | ✓ | — | ✓ |
| CSV export | — | ✓ | ✓ | — | ✓ |
| Splits CRUD / settle / unsettled | — | ✓ | ✓ | — | ✓ |
| Payment clearance queues / toggle / bulk | — | ✓ | ✓ | — | ✓ |
| List currencies | ✓ | ✓ | ✓ | — | ✓ |
| Create / update / delete currencies | — | — | ✓ | — | ✓ |
| PDF report + column config | — | — | ✓ | — | ✓ |
| CEO review / history / bulk / CEO CSV | — | — | — | ✓ | ✓* |
| Head resubmit clearance to CEO | — | — | ✓ | — | — |
| Admin users + reset password | — | — | — | — | ✓ |

\*Admin on routes that use `IsCEOOrAdmin`.

---

## JWT claims

`CustomTokenObtainPairSerializer` adds to the access token payload:

- `role` — same as `effective_role`
- `user_type_id` — FK from `users.user_type_id` (nullable)

The UI should still treat the server as authoritative; claims are for convenience only.

---

## Django admin (`/admin/`)

`User` is unmanaged and uses legacy password storage. Django admin access for legacy users depends on your data; API permissions are independent of Django admin.

---

## Related docs

- [API reference](API-REFERENCE.md)
- [Architecture](ARCHITECTURE-AND-FILE-MAP.md)
