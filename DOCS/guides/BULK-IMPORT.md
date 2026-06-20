# Bulk import (QuickBooks-style)

Skyline supports importing QuickBooks exports (CSV, legacy `.xls`, or `.xlsx`) through a shared wizard: **Upload → Map columns → Preview → Confirm**.

**Live VPS migration** (deploy vs import, reset, hybrid UI+CLI order): see [**Live QB migration**](LIVE-QB-MIGRATION.md).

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
| `projects` | Projects → **Import** | QuickBooks **Projects** Excel (`Projects1.xlsx` … `Projects4.xlsx`) |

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

   ### General Ledger linked import (recommended for Skyline migration)

   For full QuickBooks migration with documents on **Expenses**, **Bills**, **Journals**, **Transfers**, and **Receive Payment** pages (not register-only rows), export **Reports → General Ledger** CSV files and import via **Import account history (register)** with these preview options (defaults for GL filenames):

   | Option | Recommended |
   |--------|-------------|
   | **Create linked documents** | ON |
   | **Update Chart of Accounts balances** | OFF (records-only — balances unchanged) |
   | **Bank/cash sections only** | ON (~half of full GL file; avoids duplicate mirror sections) |
   | **Update exact matches (upsert)** | ON — exact full-row fingerprint → refresh metadata; otherwise **create** |
   | **Skip duplicates** | OFF for migration (upsert replaces blind skip) |

   **Seven non-overlapping files (import in this order — do not use combined exports):**

   | Step | File | Period |
   |------|------|--------|
   | 1 | `SkyLine Tours_General Ledger_Jan-June.csv` | Jan 1 – Jun 30, **2025** |
   | 2 | `SkyLine Tours_General Ledger_July-August-2025.csv` | Jul – Aug 2025 |
   | 3 | `SkyLine Tours_General LedgerSeptember 2025.csv` | Sep 2025 |
   | 4 | `SkyLine Tours_General LedgerOctober 2025.csv` | Oct 2025 |
   | 5 | `SkyLine Tours_General LedgerNovember 2025.csv` | Nov 2025 |
   | 6 | `SkyLine Tours_General LedgerDecember 2025.csv` | Dec 2025 |
   | 7 | `SkyLine Tours_General Ledger_Jan-June.-2026csv.csv` | Jan 1 – Jun 15, **2026** (largest file — allow 600s API timeout) |

   **Do not import** these if you follow the table above (duplicate date ranges):

   - `SkyLine Tours_General Ledger_September-October-2025.csv`
   - `SkyLine Tours_General Ledger_November-December-2025.csv`
   - `SkyLine Tours_General Ledger_July-December.csv`

   **Row counts:** A ~3,000-line GL file shows ~1,600 preview rows — that is **bank/cash sections only**, not data loss. Mirror expense/AP sections are skipped on purpose.

   **Upsert fingerprint:** Each row is identified by bank + date + type + number + amount + side + **customer/name + memo + split**. Payment rows with the same date and amount but different units are **separate** transactions (fixes false “already imported” skips).

   **Urdu:** Pehle COA import karo, phir upar wali 7 files chronological order mein. Har file par **Update COA balances OFF**, **Create linked documents ON**, **Update exact matches ON**. Combined wali files mat use karo.

   | Option | Purpose |
   |--------|---------|
   | **Create linked documents** | Routes Expense / JE / Bill Payment / Payment / Transfer rows to document services; register lines come from those documents |
   | **Update Chart of Accounts balances** | OFF for migration — register rows use `affects_balance=false` |
   | **Bank/cash sections only** | Skips AP/AR/expense-only GL mirror sections |
   | **Strict balance check** | Only when balance posting ON; uses CSV **Beginning Balance** row as running-balance seed |
   | **Update exact matches (upsert)** | Exact fingerprint match → update memo/register text; no balance change |

   #### Bank/cash sections only — Urdu explainer

   QuickBooks **General Ledger** har payment ko file mein **do dafa** likhta hai:

   | Same event | Bank section (11101) | Mirror section (21100 AP) |
   |------------|----------------------|---------------------------|
   | Bill Payment Cheque 65, ZNADO, E£8,208 | Cash side | AP side (same cheque) |

   **Row funnel (example: July–August 2025 file):**

   | Step | Count | Meaning |
   |------|-------|---------|
   | File lines | ~3927 | Headers, section labels, totals included |
   | Parsed transaction rows | ~3788 | Real dated rows after noise filter |
   | Will import (bank/cash only ON) | ~2257 | Unique payments — **poori history, kuch miss nahi** |
   | Mirror sections skipped | ~1531 | Duplicate listing in CSV — not lost data |

   Import wizard checkbox: **Import bank/cash register sections only (recommended)**. Expand **Samajhne ke liye / How it works** for the Cheque 65 example and live funnel counts.

   **Duplicates kahan banengi agar checkbox OFF ho?**

   | # | Skyline location | When |
   |---|------------------|------|
   | 1 | **Bank Register** — Chart of Accounts → bank account → Register | Always — same payment do register lines |
   | 2 | **Expenses / Bills / Bill Payments / Journals / Transfers** | When **Create linked documents** is ON — module pages par bhi double documents |

   **English:** ~2257 bank/cash rows is the complete unique transaction set for migration, not “half the file missing.”

   **Before clean re-import on VPS (full wipe — optional):**

   ```bash
   cd /var/www/stayline/skyline-finance
   # Backup first:
   sudo -u postgres pg_dump skyline_new_system > ~/skyline-backup-$(date +%F-%H%M).sql

   # Remove ALL migration data (register, bills, expenses, journals, transfers, invoices, suppliers, COA openings):
   sudo -u stayline .venv/bin/python manage.py reset_quickbooks_migration \
     --confirm --all --include-invoices --include-suppliers --reset-coa-balances
   ```

   Legacy partial reset (orphan register rows possible — prefer command above):

   ```bash
   sudo -u stayline .venv/bin/python manage.py reset_gl_bank_import --confirm
   sudo -u stayline .venv/bin/python manage.py reset_qb_supplier_data --confirm
   ```

   **After Account List import**, validate every account vs CSV:

   ```bash
   sudo -u stayline .venv/bin/python manage.py validate_coa_import \
     --csv=/path/to/SkyLine\ Tours_Account\ List.csv --strict --coa-only
   ```

   **After full transaction import**, validate again (without `--coa-only`):

   ```bash
   sudo -u stayline .venv/bin/python manage.py validate_coa_import \
     --csv=/path/to/SkyLine\ Tours_Account\ List.csv --strict
   ```

   Optional receptionist ledger backfill (only after COA import with **balance as-of date**):

   ```bash
   sudo -u stayline .venv/bin/python manage.py backfill_receptionist_register --since=2026-06-14 --confirm
   ```

   **Do not** import the same bill payments via both GL cash sections **and** Suppliers → Import transactions — pick one source or reset before re-import.

   **Balance rule:** Skyline balance = `starting_balance + Σ(register debits − credits where affects_balance=True)`. QuickBooks **Balance** column is validation only; preview shows **Computed balance** and **Delta** per row plus a reconciliation panel per bank account.

   ### Import checkboxes (strict contract — every transaction import)

   Set both checkboxes on the **Map columns** step **before** Preview. Changing them on Preview auto-refreshes the preview; Confirm is disabled until refresh completes. Commit also re-runs preview server-side with your final options (fixes stale cached rows).

   #### Checkbox 1: Update Chart of Accounts balances

   | State | Effect |
   |-------|--------|
   | **OFF** (default for migration) | Records created; new register rows get `affects_balance=False` — **COA grid balances do not move** |
   | **ON** | Register activity posts to `compute_account_balance` normally |

   **Urdu:** OFF = balance same; ON = import balance mein add hogi.

   #### Checkbox 2: Create linked documents (entity-aware)

   | Import button | **OFF** (local only) | **ON** (full routing) |
   |---------------|----------------------|------------------------|
   | **Bank register / Account history** (rawdata, QB register export) | Register rows only (`BankRegisterEntry`) — Expense/Journal/Bill **not** on other pages | Each type on its page: Expense→Expenses, JE→Journals, Bill Payment→Bills, Transfer→Transfers, Payment→register |
   | **COA → Import account history** (General Ledger files) | Register lines for bank sections only | Full GL routing to Expenses, Bills, Journals, Transfers + register |
   | **Suppliers → Import transactions** | Bills / vendor credits (AP subledger) only | Bills + bill payments + expenses on respective pages + payment register |
   | **Expenses → Import** | Expense records on Expenses page only | Expense + bank register posting (balance per COA checkbox) |
   | **Bills → Import** | Bills page (AP) only | Bill + linked flows where applicable |
   | **Journal Entries → Import** | Journal records on Journals page only | Posted JE + bank register lines (balance per COA checkbox) |
   | **Transfers → Import** | Transfers page only | Transfer + both bank registers (balance per COA checkbox) |

   **Urdu summary:**
   - **Linked docs OFF** = jis button se import kar rahe ho, records **sirf wahi module** (register import → sirf register; Expenses import → sirf Expenses).
   - **Linked docs ON** = mixed / GL / register file se **har type apni page** par + account/register linking.
   - Master imports (**Chart of Accounts**, **Suppliers master**) use **Import balances** instead — no linked-documents checkbox.

   **Example — `11107` register rawdata (~406 rows, Payment + Expense):**

   | Setting | Recommended |
   |---------|-------------|
   | Create linked documents | **ON** if Expense rows should appear on Expenses page |
   | Update COA balances | **ON** only if you want this file to move headline balance (skip if Account List opening is already correct) |
   | Skip duplicates | **ON** |

   Map step → check options → Preview → **0 Expense errors** when linked docs ON → Confirm.

   ### Update Chart of Accounts balances (records-only vs posting)

   Every **transaction import** shows the COA balance checkbox on the Map step (and Preview for tweaks):

   | Checkbox | When to use | Effect |
   |----------|-------------|--------|
   | **Update Chart of Accounts balances** — **OFF** (default for migration) | Account List opening balances are already correct | Creates bills, payments, expenses, journals, transfers, and register rows for history/drill-down; new register rows get `affects_balance=False` so **COA grid balances do not move** |
   | **Update Chart of Accounts balances** — **ON** | You want this import to post to live balances | Register rows affect `compute_account_balance` normally |

   **Recommended clean re-import workflow:**

   1. Import **Account List** with opening balances (`import_balances` ON).
   2. Import **Supplier transactions** with **Update COA balances OFF**.
   3. Import **General Ledger** files with **Update COA balances OFF**, **Create linked documents ON**, **Strict balance check OFF** (strict check requires balance posting).
   4. Optional: import register CSV (e.g. unit rental receipts) from a bank register page with **Update COA balances OFF** — Payment/Deposit rows become register history without changing headline balance.
   5. Run `validate_coa_import --strict` — balances should match Account List CSV.

   **Urdu:** Opening balance pehle se sahi hai to har transaction import par **Update Chart of Accounts balances** unchecked rakho — records ban jayenge, balance change nahi hoga. Checkbox ON karo to import balance mein post hoga.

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
| Manual register **Save → 400** | Category sent as wrong FK type (fixed in app) | Category uses chart account id only; ensure Django + frontend are redeployed |
| Register **Balance** column stays `$0.00` after import | Import used **Update COA balances OFF** (history-only rows) | Re-import with **Update COA balances ON**, or add new manual entries (they update balance) |
| **Transfer requires bank split account** on import | Split column empty or not a bank/cash COA account | Map Split to the **other bank account** (e.g. `11102 Cash on hand USD`); both accounts must exist in COA |
| Re-import shows hundreds of **New transactions** | First import was register-only; second import uses **Create linked documents ON** | Preview now marks matching register rows as **Already exists**; align checkbox with first import or reset before switching modes |
| Transfer rows stay in **Errors** on re-import | Split column not mapped to other bank/cash account | Map Split (e.g. `11101 Cash on hand EGP`); equity/asset splits auto-route to Journal Entry |
| Could not locate header row (register CSV) | Blank `Date` header or non-QB columns | Use **Import register** on account page; register-style CSV with Transaction Type + Debit/Credit/Amount is supported |
| All rows Bank account not found (rawdata CSV) | No Account column; imported from COA page | Open account register → **Import register**, or include account code in filename (`11107 …`) |
| Balance column looks wrong on page 1 | Old sort showed oldest rows first with partial running balance | Register defaults to **newest first**; Balance is computed across all rows; **Ending Balance** banner matches top row |
   | `Bank account not found: 11101 Cash on hand EGP` | Account label not matched (fixed in resolver) | Re-import COA so code `11101` exists; Account History matches `CODE NAME` labels |
