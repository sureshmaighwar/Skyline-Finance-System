#!/usr/bin/env bash
# Run on VPS as root to verify GitHub Actions deploy prerequisites.
# Usage: sudo bash scripts/verify-vps-deploy-setup.sh
set -euo pipefail

APP_DIR="${APP_DIR:-/var/www/stayline/skyline-finance}"
FAIL=0

ok() { echo "[ok] $*"; }
warn() { echo "[warn] $*"; }
fail() { echo "[fail] $*"; FAIL=1; }

echo "=== Skyline Finance deploy setup check ==="

if id deploy &>/dev/null; then
  ok "deploy user exists (uid=$(id -u deploy))"
else
  fail "deploy user missing"
fi

AUTH_KEYS="/home/deploy/.ssh/authorized_keys"
if [ -s "$AUTH_KEYS" ]; then
  ok "deploy authorized_keys exists ($(wc -l < "$AUTH_KEYS") line(s))"
  if grep -q "github-actions-finance-deploy" "$AUTH_KEYS" 2>/dev/null; then
    ok "github-actions-finance-deploy public key found"
  else
    warn "no github-actions-finance-deploy comment in authorized_keys (key may still work)"
  fi
else
  fail "deploy authorized_keys missing or empty: $AUTH_KEYS"
fi

if [ -d "$APP_DIR" ]; then
  ok "app dir exists: $APP_DIR"
else
  fail "app dir missing: $APP_DIR"
fi

if [ -f "$APP_DIR/scripts/vps-deploy.sh" ]; then
  ok "vps-deploy.sh present"
else
  fail "vps-deploy.sh missing — run: sudo -u stayline git -C $APP_DIR pull origin main"
fi

if [ -f /etc/sudoers.d/skyline-finance-deploy ]; then
  ok "sudoers file present"
else
  warn "missing /etc/sudoers.d/skyline-finance-deploy (deploy may fail on sudo)"
fi

if sudo -u deploy ssh -o BatchMode=yes -o StrictHostKeyChecking=no deploy@127.0.0.1 "whoami" 2>/dev/null | grep -qx deploy; then
  ok "deploy can SSH to self with authorized_keys"
else
  warn "deploy self-SSH test failed (optional; GitHub may still connect)"
fi

REMOTE="$(sudo -u stayline git -C "$APP_DIR" remote get-url origin 2>/dev/null || true)"
if [[ "$REMOTE" == git@github.com:* ]]; then
  ok "git remote uses SSH: $REMOTE"
else
  warn "git remote should be SSH, got: ${REMOTE:-none}"
fi

echo "=== done ==="
exit "$FAIL"
