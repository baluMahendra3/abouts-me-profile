from collections.abc import Collection
from datetime import UTC, date, datetime, timedelta, timezone

from django.utils import timezone as django_timezone


IST = timezone(timedelta(hours=5, minutes=30))
RESPONSE_WORKING_TIME = timedelta(hours=18)


def response_deadline(*, opened_at: datetime, holidays: Collection[date]) -> datetime:
    """Calculate a provisional deadline using 18 staffed hours and supplied holidays."""
    if not isinstance(opened_at, datetime) or django_timezone.is_naive(opened_at):
        raise ValueError("Ticket opening time must be timezone-aware.")
    if not isinstance(holidays, Collection) or any(type(day) is not date for day in holidays):
        raise ValueError("An explicit collection of holiday dates is required.")
    current = opened_at.astimezone(IST)
    remaining = RESPONSE_WORKING_TIME
    while remaining > timedelta(0):
        day_start = current.replace(hour=9, minute=0, second=0, microsecond=0)
        day_end = current.replace(hour=18, minute=0, second=0, microsecond=0)
        if current.weekday() >= 5 or current.date() in holidays or current >= day_end:
            current = day_start + timedelta(days=1)
            continue
        if current < day_start:
            current = day_start
        available = day_end - current
        if remaining <= available:
            return (current + remaining).astimezone(UTC)
        remaining -= available
        current = day_start + timedelta(days=1)
    raise RuntimeError("Support response deadline could not be calculated.")
