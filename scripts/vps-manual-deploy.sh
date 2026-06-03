#!/usr/bin/env bash
# Manual VPS deploy for finance.staylinebooking.com (no SSH deploy key required).
# Run on server as root; git/npm/collectstatic run as stayline user.
set -euo pipefail

APP_DIR="${APP_DIR:-/var/www/stayline/skyline-finance}"
LIVE_PW="${LIVE_PW:-}"

log() { echo "[vps-deploy] $*"; }

if [ ! -d "$APP_DIR" ]; then
  echo "Missing app dir: $APP_DIR" >&2
  exit 1
fi

cd "$APP_DIR"

log "Pull latest main (stayline user)..."
sudo -u stayline git pull origin main

log "Frontend build..."
cd frontend
sudo -u stayline npm ci
sudo -u stayline npm run build
cd ..

log "Collect static..."
sudo -u stayline .venv/bin/python manage.py collectstatic --noinput

log "Restart Gunicorn..."
sudo systemctl restart skyline-finance-gunicorn
sleep 2

log "Health check..."
curl -sf https://finance.staylinebooking.com/api/health/
echo

if [ -n "$LIVE_PW" ]; then
  log "Updating finance staff passwords..."
  sudo -u stayline .venv/bin/python manage.py ensure_finance_staff --password "$LIVE_PW"
else
  log "Skip staff passwords (set LIVE_PW env to run ensure_finance_staff)."
fi

log "Done."
