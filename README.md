<div align="center">

<img src="./DOCS/assets/readme-hero.svg" alt="Skyline Finance" width="98%" />

<br />

[![Private](https://img.shields.io/badge/Repository-PRIVATE-111827?style=for-the-badge&logo=github&logoColor=white)](./DOCS/GITHUB-REPOSITORY.md)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](./LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.0-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-14%2B-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-5-646CFF?style=for-the-badge&logo=vite&logoColor=white)](https://vitejs.dev/)
[![Tailwind](https://img.shields.io/badge/Tailwind-4-38B2AC?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)

### Sky-Line Tours · Skyline Finance System

**Internal** hotel finance platform — reservations, multi-currency payments, Team → Head → CEO clearance, splits, PDF reports

<sub>Django REST · PostgreSQL legacy schema · React SPA · JWT RBAC · Whitenoise single-port deploy</sub>

<br />

| [Documentation hub](DOCS/README.md) | [Setup & run](DOCS/SETUP-AND-RUN-GUIDE.md) | [Animated docs portal](DOCS/index.html) | [Collection & currency guide](DOCS/RECEPTION-COLLECTION-AND-CURRENCY.md) |
|:---:|:---:|:---:|:---:|

<br />

</div>

---

## What this system does

Skyline Finance connects **front desk payment capture** to **accounting clearance** without rewriting your legacy PostgreSQL schema. Receptionists record cash and digital payments in guest currencies; accounting teams approve and split lines; the head configures currencies and exports PDFs; an optional CEO queue reviews escalations.

```mermaid
flowchart TB
  subgraph desk [Reception]
    RD[Receptionist Dashboard]
    RP[Payments Page]
    PCS[Payment Collection Summary]
  end
  subgraph api [Django API]
    TXN[Transactions]
    STATS[collection-stats]
    CUR[config/currencies]
  end
  subgraph acc [Accounting]
    TEAM[Team Dashboard]
    HEAD[Head Dashboard]
    CEO[CEO Dashboard]
  end
  RD --> TXN
  RP --> PCS
  PCS --> STATS
  HEAD --> CUR
  TXN --> TEAM --> HEAD --> CEO
```

---

## Highlights (recent)

| Feature | Summary |
|---------|---------|
| **Payment collection (zero-conversion)** | Raw totals per currency + fixed Instapay/Visa/Other rows; progress = paid on active stays ÷ invoiced EGP |
| **Real-time summary sync** | `collection-stats` cache invalidates when desk saves or payments are edited |
| **Currency PKR helper** | Head drawer: “1 EGP = 5.3 PKR” auto-stores `0.1887` rate; edit form matches create (no code field) |
| **Team splits** | Append-only manual splits, multi-night pricing, row styling, column picker fixes |

Details → [**Reception collection & currency rates**](DOCS/RECEPTION-COLLECTION-AND-CURRENCY.md)

---

## Role dashboards

| Role | Route | Primary work |
|------|-------|----------------|
| Receptionist | `/dashboard/receptionist` | Search stays, capture payments, new reservations |
| Receptionist | `/dashboard/receptionist/payments` | Payment list + **collection summary** |
| Accounting team | `/dashboard/accounting-team` | Clearance queue, splits, CSV |
| Accounting head | `/dashboard/accounting-head` | Head clearance, **currencies**, PDF reports |
| CEO | `/dashboard/ceo` | Review queue (optional) |
| Admin | `/dashboard/admin` | Users |

---

## Quick start

<details open>
<summary><strong>First run</strong> (after <code>.env</code> is configured)</summary>

**Windows (venv):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

**Database & seed:**

```bash
python manage.py migrate
python manage.py skyline_seed_egp
python manage.py ensure_ceo_user
```

**Frontend build (production-style):**

```bash
cd frontend
npm install
npm run build
cd ..
python manage.py collectstatic --noinput
```

Full walkthrough → [**Setup and run guide**](DOCS/SETUP-AND-RUN-GUIDE.md)

</details>

<details>
<summary><strong>Daily development</strong> (hot reload)</summary>

| Terminal | Command | URL |
|----------|---------|-----|
| API | `python manage.py runserver 0.0.0.0:8000` | http://127.0.0.1:8000 |
| UI | `cd frontend && npm run dev` | http://localhost:3000 |

Vite proxies `/api` to Django (`frontend/vite.config.ts`).

</details>

<details>
<summary><strong>Single port</strong> (API + built SPA)</summary>

After `npm run build` and `collectstatic`:

- Windows: `start.bat`
- Linux/macOS: `./start.sh`

Open **http://127.0.0.1:8000/**

</details>

---

## PKR / weak currency (30-second rule)

Stored rate = **EGP per 1 foreign unit** → `EGP = amount × rate`.

| Market | Head UI | Stored rate |
|--------|---------|-------------|
| 1 EGP = 5.3 PKR | **1 EGP equals:** `5.3` | `0.1887` |
| 1 USD = 48 EGP | **Rate to EGP:** `48` | `48.0000` |

Do **not** enter `5.3` in Rate to EGP for PKR.

---

## Documentation map

<div align="center">

| Guide | Topic |
|-------|--------|
| [DOCS/README.md](DOCS/README.md) | Hub index |
| [PROJECT-DEEP-DIVE.md](DOCS/PROJECT-DEEP-DIVE.md) | Stack, flows, file links |
| [ARCHITECTURE-AND-FILE-MAP.md](DOCS/ARCHITECTURE-AND-FILE-MAP.md) | Folders & diagrams |
| [API-REFERENCE.md](DOCS/API-REFERENCE.md) | HTTP endpoints |
| [ROLES-AND-PERMISSIONS.md](DOCS/ROLES-AND-PERMISSIONS.md) | RBAC |
| [FRONTEND-UI-GUIDE.md](DOCS/FRONTEND-UI-GUIDE.md) | React UI patterns |
| [RECEPTION-COLLECTION-AND-CURRENCY.md](DOCS/RECEPTION-COLLECTION-AND-CURRENCY.md) | Collection stats + FX |
| [COMMANDS_RUNBOOK.md](DOCS/COMMANDS_RUNBOOK.md) | Command history |
| [SECURITY-GUIDE.md](DOCS/SECURITY-GUIDE.md) | Auth & hardening |
| [index.html](DOCS/index.html) | Animated browser portal |

</div>

---

## Engineering principles

- **Legacy PostgreSQL tables** stay `managed=False` — no migrations that `ALTER` legacy DDL.
- **Managed tables only:** `core_currency`, `core_detailedtransactionlog`, `core_paymentclearance`.
- **Money:** `Decimal` / `DecimalField` everywhere; never float for ledger math.
- **Docs:** new markdown lives under **`DOCS/`** only.

---

## Repository layout

```text
Finance/
├── DOCS/              Canonical documentation + index.html portal
├── core/              Models, API, services, managed migrations
├── finance_backend/   Django settings & root URLs
├── frontend/          Vite + React + TypeScript SPA
├── templates/         Production index shell
├── manage.py
├── requirements.txt
└── start.bat / start.sh
```

---

<div align="center">

**Sky-Line Tours** · Internal tooling · Private repository

[GitHub setup](DOCS/GITHUB-REPOSITORY.md) · [MIT License](LICENSE)

</div>
