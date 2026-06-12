# Monitoring runbook

## Health endpoint

- **URL:** `GET /api/health/`
- **Expected 200 payload:**

```json
{
  "success": true,
  "data": {
    "status": "healthy",
    "database": "connected",
    "cache": "ok",
    "cache_backend": "DatabaseCache",
    "version": "2.0",
    "timestamp": "2026-06-12T12:00:00+00:00"
  }
}
```

Alert when:

- HTTP status is not 200 (production returns **503** when cache or database is degraded)
- `data.database` is not `connected`
- `data.cache` is not `ok`
- `data.status` is `degraded`

## External uptime check (recommended)

Ping every **60 seconds** from an external monitor (UptimeRobot, Better Stack, or Windows Task Scheduler + curl).

Example (PowerShell):

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health/" | ConvertTo-Json
```

## Cache table (DatabaseCache)

After deploy or first install (automated in `scripts/vps-deploy.sh` and `start.sh`):

```powershell
cmd /c C:\Users\sures\run_finance_cmd.bat manage.py ensure_cache_table
cmd /c C:\Users\sures\run_finance_cmd.bat manage.py migrate
```

Set `CACHE_BACKEND=file` in `.env` only for **single-process** local dev (not recommended on multi-worker Gunicorn).

## Security signals (admin UI)

- **Admin → Security Center:** audit log, IP blocks, system status JSON
- Auto IP block: **20 failed logins / 15 min** from same IP (tunable via `IP_BLOCK_FAIL_THRESHOLD`)

## Optional reverse proxy

For production, place nginx `limit_req` in front of Django as first-line rate limiting (see `DOCS/SECURITY-GUIDE.md`).
