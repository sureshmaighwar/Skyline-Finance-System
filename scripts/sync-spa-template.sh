#!/usr/bin/env bash
# Write Django SPA shell with collectstatic-compatible asset URLs.
# Vite build/index.html uses /static/static/... — Django serves /static/js/ and /static/css/.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="$ROOT_DIR/templates/index.html"
BUILD_CSS="$ROOT_DIR/frontend/build/static/css"

css_file="index.css"
if [ -d "$BUILD_CSS" ]; then
  first_css="$(find "$BUILD_CSS" -maxdepth 1 -name '*.css' -type f | head -1)"
  if [ -n "$first_css" ]; then
    css_file="$(basename "$first_css")"
  fi
fi

cat > "$TEMPLATE" <<EOF
<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Skyline Finance</title>
    <link rel="stylesheet" href="/static/css/${css_file}" />
    <script type="module" src="/static/js/main.js"></script>
  </head>
  <body>
    <div id="root"></div>
  </body>
</html>
EOF

echo "[sync-spa-template] Wrote $TEMPLATE (css=${css_file})"
