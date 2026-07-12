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

log "Ensure cache table (throttles, lockout, IP block counters)..."
sudo -u stayline .venv/bin/python manage.py ensure_cache_table

log "Frontend build..."
cd frontend
sudo -u stayline npm ci
sudo -u stayline npm run build
cd ..

log "Collect static..."
sudo -u stayline .venv/bin/python manage.py collectstatic --noinput

log "Verify static assets..."
TEMPLATE_HTML="$APP_DIR/templates/index.html"
CSS_FILE=$(grep -oE '/static/css/[^"]+\.css' "$TEMPLATE_HTML" | head -1 | sed 's|.*/||')
JS_FILE=$(grep -oE '/static/js/[^"]+\.js' "$TEMPLATE_HTML" | head -1 | sed 's|.*/||')
if [ -z "$CSS_FILE" ] || [ -z "$JS_FILE" ]; then
  echo "Could not parse CSS/JS paths from templates/index.html" >&2
  exit 1
fi
log "Template references css=$CSS_FILE js=$JS_FILE"
for check_path in \
  "$APP_DIR/frontend/build/css/$CSS_FILE" \
  "$APP_DIR/frontend/build/js/$JS_FILE" \
  "$APP_DIR/staticfiles/css/$CSS_FILE" \
  "$APP_DIR/staticfiles/js/$JS_FILE"; do
  if [ ! -f "$check_path" ]; then
    echo "Missing static asset: $check_path" >&2
    exit 1
  fi
done

LAZY_CHUNK=$(find "$APP_DIR/frontend/build/js" -maxdepth 1 -name 'InvoicesPage-*.js' 2>/dev/null | head -1)
if [ -z "$LAZY_CHUNK" ] || [ ! -f "$LAZY_CHUNK" ]; then
  echo "Missing lazy chunk InvoicesPage-*.js in frontend/build/js/" >&2
  exit 1
fi
if grep -q '/static/static/' "$APP_DIR/frontend/build/js/$JS_FILE" 2>/dev/null; then
  echo "ERROR: Entry bundle references /static/static/ — fix vite output paths before deploy." >&2
  exit 1
fi
log "Static assets verified in build/ and staticfiles/ (lazy chunk: $(basename "$LAZY_CHUNK"))"

log "Restart Gunicorn..."
sudo systemctl restart skyline-finance-gunicorn
sleep 2

SITE_ORIGIN="${HEALTH_URL%%/api/health/*}"
if [ "$SITE_ORIGIN" != "$HEALTH_URL" ]; then
  log "Verify public static URLs..."
  curl -sfI "$SITE_ORIGIN/static/css/$CSS_FILE" >/dev/null
  curl -sfI "$SITE_ORIGIN/static/js/$JS_FILE" >/dev/null
fi

log "Health check: $HEALTH_URL"
HEALTH_BODY="$(curl -sf "$HEALTH_URL")"
echo "$HEALTH_BODY"
if echo "$HEALTH_BODY" | grep -q '"cache":"error"'; then
  echo "ERROR: /api/health/ reports cache=error. Run ensure_cache_table and verify CACHE_BACKEND." >&2
  exit 1
fi
if echo "$HEALTH_BODY" | grep -q '"status":"degraded"'; then
  echo "ERROR: /api/health/ is degraded (database or cache)." >&2
  exit 1
fi

log "Done."
