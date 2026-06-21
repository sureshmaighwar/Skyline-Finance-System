# Skyline Finance — Documentation Hub

![Private](https://img.shields.io/badge/repository-private-6B7280?style=flat-square&logo=github)
![Python](https://img.shields.io/badge/python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.0-092E20?style=flat-square&logo=django&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-14+-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=black)

**Internal** financial platform for Sky-Line Tours: reservations, transactions, multi-stage **payment clearance** (Team → Head → CEO), currencies, splits, PDF reporting, JWT role dashboards. **Not public software** — keep the GitHub repo **private** unless leadership approves otherwise.

**Interactive portal (CSS animations):** open [`index.html`](index.html) in your browser from this `DOCS` folder.

---

## Start here

| I want to… | Open |
|------------|------|
| **Full picture:** what each layer does,why tools were chosen, how files link | [**Complete project guide**](PROJECT-DEEP-DIVE.md) |
| Install dependencies, `.env`, dev vs production | [**Setup guide**](guides/SETUP.md) |
| Folders, Django apps, file map + diagram | [**Architecture and file map**](ARCHITECTURE-AND-FILE-MAP.md) |
| **Queryable codebase graph** (Graphify: interactive HTML, report, call-flow) | [**Graphify context graph**](graphify/README.md) |
| HTTP endpoints and response envelope | [**API reference**](API-REFERENCE.md) |
| Roles → permissions | [**Roles and permissions**](ROLES-AND-PERMISSIONS.md) |
| Commands we ran | [**Commands runbook**](COMMANDS_RUNBOOK.md) |
| **New GitHub repo:** description text & topics | [**GitHub repository (private)**](GITHUB-REPOSITORY.md) |
| Lock down auth, CSRF, CSP, audit | [**Security guide**](SECURITY-GUIDE.md) |
| **Live deploy security checklist** | [**Live deployment security**](guides/LIVE-DEPLOYMENT-SECURITY.md) |
| **Pre-deploy security testing** | [**Security testing runbook**](runbooks/SECURITY-TESTING.md) |
| Uptime / health monitoring | [**Monitoring runbook**](runbooks/MONITORING.md) |
| UI patterns (React) | [**Frontend UI guide**](FRONTEND-UI-GUIDE.md) |
| QuickBooks bulk import (COA, history, suppliers, documents) | [**Bulk import guide**](guides/BULK-IMPORT.md) |
| **Live VPS QuickBooks migration** (deploy, reset, import order) | [**Live QB migration**](guides/LIVE-QB-MIGRATION.md) |
| Customer master + financial reports QA | [**Customer & reports QA**](guides/CUSTOMER-REPORTS-QA.md) |
| QB source-of-truth / gap analysis / column linking | [**QB-SOURCE-OF-TRUTH**](guides/QB-SOURCE-OF-TRUTH.md), [**GAP-ANALYSIS**](guides/QB-IMPORT-GAP-ANALYSIS.md), [**COLUMN-LINKING**](guides/QB-COLUMN-LINKING.md) |
| Payment collection + currency rates (PKR) | [**Reception collection & currency**](RECEPTION-COLLECTION-AND-CURRENCY.md) |
| Visual animated hub | [**index.html**](index.html) |

---

## Repository layout (summary)

```text
Finance/
├── DOCS/assets/          ← README banner (readme-hero.svg), logo, architecture SVG
├── DOCS/                 ← You are here (canonical human docs + LICENSE pointer)
├── LICENSE               ← MIT (root; see file)
├── finance_backend/      Django project (settings, root URLs)
├── core/                 Models, API, auth, services, migrations (managed tables only)
├── frontend/             Vite + React SPA
├── templates/            index.html for production SPA shell
├── manage.py
├── requirements.txt
├── start.bat / start.sh
└── .env.example
```

---

## Legal

- Source licensing: see root [**LICENSE**](../LICENSE) (MIT).
- This project may remain **private** on GitHub; the LICENSE defines terms for code use within your organization’s policies.

---

## Contributing to docs

- Add or edit markdown **only under `DOCS/`** (see `.cursor/rules/documentation-only-in-docs.mdc`).
- Update this hub table when you add major guides.

---

*Documentation is maintained in English to match code, APIs, and tooling output.*
