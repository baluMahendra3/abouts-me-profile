from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from core.models import Account, Profile, SupportTicket, TicketNotification
from identity.email_verification import normalize_email


TICKET_PAGE_SIZE = 50


class TicketConflict(Exception):
    pass


@dataclass(frozen=True)
class TicketUpdate:
    revision: int
    kind: str
    status: str
    priority: str
    created_at: datetime


@dataclass(frozen=True)
class TicketUpdatesPage:
    updates: tuple[TicketUpdate, ...]
    next_after_revision: int | None


@dataclass(frozen=True)
class TicketListCursor:
    created_at: datetime
    ticket_id: UUID


@dataclass(frozen=True)
class TicketSummary:
    ticket_id: UUID
    category: str
    status: str
    priority: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class TicketListPage:
    tickets: tuple[TicketSummary, ...]
    next_cursor: TicketListCursor | None


def _validated_priority(priority: str) -> str:
    if not isinstance(priority, str) or priority not in SupportTicket.Priority.values:
        raise ValidationError({"priority": "Choose a valid priority."})
    return priority


def _validated_revision(revision: int) -> None:
    if type(revision) is not int or revision < 0:
        raise ValueError("Expected revision must be a non-negative integer.")


def _owner_id(owner: Account) -> UUID:
    if not isinstance(owner, Account) or not isinstance(owner.pk, UUID):
        raise TicketConflict("Ticket is unavailable or has changed.")
    return owner.pk


def create_ticket(
    *, owner: Account | None, profile_id: UUID | None, operation_id: UUID, contact_email: str,
    category: str, description: str, priority: str = SupportTicket.Priority.NORMAL,
) -> SupportTicket:
    """Create a synthetic ticket; this does not authenticate, notify or expose guest access."""
    if not isinstance(operation_id, UUID):
        raise ValueError("Operation ID must be a UUID.")
    priority = _validated_priority(priority)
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
                "initial_priority": priority,
                "priority": priority,
            },
        )
        if not created and (
            ticket.owner_id != (account.pk if account is not None else None)
            or ticket.profile_id != (profile.pk if profile is not None else None)
            or ticket.contact_email != email
            or ticket.category != category
            or ticket.description != description
            or ticket.initial_priority != priority
        ):
            raise TicketConflict("Ticket is unavailable or has changed.")
        if created:
            TicketNotification.objects.create(
                ticket=ticket,
                revision=0,
                kind=TicketNotification.Kind.CREATED,
                status=ticket.status,
                priority=ticket.priority,
            )
        return ticket


def get_owned_ticket(*, owner: Account, ticket_id: UUID) -> SupportTicket:
    """Look up an account-scoped ticket; callers must authenticate the owner."""
    ticket = SupportTicket.objects.filter(pk=ticket_id, owner_id=_owner_id(owner)).first()
    if ticket is None:
        raise TicketConflict("Ticket is unavailable or has changed.")
    return ticket


def list_owned_tickets(*, owner: Account, before: TicketListCursor | None = None) -> TicketListPage:
    """List account-scoped tickets in bounded pages; callers must authenticate the owner."""
    owner_id = _owner_id(owner)
    if not Account.objects.filter(pk=owner_id).exists():
        raise TicketConflict("Ticket account is unavailable.")
    tickets = SupportTicket.objects.filter(owner_id=owner_id)
    if before is not None:
        if (
            not isinstance(before, TicketListCursor)
            or not isinstance(before.created_at, datetime)
            or timezone.is_naive(before.created_at)
            or not isinstance(before.ticket_id, UUID)
        ):
            raise ValueError("Ticket cursor must have a timezone-aware date and UUID.")
        tickets = tickets.filter(
            Q(created_at__lt=before.created_at)
            | Q(created_at=before.created_at, pk__lt=before.ticket_id)
        )
    rows = list(
        tickets.order_by("-created_at", "-id")
        .values_list("id", "category", "status", "priority", "created_at", "updated_at")[
            :TICKET_PAGE_SIZE + 1
        ]
    )
    summaries = tuple(TicketSummary(*row) for row in rows[:TICKET_PAGE_SIZE])
    next_cursor = (
        TicketListCursor(created_at=summaries[-1].created_at, ticket_id=summaries[-1].ticket_id)
        if len(rows) > TICKET_PAGE_SIZE else None
    )
    return TicketListPage(tickets=summaries, next_cursor=next_cursor)


def get_owned_ticket_updates(
    *, owner: Account, ticket_id: UUID, after_revision: int = -1
) -> TicketUpdatesPage:
    """Return one page of account-scoped updates; callers must authenticate the owner."""
    if type(after_revision) is not int or not -1 <= after_revision <= 9223372036854775807:
        raise ValueError("Update cursor must be a valid revision or -1.")
    owner_id = _owner_id(owner)
    with transaction.atomic():
        ticket = SupportTicket.objects.select_for_update().filter(
            pk=ticket_id, owner_id=owner_id
        ).first()
        if ticket is None:
            raise TicketConflict("Ticket is unavailable or has changed.")
        rows = list(
            TicketNotification.objects.filter(ticket=ticket, revision__gt=after_revision)
            .order_by("revision")
            .values_list("revision", "kind", "status", "priority", "created_at")[
                :TICKET_PAGE_SIZE + 1
            ]
        )
        updates = tuple(TicketUpdate(*row) for row in rows[:TICKET_PAGE_SIZE])
        next_after = updates[-1].revision if len(rows) > TICKET_PAGE_SIZE else None
        return TicketUpdatesPage(updates=updates, next_after_revision=next_after)


def _change_owned_ticket(
    *, owner: Account, ticket_id: UUID, expected_revision: int, reopen: bool
) -> int:
    _validated_revision(expected_revision)
    owner_id = _owner_id(owner)
    with transaction.atomic():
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
        TicketNotification.objects.create(
            ticket=ticket,
            revision=expected_revision + 1,
            kind=TicketNotification.Kind.STATUS_CHANGED,
            status=next_status,
            priority=ticket.priority,
        )
        return expected_revision + 1


def close_owned_ticket(*, owner: Account, ticket_id: UUID, expected_revision: int) -> int:
    return _change_owned_ticket(
        owner=owner, ticket_id=ticket_id, expected_revision=expected_revision, reopen=False
    )


def reopen_owned_ticket(*, owner: Account, ticket_id: UUID, expected_revision: int) -> int:
    return _change_owned_ticket(
        owner=owner, ticket_id=ticket_id, expected_revision=expected_revision, reopen=True
    )


def set_owned_ticket_priority(
    *, owner: Account, ticket_id: UUID, expected_revision: int, priority: str
) -> int:
    priority = _validated_priority(priority)
    _validated_revision(expected_revision)
    owner_id = _owner_id(owner)
    with transaction.atomic():
        ticket = SupportTicket.objects.filter(
            pk=ticket_id, owner_id=owner_id, revision=expected_revision
        ).first()
        if ticket is None:
            raise TicketConflict("Ticket is unavailable or has changed.")
        if ticket.priority == priority:
            return expected_revision
        updated = SupportTicket.objects.filter(
            pk=ticket_id, owner_id=owner_id, revision=expected_revision
        ).update(priority=priority, revision=F("revision") + 1, updated_at=timezone.now())
        if updated != 1:
            raise TicketConflict("Ticket is unavailable or has changed.")
        TicketNotification.objects.create(
            ticket=ticket,
            revision=expected_revision + 1,
            kind=TicketNotification.Kind.PRIORITY_CHANGED,
            status=ticket.status,
            priority=priority,
        )
        return expected_revision + 1
