# QuickBooks column linking at import

How GL and master imports map CSV/XLS columns to database fields.

## Chart of Accounts (Account List.csv)

| QB column | System field | Model |
|-----------|--------------|-------|
| Full name | `full_name` | `BankAccount` (hierarchy via parent) |
| Number | `code` | `BankAccount.code` |
| Type / Detail type | `account_type`, `detail_type` | `BankAccount` |
| Total balance | `starting_balance` | `BankAccount` (reference) |
| Currency | `currency_id` | `Currency` FK |

## Suppliers master (Suppliers.xls)

| QB column | System field | Model |
|-----------|--------------|-------|
| Supplier | `display_name` | `Supplier` |
| Open Balance | **Not imported on master path** | Use `sync_reference_balances` for display |
| Currency | `currency_id` | `Supplier` |

## General Ledger rows

| QB column | Import field | Linked FK resolution |
|-----------|--------------|----------------------|
| Account (section) | `section_account` | `resolve_bank_account()` → `BankAccount` |
| Split | `split_account` | `resolve_split_account()` → `BankAccount` |
| Name | `entry_name`, supplier/customer | `resolve_supplier()`, customer labels |
| Memo/Description | `memo` | Register + document memo |
| Project | `project` | `resolve_project_from_gl()` → `CustomerProject` |
| Unit | `unit` | Register `unit_label`, project resolution |

## Projects xlsx

| QB column | System field | Model |
|-----------|--------------|-------|
| Project name | `name` | `CustomerProject` |
| Customer | `customer_id` | `Customer` (auto-create) |
| File / unit ref | `external_ref` | `CustomerProject` |
| Income / Costs / Profit | `reported_*` | Display-only QB snapshot |

## Idempotency

GL rows use fingerprint keys in memo (`[QB:GL:…]`) and register dedup keys. Re-import with `skip_duplicates` must create zero new bills/payments.
