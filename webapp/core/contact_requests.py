from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from core.models import Account, ContactRequest, ContactRequestEvent, Profile
from core.pagination import before_created_at
from identity.email_verification import normalize_email


CONTACT_PAGE_SIZE = 50


class ContactConflict(Exception):
    pass


class ContactFormDisabled(ContactConflict):
    pass


@dataclass(frozen=True)
class ContactListCursor:
    created_at: datetime
    request_id: UUID


@dataclass(frozen=True)
class ContactSummary:
    request_id: UUID
    profile_id: UUID
    visitor_name: str
    is_read: bool
    created_at: datetime


@dataclass(frozen=True)
class ContactListPage:
    requests: tuple[ContactSummary, ...]
    next_cursor: ContactListCursor | None


def _owner_id(owner: Account) -> UUID:
    if not isinstance(owner, Account) or not isinstance(owner.pk, UUID):
        raise ContactConflict("Contact request is unavailable or has changed.")
    return owner.pk


def _matching_contact(
    contact: ContactRequest, *, profile_id: UUID, visitor_name: str,
    visitor_email: str, message: str,
) -> ContactRequest:
    if (
        contact.profile_id != profile_id
        or contact.visitor_name != visitor_name
        or contact.visitor_email != visitor_email
        or contact.message != message
    ):
        raise ContactConflict("Contact request is unavailable or has changed.")
    return contact


def set_contact_form_enabled(
    *, owner: Account, profile_id: UUID, expected_revision: int, enabled: bool
) -> int:
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Expected revision must be a non-negative integer.")
    if type(enabled) is not bool:
        raise ValueError("Contact-form state must be true or false.")
    owner_id = _owner_id(owner)
    profile = Profile.objects.filter(
        pk=profile_id, owner_id=owner_id, contact_form_revision=expected_revision
    ).first()
    if profile is None:
        raise ContactConflict("Contact request is unavailable or has changed.")
    if profile.contact_form_enabled is enabled:
        matched = Profile.objects.filter(
            pk=profile_id, owner_id=owner_id,
            contact_form_revision=expected_revision, contact_form_enabled=enabled,
        ).update(contact_form_enabled=enabled)
        if matched != 1:
            raise ContactConflict("Contact request is unavailable or has changed.")
        return expected_revision
    updated = Profile.objects.filter(
        pk=profile_id, owner_id=owner_id, contact_form_revision=expected_revision
    ).update(contact_form_enabled=enabled, contact_form_revision=F("contact_form_revision") + 1)
    if updated != 1:
        raise ContactConflict("Contact request is unavailable or has changed.")
    return expected_revision + 1


def create_contact_request(
    *, owner: Account, profile_id: UUID, operation_id: UUID, visitor_name: str,
    visitor_email: str, message: str, disclosure_accepted: bool,
) -> tuple[ContactRequest, bool]:
    """Create a synthetic private request; this does not authorize or send notifications."""
    if not isinstance(operation_id, UUID):
        raise ValueError("Operation ID must be a UUID.")
    if disclosure_accepted is not True:
        raise ValidationError({"disclosure_accepted": "The disclosure must be acknowledged."})
    for name, value, limit in (
        ("visitor_name", visitor_name, 100),
        ("message", message, 10000),
    ):
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValidationError({name: f"Enter non-blank text up to {limit} characters."})
    email, _ = normalize_email(visitor_email)
    if len(email) > 254:
        raise ValidationError({"visitor_email": "Enter a valid email address."})
    owner_id = _owner_id(owner)
    if not isinstance(profile_id, UUID):
        raise ContactConflict("Contact request is unavailable or has changed.")
    with transaction.atomic():
        profile = Profile.objects.select_for_update().filter(pk=profile_id, owner_id=owner_id).first()
        if profile is None:
            raise ContactConflict("Contact request is unavailable or has changed.")
        existing = ContactRequest.objects.filter(operation_id=operation_id).first()
        if existing is not None:
            return _matching_contact(
                existing, profile_id=profile.pk, visitor_name=visitor_name,
                visitor_email=email, message=message,
            ), False
        if not profile.contact_form_enabled:
            raise ContactFormDisabled("Contact form is unavailable.")
        contact, created = ContactRequest.objects.get_or_create(
            operation_id=operation_id,
            defaults={
                "profile": profile, "visitor_name": visitor_name,
                "visitor_email": email, "message": message,
            },
        )
        if not created:
            _matching_contact(
                contact, profile_id=profile.pk, visitor_name=visitor_name,
                visitor_email=email, message=message,
            )
        if created:
            ContactRequestEvent.objects.bulk_create(
                [
                    ContactRequestEvent(request=contact, kind=ContactRequestEvent.Kind.OWNER_NOTIFICATION),
                    ContactRequestEvent(request=contact, kind=ContactRequestEvent.Kind.VISITOR_CONFIRMATION),
                ]
            )
        return contact, created


