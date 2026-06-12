"""Ensure DatabaseCache table exists and cache read/write works."""

from __future__ import annotations

from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create django_cache table (DatabaseCache) and verify cache read/write."

    def handle(self, *args, **options) -> None:
        backend = settings.CACHES["default"]["BACKEND"]
        if backend.endswith("DatabaseCache"):
            call_command("createcachetable", verbosity=max(int(options.get("verbosity", 1)) - 1, 0))

        cache.set("skyline_cache_self_test", "ok", 30)
        if cache.get("skyline_cache_self_test") != "ok":
            self.stderr.write(
                self.style.ERROR(
                    "Cache self-test failed. For production, use CACHE_BACKEND=database and run "
                    "manage.py createcachetable (or ensure_cache_table)."
                )
            )
            raise SystemExit(1)

        backend_name = backend.rsplit(".", 1)[-1]
        self.stdout.write(self.style.SUCCESS(f"Cache OK ({backend_name})."))
