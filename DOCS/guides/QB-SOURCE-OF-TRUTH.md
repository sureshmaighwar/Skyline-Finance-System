# QuickBooks source-of-truth matrix

Authoritative sources for migration parity checks. See [LIVE-QB-MIGRATION.md](LIVE-QB-MIGRATION.md) for operator steps.

| Display / metric | Authoritative source | Never use for this |
|------------------|----------------------|-------------------|
| Supplier banner (unpaid EGP) | Sum of live `Bill.balance_due > 0` in DB | Suppliers.xls Open Balance, `reported_open_balance` |
| Supplier list row balance | `reported_open_balance` after `sync_reference_balances` | Open bills sum (banner) |
| COA QuickBooks / reference balance | `starting_balance` from Account List.csv | Register activity, GL import |
| COA live / bank balance | Register (`affects_balance=True` after reconcile) | Account List Total balance post-GL |
| Project master | Projects1–4.xlsx | GL |
| Project transactions tab | Lines/registers with `project_id` / `qb_extra` + business-event dedupe | All register rows mentioning unit text |
| Transactional history | 13 GL CSVs in `QB-Data/General Ledger/` | Transaction List, Transaction Detail, Jun19 zip GL |
| 11107 supplemental | `11107 Units Rental Revenues - rawdata.csv` after GL, skip duplicates | Before GL or without skip |
| EGP AP ground truth check | Unpaid Bills.xls (5 bills, EGP 4,650,000) | GL simulator alone when mismatch |

## Unit 108 counts (do not conflate)

| Count | Typical value | Use |
|-------|---------------|-----|
| Raw GL legs mentioning Unit 108 | ~918 | Diagnostic only |
| Deduped business events (payment/invoice) | ~452 | QuickBooks-like target |
| App `list_project_transactions` | 400–470 after backfill | User-facing Transactions tab |
