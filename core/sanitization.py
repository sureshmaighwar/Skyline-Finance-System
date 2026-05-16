"""Input sanitization for notes and free-text fields (XSS reduction)."""

from __future__ import annotations

import re


_TAG_PATTERN = re.compile(r"<[^>]+>")


def strip_html_tags(value: str | None, *, max_length: int = 8000) -> str:
    """Remove HTML/XML angle-bracket tags from user-supplied text."""
    if value is None:
        return ""
    s = str(value).strip()
    if len(s) > max_length:
        s = s[:max_length]
    return _TAG_PATTERN.sub("", s)
