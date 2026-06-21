"""Tests for console-safe stdout helpers (VPS latin-1 terminals)."""

from __future__ import annotations

from django.test import SimpleTestCase

from core.console_safe import console_safe


class ConsoleSafeTests(SimpleTestCase):
    def test_em_dash_normalized_for_latin1(self) -> None:
        text = "List-only mode — reference columns skipped."
        safe = console_safe(text, encoding="latin-1")
        safe.encode("latin-1")
        self.assertIn("-", safe)
        self.assertNotIn("\u2014", safe)

    def test_en_dash_normalized_for_latin1(self) -> None:
        safe = console_safe("Dry run – preview", encoding="latin-1")
        safe.encode("latin-1")
        self.assertEqual(safe, "Dry run - preview")

    def test_arabic_backslashreplace_on_latin1(self) -> None:
        safe = console_safe("محجوز", encoding="latin-1")
        safe.encode("latin-1")

    def test_patch_django_output_wrapper(self) -> None:
        from io import StringIO

        from django.core.management.base import OutputWrapper

        from core.console_safe import patch_django_management_output

        class Latin1StringIO(StringIO):
            encoding = "latin-1"

        patch_django_management_output()
        buf = Latin1StringIO()
        wrapper = OutputWrapper(buf)
        wrapper.write("Masters — projects: 162/162")
        output = buf.getvalue()
        self.assertIn("-", output)
        self.assertNotIn("\u2014", output)
