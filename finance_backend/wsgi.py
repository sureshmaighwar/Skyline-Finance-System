"""WSGI config for finance_backend project."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")

application = get_wsgi_application()
