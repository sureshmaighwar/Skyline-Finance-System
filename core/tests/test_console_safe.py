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
