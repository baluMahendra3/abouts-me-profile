from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from core.models import Account, Profile, SupportTicket
from identity.email_verification import normalize_email


class TicketConflict(Exception):
    pass


def _owner_id(owner: Account) -> UUID:
    if not isinstance(owner, Account) or not isinstance(owner.pk, UUID):
        raise TicketConflict("Ticket is unavailable or has changed.")
    return owner.pk


def create_ticket(
    *, owner: Account | None, profile_id: UUID | None, operation_id: UUID, contact_email: str,
    category: str, description: str,
) -> SupportTicket:
    """Create a synthetic ticket; this does not authenticate, notify or expose guest access."""
    if not isinstance(operation_id, UUID):
        raise ValueError("Operation ID must be a UUID.")
    email, _ = normalize_email(contact_email)
    if len(email) > 254:
        raise ValidationError({"contact_email": "Enter a valid email address."})
    for name, value, limit in (
        ("category", category, 100),
        ("description", description, 10000),
    ):
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValidationError({name: f"Enter non-blank text up to {limit} characters."})
    if profile_id is not None and (owner is None or not isinstance(profile_id, UUID)):
        raise TicketConflict("Ticket profile is unavailable.")
    with transaction.atomic():
        account = None
        profile = None
        if owner is not None:
            account = Account.objects.select_for_update().filter(pk=_owner_id(owner)).first()
            if account is None:
                raise TicketConflict("Ticket account is unavailable.")
        if profile_id is not None:
            profile = Profile.objects.select_for_update().filter(pk=profile_id, owner=account).first()
            if profile is None:
                raise TicketConflict("Ticket profile is unavailable.")
        ticket, created = SupportTicket.objects.get_or_create(
            operation_id=operation_id,
            defaults={
                "owner": account,
                "profile": profile,
                "contact_email": email,
                "category": category,
                "description": description,
            },
        )
        if not created and (
            ticket.owner_id != (account.pk if account is not None else None)
            or ticket.profile_id != (profile.pk if profile is not None else None)
            or ticket.contact_email != email
            or ticket.category != category
            or ticket.description != description
        ):
            raise TicketConflict("Ticket is unavailable or has changed.")
        return ticket


def get_owned_ticket(*, owner: Account, ticket_id: UUID) -> SupportTicket:
    """Look up an account-scoped ticket; callers must authenticate the owner."""
    ticket = SupportTicket.objects.filter(pk=ticket_id, owner_id=_owner_id(owner)).first()
    if ticket is None:
        raise TicketConflict("Ticket is unavailable or has changed.")
    return ticket


def _change_owned_ticket(
    *, owner: Account, ticket_id: UUID, expected_revision: int, reopen: bool
) -> int:
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Expected revision must be a non-negative integer.")
    owner_id = _owner_id(owner)
    ticket = SupportTicket.objects.filter(
        pk=ticket_id, owner_id=owner_id, revision=expected_revision
    ).first()
    if ticket is None:
        raise TicketConflict("Ticket is unavailable or has changed.")
    if reopen:
        if ticket.status != SupportTicket.Status.RESOLVED:
            raise TicketConflict("Only a resolved ticket can be reopened.")
        next_status = SupportTicket.Status.OPEN
    else:
        if ticket.status == SupportTicket.Status.CLOSED:
            return expected_revision
        next_status = SupportTicket.Status.CLOSED
    updated = SupportTicket.objects.filter(
        pk=ticket_id, owner_id=owner_id, revision=expected_revision, status=ticket.status
    ).update(status=next_status, revision=F("revision") + 1, updated_at=timezone.now())
    if updated != 1:
        raise TicketConflict("Ticket is unavailable or has changed.")
    return expected_revision + 1


def close_owned_ticket(*, owner: Account, ticket_id: UUID, expected_revision: int) -> int:
    return _change_owned_ticket(
        owner=owner, ticket_id=ticket_id, expected_revision=expected_revision, reopen=False
    )


def reopen_owned_ticket(*, owner: Account, ticket_id: UUID, expected_revision: int) -> int:
    return _change_owned_ticket(
        owner=owner, ticket_id=ticket_id, expected_revision=expected_revision, reopen=True
    )
