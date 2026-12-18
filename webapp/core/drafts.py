from collections.abc import Mapping
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db.models import F
from django.utils import timezone

from core.models import Account, Draft
from core.profile_content import EconomyProfileContentForm


class DraftWriteConflict(Exception):
    pass


CONTENT_FIELDS = frozenset(
    {"profile_type", "title", "role_or_category", "description", "custom_text"}
)


def _validated_content(
    content: Mapping[str, str], *, require_all_fields: bool = False
) -> dict[str, str]:
    if not isinstance(content, Mapping) or any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in content.items()
    ):
        raise ValidationError("Draft content must contain text fields.")
    if set(content) - CONTENT_FIELDS:
        raise ValidationError("Draft content contains unsupported fields.")
    if require_all_fields and set(content) != CONTENT_FIELDS:
        raise ValidationError("A save must include every draft content field.")
    form = EconomyProfileContentForm(content)
    if not form.is_valid():
        raise ValidationError(form.errors)
    return dict(form.cleaned_data)


def create_draft(*, owner: Account, content: Mapping[str, str]) -> Draft:
    return Draft.objects.create(owner=owner, content=_validated_content(content))


def save_draft(
    *, owner: Account, draft_id: UUID, expected_revision: int, content: Mapping[str, str]
) -> int:
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Expected revision must be a non-negative integer.")
    cleaned = _validated_content(content, require_all_fields=True)
    updated = Draft.objects.filter(
        pk=draft_id, owner_id=owner.pk, revision=expected_revision
    ).update(content=cleaned, revision=F("revision") + 1, updated_at=timezone.now())
    if updated != 1:
        raise DraftWriteConflict("Draft is unavailable or has changed; reload before saving.")
    return expected_revision + 1