| GL upload ~2500 rows but preview ~1200 | **Bank/cash sections only** ON (default for General Ledger) | Expected: only bank/cash register sections import; expense/AP/AR mirror sections are skipped to avoid duplicates |
| Most rows show **Skipped** but each row is different | Weak duplicate key (same date+amount Payments without customer name in key) | Fixed: full-row fingerprint + upsert; redeploy and re-preview with **Update exact matches ON**, **Skip duplicates OFF** |
| Preview **Will update** vs **New** | Exact fingerprint already in DB from prior import | Expected with upsert-on-top migration; metadata refreshes without balance change |
| Four errors on one row: missing date, amount, bank, type | QuickBooks GL **section header** row (e.g. `11101 Cash on hand EGP,,,`) parsed as data | Fixed: section headers are skipped; redeploy backend and re-preview |
| Exchange Gain rows fail bank lookup | Section title is `Exchange Gain or Loss-1` but bank is in **Account full name** | Fixed: import uses `Account full name` / `__section_account__` for bank resolution |
| Commit fails `'int' object has no attribute 'quantize'` on GL Payment import | Historical Payment rows with no open invoices → empty payment lines → `sum([])` returned int | Fixed in `compute_receive_payment_totals`; keep **Update Chart of Accounts balances OFF** for history-only import |
| Invalid date on every XLS row | Excel serial dates not parsed | Server formats XLS date cells as `YYYY-MM-DD` automatically |
| **`line contains NUL`** on Suppliers `.xls` preview | Binary XLS parsed as CSV during export detection | Fixed server-side; redeploy and re-upload QuickBooks **Suppliers** export |
| QuickBooks `.xls` is HTML table (common export) | xlrd cannot read HTML-as-XLS | Server parses HTML table automatically; CSV also works |
| Map step shows **Detected: unknown**, all Not mapped | QB uses **Supplier** header, not Vendor | Redeploy fix; headers auto-map (Supplier → Display name, etc.) |
| All supplier **Open balance** values show **0.00** after import | First import saved contacts only; balances need opening bills | Re-import with **Update existing** + **Import Open Balance as opening bills**, or use **Import transactions** for full history |
| **400** on preview with `entity=suppliers` and Transaction List CSV | Wrong import type — transaction report uploaded via supplier master import | Use **Import** → **Import transactions (QB report)**, or click **Switch to Supplier transactions** in the mismatch panel |
| Only one **Import** button on production (no dropdown) | SPA not redeployed after supplier transaction import feature | Run `scripts/vps-deploy.sh` on VPS, then hard refresh (Ctrl+Shift+R) |
| Banner totals wrong / malformed currency | Mixed-currency rollup or partial opening bills only | On VPS: `sudo -u stayline .venv/bin/python manage.py reset_qb_supplier_data --confirm` (see **Production (Linux VPS)** below), then **Import transactions** from Transaction List by Supplier |
| Supplier list rows show **$0** but banner shows large EGP total | Bills linked to vendor names that do not match supplier `display_name`, or bills belong to suppliers not on current page | Reconcile via Suppliers banner footnote (sum of supplier open balances vs open bills total). Re-import bills with vendor names matching master `display_name`; bill import now fuzzy-matches suffixes like `Vendor - USD`. |
| `GET /api/suppliers/{id}/transactions/` returns **404** after deploy | Migration `0027` not applied (`Expense.supplier_id`) or stale Django process | Run `python manage.py migrate` (through `0027` and `0028`), restart gunicorn/runserver, retry |
| Preview warns opening balance equity account missing | No Opening balance equity chart account | Import COA first; bill still created (split may be blank until equity account exists) |

