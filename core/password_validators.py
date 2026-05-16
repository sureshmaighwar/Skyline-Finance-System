"""Strong password validators aligned with security policy."""

from __future__ import annotations

import re
from typing import Any

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _


class ComplexityValidator:
    """Minimum length 10 and at least one upper, lower, digit, special character."""

    def __init__(self, min_length: int = 10) -> None:
        self.min_length = min_length

    def validate(self, password: str, user: Any | None = None) -> None:
        if len(password) < self.min_length:
            raise ValidationError(
                _("Password must contain at least %(len)s characters."),
                code="password_too_short",
                params={"len": self.min_length},
            )
        if not re.search(r"[A-Z]", password):
            raise ValidationError(_("Password must include at least one uppercase letter."), code="password_no_upper")
        if not re.search(r"[a-z]", password):
            raise ValidationError(_("Password must include at least one lowercase letter."), code="password_no_lower")
        if not re.search(r"\d", password):
            raise ValidationError(_("Password must include at least one number."), code="password_no_digit")
        if not re.search(r"[^\w\s]", password):
            raise ValidationError(
                _("Password must include at least one special character."),
                code="password_no_special",
            )

    def get_help_text(self) -> str:
        return _(
            "Your password must be at least 10 characters and include uppercase, lowercase, "
            "a number, and a special character."
        )
