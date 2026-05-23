<p align="center">
  <img
    src="https://github.com/sureshbarach2001/Skyline-Finance-System/blob/e740a8455c120ec831130e93eeb1125285573f2a/DOCS/assets/readme-hero.svg"
    alt="Skyline Finance System banner"
    width="100%"
  />
</p>

<p align="center">
  <img
    src="https://github.com/sureshbarach2001/Skyline-Finance-System/blob/e740a8455c120ec831130e93eeb1125285573f2a/DOCS/assets/skyline-logo.svg"
    alt="Skyline Finance logo"
    width="96"
  />
</p>

<p align="center">
  <a href="./DOCS/GITHUB-REPOSITORY.md"><img src="https://img.shields.io/badge/Repository-PRIVATE-111827?style=for-the-badge&logo=github&logoColor=white" alt="Private repository"/></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge" alt="MIT License"/></a>
  <br/>
  <img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python"/>
  <img src="https://img.shields.io/badge/Django-5.0-092E20?style=for-the-badge&logo=django&logoColor=white" alt="Django"/>
  <img src="https://img.shields.io/badge/PostgreSQL-14+-4169E1?style=for-the-badge&logo=postgresql&logoColor=white" alt="PostgreSQL"/>
  <br/>
  <img src="https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black" alt="React"/>
  <img src="https://img.shields.io/badge/Vite-5-646CFF?style=for-the-badge&logo=vite&logoColor=white" alt="Vite"/>
  <img src="https://img.shields.io/badge/Tailwind-4-38B2AC?style=for-the-badge&logo=tailwindcss&logoColor=white" alt="Tailwind"/>
</p>

<p align="center">
  <img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=22&duration=3800&pause=900&color=38BDF8&center=true&vCenter=true&repeat=true&width=900&lines=Sky-Line+Tours+%C2%B7+Finance+System;Multi-currency+front-desk+payments;Team+%E2%86%92+Head+%E2%86%92+CEO+clearance;Zero-conversion+collection+summary" alt="Animated tagline" />
</p>

<p align="center">
  <strong>Internal hotel finance platform</strong> — reservations, payments, clearance, splits, PDF reports<br/>
  <sub>Django REST · Legacy PostgreSQL · React SPA · JWT RBAC · Whitenoise deploy</sub>
</p>

<p align="center">
  <a href="./DOCS/README.md"><b>Documentation</b></a>
  &nbsp;&bull;&nbsp;
  <a href="./DOCS/SETUP-AND-RUN-GUIDE.md"><b>Setup</b></a>
  &nbsp;&bull;&nbsp;
  <a href="./DOCS/index.html"><b>Animated docs portal</b></a>
  &nbsp;&bull;&nbsp;
  <a href="./DOCS/RECEPTION-COLLECTION-AND-CURRENCY.md"><b>Collection &amp; PKR</b></a>
</p>

<p align="center">
  <img src="https://capsule-render.vercel.app/api?type=waving&color=0:111827,50:1e3a5a,100:312e81&height=120&section=header&text=Skyline%20Finance&fontSize=42&fontColor=e2e8f0&animation=fadeIn" alt="Decorative header wave" width="100%"/>
</p>

---

## Overview

Skyline Finance connects **reception payment capture** to **accounting clearance** without altering legacy PostgreSQL tables. Receptionists record cash and digital payments in guest currencies; accounting teams approve and split lines; the head configures exchange rates and exports PDFs; an optional CEO queue reviews escalations.

<p align="center">
  <img
    src="https://github.com/sureshbarach2001/Skyline-Finance-System/blob/e740a8455c120ec831130e93eeb1125285573f2a/DOCS/assets/architecture-flow.svg"
    alt="Architecture flow diagram"
    width="92%"
  />
</p>

> **Note:** Open [`DOCS/index.html`](DOCS/index.html) in a browser for the full **animated** documentation portal.

---

## Feature highlights

<table>
  <tr>
    <td align="center" width="25%">
      <h3>💳 Reception</h3>
      <p>Desk capture, payments list, <strong>zero-conversion</strong> collection summary with live cache refresh</p>
    </td>
    <td align="center" width="25%">
      <h3>✅ Clearance</h3>
      <p>Team → Head → CEO workflow, splits, row styling, bulk actions</p>
    </td>
    <td align="center" width="25%">
      <h3>💱 Currencies</h3>
      <p>Head drawer with <strong>1 EGP = X PKR</strong> helper; correct <code>conversion_rate_to_egp</code></p>
    </td>
    <td align="center" width="25%">
      <h3>📄 Reports</h3>
      <p>Configurable PDF columns, payment totals, audit-friendly exports</p>
    </td>
  </tr>
</table>

| Capability | Detail |
|------------|--------|
| **Payment collection** | Raw `currency_buckets` / `method_buckets`; progress = paid on active stays ÷ invoiced EGP |
| **Real-time sync** | `collection-stats` invalidates on desk save and payment edit/delete |
| **PKR-style rates** | Enter market quote in “1 EGP equals”; system stores EGP-per-unit multiplier |
| **Team splits** | Append-only manual splits, multi-night pricing, column picker fixes |