**Note (English / Urdu):** Account List sirf accounts import karta hai; balances/transactions ke liye Account History **dusre step** mein import karein.

## Post-reset migration playbook (empty DB, COA list only)

Use this after `reset_quickbooks_migration --all --include-suppliers --include-invoices --reset-coa-balances`. **Do not reset again** — import in this order:

| Step | Skyline action | File | ON | OFF |
|------|----------------|------|----|-----|
| 0 | Dropdown Setup → Currencies | — | All codes from Account List `Currency` (except EGP) | — |
| 1 | Chart of Accounts → **Import accounts** | `SkyLine Tours_Account List.csv` | **Import balances**, Update existing | — |
| 2 | Suppliers → **Import suppliers (master)** | `Suppliers.xls` | Update existing | **Import Open Balance** |
| 3 | Suppliers → **Import transactions (QB report)** | **Transaction List by Supplier.csv** (export from QB Reports) | **Create linked documents** | — |
| 4 | Chart of Accounts → **Import account history** | Seven canonical GL files (chronological) | Linked docs, Bank sections only, Update exact matches | **Update COA balances**, Skip duplicates |
| 5 | Bank **11107** register → **Import register** | `11107 Units Rental Revenues - rawdata.csv` | Create linked documents | Update COA balances (optional) |
| 6 | Validate | CLI | `validate_coa_import --strict`, `diagnose_supplier_ap` | — |

