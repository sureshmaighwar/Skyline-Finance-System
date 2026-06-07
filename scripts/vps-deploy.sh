#!/usr/bin/env bash
# Production deploy for finance.staylinebooking.com.
# Intended to run as the `deploy` user (GitHub Actions SSH); app commands run as `stayline`.
set -euo pipefail

APP_DIR="${APP_DIR:-/var/www/stayline/skyline-finance}"
HEALTH_URL="${HEALTH_URL:-https://finance.staylinebooking.com/api/health/}"

log() { echo "[vps-deploy] $*"; }

if [ ! -d "$APP_DIR" ]; then
  echo "Missing app dir: $APP_DIR" >&2
  exit 1
fi

cd "$APP_DIR"

log "Sync latest main (stayline user)..."
sudo -u stayline git fetch origin main
sudo -u stayline git reset --hard origin/main

log "Install Python deps..."
sudo -u stayline .venv/bin/pip install -r requirements.txt -q

log "Apply migrations..."
sudo -u stayline .venv/bin/python manage.py migrate --noinput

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

log "Health check: $HEALTH_URL"
curl -sf "$HEALTH_URL"
echo

log "Done."
