#!/usr/bin/env bash
# Cross-platform wrapper — logic lives in sync-spa-template.mjs (Windows + Linux).
set -eu

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec node "$ROOT_DIR/scripts/sync-spa-template.mjs"
