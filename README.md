<div align="center">

<img src="./DOCS/assets/readme-hero.svg" alt="Skyline Finance" width="98%" />

<br />

[![Private](https://img.shields.io/badge/Repo-PRIVATE-111827?style=for-the-badge&logo=github&logoColor=white)](./DOCS/GITHUB-REPOSITORY.md)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](./LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.0-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-14%2B-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-5-646CFF?style=for-the-badge&logo=vite&logoColor=white)](https://vitejs.dev/)

### Sky-Line Tours · Skyline Finance System

**Internal** hotel finance operations · **Django REST** · **PostgreSQL** · **React (Vite)** · **JWT RBAC**

<sub>Team → Head → CEO clearance · Currencies · Splits · PDF reports · Single-command deploy</sub>

<br />

| [Documentation hub](DOCS/README.md) | [Setup & run](DOCS/SETUP-AND-RUN-GUIDE.md) | [Full project guide](DOCS/PROJECT-DEEP-DIVE.md) | [Animated docs portal](DOCS/index.html) |
|:---:|:---:|:---:|:---:|

<br />

</div>

> **Visibility:** This codebase is intended for a **private** GitHub organization/repository. Do not publish customer or production credentials. See [DOCS/GITHUB-REPOSITORY.md](DOCS/GITHUB-REPOSITORY.md) for a ready-made repo description and topics.

---

<details open>
<summary><strong>Quick start</strong> (after <code>.env</code> is configured)</summary>

**Windows (venv recommended):** upgrade pip via the interpreter:

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Full sequence (migrate, seed EGP, optional CEO user, build frontend, collectstatic) → [**Setup and run guide**](DOCS/SETUP-AND-RUN-GUIDE.md).

```bash
python manage.py migrate
python manage.py skyline_seed_egp
python manage.py ensure_ceo_user
cd frontend && npm install && npm run build && cd ..
python manage.py collectstatic --noinput
```

**One port (API + built SPA):** `start.bat` (Windows) or `./start.sh` (Linux/macOS).

**Dev (hot reload UI):** Terminal A → `python manage.py runserver 0.0.0.0:8000` · Terminal B → `cd frontend && npm run dev` → [http://localhost:3000](http://localhost:3000)

</details>

---

<div align="center">

| Architecture | API | Roles | Commands | License |
|:---:|:---:|:---:|:---:|:---:|
| [File map](DOCS/ARCHITECTURE-AND-FILE-MAP.md) | [Reference](DOCS/API-REFERENCE.md) | [Matrix](DOCS/ROLES-AND-PERMISSIONS.md) | [Runbook](DOCS/COMMANDS_RUNBOOK.md) | [MIT](LICENSE) |

</div>

---

### Principles

- **No migrations** altering legacy PostgreSQL tables — managed DDL only for `core_currency`, `core_detailedtransactionlog`, `core_paymentclearance`.
- **Money:** `Decimal` / `DecimalField`, never raw float for money.
- **Docs:** new markdown **only in `DOCS/`** (see `.cursor/rules/documentation-only-in-docs.mdc`).

---

<div align="center">

**Sky-Line Tours** · Internal tooling · © 2026

</div>
