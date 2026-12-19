from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone as datetime_timezone
from fractions import Fraction
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core.availability import (
    CheckConflict,
    availability_summary,
    record_journey_check,
)
from core.models import JourneyCheck


class AvailabilityTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.end = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
        self.start = self.end - timedelta(minutes=500)

    def record_checks(self, count, failures=()):
        for index in range(count):
            record_journey_check(
                journey="profile-view",
                scheduled_at=self.start + timedelta(minutes=5 * index),
                succeeded=index not in failures,
            )

    def test_exact_99_percent_boundary_and_idempotent_retry(self):
        self.record_checks(100, failures={99})
        record_journey_check(
            journey="profile-view", scheduled_at=self.start, succeeded=True,
        )
        summary = availability_summary(journey="profile-view", start=self.start, end=self.end)
        self.assertEqual(
            (summary.scheduled, summary.succeeded, summary.failed, summary.missing),
            (100, 99, 1, 0),
        )
        self.assertEqual(summary.availability, Fraction(99, 100))
        self.assertTrue(summary.meets_target)

    def test_below_target_and_different_journeys_are_separate(self):
        self.record_checks(100, failures={98, 99})
        record_journey_check(journey="other-journey", scheduled_at=self.start, succeeded=True)
        summary = availability_summary(journey="profile-view", start=self.start, end=self.end)
        self.assertEqual((summary.succeeded, summary.failed, summary.missing), (98, 2, 0))
        self.assertEqual(summary.availability, Fraction(49, 50))
        self.assertFalse(summary.meets_target)

    def test_missing_checks_are_reported_without_claiming_a_target_result(self):
        self.record_checks(99)
        summary = availability_summary(journey="profile-view", start=self.start, end=self.end)
        self.assertEqual(
            (summary.scheduled, summary.succeeded, summary.failed, summary.missing),
            (100, 99, 0, 1),
        )
        self.assertIsNone(summary.availability)
        self.assertIsNone(summary.meets_target)

    def test_conflicting_retry_does_not_replace_recorded_result(self):
        record_journey_check(journey="profile-view", scheduled_at=self.start, succeeded=True)
        with self.assertRaises(CheckConflict):
            record_journey_check(journey="profile-view", scheduled_at=self.start, succeeded=False)
        summary = availability_summary(
            journey="profile-view", start=self.start, end=self.start + timedelta(minutes=5)
        )
        self.assertEqual((summary.succeeded, summary.failed), (1, 0))

    def test_timezone_offsets_identify_the_same_slot(self):
        offset = datetime_timezone(timedelta(hours=5, minutes=30))
        first = record_journey_check(
            journey="profile-view", scheduled_at=self.start, succeeded=True,
        )
        retry = record_journey_check(
            journey="profile-view", scheduled_at=self.start.astimezone(offset), succeeded=True,
        )
        self.assertEqual(first.pk, retry.pk)

    def test_invalid_stored_slot_cannot_be_counted_as_a_scheduled_check(self):
        JourneyCheck.objects.create(
            journey="profile-view", scheduled_at=self.start + timedelta(seconds=1), succeeded=True,
        )
        with self.assertRaises(ValueError):
            availability_summary(journey="profile-view", start=self.start, end=self.end)

    def test_invalid_checks_and_ranges_fail_explicitly(self):
        for journey in ("", "Bad Name", "a" * 65, None):
            with self.subTest(journey=journey), self.assertRaises(ValueError):
                record_journey_check(journey=journey, scheduled_at=self.start, succeeded=True)
        for instant in (
            self.start.replace(tzinfo=None),
            self.start + timedelta(seconds=1),
            self.end + timedelta(minutes=5),
        ):
            with self.subTest(instant=instant), self.assertRaises(ValueError):
                record_journey_check(journey="profile-view", scheduled_at=instant, succeeded=True)
        with self.assertRaises(ValueError):
            record_journey_check(journey="profile-view", scheduled_at=self.start, succeeded=1)
        for start, end in (
            (self.start, self.start),
            (self.start + timedelta(minutes=1), self.end),
            (self.start, self.end + timedelta(minutes=5)),
        ):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                availability_summary(journey="profile-view", start=start, end=end)


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class AvailabilityConcurrencyTests(TransactionTestCase):
    def test_competing_results_cannot_replace_one_another(self):
        now = timezone.now()
        slot = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
        barrier = Barrier(2)

        def record(result):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    check = record_journey_check(
                        journey="profile-view", scheduled_at=slot, succeeded=result,
                    )
                    return "recorded", check.succeeded
                except CheckConflict:
                    return "conflict", None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(record, result) for result in (True, False)]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual([status for status, _ in outcomes], ["recorded", "conflict"])
        self.assertEqual(JourneyCheck.objects.filter(journey="profile-view", scheduled_at=slot).count(), 1)
