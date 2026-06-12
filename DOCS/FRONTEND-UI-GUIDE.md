# Frontend UI Guide

## Overview

The finance frontend is a React 18 + TypeScript application built with Vite and served in two modes:

- Development: Vite on `localhost:3000` with `/api` proxied to Django on `127.0.0.1:8000`
- Production-like local flow: `npm run build` -> Django `collectstatic` -> Django serves assets from `/static/`

The UI is organized around role-based dashboards:

- `admin` -> `AdminOverviewPage`, `AdminSecurityPage`, `AdminDashboard`
- `receptionist` -> `ReceptionistDashboard`
- `accounting_team` -> `TeamDashboard`
- `accounting_head` -> `HeadDashboard`
- Reception payments -> `ReceptionistPaymentsPage` + `PaymentCollectionTable`

## Design System

Shared UI primitives live in `frontend/src/components/ui.tsx`.

Main building blocks:

- `Button`
- `Card`
- `SectionHeader`
- `Badge`
- `Field`
- `Input`
- `Select`
- `Textarea`
- `StatCard`
- `DataTable`
- `EmptyState`
- `SkeletonRows`
- `Modal`
- `Drawer`

Shared dashboard chrome lives in `frontend/src/components/dashboard-layout.tsx`.

## Styling

Styling is powered by Tailwind CSS through `frontend/src/styles.css` and the Tailwind Vite plugin configured in `frontend/vite.config.ts`.

Current visual direction:

- Primary actions: indigo
- Secondary panels: slate
- Success state: emerald
- Reception capture highlights: amber
- Destructive state: rose

Theme adjustments should be done in:

- `frontend/src/styles.css` for global theme/base behavior
- component class names inside `frontend/src/components/ui.tsx`

## API and State

API requests use `frontend/src/api.ts`.

Key behaviors:

- Auto-resolves same-origin `/api` when possible to avoid `localhost` vs `127.0.0.1` CORS mismatches
- Adds JWT bearer token from local storage
- Redirects to `/login` on `401`

Envelope parsing utilities live in `frontend/src/envelope.ts`.

GET-heavy screens use React Query for:

- caching
- refetch control
- loading states

### Payment collection summary

| File | Notes |
|------|-------|
| `components/PaymentCollectionTable.tsx` | Vertical currency + method rows, Framer Motion, progress card |
| `lib/paymentCollectionAggregate.ts` | Parses `collection-stats`, EGP-first ordering, raw formatting |
| Query key | `["collection-stats", deskDate, rangeType, …]` |
| Invalidation | `ReceptionistDashboard` save; `ReceptionistPaymentsPage` edit/delete |

### Currency configuration (Head)

| File | Notes |
|------|-------|
| `pages/HeadDashboard.tsx` | Currencies tab; drawer without code field on edit |
| `lib/currencyRate.ts` | `unitsPerEgp`, `rateFromUnitsPerEgp`, payment preview math |

See [Reception collection & currency](RECEPTION-COLLECTION-AND-CURRENCY.md).

## Admin User Management Notes

The admin UI currently supports:

- listing users
- filtering/searching
- creating employees
- editing employees
- deactivating employees
- resetting passwords

Important limitation:

- The backend currently exposes `user_type_id`, but not a dedicated `user_types` lookup endpoint for readable labels.
- Because of that, the admin drawer currently uses a `User type ID` field instead of a fully labeled dropdown.

If a future backend endpoint for user types is added, swap that field to a dynamic select without changing the rest of the drawer flow.

## Deployment Notes

Recommended local production-like flow:

```bash
cd frontend
npm run build
cd ..
python manage.py collectstatic --noinput
python manage.py runserver 0.0.0.0:8000
```

For development:

```bash
cd frontend
npm run dev
```

Keep `frontend/.env` with `VITE_API_BASE=` empty when:

- the SPA is served by Django
- Vite proxy is used in local development

Only set `VITE_API_BASE` when the API truly lives on a separate origin.
