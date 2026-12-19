import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from fractions import Fraction

from django.db import transaction
from django.utils import timezone

from core.models import JourneyCheck, JourneyFailureAlert, JourneyMonitor


CHECK_INTERVAL = timedelta(minutes=5)
MAX_PROCESS_BATCH = 288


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


@dataclass(frozen=True)
class CheckProcessingResult:
    processed: int
    next_slot: datetime
    more_ready: bool
    waiting_for_check: bool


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


def configure_journey_monitor(*, journey: str, start: datetime) -> JourneyMonitor:
    """Set a synthetic monitoring start; this does not schedule checks."""
    identifier = _journey(journey)
    first = _slot(start)
    if first > timezone.now():
        raise ValueError("Monitoring cannot start in a future slot.")
    monitor, created = JourneyMonitor.objects.get_or_create(
        journey=identifier, defaults={"start_at": first, "next_slot": first}
    )
    if not created and monitor.start_at != first:
        raise CheckConflict("Journey monitoring is already configured with another start.")
    return monitor


def process_journey_checks(*, journey: str) -> CheckProcessingResult:
    """Process contiguous synthetic results and queue undelivered alert events."""
    identifier = _journey(journey)
    with transaction.atomic():
        monitor = JourneyMonitor.objects.select_for_update().filter(journey=identifier).first()
        if monitor is None:
            raise CheckConflict("Journey monitoring is not configured.")
        next_slot = _slot(monitor.next_slot)
        now = timezone.now()
        processed = 0
        while processed < MAX_PROCESS_BATCH and next_slot <= now:
            check = JourneyCheck.objects.filter(journey=identifier, scheduled_at=next_slot).first()
            if check is None:
                break
            if check.succeeded:
                monitor.consecutive_failures = 0
            elif monitor.consecutive_failures < 2:
                monitor.consecutive_failures += 1
                if monitor.consecutive_failures == 2:
                    JourneyFailureAlert.objects.create(monitor=monitor, triggered_at=next_slot)
            processed += 1
            next_slot += CHECK_INTERVAL
        monitor.next_slot = next_slot
        monitor.save(update_fields=["next_slot", "consecutive_failures"])
        next_ready = next_slot <= now and JourneyCheck.objects.filter(
            journey=identifier, scheduled_at=next_slot
        ).exists()
        return CheckProcessingResult(
            processed=processed,
            next_slot=next_slot,
            more_ready=next_ready,
            waiting_for_check=next_slot <= now and not next_ready,
        )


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