**Urdu:** Reset ke baad pehle Account List (**balance ON**) → Suppliers (**opening balance OFF**) → **Transaction List (zaroori)** → GL files date order → 11107 register page se rawdata.

**GL files (no duplicates):** Import only the seven non-overlapping period files (`Jan–Jun 2025`, `Jul–Aug 2025`, `Sep`, `Oct`, `Nov`, `Dec`, `Jan–Jun 2026`). Do not also import monthly overlap files for the same dates.

## Register unified columns + metadata capture

Bank register rows now persist QuickBooks GL columns in `ref_number` + `qb_extra` JSON at import time (unit, customer, supplier, project text, product, quantity, rate, tax, etc.). The register **Columns** menu shows a sparse grid like QuickBooks — only fields relevant to each row type are filled.

| Register column | Typical source |
|-----------------|----------------|
| No. | GL `Number`, expense ref, bill/payment ref |
| Supplier / Customer / Unit | GL columns + linked document |
| Category / Split | Split account or transfer counterparty |
| Project / Files | `qb_extra` now; full UI later without re-import |

Run migration before import: `python manage.py migrate` (applies `0029_bankregisterentry_qb_metadata`).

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

**Transfer rows:** map **Split account** to the **other bank/cash account** in Chart of Accounts (e.g. `11101 Cash on hand EGP`). Expense categories or equity accounts are not valid transfer splits when **Create linked documents** is ON.

