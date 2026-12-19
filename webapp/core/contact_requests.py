from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from core.models import Account, ContactRequest, ContactRequestEvent, Profile
from identity.email_verification import normalize_email


class ContactConflict(Exception):
    pass


def _owner_id(owner: Account) -> UUID:
    if not isinstance(owner, Account) or not isinstance(owner.pk, UUID):
        raise ContactConflict("Contact request is unavailable or has changed.")
    return owner.pk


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
        contact, created = ContactRequest.objects.get_or_create(
            operation_id=operation_id,
            defaults={
                "profile": profile, "visitor_name": visitor_name,
                "visitor_email": email, "message": message,
            },
        )
        if not created and (
            contact.profile_id != profile.pk
            or contact.visitor_name != visitor_name
            or contact.visitor_email != email
            or contact.message != message
        ):
            raise ContactConflict("Contact request is unavailable or has changed.")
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
        return expected_revision
    updated = ContactRequest.objects.filter(
        pk=request_id, profile__owner_id=owner_id, revision=expected_revision
    ).update(is_read=is_read, revision=F("revision") + 1, updated_at=timezone.now())
    if updated != 1:
        raise ContactConflict("Contact request is unavailable or has changed.")
    return expected_revision + 1