def get_owned_contact_request(*, owner: Account, request_id: UUID) -> ContactRequest:
    """Look up one owner-scoped request; callers must authenticate the owner."""
    contact = ContactRequest.objects.filter(pk=request_id, profile__owner_id=_owner_id(owner)).first()
    if contact is None:
        raise ContactConflict("Contact request is unavailable or has changed.")
    return contact


def list_owned_contact_requests(
    *, owner: Account, profile_id: UUID | None = None, before: ContactListCursor | None = None
) -> ContactListPage:
    """List owner-scoped synthetic requests; callers must authenticate the owner."""
    owner_id = _owner_id(owner)
    if not Account.objects.filter(pk=owner_id).exists():
        raise ContactConflict("Contact request is unavailable or has changed.")
    contacts = ContactRequest.objects.filter(profile__owner_id=owner_id)
    if profile_id is not None:
        if not isinstance(profile_id, UUID) or not Profile.objects.filter(
            pk=profile_id, owner_id=owner_id
        ).exists():
            raise ContactConflict("Contact request is unavailable or has changed.")
        contacts = contacts.filter(profile_id=profile_id)
    if before is not None:
        if not isinstance(before, ContactListCursor):
            raise ValueError("Contact cursor must have a timezone-aware date and UUID.")
        contacts = contacts.filter(before_created_at(before.created_at, before.request_id))
    rows = list(
        contacts.order_by("-created_at", "-id")
        .values_list("id", "profile_id", "visitor_name", "is_read", "created_at")[
            :CONTACT_PAGE_SIZE + 1
        ]
    )
    summaries = tuple(ContactSummary(*row) for row in rows[:CONTACT_PAGE_SIZE])
    next_cursor = (
        ContactListCursor(created_at=summaries[-1].created_at, request_id=summaries[-1].request_id)
        if len(rows) > CONTACT_PAGE_SIZE else None
    )
    return ContactListPage(requests=summaries, next_cursor=next_cursor)


def set_contact_read_state(
    *, owner: Account, request_id: UUID, expected_revision: int, is_read: bool
) -> int:
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Expected revision must be a non-negative integer.")
    if type(is_read) is not bool:
        raise ValueError("Read state must be true or false.")
    owner_id = _owner_id(owner)
    contact = ContactRequest.objects.filter(
        pk=request_id, profile__owner_id=owner_id, revision=expected_revision
    ).first()
    if contact is None:
        raise ContactConflict("Contact request is unavailable or has changed.")
    if contact.is_read is is_read:
        matched = ContactRequest.objects.filter(
            pk=request_id, profile__owner_id=owner_id,
            revision=expected_revision, is_read=is_read,
        ).update(is_read=is_read)
        if matched != 1:
            raise ContactConflict("Contact request is unavailable or has changed.")
        return expected_revision
    updated = ContactRequest.objects.filter(
        pk=request_id, profile__owner_id=owner_id, revision=expected_revision
    ).update(is_read=is_read, revision=F("revision") + 1, updated_at=timezone.now())
    if updated != 1:
        raise ContactConflict("Contact request is unavailable or has changed.")
    return expected_revision + 1
