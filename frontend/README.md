# Skyline Finance — Frontend (Vite + React)

<div align="center">

![React](https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-5-646CFF?style=flat-square&logo=vite&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Tailwind](https://img.shields.io/badge/Tailwind-4-38B2AC?style=flat-square&logo=tailwindcss&logoColor=white)

Role-based SPA for **Skyline Finance** — reception, accounting team/head, CEO, admin.

</div>

---

## Commands

| Command | Purpose |
|---------|---------|
| `npm install` | Install dependencies |
| `npm run dev` | Vite dev server (proxies `/api` → Django `:8000`) |
| `npm run build` | Production bundle → `build/` (Django `collectstatic`) |

---

## Key modules (recent)

| Path | Purpose |
|------|---------|
| `src/components/PaymentCollectionTable.tsx` | Reception payment collection summary |
| `src/lib/paymentCollectionAggregate.ts` | Raw currency/method aggregation |
| `src/lib/currencyRate.ts` | EGP ↔ foreign unit math for Head drawer |
| `src/pages/HeadDashboard.tsx` | Currencies, clearance, PDF |
| `src/pages/ReceptionistPaymentsPage.tsx` | Payments list + collection card |

---

## Layout

| Path | Role |
|------|------|
| `src/App.tsx` | Routes & role redirects |
| `src/pages/` | Dashboards per role |
| `src/components/` | Shared UI (layout, clearance, forms) |
| `src/api.ts` | Axios + JWT |
| `vite.config.ts` | `base: '/static/'` for integrated Django deploy |

---

## Documentation

Monorepo docs live in **[../DOCS/README.md](../DOCS/README.md)**.

| Topic | Guide |
|-------|--------|
| Setup | [SETUP-AND-RUN-GUIDE.md](../DOCS/SETUP-AND-RUN-GUIDE.md) |
| Collection + PKR rates | [RECEPTION-COLLECTION-AND-CURRENCY.md](../DOCS/RECEPTION-COLLECTION-AND-CURRENCY.md) |
| UI patterns | [FRONTEND-UI-GUIDE.md](../DOCS/FRONTEND-UI-GUIDE.md) |

Private repository — [GITHUB-REPOSITORY.md](../DOCS/GITHUB-REPOSITORY.md).
