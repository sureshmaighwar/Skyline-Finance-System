#!/usr/bin/env bash
# One-shot: deps, migrations, EGP seed, frontend build, collectstatic, runserver.
set -euo pipefail
cd "$(dirname "$0")"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py ensure_cache_table
python manage.py skyline_seed_egp
pushd frontend >/dev/null
npm install
npm run build
popd >/dev/null
python manage.py collectstatic --noinput
python manage.py runserver 0.0.0.0:8000