**Urdu:** Transfer ke liye Split column mein doosra bank account code hona chahiye (11101, 11102, …).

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

### Clean re-import from SkyLine QB exports (recommended — QB parity)

**Urdu:** Pehle COA → suppliers (opening balance **band**) → **Transaction List** (supplier ki sari bills/payments/expenses) → phir GL sirf bank register ke liye.

**Full reset (after code deploy):**

```powershell
cd "E:\Project's\Sky-Line-Tours\Finance-System\Finance"
python manage.py reset_quickbooks_migration --all --include-suppliers --include-invoices --confirm
```

**QuickBooks exports required:**

| # | QuickBooks menu | Save as |
|---|-----------------|---------|
| 1 | Lists → Chart of Accounts → Export | `SkyLine Tours_Account List.csv` |
| 2 | Expenses → Suppliers → Export | `Suppliers.xls` |
| 3 | Reports → **Transaction List by Supplier** → CSV | `SkyLine Tours_Transaction List by Supplier.csv` |
| 4 | Reports → General Ledger (by period) | All `SkyLine Tours_General Ledger*.csv` |
| 5 | (Optional) Account 11107 register | `11107 Units Rental Revenues - rawdata.csv` |

**Import order (exact):**

| Step | UI location | File | ON | OFF |
|------|-------------|------|-----|-----|
| 0 | Dropdown Setup → Currencies | — | Add EGP, USD, … | — |
| 1 | Chart of Accounts → Import accounts | Account List.csv | Import balances, Update existing | — |
| 2 | Suppliers → Import suppliers (master) | Suppliers.xls | Update existing | **Import Open Balance** |
| 3 | Suppliers → **Import transactions (QB report)** | Transaction List by Supplier.csv | **Create linked documents** | Strict |
| 4 | Chart of Accounts → Import account history | GL files (chronological) | Linked docs, Bank sections only | **Update COA balances** |
| 5 | Bank 11107 register → Import register | 11107 rawdata.csv | Linked docs | Update COA |

**GL chronological order:** JAN → FEB → MARCH → April 1-15 → April 16-30 → MAY → JUNE → Jan-June → July-August → September → October → November → December.

Each GL file: Preview → **Errors only** must be 0 → Confirm import.

**Transfer rows:** Equity/asset splits (e.g. `21201 Yaser Ahmed nagib`) import as **Journal Entry**, not errors. Empty Split on register import becomes register-only.

**Post-import validation:**

```powershell
python manage.py validate_coa_import --csv="c:\Users\sures\Downloads\Documents\DATA\done\SkyLine Tours_Account List.csv" --strict
python manage.py diagnose_supplier_ap
python manage.py repair_bill_due_dates --confirm
```

**Do NOT run** `repair_import_surplus_credits --confirm` unless diagnose still shows hundreds of surplus `-CR` credits **after** steps 1–4 above. If you run repair, **immediately re-import Transaction List (step 3 only)**.

