from typing import TypedDict
from urllib.parse import quote, urlsplit

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email as validate_django_email

from identity.email_verification import normalize_email


def _validate_web_url(value: str) -> None:
    try:
        parsed = urlsplit(value)
        parsed.port  # Access validates the port's syntax and range.
    except ValueError:
        raise ValidationError("Enter a valid HTTP or HTTPS address.") from None
    if (
        parsed.scheme not in ("http", "https")
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValidationError("Enter an HTTP or HTTPS address without account credentials.")


class ContactEmailField(forms.CharField):
    def to_python(self, value):
        value = super().to_python(value)
        if value:
            try:
                validate_django_email(value)
            except ValidationError:
                normalized, _ = normalize_email(value)
                return normalized
        return value


class ContactActionsForm(forms.Form):
    phone = forms.RegexField(
        regex=r"^\+?(?=[0-9 ()-]*[0-9])[0-9 ()-]+$",
        max_length=40,
        required=False,
        label="Phone number",
        error_messages={"invalid": "Use digits, spaces, parentheses, hyphens and an optional leading +."},
    )
    email = ContactEmailField(
        max_length=254, required=False, label="Contact email",
        widget=forms.TextInput(attrs={"autocomplete": "email", "inputmode": "email"}),
    )
    website = forms.URLField(
        max_length=2048, required=False, label="Website",
        assume_scheme="https", validators=[_validate_web_url],
        widget=forms.TextInput(attrs={"inputmode": "url"}),
    )
    social = forms.URLField(
        max_length=2048, required=False, label="Social profile",
        assume_scheme="https", validators=[_validate_web_url],
        widget=forms.TextInput(attrs={"inputmode": "url"}),
    )


class ContactAction(TypedDict):
    label: str
    href: str
    external: bool


def validate_contact_actions(data: object) -> dict[str, str]:
    fields = ContactActionsForm.base_fields
    if (
        not isinstance(data, dict)
        or any(not isinstance(key, str) or key not in fields for key in data)
        or any(not isinstance(value, str) for value in data.values())
    ):
        raise ValidationError("Stored contact actions are invalid.")
    form = ContactActionsForm(data)
    if not form.is_valid():
        raise ValidationError(form.errors)
    return {key: value for key, value in form.cleaned_data.items() if value}


def contact_action_links(data: object) -> list[ContactAction]:
    actions = validate_contact_actions(data)
    links: list[ContactAction] = []
    if actions.get("phone"):
        phone = "".join(char for char in actions["phone"] if char in "+0123456789")
        links.append({"label": "Call", "href": f"tel:{phone}", "external": False})
    if actions.get("email"):
        links.append(
            {"label": "Email", "href": f"mailto:{quote(actions['email'], safe='@')}", "external": False}
        )
    for key, label in (("website", "Website"), ("social", "Social profile")):
        if actions.get(key):
            links.append({"label": label, "href": actions[key], "external": True})
    return links
