import json
from copy import deepcopy
from dataclasses import asdict, dataclass
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.crypto import constant_time_compare, salted_hmac

from core.address import normalize_draft_address
from core.catalog import (
    ECONOMY_SECTIONS,
    ECONOMY_TEXT_SECTION_SLUGS,
    LEGACY_ECONOMY_TEXT_SECTION_SLUGS,
)
from core.contact_actions import validate_contact_actions
from core.drafts import (
    DraftWriteConflict,
    draft_contact_actions,
    draft_section_texts,
    draft_sections,
    open_or_create_draft,
    rename_draft_section,
    save_draft_with_template,
    select_draft_sections,
    set_draft_appearance,
    set_draft_contact_actions,
    set_draft_desired_address,
    set_draft_search_metadata,
    set_draft_section_text,
)
from core.models import Account, Draft
from core.profile_content import validate_economy_sections


@dataclass(frozen=True)
class DraftPresentation:
    preset: str
    search_title: str | None
    search_description: str | None


@dataclass(frozen=True)
class DraftAddress:
    name: str | None


@dataclass(frozen=True)
class DraftEdits:
    content: dict[str, str]
    template_slug: str | None
    sections: tuple[str, ...] | None
    section_order: tuple[str, ...] | None
    section_titles: dict[str, str] | None
    section_texts: dict[str, str] | None
    presentation: DraftPresentation | None
    address: DraftAddress | None = None
    contact_actions: dict[str, str] | None = None


def _ordered_sections(
    *, selected: tuple[str, ...], existing: list[str], order: tuple[str, ...] | None
) -> list[str]:
    chosen = validate_economy_sections(list(selected))
    explicit = validate_economy_sections(list(order)) if order is not None else []
    explicit = [slug for slug in explicit if slug in chosen]
    return explicit + [slug for slug in existing if slug in chosen and slug not in explicit] + [
        slug for slug in chosen if slug not in existing and slug not in explicit
    ]


def _apply_edits(*, owner: Account, draft: Draft, revision: int, edits: DraftEdits) -> int:
    if edits.sections is None and edits.section_order is not None:
        raise ValidationError("Section order requires a section selection.")
    if edits.sections is not None:
        existing = [slug for slug, _ in draft_sections(draft)]
        sections = _ordered_sections(
            selected=edits.sections, existing=existing, order=edits.section_order,
        )
        if sections != existing:
            revision = select_draft_sections(
                owner=owner, draft_id=draft.pk, expected_revision=revision, sections=sections,
            )
    if edits.section_titles is not None or edits.section_texts is not None:
        if (
            edits.section_titles is None
            or edits.section_texts is None
            or set(edits.section_titles) != {slug for slug, _ in ECONOMY_SECTIONS}
            or not LEGACY_ECONOMY_TEXT_SECTION_SLUGS <= set(edits.section_texts)
            or not set(edits.section_texts) <= ECONOMY_TEXT_SECTION_SLUGS
        ):
            raise ValidationError("Section details are incomplete.")
        draft_sections(draft)
        texts = draft_section_texts(draft)
        for slug, label in ECONOMY_SECTIONS:
            title = edits.section_titles[slug]
            if title != draft.section_titles.get(slug, label):
                revision = rename_draft_section(
                    owner=owner, draft_id=draft.pk, expected_revision=revision,
                    section=slug, title=title,
                )
            if slug in edits.section_texts:
                text = edits.section_texts[slug]
                if text != texts.get(slug, ""):
                    revision = set_draft_section_text(
                        owner=owner, draft_id=draft.pk, expected_revision=revision,
                        section=slug, text=text,
                    )
    if edits.presentation is not None:
        presentation = edits.presentation
        if presentation.preset != draft.appearance_preset:
            revision = set_draft_appearance(
                owner=owner, draft_id=draft.pk, expected_revision=revision,
                preset=presentation.preset,
            )
        if (
            presentation.search_title != draft.search_title
            or presentation.search_description != draft.search_description
        ):
            revision = set_draft_search_metadata(
                owner=owner, draft_id=draft.pk, expected_revision=revision,
                title=presentation.search_title, description=presentation.search_description,
            )
    if edits.address is not None:
        desired = normalize_draft_address(edits.address.name)
        if desired != draft.desired_address:
            revision = set_draft_desired_address(
                owner=owner, draft_id=draft.pk, expected_revision=revision, name=desired,
            )
    if edits.contact_actions is not None:
        actions = validate_contact_actions(edits.contact_actions)
        if actions != draft_contact_actions(draft):
            revision = set_draft_contact_actions(
                owner=owner, draft_id=draft.pk, expected_revision=revision, actions=actions,
            )
    return revision


