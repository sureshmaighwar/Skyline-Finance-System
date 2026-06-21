# Skyline Finance — Graphify context graph

**Generated:** 2026-06-20 · **Graphify:** 0.8.44 · **Commit:** `43f6ee24`

[Graphify](https://github.com/safishamsi/graphify) turns this repository into a **queryable knowledge graph** — symbols, imports, call edges, doc sections, and inferred relationships — so you can explore architecture without grepping every file.

## Artifacts (open locally)

| File | Purpose |
|------|---------|
| [`graphify-out/graph.html`](graphify-out/graph.html) | Interactive browser graph — search, filter, click nodes (~4.5k nodes) |
| [`graphify-out/GRAPH_REPORT.md`](graphify-out/GRAPH_REPORT.md) | Highlights: god nodes, surprising connections, communities, suggested questions |
| [`graphify-out/graph.json`](graphify-out/graph.json) | Full machine-readable graph for CLI / MCP queries |
| [`skyline-finance-callflow.html`](skyline-finance-callflow.html) | Mermaid call-flow architecture (16 sections, zoom/pan) |

## Stats (this build)

- **4,474** nodes · **17,965** edges · **175** communities
- **400** source files indexed (~279k words)
- **66%** EXTRACTED · **34%** INFERRED (AST + structural inference; no LLM cost)
- Top hubs: `Currency`, `BankAccount`, `Supplier`, `User`, `Bill`, `IsAccountingTeamOrAbove`, `BankRegisterEntry`, `ExportThrottle`, `CustomerProject`

## Regenerate (Windows)

Use a drive letter to avoid the apostrophe in `Project's`:

```bat
subst X: "E:\Project's\Sky-Line-Tours\Finance-System\Finance"
X:
cd /d X:\

REM AST-only rebuild (code + markdown structure; free, offline)
graphify update . --force

REM Copy commit-worthy outputs into DOCS
mkdir DOCS\graphify\graphify-out 2>nul
copy /Y graphify-out\graph.json DOCS\graphify\graphify-out\
copy /Y graphify-out\graph.html DOCS\graphify\graphify-out\
copy /Y graphify-out\GRAPH_REPORT.md DOCS\graphify\graphify-out\
copy /Y graphify-out\manifest.json DOCS\graphify\graphify-out\

REM Mermaid architecture page
graphify export callflow-html --output DOCS\graphify\skyline-finance-callflow.html
```

### Optional: richer doc semantics (LLM)

Markdown **structure** is indexed offline. For deeper semantic edges in long guides, set an API key and run:

```bat
set GEMINI_API_KEY=...
graphify extract . --force --mode deep
```

Then re-copy artifacts into `DOCS/graphify/` as above.

### Optional: live PostgreSQL schema

If `.env` has a dev DSN:

```bat
graphify extract . --postgres "postgresql://USER:PASS@localhost/DBNAME" --force
```

Adds table/FK nodes alongside Django migrations (managed tables only).

## Query the graph

From repo root (after `subst X:`):

```bat
graphify query "how does JWT login work?"
graphify query "financial report PDF export" --graph DOCS\graphify\graphify-out\graph.json
graphify path "LoginView" "FinancialReportRunView"
graphify explain "IsAccountingTeamOrAbove"
```

## Coverage (included)

| Area | Paths |
|------|--------|
| Django backend | `core/` — models, views, urls, serializers, permissions, auth, services, throttles, management commands |
| Financial reports | `core/financial_reports/` |
| QB / bulk import | `core/import_services/` |
| Frontend | `frontend/src/` — pages, components, lib, api hooks |
| Project config | `finance_backend/`, `templates/`, `requirements.txt`, CI/deploy scripts |
| Docs | `DOCS/` — all markdown guides, API reference, runbooks |
| Migrations | `core/migrations/` (managed tables only) |
| Tests | `core/tests/`, `frontend/src/**/*.test.ts(x)` |

## Excluded (`.graphifyignore`)

- `data/project_gl_cache/` — import snapshot JSON (noise)
- `QB-Data/`, SQL backups, binary fonts, one-off local scripts

`.gitignore` patterns (e.g. `node_modules/`, `.venv/`) are merged automatically.

## Gaps / manual steps

1. **Community labels** — generic `Community N` names (no LLM API key during build). Run `graphify label . --backend=gemini` to rename hubs if desired.
2. **Semantic doc extraction** — prose “why” nodes from long guides need `graphify extract` with an LLM backend.
3. **Existing DB tables** — reflected `managed=False` models appear in Python AST; live Postgres `--postgres` adds server-side FK graph if you run it.
4. **Root `graphify-out/`** — working directory during rebuild; canonical copies live here under `DOCS/graphify/`.

## Install Graphify (once per machine)

```bat
pipx install graphifyy
REM or: uv tool install graphifyy
graphify --version
```

Optional Cursor integration: `graphify cursor install --project` (writes `.cursor/rules/graphify.mdc`).
