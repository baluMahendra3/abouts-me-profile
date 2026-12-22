from collections.abc import Mapping
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db.models import F
from django.utils import timezone

from core.address import normalize_draft_address
from core.catalog import (
    ECONOMY_APPEARANCE_PRESETS,
    ECONOMY_SECTION_SLUGS,
    ECONOMY_SECTIONS,
    ECONOMY_TEXT_SECTION_SLUGS,
    MAX_SECTION_TEXT_LENGTH,
    MAX_SECTION_TITLE_LENGTH,
    find_template,
)
from core.contact_actions import validate_contact_actions
from core.models import Account, Draft
from core.profile_content import (
    EconomyProfileContentForm,
    resolve_search_metadata,
    validate_economy_sections,
    validate_search_metadata,
)


class DraftWriteConflict(Exception):
    pass


CONTENT_FIELDS = frozenset(
    {"profile_type", "title", "role_or_category", "description", "custom_text"}
)
ECONOMY_APPEARANCE_SLUGS = frozenset(slug for slug, _ in ECONOMY_APPEARANCE_PRESETS)


def _validated_content(
    content: Mapping[str, str], *, require_all_fields: bool = False,
    require_complete: bool = False,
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
    form = EconomyProfileContentForm(content, require_complete=require_complete)
    if not form.is_valid():
        raise ValidationError(form.errors)
    return dict(form.cleaned_data)


def _validate_template(template_slug: str, profile_type: str) -> None:
    template = find_template(template_slug)
    if template is None:
        raise ValidationError("Choose a valid template.")
    if template["category"].lower() != profile_type:
        raise ValidationError("The template must match the draft's profile type.")


def _draft_at_revision(*, owner: Account, draft_id: UUID, expected_revision: int) -> Draft:
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Expected revision must be a non-negative integer.")
    draft = Draft.objects.only(
        "content", "template_slug", "section_order", "section_titles", "section_texts",
        "contact_actions",
        "search_title", "search_description", "appearance_preset",
    ).filter(
        pk=draft_id, owner_id=owner.pk, revision=expected_revision
    ).first()
    if draft is None:
        raise DraftWriteConflict("Draft is unavailable or has changed; reload before saving.")
    return draft


def _write_draft(
    *, owner: Account, draft_id: UUID, expected_revision: int,
    **changes: dict[str, str] | str | list[str] | None,
) -> int:
    updated = Draft.objects.filter(
        pk=draft_id, owner_id=owner.pk, revision=expected_revision
    ).update(revision=F("revision") + 1, updated_at=timezone.now(), **changes)
    if updated != 1:
        raise DraftWriteConflict("Draft is unavailable or has changed; reload before saving.")
    return expected_revision + 1


def _prepare_new_draft(
    content: Mapping[str, str], template_slug: str | None
) -> dict[str, str]:
    cleaned = _validated_content(content)
    if template_slug is not None:
        _validate_template(template_slug, cleaned["profile_type"])
    return cleaned


def create_draft(
    *, owner: Account, content: Mapping[str, str], template_slug: str | None = None
) -> Draft:
    cleaned = _prepare_new_draft(content, template_slug)
    return Draft.objects.create(owner=owner, content=cleaned, template_slug=template_slug)


def open_or_create_draft(
    *, owner: Account, content: Mapping[str, str], template_slug: str | None = None
) -> tuple[Draft, bool]:
    # Callable defaults are validated only if a new draft is needed.
    return Draft.objects.get_or_create(
        owner=owner,
        defaults={
            "content": lambda: _prepare_new_draft(content, template_slug),
            "template_slug": template_slug,
        },
    )


def save_draft(
    *, owner: Account, draft_id: UUID, expected_revision: int, content: Mapping[str, str]
) -> int:
    cleaned = _validated_content(content, require_all_fields=True)
    existing = _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    if existing.template_slug is not None:
        _validate_template(existing.template_slug, cleaned["profile_type"])
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision, content=cleaned
    )


def save_draft_with_template(
    *, owner: Account, draft_id: UUID, expected_revision: int,
    content: Mapping[str, str], template_slug: str | None,
) -> int:
    """Save content and its compatible template in the same revision-checked write."""
    cleaned = _validated_content(content, require_all_fields=True)
    existing = _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    selected_template = template_slug if template_slug is not None else existing.template_slug
    if selected_template is not None:
        _validate_template(selected_template, cleaned["profile_type"])
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision,
        content=cleaned, template_slug=selected_template,
    )


def switch_draft_template(
    *, owner: Account, draft_id: UUID, expected_revision: int, template_slug: str
) -> int:
    existing = _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    cleaned = _validated_content(existing.content)
    _validate_template(template_slug, cleaned["profile_type"])
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision, template_slug=template_slug
    )


def draft_desired_address(draft: Draft) -> str | None:
    normalized = normalize_draft_address(draft.desired_address)
    if normalized != draft.desired_address:
        raise ValidationError("Stored draft address is invalid.")
    return normalized


