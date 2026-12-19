import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from fractions import Fraction

from django.utils import timezone

from core.models import JourneyCheck


CHECK_INTERVAL = timedelta(minutes=5)


class CheckConflict(Exception):
    pass


@dataclass(frozen=True)
class AvailabilitySummary:
    scheduled: int
    succeeded: int
    failed: int
    missing: int
    availability: Fraction | None
    meets_target: bool | None


def _journey(value: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) > 64
        or re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value) is None
    ):
        raise ValueError("Journey must be a lowercase identifier up to 64 characters.")
    return value


def _slot(value: datetime) -> datetime:
    if not isinstance(value, datetime) or timezone.is_naive(value):
        raise ValueError("Check time must be timezone-aware.")
    instant = value.astimezone(UTC)
    if instant.minute % 5 or instant.second or instant.microsecond:
        raise ValueError("Check time must align to a five-minute UTC slot.")
    return instant


def record_journey_check(*, journey: str, scheduled_at: datetime, succeeded: bool) -> JourneyCheck:
    """Record a trusted synthetic result; this does not run or authorize a check."""
    identifier = _journey(journey)
    slot = _slot(scheduled_at)
    if slot > timezone.now():
        raise ValueError("A check cannot be recorded for a future slot.")
    if type(succeeded) is not bool:
        raise ValueError("A check result must be true or false.")
    check, created = JourneyCheck.objects.get_or_create(
        journey=identifier, scheduled_at=slot, defaults={"succeeded": succeeded}
    )
    if not created and check.succeeded is not succeeded:
        raise CheckConflict("A different result was already recorded for this slot.")
    return check


def availability_summary(*, journey: str, start: datetime, end: datetime) -> AvailabilitySummary:
    """Calculate one journey's scheduled coverage over a completed UTC range."""
    identifier = _journey(journey)
    first, after_last = _slot(start), _slot(end)
    if after_last <= first or after_last > timezone.now():
        raise ValueError("The check range must be nonempty and end no later than now.")
    scheduled = (after_last - first) // CHECK_INTERVAL
    succeeded = failed = 0
    checks = JourneyCheck.objects.filter(
        journey=identifier, scheduled_at__gte=first, scheduled_at__lt=after_last
    ).values_list("scheduled_at", "succeeded")
    for instant, result in checks.iterator():
        _slot(instant)
        if result:
            succeeded += 1
        else:
            failed += 1
    missing = scheduled - succeeded - failed
    if missing < 0:
        raise CheckConflict("Recorded checks exceed the scheduled range.")
    availability = None if missing else Fraction(succeeded, scheduled)
    meets_target = None if availability is None else availability >= Fraction(99, 100)
    return AvailabilitySummary(scheduled, succeeded, failed, missing, availability, meets_target)
