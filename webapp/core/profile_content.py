from django import forms
from django.core.exceptions import ValidationError

from core.catalog import ECONOMY_SECTION_SLUGS, MAX_ECONOMY_SECTIONS


MAX_SEARCH_TITLE_LENGTH = 60
MAX_SEARCH_DESCRIPTION_LENGTH = 200


def validate_economy_sections(sections: object) -> list[str]:
    if not isinstance(sections, list):
        raise ValidationError("Sections must be a list of section names.")
    if len(sections) > MAX_ECONOMY_SECTIONS:
        raise ValidationError(f"Choose no more than {MAX_ECONOMY_SECTIONS} sections.")
    if any(not isinstance(slug, str) for slug in sections):
        raise ValidationError("Sections must be a list of section names.")
    if len(set(sections)) != len(sections) or any(
        slug not in ECONOMY_SECTION_SLUGS for slug in sections
    ):
        raise ValidationError("Choose distinct, supported sections.")
    return list(sections)


def validate_search_metadata(
    title: str | None, description: str | None
) -> tuple[str | None, str | None]:
    if title is not None and not isinstance(title, str):
        raise ValidationError({"search_title": "Search title must be text."})
    if title is not None and len(title) > MAX_SEARCH_TITLE_LENGTH:
        raise ValidationError(
            {"search_title": f"Search title must be at most {MAX_SEARCH_TITLE_LENGTH} characters."}
        )
    if description is not None and not isinstance(description, str):
        raise ValidationError({"search_description": "Search description must be text."})
    if description is not None and len(description) > MAX_SEARCH_DESCRIPTION_LENGTH:
        message = f"Search description must be at most {MAX_SEARCH_DESCRIPTION_LENGTH} characters."
        raise ValidationError({"search_description": message})
    return title, description


def resolve_search_metadata(
    profile_title: str, profile_description: str,
    title_override: str | None, description_override: str | None,
) -> tuple[str, str]:
    title_override, description_override = validate_search_metadata(
        title_override, description_override
    )
    return (
        profile_title[:MAX_SEARCH_TITLE_LENGTH] if title_override is None else title_override,
        profile_description[:MAX_SEARCH_DESCRIPTION_LENGTH]
        if description_override is None else description_override,
    )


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
