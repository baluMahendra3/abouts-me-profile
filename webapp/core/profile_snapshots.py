from copy import deepcopy
from typing import TypedDict
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max

from core.contact_actions import ContactAction, contact_action_links
from core.drafts import (
    draft_contact_actions,
    draft_desired_address,
    draft_search_metadata,
    draft_section_texts,
    draft_sections,
    validate_draft_content,
    validate_draft_content_for_publication,
)
from core.models import Account, Draft, Profile, ProfileSnapshot


SNAPSHOT_FIELDS = frozenset(
    {
        "schema_version", "content", "template_slug", "section_order", "section_titles",
        "appearance_preset", "search_title", "search_description",
        "search_title_override", "search_description_override",
    }
)
SNAPSHOT_V2_FIELDS = SNAPSHOT_FIELDS | {"section_texts"}
SNAPSHOT_V3_FIELDS = SNAPSHOT_V2_FIELDS | {"desired_address"}
SNAPSHOT_V5_FIELDS = SNAPSHOT_V3_FIELDS | {"contact_actions"}


class SnapshotSectionPreview(TypedDict):
    slug: str
    title: str
    text: str


class SnapshotPreview(TypedDict):
    profile_type: str
    title: str
    role_or_category: str
    description: str
    template_slug: str
    appearance_preset: str
    search_title: str
    search_description: str
    sections: list[SnapshotSectionPreview]
    contact_actions: list[ContactAction]


class ProfileSnapshotConflict(Exception):
    pass


def create_profile(*, owner: Account) -> Profile:
    """Create an internal profile record; this does not publish or authorize it."""
    with transaction.atomic():
        locked = Account.objects.select_for_update().filter(pk=owner.pk).first()
        if locked is None:
            raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
        return Profile.objects.create(owner=locked)


def _matching_snapshot(
    snapshot: ProfileSnapshot, *, profile_id: UUID, draft_id: UUID, expected_revision: int
) -> ProfileSnapshot:
    if (
        snapshot.profile_id != profile_id
        or snapshot.source_draft_id != draft_id
        or snapshot.source_revision != expected_revision
    ):
        raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
    return snapshot


def capture_profile_snapshot(
    *, owner: Account, profile_id: UUID, draft_id: UUID, expected_revision: int,
    operation_id: UUID,
) -> ProfileSnapshot:
    """Capture validated content only; publication needs separate authorization and payment gates."""
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Expected revision must be a non-negative integer.")
    if not isinstance(operation_id, UUID):
        raise ValueError("Operation ID must be a UUID.")
    with transaction.atomic():
        profile = (
            Profile.objects.select_for_update()
            .filter(pk=profile_id, owner_id=owner.pk)
            .first()
        )
        if profile is None:
            raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
        existing = ProfileSnapshot.objects.filter(operation_id=operation_id).first()
        if existing is not None:
            return _matching_snapshot(
                existing, profile_id=profile.pk, draft_id=draft_id,
                expected_revision=expected_revision,
            )
        draft = (
            Draft.objects.select_for_update()
            .filter(pk=draft_id, owner_id=owner.pk, revision=expected_revision)
            .first()
        )
        if draft is None:
            raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
        if draft.target_profile_id is not None and draft.target_profile_id != profile.pk:
            raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
        validate_draft_content_for_publication(
            owner=owner, draft_id=draft.pk, expected_revision=expected_revision
        )
        search_title, search_description = draft_search_metadata(draft)
        actions = draft_contact_actions(draft)
        latest = profile.snapshots.aggregate(value=Max("sequence"))["value"]
        sequence = 1 if latest is None else latest + 1
        schema_version = 5 if actions else (4 if "contact" in draft.section_texts else 3)
        snapshot_data = {
            "schema_version": schema_version,
            "content": draft.content,
            "template_slug": draft.template_slug,
            "section_order": draft.section_order,
            "section_titles": draft.section_titles,
            "section_texts": draft.section_texts,
            "desired_address": draft_desired_address(draft),
            "appearance_preset": draft.appearance_preset,
            "search_title": search_title,
            "search_description": search_description,
            "search_title_override": draft.search_title,
            "search_description_override": draft.search_description,
        }
        if actions:
            snapshot_data["contact_actions"] = actions
        data = deepcopy(snapshot_data)
        try:
            with transaction.atomic():
                return ProfileSnapshot.objects.create(
                    profile=profile,
                    sequence=sequence,
                    source_draft_id=draft.pk,
                    source_revision=expected_revision,
                    operation_id=operation_id,
                    data=data,
                )
        except IntegrityError:
            existing = ProfileSnapshot.objects.filter(operation_id=operation_id).first()
            if existing is None:
                raise
            return _matching_snapshot(
                existing, profile_id=profile.pk, draft_id=draft_id,
                expected_revision=expected_revision,
            )