def open_or_create_edited_draft(*, owner: Account, edits: DraftEdits) -> tuple[Draft, bool]:
    """Create all draft changes atomically or return an existing draft unchanged."""
    with transaction.atomic():
        draft, created = open_or_create_draft(
            owner=owner, content=edits.content, template_slug=edits.template_slug,
        )
        if created:
            _apply_edits(owner=owner, draft=draft, revision=draft.revision, edits=edits)
        return draft, created


def _save_fingerprint(
    *, owner: Account, draft_id: UUID, expected_revision: int, edits: DraftEdits, secret: str,
) -> str:
    try:
        payload = json.dumps(
            {
                "owner_id": str(owner.pk), "draft_id": str(draft_id),
                "expected_revision": expected_revision, "edits": asdict(edits),
            },
            sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        )
    except (TypeError, ValueError):
        raise ValidationError("Draft save details are invalid.") from None
    return salted_hmac(
        "abouts.draft-save.v1", payload, secret=secret, algorithm="sha256"
    ).hexdigest()


def save_edited_draft(
    *, owner: Account, draft_id: UUID, expected_revision: int, edits: DraftEdits,
    operation_id: UUID | None = None,
) -> int:
    """Save a revision-checked draft and related changes in one transaction."""
    if operation_id is not None and not isinstance(operation_id, UUID):
        raise ValueError("Save operation ID must be a UUID.")
    if operation_id is not None:
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("Expected revision must be a non-negative integer.")
        edits = deepcopy(edits)
    with transaction.atomic():
        query = Draft.objects.filter(pk=draft_id, owner_id=owner.pk)
        if operation_id is not None:
            draft = query.select_for_update().first()
        else:
            draft = query.filter(revision=expected_revision).first()
        if draft is None:
            raise DraftWriteConflict("Draft is unavailable or has changed; reload before saving.")
        if operation_id is not None and draft.last_save_operation_id == operation_id:
            if (
                draft.last_save_revision == draft.revision
                and isinstance(draft.last_save_fingerprint, str)
                and any(
                    constant_time_compare(
                        draft.last_save_fingerprint,
                        _save_fingerprint(
                            owner=owner, draft_id=draft_id, expected_revision=expected_revision,
                            edits=edits, secret=secret,
                        ),
                    )
                    for secret in (settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS)
                )
            ):
                return draft.revision
            raise DraftWriteConflict("Draft is unavailable or has changed; reload before saving.")
        if draft.revision != expected_revision:
            raise DraftWriteConflict("Draft is unavailable or has changed; reload before saving.")
        revision = save_draft_with_template(
            owner=owner, draft_id=draft_id, expected_revision=expected_revision,
            content=edits.content, template_slug=edits.template_slug,
        )
        revision = _apply_edits(owner=owner, draft=draft, revision=revision, edits=edits)
        if operation_id is not None:
            fingerprint = _save_fingerprint(
                owner=owner, draft_id=draft_id, expected_revision=expected_revision,
                edits=edits, secret=settings.SECRET_KEY,
            )
            updated = query.filter(revision=revision).update(
                last_save_operation_id=operation_id, last_save_revision=revision,
                last_save_fingerprint=fingerprint,
            )
            if updated != 1:
                raise DraftWriteConflict("Draft is unavailable or has changed; reload before saving.")
        return revision
