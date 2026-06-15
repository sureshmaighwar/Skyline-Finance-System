# Bulk import (QuickBooks-style)

Skyline supports importing QuickBooks exports (CSV, legacy `.xls`, or `.xlsx`) through a shared wizard: **Upload → Map columns → Preview → Confirm**.

## API

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/imports/preview/?entity=…` | Parse file and return preview + `preview_token` (15 min) |
| `POST` | `/api/imports/commit/` | Commit cached preview (`Idempotency-Key` header recommended) |
| `GET` | `/api/imports/templates/{entity}/` | Download CSV template |
| `GET` | `/api/imports/entities/` | List supported entities |

Permissions: authenticated **accounting team or above**.

## Supported entities

| Entity key | UI entry point | Source export |
|------------|----------------|---------------|
| `chart_of_accounts` | Chart of Accounts → **Import accounts (Account List)** | QuickBooks **Account List** CSV |
| `account_history` | Chart of Accounts → **Import account history (register)**; any bank register → **Import register** | QuickBooks **Account History** XLS/CSV |
| `suppliers` | Suppliers → **Import** → **Import suppliers (master)** | QuickBooks **Suppliers** XLS/CSV |
| `supplier_transactions` | Suppliers → **Import** → **Import transactions (QB report)** | QuickBooks **Transaction List by Supplier** CSV |
| `journal_entries` | Journal Entries → **Import from file** | Flat CSV (`journal_no`, `journal_date`, `account_code`, `debit`, `credit`) |
| `expenses` | Expenses → **Import** | Expense-style CSV (date, payment account, category, amount) |
| `bills` | Bills → **Import** | Bill CSV (date, vendor, account, amount) |
| `transfers` | Transfers → **Import** | Transfer CSV (date, from/to accounts, amount) |

## Recommended import order

1. Verify currencies (EGP seeded; add USD/EUR/SAR as needed).
2. **Chart of Accounts** (Account List) — master data, hierarchy via `Full name` colon paths. **Total balance** column sets each account’s opening balance (QuickBooks Balance in the grid).
3. **Account History** — register transactions (`BankRegisterEntry`). After history import, balance = opening balance ± register lines.
4. **Suppliers**
5. Journal entries, expenses, bills, transfers

## Currencies (no separate QuickBooks export)

QuickBooks does **not** export a standalone currency list. Currency codes appear in the **Account List** CSV column `Currency` (e.g. `EGP`, `USD`, `EUR`, `SAR`, `AED`).

### Before Chart of Accounts import

1. Open `SkyLine Tours_Account List.csv` in Excel.
2. Select the **Currency** column → filter or copy unique values.
3. In Skyline: **Dashboard → Dropdown Setup → Currencies → Add currency** for each code **except EGP** (EGP is seeded and locked).
4. Enter the **currency code exactly** as in QuickBooks (e.g. **`AED`** for UAE Dirham — not auto-generated `UAE`).
5. QuickBooks sometimes uses **`EURO`** in the Currency column — add **`EUR`** in Dropdown Setup; import maps `EURO` → `EUR` automatically.
6. **Rate to EGP** = how many Egyptian pounds for **1 unit** of that currency (max **4 decimal places**).  
   Example: if 1 AED ≈ 14.12 EGP, enter `14.12`.

During COA import preview, Skyline lists any **missing currencies** still not in Dropdown Setup. Add them there, then re-upload or refresh preview.

**Urdu:** QuickBooks se alag currency file nahi aati — Account List ke `Currency` column se codes nikaalo, pehle Dropdown Setup mein add karo, phir COA import karo.

## Which file for which button?

Use this table before uploading. The import wizard detects QuickBooks export type from column headers and **blocks mismatched pairings** (HTTP 400 with a “Switch to …” action in the UI).

| Example filename | QuickBooks export | Skyline button / entity |
|------------------|-------------------|-------------------------|
| `SkyLine Tours_Account List.csv` | Reports → Account List | **Import accounts (Account List)** → `chart_of_accounts` |
| `Account History.xls` | Reports → Account History | **Import account history (register)** → `account_history` |
| `Suppliers.xls` | Expenses → Suppliers | Suppliers → **Import** → **Import suppliers (master)** → `suppliers` |
| `SkyLine Tours_Transaction List by Supplier.csv` | Reports → Transaction List by Supplier | Suppliers → **Import** → **Import transactions (QB report)** → `supplier_transactions` |
| Flat journal CSV | Custom / GL export | Journal Entries → **Import from file** → `journal_entries` |

**Account List vs Account History**

- **Account List** = master chart of accounts only (`Number`, `Full name`, `Type`, `Detail type`, `Total balance`, `Currency`, `Deleted`). It does **not** contain register transactions.
- **Account History** = bank register lines (`Date`, `Transaction Type`, `Amount`, `Split`, `Balance`, memo/name columns). Import this **after** Chart of Accounts exists.

### QuickBooks export paths (step by step)

1. **Chart of Accounts (Account List)**  
   QuickBooks → **Reports** → **Account List** → **Export** → CSV  
   (Alternative: **Lists** → **Chart of accounts** → **Export**)

2. **Account History (register)**  
   QuickBooks → **Reports** → **Account History** → choose account(s) → **Export** → Excel/CSV  
   Upload via **Import account history (register)** (Chart of Accounts page) or **Import register** on a bank account register page — **only after COA import**.

   Imported lines appear in the same register table as manual **New entry** rows (`BankRegisterEntry`). Each QuickBooks account section routes to the matching Skyline account by code/name (e.g. `11101 Cash on hand EGP` → account code `11101`).

   **Date filter:** The register defaults to the last 12 months. After import, clear the date range or widen it to see older transactions.

3. **Suppliers**  
   QuickBooks → **Expenses** → **Suppliers** → **Export**  
   Check **Import Open Balance as opening bills** to persist QuickBooks vendor balances (positive = amount owed; negative = vendor credit). Each supplier gets one idempotent bill `QB-OPEN-BAL`.  
   **If suppliers were imported before this option existed**, re-import the same file with **Update existing** + **Import Open Balance as opening bills** checked — master data updates and opening bills are created/updated.

4. **Expenses / Bills / Transfers**  
   Use transaction-list or module-specific exports with Date, accounts, payee/vendor, and Amount columns matching the Skyline template.

### Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Date / Amount / Transaction type not mapped | Account List CSV uploaded to **Account History** | Use **Import accounts (Account List)** instead |
| `Type` mapped to Transaction type, `Description` to Memo | Same wrong pairing | Switch import type; server now rejects this mismatch |
| Row count includes `TOTAL` or timestamp footer | Normal QB report footer | Preview skips TOTAL/footer rows for COA |
| Missing currency (EUR, SAR, USD, AED) | Currency not in Skyline or wrong code (e.g. UAE vs AED) | Add in Dropdown Setup with **exact QB code** before COA import |
| QB shows `EURO` in Currency column | QuickBooks label differs from ISO code | Add **`EUR`** in Dropdown Setup; import aliases `EURO` → `EUR` |
| `Cost of Sales` / subaccount blank Type | QB regional label or empty subaccount Type column | Maps to `cost_of_goods_sold`; subaccounts inherit parent Type |
| `Assets available for sale` detail warning | QB detail label differs from internal list | Aliased to `investment_other` under current assets |
| Confirm import **Network Error** / CORS `idempotency-key` | Dev CORS preflight blocked custom header | Restart Django after deploy; commit also sends `idempotency_key` in JSON body |
| Preview shows Errors count but table looks fine | Errors may be on rows beyond first 50 | Use **Errors only** toggle in preview step |
| Balance wrong after COA import | Total balance was not applied (old import set starting to 0) | Re-import with **Update existing** + **Import Total balance as opening balance** checked |
| Account history warns “missing accounts” | COA not imported yet | Import Account List first, then Account History |
| Register empty after successful import | Date filter hides older rows | Clear **From/To** dates on register toolbar or use **Import register** (auto-clears filter) |
| Could not locate header row (register CSV) | Blank `Date` header or non-QB columns | Use **Import register** on account page; register-style CSV with Transaction Type + Debit/Credit/Amount is supported |
| All rows Bank account not found (rawdata CSV) | No Account column; imported from COA page | Open account register → **Import register**, or include account code in filename (`11107 …`) |
| Balance column looks wrong on page 1 | Old sort showed oldest rows first with partial running balance | Register defaults to **newest first**; Balance is computed across all rows; **Ending Balance** banner matches top row |
| `Bank account not found: 11101 Cash on hand EGP` | Account label not matched (fixed in resolver) | Re-import COA so code `11101` exists; Account History matches `CODE NAME` labels |
| Invalid date on every XLS row | Excel serial dates not parsed | Server formats XLS date cells as `YYYY-MM-DD` automatically |
| **`line contains NUL`** on Suppliers `.xls` preview | Binary XLS parsed as CSV during export detection | Fixed server-side; redeploy and re-upload QuickBooks **Suppliers** export |
| QuickBooks `.xls` is HTML table (common export) | xlrd cannot read HTML-as-XLS | Server parses HTML table automatically; CSV also works |
| Map step shows **Detected: unknown**, all Not mapped | QB uses **Supplier** header, not Vendor | Redeploy fix; headers auto-map (Supplier → Display name, etc.) |
| All supplier **Open balance** values show **0.00** after import | First import saved contacts only; balances need opening bills | Re-import with **Update existing** + **Import Open Balance as opening bills**, or use **Import transactions** for full history |
| **400** on preview with `entity=suppliers` and Transaction List CSV | Wrong import type — transaction report uploaded via supplier master import | Use **Import** → **Import transactions (QB report)**, or click **Switch to Supplier transactions** in the mismatch panel |
| Only one **Import** button on production (no dropdown) | SPA not redeployed after supplier transaction import feature | Run `scripts/vps-deploy.sh` on VPS, then hard refresh (Ctrl+Shift+R) |
| Banner totals wrong / malformed currency | Mixed-currency rollup or partial opening bills only | On VPS: `sudo -u stayline .venv/bin/python manage.py reset_qb_supplier_data --confirm` (see **Production (Linux VPS)** below), then **Import transactions** from Transaction List by Supplier |
| Preview warns opening balance equity account missing | No Opening balance equity chart account | Import COA first; bill still created (split may be blank until equity account exists) |

**Note (English / Urdu):** Account List sirf accounts import karta hai; balances/transactions ke liye Account History **dusre step** mein import karein.

## Chart of Accounts column map

| QuickBooks column | Skyline field |
|-------------------|---------------|
| `Number` | `BankAccount.code` (auto-generated if blank) |
| `Full name` | `name` + parent (`:` hierarchy) |
| `Type` | `account_type` (QB label → internal code) |
| `Detail type` | `detail_type` |
| `Description` | `description` |
| `Currency` | `Currency` FK |
| `Deleted` | Skip when `Yes` (unless “Import inactive” checked) |
| `Total balance` | Sets `starting_balance` (opening balance) when **Import Total balance** is checked |

## Account History column map

| QuickBooks column | Skyline field |
|-------------------|---------------|
| Section account name | `bank_account` (matches `CODE`, `NAME`, or `CODE NAME` / `CODE — NAME`) |
| `Date` | `entry_date` |
| `Transaction Type` | `BankTransactionType` (created if missing) |
| `Name` | `entry_name` |
| `Memo/Description` | `memo` |
| `Split` | `chart_account` |
| `Amount` | `side` + `amount` (sign → debit/credit) |
| `Balance` | Warning-only reconciliation |

Duplicate rows matching `(bank_account, date, amount, memo, split, side)` are skipped when **Skip duplicates** is enabled.

### Single-account register CSV (rawdata / export)

Use **Import register** on the bank account register page (not Chart of Accounts list) so Skyline knows which account receives the rows (`bank_account_id`).

Supported columns (QuickBooks Account History **or** register export):

| CSV column | Skyline field |
|------------|---------------|
| `Date` (or blank first header repaired automatically) | `entry_date` (`dd/mm/yyyy` preferred) |
| `Transaction Type` | `BankTransactionType` |
| Name column (even if mislabeled, e.g. `unit 5`) | `entry_name` |
| `Memo/Description` | `memo` |
| `Category` or `Split` | `chart_account` (split) |
| `Debit` / `Credit` | `side` + `amount` (preferred over signed `Amount`) |
| `Amount` | fallback signed amount |
| Filename `11107 …` | default account code when no Account column |

Example: `11107 Units Rental Revenues - rawdata.csv` (~351 Payment + Expense rows).

## Suppliers column map

| QuickBooks column | Skyline field |
|-------------------|---------------|
| `Vendor` / display name | `display_name` (upsert key) |
| `Company` | `company_name` |
| Contact / address columns | Matching `Supplier` fields |
| `Open Balance` | Creates idempotent opening AP bill (`QB-OPEN-BAL`) when **Import Open Balance as opening bills** is checked; supplier list `open_balance` = sum of open bills |

## Supplier migration from QuickBooks (full history)

Use this workflow when migrating vendor **bills, bill payments, expenses, and open balances** from QuickBooks reports.

### Prerequisites

1. Chart of Accounts imported (Account List CSV).
2. Currencies configured in Dropdown Setup (USD, EGP, EUR, …).
3. Suppliers master imported from `Suppliers.xls` — **uncheck** *Import Open Balance as opening bills* when you will import the Transaction List (avoids duplicate `QB-OPEN-BAL` bills).

### Clean re-import (recommended)

Removes prior QuickBooks-imported bills, payments, and tagged expenses. **Does not delete supplier master records.**

**Local development (Windows):**

```powershell
.venv\Scripts\python.exe manage.py reset_qb_supplier_data --confirm
```

**Local development (Linux / macOS):**

```bash
.venv/bin/python manage.py reset_qb_supplier_data --confirm
```

### Production (Linux VPS)

App root: `/var/www/stayline/skyline-finance`. Deploy script runs Django as the `stayline` user (`scripts/vps-deploy.sh`).

```bash
cd /var/www/stayline/skyline-finance
sudo -u stayline .venv/bin/python manage.py reset_qb_supplier_data --confirm
```

Then in the SPA: **Suppliers → Import → Import transactions (QB report)** with `SkyLine Tours_Transaction List by Supplier.csv`.

**Do not** use `.venv\Scripts\python.exe` on Ubuntu — that path is Windows-only.

### Import order

| Step | QuickBooks export | Skyline action |
|------|-------------------|----------------|
| 1 | Expenses → Suppliers → Export (`Suppliers.xls`) | Suppliers → **Import** → **Import suppliers (master)** (uncheck opening balance if importing Transaction List next) |
| 2 | Reports → **Transaction List by Supplier** → CSV | Suppliers → **Import** → **Import transactions (QB report)** |
| 3 | Reports → Supplier Balance Detail (optional) | Compare GRAND TOTAL open balance to Suppliers page banner |
| 4 | Expenses by Supplier Summary (optional) | Spot-check expense totals |

**Primary file:** `SkyLine Tours_Transaction List by Supplier.csv` — section-per-supplier rows with `Bill`, `Bill Payment (Cheque)`, `Expense`, `Supplier Credit`, and `Deposit` lines.

**Not imported from reports:** `Expenses by Supplier Summary` (totals only), `Purchases by Supplier Detail` (alternate format — use Transaction List instead).

### What each transaction type creates

| QB type | Skyline record |
|---------|----------------|
| Bill | Open bill (paid down by later payments in same file) |
| Bill Payment (Cheque) | Bill payment (FIFO apply to open bills; surplus → vendor credit) |
| Supplier Credit / Deposit | Vendor credit bill (negative open balance) |
| Expense | Expense with memo `[Supplier: …]` |
| Exchange Gain Or Loss | Skipped (preview warning) |

### After import

- Hard refresh the SPA.
- Suppliers page banner shows **Unpaid / Open bills / Paid** from real bills and payments.
- Bills, Pay Bills, and Expenses pages list imported history.
- Re-import is idempotent (`QB-…` keys skip duplicates).

## Options (preview confirm step)

- **Update existing records** — upsert by account code or supplier display name (Chart of Accounts / Suppliers only).
- **Skip duplicates** — account history register lines.
- **Import inactive/deleted rows** — include QB `Deleted=Yes` COA rows.
- **Import Total balance as opening balance** — Chart of Accounts only.
- **Import Open Balance as opening bills** — Suppliers only; creates/updates one `QB-OPEN-BAL` bill per vendor from the QuickBooks Open Balance column (supports negative vendor credits).

Account History preview shows a **Missing accounts** panel when section names are not in the chart of accounts, and an **Errors only** filter (same as COA import).

## Limits and audit

- Max file size: **10 MB**
- Max rows per preview/commit: **5,000**
- Actions logged to `SecurityAuditLog`: `import.preview`, `import.commit`

## Dependencies

- Backend: `xlrd` (`.xls`), `openpyxl` (`.xlsx`)
- Frontend: `xlsx` (SheetJS) for optional client-side parsing

Sample fixtures for tests live under `core/tests/fixtures/imports/` (including `sample_account_list_qb_title.csv` with QB title rows and TOTAL/footer).

## Export type detection (API)

Preview responses include `detected_export_type` and `detected_export_label`. When the uploaded file does not match the selected entity, the API returns **400** with code `import_export_mismatch` and `suggested_entity` for the UI switch action.
