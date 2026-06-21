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