Full guide → [**Reception collection & currency rates**](DOCS/RECEPTION-COLLECTION-AND-CURRENCY.md)

---

## Role dashboards

| Role | Route | Primary work |
|------|-------|----------------|
| **Receptionist** | `/dashboard/receptionist` | Search stays, capture payments, new reservations |
| **Receptionist** | `/dashboard/receptionist/payments` | Payment list + collection summary |
| **Accounting team** | `/dashboard/accounting-team` | Clearance queue, splits, CSV |
| **Accounting head** | `/dashboard/accounting-head` | Head clearance, currencies, PDF |
| **CEO** | `/dashboard/ceo` | Review queue (optional) |
| **Admin** | `/dashboard/admin` | User management |

---

## Quick start

<details open>
<summary><b>First run</b> (after <code>.env</code> is configured)</summary>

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

→ [**Full setup guide**](DOCS/SETUP-AND-RUN-GUIDE.md)

</details>

<details>
<summary><b>Daily development</b> (hot reload)</summary>

| Terminal | Command | URL |
|----------|---------|-----|
| API | `python manage.py runserver 0.0.0.0:8000` | http://127.0.0.1:8000 |
| UI | `cd frontend && npm run dev` | http://localhost:3000 |

Vite proxies `/api` to Django.

</details>

<details>
<summary><b>Single port</b> (API + built SPA)</summary>

After `npm run build` and `collectstatic`:

- **Windows:** `start.bat`
- **Linux / macOS:** `./start.sh`

Open **http://127.0.0.1:8000/**

</details>

---

## PKR / weak currency (30-second rule)

Stored rate = **EGP per 1 foreign unit** → `EGP = amount × rate`.

| Market quote | Head UI | Stored rate |
|--------------|---------|-------------|
| 1 EGP = 5.3 PKR | **1 EGP equals:** `5.3` | `0.1887` |
| 1 USD = 48 EGP | **Rate to EGP:** `48` | `48.0000` |

Do **not** enter `5.3` in **Rate to EGP** for PKR.

---

## Documentation

<p align="center">
  <a href="./DOCS/PROJECT-DEEP-DIVE.md"><img src="https://img.shields.io/badge/Deep_Dive-0f172a?style=for-the-badge&logo=bookstack&logoColor=38bdf8" alt="Deep dive"/></a>
  <a href="./DOCS/API-REFERENCE.md"><img src="https://img.shields.io/badge/API_Reference-0f172a?style=for-the-badge&logo=swagger&logoColor=86efac" alt="API"/></a>
  <a href="./DOCS/ARCHITECTURE-AND-FILE-MAP.md"><img src="https://img.shields.io/badge/Architecture-0f172a?style=for-the-badge&logo=sitemap&logoColor=a78bfa" alt="Architecture"/></a>
  <a href="./DOCS/SECURITY-GUIDE.md"><img src="https://img.shields.io/badge/Security-0f172a?style=for-the-badge&logo=shield&logoColor=fca5a5" alt="Security"/></a>
</p>

| Guide | Topic |
|-------|--------|
| [DOCS/README.md](DOCS/README.md) | Documentation hub |
| [PROJECT-DEEP-DIVE.md](DOCS/PROJECT-DEEP-DIVE.md) | Stack, flows, file links |
| [ARCHITECTURE-AND-FILE-MAP.md](DOCS/ARCHITECTURE-AND-FILE-MAP.md) | Folders and diagrams |
| [API-REFERENCE.md](DOCS/API-REFERENCE.md) | HTTP endpoints |
| [FRONTEND-UI-GUIDE.md](DOCS/FRONTEND-UI-GUIDE.md) | React UI patterns |
| [index.html](DOCS/index.html) | **Animated** local docs portal |

---

## Engineering principles

```
┌─────────────────────────────────────────────────────────────┐
│  Legacy PostgreSQL  →  managed=False  →  no ALTER migrations │
│  Managed tables     →  currency · splits · clearance only    │
│  Money              →  Decimal everywhere (never float)      │
│  Docs               →  DOCS/ folder only                   │
└─────────────────────────────────────────────────────────────┘
```

---

## Repository layout

```text
Finance/
├── DOCS/assets/       README banner, logo, architecture SVG
├── DOCS/              Guides + animated index.html portal
├── core/              Models, API, services
├── finance_backend/   Django settings
├── frontend/          Vite + React SPA
├── templates/         Production SPA shell
├── manage.py
└── start.bat / start.sh
```

---

<p align="center">
  <img src="https://capsule-render.vercel.app/api?type=waving&color=0:312e81,50:1e3a5a,100:111827&height=100&section=footer&reversal=true&fontSize=24&fontColor=94a3b8&text=Sky-Line+Tours&animation=fadeIn" alt="Footer wave" width="100%"/>
</p>

<p align="center">
  <b>Sky-Line Tours</b> · Internal tooling · Private repository<br/>
  <a href="./DOCS/GITHUB-REPOSITORY.md">GitHub setup</a> · <a href="./LICENSE">MIT License</a>
</p>
