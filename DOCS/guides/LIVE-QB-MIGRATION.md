# Live website — QuickBooks migration guide

Use this when moving QuickBooks data to **finance.staylinebooking.com** after a code deploy. Complements [Bulk import](BULK-IMPORT.md) and [GL reset & re-import](GL-RESET-REIMPORT.md).

**Urdu summary:** Git push sirf code update karta hai — local DB live par nahi jati. Import button se data **reset nahi** hota; galat partial data ke liye pehle VPS par backup + `reset_quickbooks_migration --confirm`. Local jaisa exact result ke liye UI import **aur** VPS CLI dono chahiye.

---

## Quick answers

| Question | Answer |
|----------|--------|
| Does git push + redeploy import data? | **No** — only new code and DB migrations. |
| Will live Import match local if I upload the same files? | **Mostly yes** if you use the same order, checkboxes, and run the CLI steps below. |
| Does Import reset suppliers / expenses / transactions? | **No** — Import appends or upserts. Full wipe = `reset_quickbooks_migration --confirm` only. |
| Live already has partial/wrong import? | **Backup → reset → clean re-import** (this guide). |

---

## What deploy does vs what it does not

| Deploy (`scripts/vps-deploy.sh`) | Does **not** deploy |
|----------------------------------|---------------------|
| Latest Python + React code | Local PostgreSQL rows |
| `migrate`, `collectstatic`, restart | CSV/XLS files on your PC |
| Cache table ensure | `backfill_project_links`, `reconcile_coa_bank_balances` results |

App root on VPS: `/var/www/stayline/skyline-finance`  
Run Django as user **`stayline`**: `sudo -u stayline .venv/bin/python manage.py …`

---

## UI Import vs VPS CLI

| Task | Website (Import) | VPS CLI |
|------|------------------|---------|
| Chart of Accounts | COA → Import accounts | `validate_coa_import --strict` |
| Suppliers master | Suppliers → Import master | — |
| Supplier AP / banner | GL import (preferred) or Supplier transactions | `validate_gl_supplier_ap`, `backfill_gl_documents` |
| GL (13 files) | COA → Import account history | `reset_and_reimport_gl` (pipeline) |
| Projects (162 units) | Projects → Import xlsx | `import_projects_xlsx --dir …` |
| Project Transactions (~452 for Unit 108) | **Not automatic** | `backfill_project_links --confirm` |
| COA bank balance display freeze | **Not in UI** | `reconcile_coa_bank_balances --confirm` |
| Full data wipe | **Not in UI** | `reset_quickbooks_migration --confirm --all …` |

---

## Phase A — Deploy latest code

1. Push to GitHub `main`.
2. On VPS (as `deploy` or root):

   ```bash
   bash /var/www/stayline/skyline-finance/scripts/vps-deploy.sh
   ```

   Or use CI/GitHub Actions if configured.

3. Browser: **Ctrl+Shift+R** on `https://finance.staylinebooking.com`.
4. Confirm **Suppliers → Import** shows dropdown (master vs transactions). If not, deploy did not finish.

---

## Phase B — Backup (required before reset)

Live database name is **`skyline_booking`** (not `skyline_new_system`).

```bash
sudo -u postgres pg_dump skyline_booking > ~/skyline-backup-$(date +%F-%H%M).sql
```

Or run the scripted backup:

```bash
export DB_NAME=skyline_booking
sudo bash /var/www/stayline/skyline-finance/scripts/live-qb-migration.sh backup
```

---

## Phase C — Upload QuickBooks files to VPS

Windows paths (`C:\Users\…`) do **not** work on Linux. Copy once:

```bash
# From your PC (PowerShell / scp example)
scp -r "C:\Users\sures\Downloads\Documents\DATA\*" stayline@YOUR_VPS:/home/stayline/qb-data/
```

On VPS, default data path is `/var/www/stayline/skyline-finance/DATA`:

```bash
export QB_DATA_DIR=/var/www/stayline/skyline-finance/DATA
export DB_NAME=skyline_booking
```

Required files:

| File | Purpose |
|------|---------|
| `SkyLine Tours_Account List.csv` | COA + opening balances |
| `Suppliers.xls` | Supplier master |
| `Projects1.xlsx` … `Projects4.xlsx` | Projects list |
| 13 × `SkyLine Tours_General Ledger*.csv` | Transactions (monthly set) |
| `Unpaid Bills.xls` | Validation (optional) |

**Do not** import overlapping combined GL exports for the same dates — see [Bulk import — GL file set](BULK-IMPORT.md).

---

## Validate crashed but GL completed (repair path)

If `~/gl-import.log` shows **13/13** GL files and backfill ran, **do not** re-import GL or wipe.

1. Deploy Phase A hotfixes (`git pull` + `vps-deploy.sh`).
2. Set UTF-8: `export LANG=C.UTF-8 PYTHONIOENCODING=utf-8`
3. Validate:

   ```bash
   DATA=/var/www/stayline/skyline-finance/QB-Data
   sudo -u stayline .venv/bin/python manage.py validate_gl_supplier_ap \
     --compare-db --egp-banner --unpaid-xls "$DATA/Unpaid Bills.xls" --csv-dir "$DATA"
   ```

4. If banner ≠ EGP 4,650,000:

   ```bash
   sudo bash /var/www/stayline/skyline-finance/scripts/live-qb-migration.sh repair --confirm
   ```

   Or manually:

   ```bash
   sudo -u stayline .venv/bin/python manage.py restore_open_bills_from_unpaid_xls \
     --xls "$DATA/Unpaid Bills.xls" --confirm
   sudo -u stayline .venv/bin/python manage.py dedupe_open_bills --confirm --egp-only
   ```