def open_draft_from_snapshot(
    *, owner: Account, profile_id: UUID, snapshot_id: UUID
) -> tuple[Draft, bool]:
    """Open an existing draft or restore a selected snapshot without publishing it."""
    with transaction.atomic():
        account = Account.objects.filter(pk=owner.pk).first()
        if account is None:
            raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
        existing = Draft.objects.filter(owner=account).first()
        if existing is not None:
            return existing, False
        profile = (
            Profile.objects.select_for_update()
            .filter(pk=profile_id, owner=account)
            .first()
        )
        if profile is None:
            raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
        snapshot = (
            ProfileSnapshot.objects.select_for_update()
            .filter(pk=snapshot_id, profile=profile)
            .first()
        )
        if snapshot is None:
            raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
        candidate, _ = _snapshot_candidate(owner=account, profile=profile, data=snapshot.data)
        return Draft.objects.get_or_create(
            owner=account,
            defaults={
                "target_profile": profile,
                "content": candidate.content,
                "template_slug": candidate.template_slug,
                "section_order": candidate.section_order,
                "section_titles": candidate.section_titles,
                "section_texts": candidate.section_texts,
                "contact_actions": candidate.contact_actions,
                "desired_address": candidate.desired_address,
                "appearance_preset": candidate.appearance_preset,
                "search_title": candidate.search_title,
                "search_description": candidate.search_description,
            },
        )


def _snapshot_candidate(
    *, owner: Account, profile: Profile, data: object
) -> tuple[Draft, dict[str, str]]:
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int:
        raise ValidationError("Snapshot data is invalid.")
    version = data["schema_version"]
    if (
        (version == 1 and set(data) != SNAPSHOT_FIELDS)
        or (version == 2 and set(data) != SNAPSHOT_V2_FIELDS)
        or (version in (3, 4) and set(data) != SNAPSHOT_V3_FIELDS)
        or (version == 5 and set(data) != SNAPSHOT_V5_FIELDS)
        or version not in (1, 2, 3, 4, 5)
    ):
        raise ValidationError("Snapshot data is invalid.")
    if (
        version in (2, 3)
        and isinstance(data["section_texts"], dict)
        and "contact" in data["section_texts"]
    ):
        raise ValidationError("Snapshot data is invalid.")
    candidate = Draft(
        owner=owner,
        target_profile=profile,
        content=deepcopy(data["content"]),
        template_slug=data["template_slug"],
        section_order=deepcopy(data["section_order"]),
        section_titles=deepcopy(data["section_titles"]),
        section_texts=deepcopy(data["section_texts"]) if version >= 2 else {},
        contact_actions=deepcopy(data["contact_actions"]) if version >= 5 else {},
        desired_address=data["desired_address"] if version >= 3 else None,
        appearance_preset=data["appearance_preset"],
        search_title=data["search_title_override"],
        search_description=data["search_description_override"],
    )
    content = validate_draft_content(candidate)
    draft_desired_address(candidate)
    if draft_search_metadata(candidate) != (data["search_title"], data["search_description"]):
        raise ValidationError("Snapshot data is invalid.")
    return candidate, content


def preview_profile_snapshot(
    *, owner: Account, profile_id: UUID, snapshot_id: UUID
) -> SnapshotPreview:
    """Return a private content projection; this does not publish or authorize a profile."""
    with transaction.atomic():
        profile = (
            Profile.objects.select_for_update()
            .filter(pk=profile_id, owner_id=owner.pk)
            .first()
        )
        if profile is None:
            raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
        snapshot = (
            ProfileSnapshot.objects.select_for_update()
            .filter(pk=snapshot_id, profile=profile)
            .first()
        )
        if snapshot is None:
            raise ProfileSnapshotConflict("Profile is unavailable or has changed.")
        candidate, content = _snapshot_candidate(owner=owner, profile=profile, data=snapshot.data)
        if candidate.template_slug is None:
            raise ValidationError("Snapshot data is invalid.")
        search_title, search_description = draft_search_metadata(candidate)
        section_texts = draft_section_texts(candidate)
        sections = [
            SnapshotSectionPreview(
                slug=slug,
                title=title,
                text=content["custom_text"] if slug == "custom" else section_texts.get(slug, ""),
            )
            for slug, title in draft_sections(candidate)
        ]
        return SnapshotPreview(
            profile_type=content["profile_type"],
            title=content["title"],
            role_or_category=(
                content["role_or_category"] if content["profile_type"] != "general" else ""
            ),
            description=content["description"],
            template_slug=candidate.template_slug,
            appearance_preset=candidate.appearance_preset,
            search_title=search_title,
            search_description=search_description,
            sections=sections,
            contact_actions=(
                contact_action_links(draft_contact_actions(candidate))
                if any(section["slug"] == "contact" for section in sections) else []
            ),
        )
