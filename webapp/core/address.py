import re

from django import forms
from django.core.exceptions import ValidationError


RESERVED_NAMES = frozenset({"admin", "support", "billing", "templates", "address"})


class ProfileAddressForm(forms.Form):
    name = forms.CharField(label="Profile address name", min_length=5, max_length=100, strip=False)

    def clean_name(self):
        name = self.cleaned_data["name"].lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*[a-z0-9]", name):
            raise ValidationError(
                "Use only letters, numbers and hyphens, with no hyphen at either end."
            )
        if name in RESERVED_NAMES:
            raise ValidationError("This name is reserved for the platform.")
        return name
