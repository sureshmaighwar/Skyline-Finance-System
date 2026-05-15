# GitHub repository (private)

Use this file when configuring a **new private** GitHub repository for this project.

---

## Recommended repository description

Copy one line into **Repository → Settings → General → Description** (max ~350 characters on GitHub; shorten if needed):

**Short (fits GitHub UI comfortably):**

> Private Django + DRF + PostgreSQL finance API with React (Vite) dashboards for hotel reservations, payment clearance (Team → Head → CEO), currencies, splits, PDF reports, JWT RBAC. Single-process deploy, Whitenoise SPA — Sky-Line Tours internal.

**Longer (About / internal wiki):**

> Internal Sky-Line Tours **Skyline Finance System**: role-based financial operations for reservations and transactions. Backend: **Django 5**, **Django REST Framework**, **PostgreSQL** (legacy schema preserved; managed migrations only for `core_currency`, `core_detailedtransactionlog`, `core_paymentclearance`). Frontend: **React 18** + **Vite**, **Tailwind**, **Axios** + JWT. Features: receptionist payments, accounting team clearance & splits, head approval & currency/PDF config, optional CEO review queue, admin users. No Docker/Celery/Redis in this variant — `start.bat` / `start.sh` for production-style run. Documentation in `/DOCS`. **Private repository** — not for public distribution.

---

## Suggested topics (GitHub)

Add under repository topics (internal tags):

`django` `drf` `postgresql` `react` `vite` `typescript` `jwt` `hotel` `fintech` `internal` `sky-line-tours`

*(Do not add `public` or misleading OSS tags if the repo stays private.)*

---

## Visibility

- Keep the repository **Private** unless legal/comms explicitly approves public release.
- **LICENSE** in the repo root is MIT for clarity of reuse *within your org*; private visibility still restricts who can see the code on GitHub.

---

## README pointer

Clone instructions and full docs: root [`README.md`](../README.md) → [`DOCS/README.md`](README.md).
