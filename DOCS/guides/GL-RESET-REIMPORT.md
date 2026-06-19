# GL-only reset and re-import playbook

Use this when QuickBooks migration data has duplicates, wrong AP balances, or mixed Transaction List + GL imports. **Does not touch** legacy `transactions_log` / receptionist tables.

**Production VPS:** full step-by-step (backup, reset, UI order, scripted CLI) — [**Live QB migration**](LIVE-QB-MIGRATION.md) and `scripts/live-qb-migration.sh`.

## What reset deletes vs keeps

| Deleted (`reset_quickbooks_migration --all`) | Kept |
|---|---|
| All `BankRegisterEntry` rows | `transactions_log`, reservations, users |
| All bills, bill payments, expenses, journal entries, transfers | Chart of accounts master (accounts remain; balances zeroed if `--reset-coa-balances`) |
| Optional: suppliers (`--include-suppliers`) | Currencies (`core_currency`) |
| Optional: invoices (`--include-invoices`) | Projects/customers (unless you re-import xlsx) |

## One-command pipeline (recommended)

Dry-run first (default):

```powershell
subst X: "E:\Project's\Sky-Line-Tours\Finance-System\Finance"
X:
cd \
.venv\Scripts\python.exe manage.py reset_and_reimport_gl --csv-dir "C:\Users\sures\Downloads\Documents\DATA"
```

Execute full reset + single-pass re-import:

```powershell
.venv\Scripts\python.exe manage.py reset_and_reimport_gl --confirm --csv-dir "C:\Users\sures\Downloads\Documents\DATA"
```

Keep the 162 projects already imported:

```powershell
.venv\Scripts\python.exe manage.py reset_and_reimport_gl --confirm --skip-projects --csv-dir "C:\Users\sures\Downloads\Documents\DATA"
```

**Run in Windows Terminal**, not inside Cursor, to avoid OOM on 13 large GL CSVs.

## Manual step-by-step (same as pipeline)

1. **Dry-run reset counts**
   ```powershell
   .venv\Scripts\python.exe manage.py reset_quickbooks_migration --all --reset-coa-balances
   ```

2. **Reset**
   ```powershell
   .venv\Scripts\python.exe manage.py reset_quickbooks_migration --confirm --all --reset-coa-balances
   ```

3. **Projects** (optional if `--skip-projects`)
   ```powershell
   .venv\Scripts\python.exe manage.py import_projects_xlsx --dir "C:\Users\sures\Downloads\Documents\DATA"
   ```

4. **GL bulk import** — handled automatically by `reset_and_reimport_gl --confirm` (13 files, bank + AP sections, smart skip duplicates). **Do not** import Transaction List CSV.

5. **AP backfill** (missing bills/payments only)
   ```powershell
   .venv\Scripts\python.exe manage.py backfill_gl_documents --csv-dir "C:\Users\sures\Downloads\Documents\DATA" --confirm
   ```

6. **Repair due dates**
   ```powershell
   .venv\Scripts\python.exe manage.py repair_bill_due_dates --confirm
   ```

7. **Validate**
   ```powershell
   .venv\Scripts\python.exe manage.py validate_gl_supplier_ap --compare-db --vendor-only --match-supplier-master --egp-banner --unpaid-xls "C:\Users\sures\Downloads\Documents\DATA\Unpaid Bills.xls" --csv-dir "C:\Users\sures\Downloads\Documents\DATA"
   ```

8. Hard refresh SPA (`Ctrl+Shift+R`).

## Pass criteria

| Check | Target |
|---|---|
| Elgaafary Fly Travel transaction count | ~45 (not ~87); `raw_count` may be higher, `count` after dedup ~45 |
| up scale open balance | EGP 4,650,000 |
| Suppliers banner unpaid bills | EGP ~4,650,000 (matches Unpaid Bills.xls, 5 bills) |
| zanado / other vendors | No ~2× duplicate open bills |
| Validator | `validate_gl_supplier_ap --compare-db` exits 0 |

## Duplicate fixes (code)

- **Display**: `list_supplier_transactions` dedupes by GL fingerprint and by date+amount (drops duplicate Expenses; drops Expense when Bill exists).
- **Import**: GL expense route skips when fingerprint exists, matching AP bill exists, or duplicate GL expense for vendor+date+amount.
- **Backfill**: Closed-bill fingerprints do not block new open AP bills; open-bill identity guard prevents double-create.

## Manual UI workflow (COA + Suppliers first)

Use this when you want to import **Chart of Accounts** and **Suppliers** yourself via the website **Import** button, then run GL/projects from commands only.

### Step A — Full wipe (Windows Terminal)

```powershell
cd "E:\Project's\Sky-Line-Tours\Finance-System\Finance"
python manage.py reset_quickbooks_migration --confirm --all --include-suppliers --reset-coa-balances
```

Clears: register rows, bills, payments, expenses, JEs, transfers, **suppliers**. COA accounts remain with balances zeroed unless you skip `--reset-coa-balances`. Does **not** delete projects/customers unless you delete them manually. Does **not** touch `transactions_log`.

### Step B — Website UI (you)

1. **Chart of Accounts** → Import → `SkyLine Tours_Account List.csv` (enable balance import / set balances from CSV).
2. **Suppliers** → Import → `Suppliers.xls` (**master only** — do **not** import opening-balance bills; GL owns AP).

Hard refresh after each import (`Ctrl+Shift+R`).

### Step C — Projects (command; Income/Cost/Profit from xlsx)

```powershell
python manage.py migrate
python manage.py import_projects_xlsx --dir "C:\Users\sures\Downloads\Documents\DATA"
```

Maps **Income**, **Costs**, **Profit** columns from Projects1–4.xlsx into each project (QuickBooks snapshot on the Projects list). After Step D, the **Transactions** tab on project detail fills from GL-linked expenses/bills/journals.

### Step D — Clear partial GL only (if re-running after interrupted import)

Keeps COA opening balances + suppliers + projects:

```powershell
python manage.py reset_quickbooks_migration --confirm --all
```

**Do NOT pass** `--reset-coa-balances`, `--include-suppliers`, or `--include-invoices`.

### Step E — GL + backfill + validate (command; skip COA/suppliers/projects)

```powershell
python manage.py reset_and_reimport_gl --confirm --skip-reset --skip-coa --skip-suppliers-import --skip-projects --csv-dir "C:\Users\sures\Downloads\Documents\DATA"
```

Runs: 13 GL files → AP backfill → repair due dates → validate. **Do not interrupt** (~15–25 min).

Optional cleanup after GL:

```powershell
python manage.py dedupe_open_bills --confirm --egp-only
python manage.py validate_gl_supplier_ap --compare-db --vendor-only --egp-banner --unpaid-xls "C:\Users\sures\Downloads\Documents\DATA\Unpaid Bills.xls" --csv-dir "C:\Users\sures\Downloads\Documents\DATA"
```

### Performance note

GL preview now prefetches duplicate keys once per file (`prefetch_gl_import_state`) instead of `memo__icontains` DB queries per row — fixes the hang on file 2/13.

## GL file set (13 files)

Resolver uses 8 period exports + 5 monthly 2026 files (JAN–JUNE combined excluded when monthly subsets present). Directory: `C:\Users\sures\Downloads\Documents\DATA`.
