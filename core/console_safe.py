"""Console-safe text for management commands on limited encodings (e.g. latin-1 VPS terminals)."""

from __future__ import annotations

import sys

_ASCII_DASH_REPLACEMENTS = (
    ("\u2014", "-"),  # em dash
    ("\u2013", "-"),  # en dash
)


def console_safe(text: str, encoding: str | None = None) -> str:
    """Return text that can be encoded for stdout without raising UnicodeEncodeError."""
    if not text:
        return ""
    for src, dst in _ASCII_DASH_REPLACEMENTS:
        text = text.replace(src, dst)
    enc = encoding or getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        text.encode(enc)
        return text
    except UnicodeEncodeError:
        return text.encode(enc, errors="backslashreplace").decode(enc)


def safe_write(stdout, text: str = "", style=None) -> None:
    """Write console-safe text to a Django management stdout wrapper."""
    safe = console_safe(text)
    if style is not None:
        stdout.write(style(safe))
    else:
        stdout.write(safe)


def patch_django_management_output() -> None:
    """Ensure all management command stdout/stderr survives latin-1 VPS terminals."""
    from django.core.management.base import OutputWrapper

    if getattr(OutputWrapper, "_console_safe_patched", False):
        return

    original_write = OutputWrapper.write

    def patched_write(self, msg: str = "", ending: str | None = None) -> None:
        if msg:
            msg = console_safe(str(msg))
        original_write(self, msg, ending)

    OutputWrapper.write = patched_write  # type: ignore[method-assign]
    OutputWrapper._console_safe_patched = True  # type: ignore[attr-defined]
