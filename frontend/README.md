# Skyline Finance — Frontend (Vite + React)

![React](https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-5-646CFF?style=flat-square&logo=vite&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?style=flat-square&logo=typescript&logoColor=white)

Role-based SPA for **Skyline Finance**: receptionist payments, accounting team & head dashboards, CEO review, admin users.

---

## Commands

| Command | Purpose |
|---------|---------|
| `npm install` | Install dependencies |
| `npm run dev` | Vite dev server (proxies `/api` → Django `:8000`) |
| `npm run build` | Production bundle → `build/` (copied/collected as Django static) |

---

## Layout (short)

| Path | Role |
|------|------|
| `src/App.tsx` | Routes & role redirects |
| `src/pages/` | Dashboards per role (`Receptionist`, `Team`, `Head`, `CEO`, `Admin`, …) |
| `src/components/` | Shared UI (layout, payment clearance, forms) |
| `src/api.ts` | Axios + JWT |
| `vite.config.ts` | `base: '/static/'` for integrated Django deploy |

---

## Full documentation

All detailed architecture, API, setup, and **GitHub repo description** for the monorepo live in the parent project:

**[../DOCS/README.md](../DOCS/README.md)**

Private repository — see **[../DOCS/GITHUB-REPOSITORY.md](../DOCS/GITHUB-REPOSITORY.md)**.
