from django import forms
from django.core.exceptions import ValidationError


class EconomyProfileContentForm(forms.Form):
    profile_type = forms.ChoiceField(
        choices=(
            ("professional", "Professional"),
            ("business", "Business"),
            ("general", "General"),
        )
    )
    title = forms.CharField(max_length=100, strip=False, required=False)
    role_or_category = forms.CharField(max_length=100, strip=False, required=False)
    description = forms.CharField(max_length=500, strip=False, required=False)
    custom_text = forms.CharField(max_length=2000, strip=False, required=False)

    def __init__(self, *args, require_complete=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.require_complete = require_complete

    def clean(self):
        cleaned_data = super().clean()
        if not self.require_complete:
            return cleaned_data

        required = ["title", "description"]
        if cleaned_data.get("profile_type") in ("professional", "business"):
            required.append("role_or_category")
        for field in required:
            value = cleaned_data.get(field)
            if field not in self.errors and (not value or not value.strip()):
                self.add_error(field, ValidationError("This field is required."))
        return cleaned_data
