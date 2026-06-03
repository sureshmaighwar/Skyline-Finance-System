#!/usr/bin/env bash
# Manual VPS deploy wrapper (root or deploy user).
# CI uses scripts/vps-deploy.sh directly via GitHub Actions SSH.
set -euo pipefail

APP_DIR="${APP_DIR:-/var/www/stayline/skyline-finance}"
LIVE_PW="${LIVE_PW:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export APP_DIR
export HEALTH_URL="${HEALTH_URL:-https://finance.staylinebooking.com/api/health/}"

if [ "$(id -un)" = "deploy" ]; then
  bash "$SCRIPT_DIR/vps-deploy.sh"
elif [ "$(id -un)" = "root" ]; then
  sudo -u deploy bash "$SCRIPT_DIR/vps-deploy.sh"
else
  echo "Run as root or deploy user (current: $(id -un))." >&2
  exit 1
fi

if [ -n "$LIVE_PW" ]; then
  echo "[vps-deploy] Updating finance staff passwords..."
  sudo -u stayline .venv/bin/python "$APP_DIR/manage.py" ensure_finance_staff --password "$LIVE_PW"
fi