**Parity checks:** Suppliers banner (overdue/open/paid), supplier list balances, vendor hub (Bill + Bill Payment + Expense + Vendor Credit per supplier, e.g. GRAND NILE USD).

**Manual bill create:** category lines use **chart account only** (not expense category id).

**GL Bill rows:** General Ledger `Bill` type creates Bill documents when routed from bank sections.

### Clean re-import (legacy Transaction List path)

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
| Bill Payment (Cheque) | Bill payment (FIFO apply to open bills; import skips surplus vendor credit unless enabled) |
| Supplier Credit / Deposit | Vendor credit bill (negative open balance) |
| Expense | Expense with memo `[Supplier: …]` |
| Exchange Gain Or Loss | Skipped (preview warning) |

### After import

- Hard refresh the SPA.
- Suppliers page **Money Bar** shows QuickBooks-aligned totals:
  - **Unpaid / overdue** and **Open bills** = positive bill balances only (money you owe).
  - **Vendor credits** appear separately in the banner footnote (**Unused credits**), not mixed into Open bills.
  - **Net AP** = sum of per-supplier open balances (bills minus credits), matching each vendor header.
- Supplier register shows **Showing N in Skyline**; if fewer rows than your QuickBooks export, see **Re-import missing supplier transactions** below.
- Bills, Pay Bills, and Expenses pages list imported history.
- Re-import is idempotent (`QB-…` keys skip duplicates).

### Repair import surplus vendor credits (-806M / hundreds of credits)

If the Suppliers banner shows **zero bills owed** but **hundreds of unused credits** and Net AP is a large negative EGP total, imported bill payments likely created **surplus vendor credits** (`QB-…-CR`) when no open bill existed.

1. Diagnose:

```bash
python manage.py diagnose_supplier_ap
```

2. Remove eligible surplus credits (dry-run without `--confirm`):

```bash
python manage.py repair_import_surplus_credits --confirm
```

3. Re-import **Transaction List by Supplier** with **Create linked documents** ON (default). Bills commit before bill payments on the same date; surplus `-CR` credits are **not** created on import anymore.

4. Verify: banner **Bills owed** and **Net AP** match QuickBooks; footnote row sum equals supplier list open balances (all pages).

Alternative clean slate: `python manage.py reset_qb_supplier_data --confirm`, then re-import suppliers + transaction list.

### Re-import missing supplier transactions

If a vendor register shows far fewer rows than QuickBooks (e.g. 11 vs ~45):

1. Confirm supplier **section headers** in the Transaction List CSV match the supplier **display name** in Skyline (fuzzy match strips suffixes like ` - USD`).
2. Re-import **Transaction List by Supplier** with **Create linked documents** checked (default ON) so bill payments and expenses are created, not only bills/credits.
3. Preview **skipped** rows — duplicates are skipped when `QB-…` bill numbers or memos already exist.
4. For a clean slate (destructive): run `python manage.py reset_qb_supplier_data --confirm`, then re-import suppliers master + transaction list in order.

Commit response includes per-supplier `supplier_stats` (`created`, `skipped`, `skipped_reasons`) to diagnose gaps.

## Document → register balance behavior (posting engine)

| Document | Register rows | Balance impact |
|----------|---------------|----------------|
| Journal entry | One row per line (+ optional FX rounding line) | Converts line amounts to each account's native currency |
| Bill payment | Credit on payment account | Amount in payment currency |
| Expense | Credit on payment account | Payment account currency |
| Transfer | Credit from / debit to | Converted per account currency via FX service |
| GL import (history) | Per checkbox `affects_balance` | OFF = history only; ON = live balance |

After FX fixes, re-post cross-currency journals with dry-run first:

```bash
python manage.py repost_journal_registers
python manage.py repost_journal_registers --apply
```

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

## Unified CLI (`qb_migration`)

```bash
python manage.py qb_migration assess --csv-dir QB-Data
python manage.py qb_migration master --confirm --csv-dir QB-Data
python manage.py qb_migration gl --confirm --csv-dir QB-Data
python manage.py qb_migration repair-banner --confirm --csv-dir QB-Data
python manage.py qb_migration post-steps --confirm --csv-dir QB-Data
python manage.py qb_migration verify --csv-dir QB-Data
```

GL bulk import records completed files under `data/import_checkpoints/` for resume after interruption. See [QB import gap analysis](QB-IMPORT-GAP-ANALYSIS.md).
