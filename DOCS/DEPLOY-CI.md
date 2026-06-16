# GitHub Actions auto-deploy (finance.staylinebooking.com)

Push to `main` triggers CI, then SSH deploy to the VPS as the **`deploy`** user (same pattern as Stayline main site).

## Repository secrets (Settings → Secrets → Actions)

| Secret | Example value |
|--------|----------------|
| `VPS_HOST` | `63.250.35.10` (preferred for GitHub Actions) or `server1.staylinebooking.com` |
| `VPS_USER` | `deploy` |
| `VPS_SSH_KEY` | Private key whose public half is in `/home/deploy/.ssh/authorized_keys` |
| `VPS_PORT` | `22` |
| `PROD_APP_DIR` | `/var/www/stayline/skyline-finance` |
| `PROD_HEALTH_URL` | `https://finance.staylinebooking.com/api/health/` |

Do **not** store `DJANGO_SECRET_KEY`, DB passwords, or `LIVE_PW` in GitHub Secrets.

## One-time VPS setup

1. **Actions SSH key** — public key in `/home/deploy/.ssh/authorized_keys`
2. **Git deploy key** — stayline user: `/home/stayline/.ssh/finance_repo_deploy` + GitHub Deploy key (read-only)
3. **Git remote** — `git@github.com:sureshbarach2001/Skyline-Finance-System.git` (SSH, not HTTPS)
4. **sudoers** for `deploy` — restart gunicorn + run git/npm/python as `stayline`
5. **Gunicorn** — `skyline-finance-gunicorn` on `127.0.0.1:8003` (see [`deploy/skyline-finance-gunicorn.service.example`](../deploy/skyline-finance-gunicorn.service.example))

### sudoers example

File: `/etc/sudoers.d/skyline-finance-deploy`

```
deploy ALL=(stayline) NOPASSWD: /usr/bin/git, /usr/bin/npm, /usr/bin/node
deploy ALL=(ALL) NOPASSWD: /bin/systemctl restart skyline-finance-gunicorn, /bin/systemctl status skyline-finance-gunicorn
deploy ALL=(stayline) NOPASSWD: /var/www/stayline/skyline-finance/.venv/bin/pip, /var/www/stayline/skyline-finance/.venv/bin/python
```

Adjust paths if your server differs. Run `sudo visudo -c` after edits.

## What runs on deploy

[`scripts/vps-deploy.sh`](../scripts/vps-deploy.sh):

1. `git fetch origin main` + `git reset --hard origin/main` (as stayline)
2. `pip install -r requirements.txt`
3. `migrate --noinput`
4. `npm ci && npm run build` (frontend — updates `templates/index.html` via `sync-spa-template.mjs`)
5. `collectstatic --noinput`
6. **Verify** CSS/JS from `templates/index.html` exist in `frontend/build/css|js/` and `staticfiles/`
7. `systemctl restart skyline-finance-gunicorn`
8. Health check curl

**Note:** `frontend/build/` and `staticfiles/` are **not** in git. Every deploy rebuilds assets on the VPS.

## Manual deploy (fallback)

On VPS as **root**:

```bash
bash /var/www/stayline/skyline-finance/scripts/vps-manual-deploy.sh
```

Optional staff password reset:

```bash
LIVE_PW='your-password' bash scripts/vps-manual-deploy.sh
```

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `unable to authenticate, attempted methods [none publickey]` | Public key in `/home/deploy/.ssh/authorized_keys`; `VPS_SSH_KEY` must be the **matching private key** (full `BEGIN`/`END` block). Regenerate on VPS if needed — see below. |
| SSH permission denied (other) | `VPS_USER` must be `deploy`; try `VPS_HOST` = `63.250.35.10` |
| `git pull` fails | Deploy key on stayline + SSH remote URL |
| `sudo: a password is required` | Fix sudoers for `deploy` |
| `scripts/vps-deploy.sh: No such file` | VPS par code purana hai — `sudo -u stayline git pull origin main` (HTTPS PAT ya SSH deploy key chahiye). Workflow ab pehli dafa auto pull try karta hai. |
| Health check fails | `sudo systemctl status skyline-finance-gunicorn` |
| UI broken, overlapping buttons, or unstyled pages | DevTools → Network: `/static/css/index.css` and `/static/js/index-*.js` must be **200**. If JS is **404**, redeploy failed at build/collectstatic — re-run workflow or `vps-manual-deploy.sh`. Hard refresh (Ctrl+Shift+R) or incognito. |
| `Missing static asset` in deploy log | `npm run build` did not produce expected files; check VPS Node/npm versions and build errors |
| Rollback | On VPS: `sudo -u stayline git reset --hard <good-sha>` then re-run deploy script |
| GL import **504 Gateway Timeout** on preview/commit | Nginx default `proxy_read_timeout` is 60s. Raise to **600s** for both `/api/imports/preview/` and `/api/imports/commit/`, and set Gunicorn `--timeout 600` (see [`deploy/nginx-finance.conf.example`](../deploy/nginx-finance.conf.example) and [`deploy/skyline-finance-gunicorn.service.example`](../deploy/skyline-finance-gunicorn.service.example)). After editing systemd/nginx on VPS: `sudo systemctl daemon-reload && sudo systemctl restart skyline-finance-gunicorn && sudo nginx -t && sudo systemctl reload nginx`. |

## Large import timeouts (GL / account history)

Production must allow **up to 10 minutes** for `POST /api/imports/preview/` and `POST /api/imports/commit/` when importing 1500+ GL rows:

1. **Gunicorn** — `/etc/systemd/system/skyline-finance-gunicorn.service` → `--timeout 600`
2. **Nginx** — dedicated `location /api/imports/preview/` and `location /api/imports/commit/` with `proxy_read_timeout 600s;` (template in `deploy/nginx-finance.conf.example`)
3. **App** — commit skips redundant preview re-parse when options unchanged; bulk dedup reduces per-row DB queries

After one-time VPS nginx/systemd edits, routine deploys (`git pull` + `scripts/vps-deploy.sh`) pick up app fixes automatically.

### Regenerate Actions SSH key (VPS as root)

```bash
ssh-keygen -t ed25519 -C "github-actions-finance-deploy" -f /tmp/github-actions-finance -N ""
sudo mkdir -p /home/deploy/.ssh
sudo bash -c 'cat /tmp/github-actions-finance.pub >> /home/deploy/.ssh/authorized_keys'
sudo chown -R deploy:deploy /home/deploy/.ssh
sudo chmod 700 /home/deploy/.ssh
sudo chmod 600 /home/deploy/.ssh/authorized_keys
sudo cat /tmp/github-actions-finance   # paste into GitHub secret VPS_SSH_KEY
rm -f /tmp/github-actions-finance /tmp/github-actions-finance.pub
```

Then update **Settings → Secrets → Actions → VPS_SSH_KEY** and re-run the workflow.

### Verify setup on VPS

```bash
sudo bash /var/www/stayline/skyline-finance/scripts/verify-vps-deploy-setup.sh
```

## Workflows

- [`.github/workflows/deploy-production.yml`](../.github/workflows/deploy-production.yml) — push to `main` + manual dispatch
- [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) — pull requests only




Clear all data use this commands:
    cd /var/www/stayline/skyline-finance
    source .venv/bin/activate
    export PYTHONIOENCODING=utf-8
    export LANG=C.UTF-8

    python manage.py reset_quickbooks_migration \
        --confirm --all --include-invoices --include-suppliers --reset-coa-balances