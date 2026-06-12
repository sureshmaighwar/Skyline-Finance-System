@echo off
setlocal
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py ensure_cache_table
python manage.py skyline_seed_egp
cd frontend
call npm install
call npm run build
cd ..
python manage.py collectstatic --noinput
python manage.py runserver 0.0.0.0:8000
