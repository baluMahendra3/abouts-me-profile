from dataclasses import dataclass

from django.core.exceptions import ValidationError

from core.address import ProfileAddressForm
from core.drafts import validate_draft_content
from core.models import Draft


FIELD_LABELS = {
    "profile_type": "Profile category",
    "title": "Name or title",
    "role_or_category": "Role or business category",
    "description": "Description",
    "custom_text": "Custom text",
    "template_slug": "Template",
    "appearance_preset": "Appearance",
    "search_title": "Search title",
    "search_description": "Search description",
}


@dataclass(frozen=True)
class ReviewIssue:
    message: str
    field_id: str | None


@dataclass(frozen=True)
class DraftReview:
    revision: int
    content_errors: tuple[ReviewIssue, ...]
    address_present: bool
    address_errors: tuple[str, ...]
    target_profile: bool


def _validation_messages(error: ValidationError) -> list[ReviewIssue]:
    if not hasattr(error, "error_dict"):
        return [ReviewIssue(message=message, field_id=None) for message in error.messages]
    messages = []
    for field, errors in error.message_dict.items():
        label = "Draft" if field == "__all__" else FIELD_LABELS.get(
            field, field.replace("_", " ").capitalize()
        )
        field_id = f"id_{field}" if field in FIELD_LABELS else None
        messages.extend(
            ReviewIssue(message=f"{label}: {message}", field_id=field_id) for message in errors
        )
    return messages


def inspect_saved_draft(draft: Draft) -> DraftReview:
    """Inspect saved content only; this is not a publication authorization."""
    content_errors = []
    try:
        validate_draft_content(draft)
    except ValidationError as error:
        content_errors = _validation_messages(error)
    if draft.template_slug is None and not any(
        "Choose a template." in issue.message for issue in content_errors
    ):
        content_errors.append(
            ReviewIssue(message="Template: Choose a template.", field_id="id_template_slug")
        )

    address_present = bool(draft.desired_address)
    address_errors = ()
    if address_present:
        form = ProfileAddressForm({"name": draft.desired_address})
        if not form.is_valid():
            address_errors = tuple(form.errors.get("name", []))
    return DraftReview(
        revision=draft.revision,
        content_errors=tuple(content_errors),
        address_present=address_present,
        address_errors=address_errors,
        target_profile=draft.target_profile_id is not None,
    )