5. Hard refresh Suppliers page (Ctrl+Shift+R).

See also [QB source-of-truth matrix](QB-SOURCE-OF-TRUTH.md) and [gap analysis](QB-IMPORT-GAP-ANALYSIS.md).

---

## Phase D — Reset partial/wrong data

**Recommended** when live has mixed or wrong AP/GL:

```bash
export QB_DATA_DIR=/home/stayline/qb-data
sudo bash /var/www/stayline/skyline-finance/scripts/live-qb-migration.sh reset --confirm
```

Manual equivalent:

```bash
cd /var/www/stayline/skyline-finance
sudo -u stayline .venv/bin/python manage.py reset_quickbooks_migration \
  --confirm --all --include-suppliers --reset-coa-balances
```

**GL-only wipe** (keep COA opening + supplier master): omit `--include-suppliers` and `--reset-coa-balances`. See [GL-RESET-REIMPORT.md](GL-RESET-REIMPORT.md) Step D.

### What reset deletes vs keeps

| Deleted | Kept |
|---------|------|
| Register, bills, payments, expenses, JEs, transfers | `transactions_log`, reservations, users |
| Suppliers (with `--include-suppliers`) | `core_currency` (EGP locked) |
| COA balances zeroed (`--reset-coa-balances`) | COA account rows (master) |
| | Projects/customers (until you re-import or delete) |

---

## Phase E — Import order (website + CLI)

### Step 0 — Currencies (UI)

**Dashboard → Dropdown Setup → Currencies** — add every code from Account List `Currency` column except **EGP** (seeded). Map `EURO` → add **EUR**.

### Steps 1–2 — UI (you)

| Step | Page | File | ON | OFF |
|------|------|------|----|-----|
| 1 | Chart of Accounts → **Import accounts** | Account List CSV | Import balances, Update existing | — |
| 2 | Suppliers → **Import suppliers (master)** | `Suppliers.xls` | Update existing | **Import Open Balance** |

Hard refresh after each step.

### Steps 3–7 — CLI (automated script)

After UI steps 1–2:

```bash
export QB_DATA_DIR=/home/stayline/qb-data
sudo bash /var/www/stayline/skyline-finance/scripts/live-qb-migration.sh import --confirm
```

This runs:

1. `import_projects_xlsx --dir "$QB_DATA_DIR"`
2. `reset_and_reimport_gl --confirm --skip-reset --skip-coa --skip-suppliers-import` (13 GL files)
3. `backfill_gl_documents --confirm`
4. `repair_bill_due_dates --confirm`
5. `backfill_project_links --confirm` (all projects)
6. `reconcile_coa_bank_balances --confirm` (optional COA CSV)
7. `validate_gl_supplier_ap --compare-db --egp-banner` (if Unpaid Bills.xls present)

**GL import checkboxes** (when using UI instead of CLI for GL): Create linked documents **ON**, Update COA balances **OFF**, Bank/cash sections only **ON**, Update exact matches **ON**, Skip duplicates **OFF** on first migration.

**Do not** import Transaction List by Supplier **and** full GL for the same AP without a reset — pick GL + backfill (this guide).

---

## Phase F — Verify

```bash
export QB_DATA_DIR=/home/stayline/qb-data
sudo bash /var/www/stayline/skyline-finance/scripts/live-qb-migration.sh verify
```

Manual checks:

| Check | Target |
|-------|--------|
| Suppliers banner unpaid bills | ~EGP 4,650,000 (vs Unpaid Bills.xls) |
| Project Unit 108 → Transactions tab | ~**452** (Payment/Invoice events, not 918 raw GL legs) |
| `validate_gl_supplier_ap` | Exit code 0 |
| Browser | Ctrl+Shift+R |

Unit 108 count (project id may differ on live — use name or ref):

```bash
sudo -u stayline .venv/bin/python manage.py shell -c "
from core.models import CustomerProject
from core.project_services import list_project_transactions
p = CustomerProject.objects.filter(name__icontains='Unit 108').first()
print('project', p.id if p else None, p.name if p else None)
if p: print('count', list_project_transactions(p.id, limit=2000)['count'])
"
```

---

## UI-only path (CLI minimized)

Possible but **less reliable** for local parity:

1. Phases A–C (deploy, backup, reset) — reset still needs VPS CLI.
2. UI: currencies, COA, suppliers master, Projects Import.
3. UI: import 13 GL files in **chronological order** with checkboxes in Phase E table.
4. **Missing without CLI:** project transaction backfill, COA reconcile freeze, supplier AP validation/repair.

Large GL files: ensure nginx/API timeout ≥ 600s — see [Bulk import troubleshooting](BULK-IMPORT.md).

---

## Windows local reference (not for VPS)

Use PowerShell one-liners (no `^` line continuation):

```powershell
python manage.py reset_and_reimport_gl --confirm --skip-reset --skip-coa --skip-suppliers-import --skip-projects --csv-dir "C:\Users\sures\Downloads\Documents\DATA"
python manage.py backfill_project_links --csv-dir "C:\Users\sures\Downloads\Documents\DATA" --confirm
```

On VPS use `.venv/bin/python` and `/home/stayline/qb-data`, not `C:\` paths.

---

## Related docs

- [QB source-of-truth matrix](QB-SOURCE-OF-TRUTH.md)
- [QB import gap analysis](QB-IMPORT-GAP-ANALYSIS.md)
- [QB column linking](QB-COLUMN-LINKING.md)
- [Bulk import](BULK-IMPORT.md)
- [GL reset & re-import](GL-RESET-REIMPORT.md)
- [Live deployment security](LIVE-DEPLOYMENT-SECURITY.md)
- [Commands runbook](../COMMANDS_RUNBOOK.md) — entries `[224]`–`[228]`
