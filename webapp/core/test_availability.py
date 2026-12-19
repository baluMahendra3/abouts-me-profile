from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone as datetime_timezone
from fractions import Fraction
from threading import Barrier, Event
from unittest import skipUnless
from unittest.mock import patch

from django.db import DatabaseError, close_old_connections, connection, connections
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core.availability import (
    CheckConflict,
    availability_summary,
    configure_journey_monitor,
    process_journey_checks,
    record_journey_check,
)
from core.models import JourneyCheck, JourneyFailureAlert, JourneyMonitor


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

    def test_two_failures_create_one_undelivered_alert_until_recovery(self):
        configure_journey_monitor(journey="profile-view", start=self.start)
        for index, result in enumerate((True, False, False, False, True, False, False)):
            record_journey_check(
                journey="profile-view", scheduled_at=self.start + timedelta(minutes=5 * index),
                succeeded=result,
            )
        result = process_journey_checks(journey="profile-view")
        self.assertEqual(result.processed, 7)
        alerts = list(JourneyFailureAlert.objects.order_by("triggered_at"))
        self.assertEqual(
            [alert.triggered_at for alert in alerts],
            [self.start + timedelta(minutes=10), self.start + timedelta(minutes=30)],
        )
        self.assertTrue(all(alert.delivered_at is None for alert in alerts))
        self.assertEqual(process_journey_checks(journey="profile-view").processed, 0)
        self.assertEqual(JourneyFailureAlert.objects.count(), 2)

    def test_out_of_order_results_wait_for_the_missing_slot(self):
        configure_journey_monitor(journey="profile-view", start=self.start)
        for index in (0, 2):
            record_journey_check(
                journey="profile-view", scheduled_at=self.start + timedelta(minutes=5 * index),
                succeeded=False,
            )
        first = process_journey_checks(journey="profile-view")
        self.assertEqual((first.processed, first.next_slot), (1, self.start + timedelta(minutes=5)))
        self.assertTrue(first.waiting_for_check)
        self.assertFalse(JourneyFailureAlert.objects.exists())
        record_journey_check(
            journey="profile-view", scheduled_at=self.start + timedelta(minutes=5), succeeded=False,
        )
        self.assertEqual(process_journey_checks(journey="profile-view").processed, 2)
        self.assertEqual(
            JourneyFailureAlert.objects.get().triggered_at, self.start + timedelta(minutes=5)
        )

    def test_alert_write_failure_does_not_advance_the_cursor(self):
        configure_journey_monitor(journey="profile-view", start=self.start)
        for index in range(2):
            record_journey_check(
                journey="profile-view", scheduled_at=self.start + timedelta(minutes=5 * index),
                succeeded=False,
            )
        with patch.object(JourneyFailureAlert.objects, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                process_journey_checks(journey="profile-view")
        self.assertFalse(JourneyFailureAlert.objects.exists())
        self.assertEqual(process_journey_checks(journey="profile-view").processed, 2)
        self.assertEqual(JourneyFailureAlert.objects.count(), 1)

    def test_configuration_rejects_conflicting_or_missing_journeys(self):
        configure_journey_monitor(journey="profile-view", start=self.start)
        configure_journey_monitor(journey="profile-view", start=self.start)
        with self.assertRaises(CheckConflict):
            configure_journey_monitor(
                journey="profile-view", start=self.start + timedelta(minutes=5)
            )
        with self.assertRaises(CheckConflict):
            process_journey_checks(journey="unknown")

    def test_processing_is_bounded_and_can_resume_without_duplicate_alerts(self):
        start = self.end - timedelta(minutes=5 * 289)
        configure_journey_monitor(journey="profile-view", start=start)
        JourneyCheck.objects.bulk_create(
            [
                JourneyCheck(
                    journey="profile-view", scheduled_at=start + timedelta(minutes=5 * index),
                    succeeded=False,
                )
                for index in range(289)
            ]
        )
        first = process_journey_checks(journey="profile-view")
        self.assertEqual(first.processed, 288)
        self.assertTrue(first.more_ready)
        self.assertFalse(first.waiting_for_check)
        second = process_journey_checks(journey="profile-view")
        self.assertEqual(second.processed, 1)
        self.assertFalse(second.more_ready)
        self.assertEqual(JourneyFailureAlert.objects.count(), 1)

    def test_future_stored_checks_do_not_advance_the_cursor(self):
        future = self.end + timedelta(minutes=5)
        monitor = configure_journey_monitor(journey="profile-view", start=self.start)
        JourneyMonitor.objects.filter(pk=monitor.pk).update(next_slot=future)
        JourneyCheck.objects.create(journey="profile-view", scheduled_at=future, succeeded=False)
        result = process_journey_checks(journey="profile-view")
        self.assertEqual((result.processed, result.next_slot), (0, future))
        self.assertFalse(result.waiting_for_check)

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

    def test_concurrent_processing_creates_one_alert(self):
        now = timezone.now()
        end = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
        start = end - timedelta(minutes=10)
        configure_journey_monitor(journey="profile-view", start=start)
        for index in range(2):
            record_journey_check(
                journey="profile-view", scheduled_at=start + timedelta(minutes=5 * index),
                succeeded=False,
            )
        barrier = Barrier(2)

        def process():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return process_journey_checks(journey="profile-view").processed
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(process) for _ in range(2)]
            counts = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(counts, [2, 0])
        self.assertEqual(JourneyFailureAlert.objects.count(), 1)

    def test_check_arriving_during_processing_is_reported_as_ready(self):
        now = timezone.now()
        end = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
        start = end - timedelta(minutes=5)
        configure_journey_monitor(journey="profile-view", start=start)
        gap_seen, check_recorded = Event(), Event()
        original_first = QuerySet.first

        def pause_at_gap(queryset):
            result = original_first(queryset)
            if queryset.model is JourneyCheck and result is None and not gap_seen.is_set():
                gap_seen.set()
                if not check_recorded.wait(timeout=10):
                    raise TimeoutError("Check was not recorded.")
            return result

        def process():
            close_old_connections()
            try:
                return process_journey_checks(journey="profile-view")
            finally:
                connections["default"].close()

        with patch.object(QuerySet, "first", pause_at_gap), ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(process)
            try:
                self.assertTrue(gap_seen.wait(timeout=10))
                record_journey_check(journey="profile-view", scheduled_at=start, succeeded=True)
            finally:
                check_recorded.set()
            result = future.result(timeout=30)
        self.assertEqual(result.processed, 0)
        self.assertTrue(result.more_ready)
        self.assertFalse(result.waiting_for_check)
        self.assertEqual(process_journey_checks(journey="profile-view").processed, 1)
