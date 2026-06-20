# Customer master + Reports — manual QA checklist

Run after deploy (`python manage.py migrate core`, `npm install`, `npm run build`, `collectstatic`).

## Customer master

- [ ] Dropdown Setup → Customers tab shows paginated list with search, sort, and status filter
- [ ] Create customer with full QB-style fields; opening balance saves as reference only (no JE)
- [ ] Edit `display_name`; list and project dropdown reflect the change after save
- [ ] New Project → customer field is searchable (`CustomerSearchSelect`)
- [ ] Project save succeeds with active customer; fails cleanly with inactive/invalid customer ID
- [ ] Delete customer linked to a project soft-deactivates instead of hard delete

## Reports (expanded catalog)

- [ ] Reports landing shows **featured cards** plus **category accordions** (Business overview, For my accountant, Sales, Expenses, Payables, Projects, Management)
- [ ] **Coming soon** reports appear in catalog but are not clickable
- [ ] Search filters reports by title/description across all categories

## Report viewer (all available reports)

- [ ] **Report period** preset updates From/To display immediately (even when inputs are read-only)
- [ ] Custom dates refetch; resolved dates in preview match filter bar after load
- [ ] If catalog fails (Django down or session expired), viewer shows **Retry** or sign-in message — not infinite "Loading report configuration…"
- [ ] Balance Sheet: hierarchical sections with **expand/collapse** chevrons on section and group rows
- [ ] Profit and Loss: shows Income/Expense sections; zero-activity note when no income/expense account movement
- [ ] General Ledger / Transaction List: rows appear when register or journal activity exists in range
- [ ] Trial Balance: debits and credits tie out (totals in response)
- [ ] Open Invoices, Unpaid Bills, AR/AP aging, Journal, Sales/Expenses summaries load without error

## Customize drawer

- [ ] **All** report columns listed in one scrollable panel with checkboxes (not a partial “Add columns” list)
- [ ] Visible columns can be reordered via drag handle; at least one column required
- [ ] Number format options apply to preview and export after Apply
- [ ] Cancel / Escape / outside click discard draft changes

## Exports

- [ ] Filenames start with company slug: `skyline_tours-{report_id}-{period}.{csv|xlsx|pdf}`
- [ ] Date-range exports use `{from}_to_{to}` in filename (e.g. `2026-04-01_to_2026-06-20`)
- [ ] File body includes company name and report title header rows
- [ ] **Balance Sheet / P&L PDF** matches preview: 3-line header, bold section/total rows, right-aligned money
- [ ] **Arabic / mixed-script account names** render in PDF without black squares (Noto fonts)
- [ ] Collapsed sections in preview are excluded from export (same visible rows)
- [ ] Export uses `/api/financial-reports/run/` with `format` in body (avoids ad-blocker blocking `/export/` and `/download/`)
- [ ] Export totals match on-screen report for the same filters/columns
- [ ] **Excel export**: money columns are numeric (sortable), header row styled, sheet title set
- [ ] **CSV export**: opens in Excel with UTF-8 Arabic text (BOM present)

## Regression

- [ ] Suppliers, bills, GL import, and AP banner tools unchanged
- [ ] Hard refresh finance UI after deploy (Ctrl+Shift+R)

## Automated tests (dev)

```bat
subst X: "E:\Project's\Sky-Line-Tours\Finance-System\Finance"
cd /d X:
.\.venv\Scripts\python.exe manage.py test core.tests.test_financial_reports --keepdb
cd frontend && npm test
```

SimpleTestCase report tests run without DB. Full Django TestCase suite uses `--keepdb` when legacy `users` table exists.

## Troubleshooting stuck reports

- Ensure Django API is running on `:8000` (`python manage.py runserver` or `start.bat`) while Vite dev server proxies `/api` from `:3000`.
- Hard refresh after deploy; sign in again if the viewer shows a session/auth error with **Retry**.
- Stuck on "Loading report list…" usually means catalog fetch pending; stuck with a red error means check network tab for `/api/financial-reports/catalog/`.

## Troubleshooting export blocked

- `net::ERR_BLOCKED_BY_CLIENT` is usually an **ad blocker**, not CORS. Export posts to `/api/financial-reports/run/` (same URL as preview) so filter lists for `/export/` and `/download/` do not apply.
- In dev, keep `VITE_API_BASE` empty so downloads go through the Vite proxy on `:3000` (same origin).
- If export still fails, disable uBlock/AdGuard for `localhost` or allow the site.
