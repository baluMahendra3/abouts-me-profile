import re

from django import forms
from django.core.exceptions import ValidationError


RESERVED_NAMES = frozenset({"account", "admin", "support", "billing", "templates", "address"})


class ProfileAddressForm(forms.Form):
    name = forms.CharField(label="Profile address name", min_length=5, max_length=100, strip=False)

    def clean_name(self):
        value = self.cleaned_data["name"]
        if not value.isascii() or not re.fullmatch(
            r"[a-z0-9][a-z0-9-]*[a-z0-9]", value.lower()
        ):
            raise ValidationError(
                "Use only letters, numbers and hyphens, with no hyphen at either end. "
                "Letters must be A-Z."
            )
        name = value.lower()
        if name in RESERVED_NAMES:
            raise ValidationError("This name is reserved for the platform.")
        return name


def normalize_draft_address(name: str | None) -> str | None:
    """Preserve incomplete draft input without treating it as an available address."""
    if name is None or name == "":
        return None
    if not isinstance(name, str) or len(name) > 100:
        raise ValidationError({"desired_address": "Enter no more than 100 characters."})
    return name.lower() if name.isascii() else name
