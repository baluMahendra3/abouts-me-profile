from calendar import monthrange
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone as datetime_timezone
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.models import Draft, DraftReviewReminder


class DraftReviewConflict(Exception):
    pass


class DraftReviewReminderNotDue(Exception):
    pass


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or timezone.is_naive(value):
        raise ValueError("A timezone-aware datetime is required.")
    return value.astimezone(datetime_timezone.utc)


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    year, month_index = divmod(year * 12 + month - 1 + offset, 12)
    return year, month_index + 1


def initial_review_at(created_at: datetime) -> datetime:
    created = _utc(created_at)
    year, month = _shift_month(created.year, created.month, 3)
    day = min(created.day, monthrange(year, month)[1])
    return created.replace(year=year, month=month, day=day)


def review_at(draft: Draft) -> datetime:
    if draft.review_due_at is not None:
        return _utc(draft.review_due_at)
    return initial_review_at(draft.created_at)


def drafts_due_for_review(*, at: datetime | None = None) -> Iterator[Draft]:
    """Return review candidates only; callers must enforce staff authorization."""
    at = _utc(timezone.now() if at is None else at)
    # Month-end clamping can reorder deadlines within a creation month.
    year, month = _shift_month(at.year, at.month, -2)
    candidate_end = at.replace(
        year=year, month=month, day=1, hour=0, minute=0, second=0, microsecond=0
    )
    candidates = (
        Draft.objects.filter(
            Q(review_due_at__lte=at)
            | Q(review_due_at__isnull=True, created_at__lt=candidate_end)
        )
        .only("id", "created_at", "review_due_at")
        .order_by("created_at", "id")
    )
    for draft in candidates.iterator():
        if review_at(draft) <= at:
            yield draft


def drafts_due_for_reminder(*, at: datetime | None = None) -> Iterator[Draft]:
    """Return reminder candidates only; queued or stale candidates still need checking."""
    current_time = _utc(timezone.now() if at is None else at)
    for draft in drafts_due_for_review(at=current_time + timedelta(days=7)):
        if review_at(draft) > current_time:
            yield draft


def queue_review_reminder(
    *, draft_id: UUID, expected_review_at: datetime, at: datetime | None = None
) -> tuple[DraftReviewReminder, bool]:
    """Queue an undelivered synthetic reminder; this does not send notifications."""
    expected = _utc(expected_review_at)
    current_time = _utc(timezone.now() if at is None else at)
    with transaction.atomic():
        draft = Draft.objects.select_for_update().filter(pk=draft_id).first()
        if draft is None or review_at(draft) != expected:
            raise DraftReviewConflict("Draft is unavailable or its review date has changed.")
        scheduled = expected - timedelta(days=7)
        if not scheduled <= current_time < expected:
            raise DraftReviewReminderNotDue("Draft reminder is not due.")
        reminder, created = DraftReviewReminder.objects.get_or_create(
            draft=draft, review_at=expected, defaults={"scheduled_for": scheduled}
        )
        if reminder.scheduled_for != scheduled:
            raise DraftReviewConflict("Draft reminder data is inconsistent.")
        return reminder, created


def review_reminder_is_current(*, reminder_id: UUID, at: datetime | None = None) -> bool:
    """Check current eligibility only; this does not authorize or send a reminder."""
    current_time = _utc(timezone.now() if at is None else at)
    reminder = DraftReviewReminder.objects.select_related("draft").filter(pk=reminder_id).first()
    if reminder is None:
        raise DraftReviewConflict("Draft reminder is unavailable.")
    if reminder.scheduled_for != reminder.review_at - timedelta(days=7):
        raise DraftReviewConflict("Draft reminder data is inconsistent.")
    return (
        reminder.scheduled_for <= current_time < reminder.review_at
        and review_at(reminder.draft) == reminder.review_at
    )


def extend_draft_review(
    *, draft_id: UUID, expected_review_at: datetime, new_review_at: datetime
) -> None:
    """Extend a review deadline; this does not authorize or audit staff actions."""
    expected = _utc(expected_review_at)
    new = _utc(new_review_at)
    try:
        draft = Draft.objects.only("id", "created_at", "review_due_at").get(pk=draft_id)
    except Draft.DoesNotExist:
        raise DraftReviewConflict("Draft is unavailable or its review date has changed.") from None

    current = review_at(draft)
    if current != expected:
        raise DraftReviewConflict("Draft is unavailable or its review date has changed.")
    if new <= current or new <= _utc(timezone.now()):
        raise ValidationError("Choose a later review date in the future.")

    updated = Draft.objects.filter(
        pk=draft.pk, created_at=draft.created_at, review_due_at=draft.review_due_at
    ).update(review_due_at=new)
    if updated != 1:
        raise DraftReviewConflict("Draft is unavailable or its review date has changed.")