def set_draft_desired_address(
    *, owner: Account, draft_id: UUID, expected_revision: int, name: str | None
) -> int:
    normalized = normalize_draft_address(name)
    _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision,
        desired_address=normalized,
    )


def draft_contact_actions(draft: Draft) -> dict[str, str]:
    return validate_contact_actions(draft.contact_actions)


def set_draft_contact_actions(
    *, owner: Account, draft_id: UUID, expected_revision: int, actions: object
) -> int:
    cleaned = validate_contact_actions(actions)
    _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision,
        contact_actions=cleaned,
    )


def _validated_section_titles(titles: object) -> dict[str, str]:
    if not isinstance(titles, dict) or any(
        not isinstance(slug, str)
        or slug not in ECONOMY_SECTION_SLUGS
        or not isinstance(title, str)
        or not title.strip()
        or len(title) > MAX_SECTION_TITLE_LENGTH
        for slug, title in titles.items()
    ):
        raise ValidationError("Stored section names are invalid.")
    return dict(titles)


def draft_sections(draft: Draft) -> list[tuple[str, str]]:
    sections = validate_economy_sections(draft.section_order)
    titles = _validated_section_titles(draft.section_titles)
    defaults = dict(ECONOMY_SECTIONS)
    return [(slug, titles.get(slug, defaults[slug])) for slug in sections]


def select_draft_sections(
    *, owner: Account, draft_id: UUID, expected_revision: int, sections: list[str]
) -> int:
    cleaned = validate_economy_sections(sections)
    _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision,
        section_order=cleaned,
    )


def rename_draft_section(
    *, owner: Account, draft_id: UUID, expected_revision: int, section: str, title: str
) -> int:
    if not isinstance(section, str) or section not in ECONOMY_SECTION_SLUGS:
        raise ValidationError("Choose a supported section.")
    if not isinstance(title, str) or not title.strip():
        raise ValidationError("Section name must not be blank.")
    if len(title) > MAX_SECTION_TITLE_LENGTH:
        raise ValidationError(f"Section name must not exceed {MAX_SECTION_TITLE_LENGTH} characters.")
    draft = _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    titles = _validated_section_titles(draft.section_titles)
    titles[section] = title
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision,
        section_titles=titles,
    )


def draft_section_texts(draft: Draft) -> dict[str, str]:
    texts = draft.section_texts
    if not isinstance(texts, dict) or any(
        not isinstance(slug, str)
        or slug not in ECONOMY_TEXT_SECTION_SLUGS
        or not isinstance(text, str)
        or len(text) > MAX_SECTION_TEXT_LENGTH
        for slug, text in texts.items()
    ):
        raise ValidationError("Stored section text is invalid.")
    return dict(texts)


def set_draft_section_text(
    *, owner: Account, draft_id: UUID, expected_revision: int, section: str, text: str
) -> int:
    if not isinstance(section, str) or section not in ECONOMY_TEXT_SECTION_SLUGS:
        raise ValidationError("Choose a supported text section.")
    if not isinstance(text, str) or len(text) > MAX_SECTION_TEXT_LENGTH:
        raise ValidationError(f"Section text must be at most {MAX_SECTION_TEXT_LENGTH} characters.")
    draft = _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    texts = draft_section_texts(draft)
    texts[section] = text
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision, section_texts=texts
    )


def draft_search_metadata(draft: Draft) -> tuple[str, str]:
    content = _validated_content(draft.content)
    return resolve_search_metadata(
        content["title"], content["description"], draft.search_title, draft.search_description
    )


def set_draft_search_metadata(
    *, owner: Account, draft_id: UUID, expected_revision: int,
    title: str | None, description: str | None,
) -> int:
    title, description = validate_search_metadata(title, description)
    _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision,
        search_title=title, search_description=description,
    )


def _validated_appearance(preset: str) -> str:
    if not isinstance(preset, str) or preset not in ECONOMY_APPEARANCE_SLUGS:
        raise ValidationError({"appearance_preset": "Choose a valid appearance preset."})
    return preset


def set_draft_appearance(
    *, owner: Account, draft_id: UUID, expected_revision: int, preset: str
) -> int:
    cleaned = _validated_appearance(preset)
    _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    return _write_draft(
        owner=owner, draft_id=draft_id, expected_revision=expected_revision,
        appearance_preset=cleaned,
    )


def validate_draft_content(draft: Draft) -> dict[str, str]:
    """Return validated content only; this does not authorize or publish a profile."""
    content = _validated_content(draft.content, require_complete=True)
    if draft.template_slug is None:
        raise ValidationError({"template_slug": "Choose a template."})
    _validate_template(draft.template_slug, content["profile_type"])
    draft_sections(draft)
    draft_section_texts(draft)
    draft_contact_actions(draft)
    draft_search_metadata(draft)
    _validated_appearance(draft.appearance_preset)
    return content


def validate_draft_content_for_publication(
    *, owner: Account, draft_id: UUID, expected_revision: int
) -> None:
    """Validate content only; publication needs separate authorization and an atomic revision check."""
    draft = _draft_at_revision(owner=owner, draft_id=draft_id, expected_revision=expected_revision)
    validate_draft_content(draft)
