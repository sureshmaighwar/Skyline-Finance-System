"""ASGI config for finance_backend project."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")

application = get_asgi_application()
