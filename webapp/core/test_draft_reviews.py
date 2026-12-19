from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import DatabaseError, close_old_connections, connection, connections
from django.db.models.query import QuerySet
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone as django_timezone

from core.draft_reviews import (
    DraftReviewConflict,
    DraftReviewReminderNotDue,
    drafts_due_for_reminder,
    drafts_due_for_review,
    extend_draft_review,
    initial_review_at,
    queue_review_reminder,
    review_at,
    review_reminder_is_current,
)
from core.drafts import create_draft
from core.models import Account, Draft, DraftReviewReminder


def utc(year, month, day, hour=0):
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


class InitialReviewDateTests(SimpleTestCase):
    def test_calendar_months_clamp_at_month_end_in_utc(self):
        examples = (
            (utc(2024, 1, 31, 15), utc(2024, 4, 30, 15)),
            (utc(2024, 11, 30, 15), utc(2025, 2, 28, 15)),
            (utc(2024, 2, 29, 15), utc(2024, 5, 29, 15)),
        )
        for created, expected in examples:
            with self.subTest(created=created):
                self.assertEqual(initial_review_at(created), expected)
        offset = timezone(timedelta(hours=5, minutes=30))
        created = datetime(2024, 2, 1, 0, 30, tzinfo=offset)
        self.assertEqual(initial_review_at(created), utc(2024, 4, 30, 19))

    def test_naive_dates_are_rejected(self):
        with self.assertRaises(ValueError):
            initial_review_at(datetime(2024, 1, 1))


class DraftReviewTests(TestCase):
    def make_draft(self, created):
        owner = Account.objects.create()
        draft = create_draft(
            owner=owner, content={"profile_type": "general", "title": "Synthetic"}
        )
        Draft.objects.filter(pk=draft.pk).update(created_at=created)
        draft.refresh_from_db()
        return draft

    def test_due_query_handles_month_end_and_exact_time(self):
        before = self.make_draft(utc(2024, 1, 29, 12))
        later = self.make_draft(utc(2024, 1, 30, 23))
        clamped = self.make_draft(utc(2024, 1, 31, 11))
        recent = self.make_draft(utc(2024, 2, 1, 0))

        due = {draft.pk for draft in drafts_due_for_review(at=utc(2024, 4, 30, 12))}
        self.assertEqual(due, {before.pk, clamped.pk})
        due = {draft.pk for draft in drafts_due_for_review(at=utc(2024, 4, 30, 23))}
        self.assertEqual(due, {before.pk, later.pk, clamped.pk})
        self.assertNotIn(recent.pk, due)
        self.assertEqual(Draft.objects.count(), 4)

    def test_due_query_matches_deadlines_across_year_and_leap_boundaries(self):
        created_dates = (
            utc(2023, 10, 31, 23), utc(2023, 11, 30, 12),
            utc(2023, 12, 31, 15), utc(2024, 1, 31, 15),
            utc(2024, 2, 29, 15),
        )
        drafts = [self.make_draft(created) for created in created_dates]
        for at in (
            utc(2024, 1, 31, 12), utc(2024, 2, 29, 12),
            utc(2024, 3, 31, 15), utc(2024, 4, 30, 15),
            utc(2024, 5, 29, 15),
        ):
            with self.subTest(at=at):
                expected = {
                    draft.pk for draft in drafts if initial_review_at(draft.created_at) <= at
                }
                self.assertEqual(
                    {draft.pk for draft in drafts_due_for_review(at=at)}, expected
                )

    def test_extension_is_persisted_without_changing_content_or_revision(self):
        draft = self.make_draft(utc(2024, 1, 31, 15))
        original_due = utc(2024, 4, 30, 15)
        new_due = utc(2024, 5, 10, 15)

        with patch("core.draft_reviews.timezone.now", return_value=utc(2024, 4, 30, 16)):
            extend_draft_review(
                draft_id=draft.pk, expected_review_at=original_due, new_review_at=new_due
            )
        draft.refresh_from_db()
        self.assertEqual(review_at(draft), new_due)
        self.assertEqual(draft.revision, 0)
        self.assertEqual(draft.content["title"], "Synthetic")
        self.assertEqual(list(drafts_due_for_review(at=utc(2024, 5, 10, 14))), [])
        self.assertEqual(
            [item.pk for item in drafts_due_for_review(at=new_due)], [draft.pk]
        )

    def test_stale_extension_and_shortening_do_not_overwrite_review_date(self):
        draft = self.make_draft(utc(2024, 1, 1))
        original_due = utc(2024, 4, 1)
        new_due = utc(2024, 5, 1)
        with patch("core.draft_reviews.timezone.now", return_value=utc(2024, 3, 1)):
            extend_draft_review(
                draft_id=draft.pk, expected_review_at=original_due, new_review_at=new_due
            )
            with self.assertRaises(DraftReviewConflict):
                extend_draft_review(
                    draft_id=draft.pk, expected_review_at=original_due,
                    new_review_at=utc(2024, 6, 1),
                )
            with self.assertRaises(ValidationError):
                extend_draft_review(
                    draft_id=draft.pk, expected_review_at=new_due,
                    new_review_at=original_due,
                )
        draft.refresh_from_db()
        self.assertEqual(review_at(draft), new_due)

    def test_extension_detects_another_update_between_read_and_write(self):
        draft = self.make_draft(utc(2024, 1, 1))
        original_due = utc(2024, 4, 1)
        concurrent_due = utc(2024, 5, 1)
        real_filter = Draft.objects.filter

        def change_before_update(*args, **kwargs):
            real_filter(pk=draft.pk).update(review_due_at=concurrent_due)
            return real_filter(*args, **kwargs)

        with patch("core.draft_reviews.timezone.now", return_value=utc(2024, 3, 1)):
            with patch.object(Draft.objects, "filter", side_effect=change_before_update):
                with self.assertRaises(DraftReviewConflict):
                    extend_draft_review(
                        draft_id=draft.pk, expected_review_at=original_due,
                        new_review_at=utc(2024, 6, 1),
                    )
        draft.refresh_from_db()
        self.assertEqual(review_at(draft), concurrent_due)

    def test_missing_draft_and_naive_dates_fail_explicitly(self):
        with self.assertRaises(DraftReviewConflict):
            extend_draft_review(
                draft_id=uuid4(), expected_review_at=utc(2024, 4, 1),
                new_review_at=utc(2024, 5, 1),
            )
        with self.assertRaises(ValueError):
            list(drafts_due_for_review(at=datetime(2024, 4, 1)))

    def test_extension_cannot_be_set_in_the_past(self):
        draft = self.make_draft(utc(2024, 1, 1))
        with patch("core.draft_reviews.timezone.now", return_value=utc(2024, 6, 1)):
            with self.assertRaises(ValidationError):
                extend_draft_review(
                    draft_id=draft.pk, expected_review_at=utc(2024, 4, 1),
                    new_review_at=utc(2024, 5, 1),
                )
        draft.refresh_from_db()
        self.assertIsNone(draft.review_due_at)

    def test_reminder_is_queued_once_in_the_seven_day_window(self):
        draft = self.make_draft(utc(2024, 1, 1))
        due = utc(2024, 4, 1)
        with self.assertRaises(DraftReviewReminderNotDue):
            queue_review_reminder(
                draft_id=draft.pk, expected_review_at=due, at=due - timedelta(days=7, seconds=1)
            )
        event, created = queue_review_reminder(
            draft_id=draft.pk, expected_review_at=due, at=due - timedelta(days=7)
        )
        retry, retried = queue_review_reminder(
            draft_id=draft.pk, expected_review_at=due, at=due - timedelta(days=6)
        )
        self.assertTrue(created)
        self.assertFalse(retried)
        self.assertEqual(event.pk, retry.pk)
        self.assertEqual(event.scheduled_for, due - timedelta(days=7))
        self.assertTrue(review_reminder_is_current(reminder_id=event.pk, at=due - timedelta(days=6)))
        self.assertFalse(review_reminder_is_current(reminder_id=event.pk, at=due))
        with self.assertRaises(DraftReviewReminderNotDue):
            queue_review_reminder(draft_id=draft.pk, expected_review_at=due, at=due)

    def test_reminder_candidates_respect_both_window_boundaries(self):
        now = utc(2024, 3, 25)
        expected = self.make_draft(utc(2024, 1, 1))
        due_now = self.make_draft(utc(2024, 1, 2))
        later = self.make_draft(utc(2024, 1, 3))
        legacy = self.make_draft(utc(2024, 1, 1))
        Draft.objects.filter(pk=expected.pk).update(review_due_at=now + timedelta(days=7))
        Draft.objects.filter(pk=due_now.pk).update(review_due_at=now)
        Draft.objects.filter(pk=later.pk).update(review_due_at=now + timedelta(days=7, seconds=1))
        self.assertEqual(
            {draft.pk for draft in drafts_due_for_reminder(at=now)}, {expected.pk, legacy.pk}
        )
        with self.assertRaises(ValueError):
            list(drafts_due_for_reminder(at=datetime(2024, 3, 25)))

    def test_extension_makes_old_reminder_stale_and_allows_a_new_one(self):
        draft = self.make_draft(utc(2024, 1, 1))
        old_due, new_due = utc(2024, 4, 1), utc(2024, 5, 1)
        old, _ = queue_review_reminder(
            draft_id=draft.pk, expected_review_at=old_due, at=old_due - timedelta(days=7)
        )
        with patch("core.draft_reviews.timezone.now", return_value=utc(2024, 3, 26)):
            extend_draft_review(draft_id=draft.pk, expected_review_at=old_due, new_review_at=new_due)
        self.assertFalse(review_reminder_is_current(reminder_id=old.pk, at=utc(2024, 3, 27)))
        with self.assertRaises(DraftReviewConflict):
            queue_review_reminder(
                draft_id=draft.pk, expected_review_at=old_due, at=old_due - timedelta(days=6)
            )
        new, created = queue_review_reminder(
            draft_id=draft.pk, expected_review_at=new_due, at=new_due - timedelta(days=7)
        )
        self.assertTrue(created)
        self.assertNotEqual(old.pk, new.pk)
        self.assertEqual(DraftReviewReminder.objects.filter(draft=draft).count(), 2)

    def test_reminder_missing_draft_or_naive_time_fails_explicitly(self):
        with self.assertRaises(DraftReviewConflict):
            queue_review_reminder(
                draft_id=uuid4(), expected_review_at=utc(2024, 4, 1), at=utc(2024, 3, 25)
            )
        with self.assertRaises(ValueError):
            queue_review_reminder(
                draft_id=uuid4(), expected_review_at=utc(2024, 4, 1), at=datetime(2024, 3, 25)
            )
        with self.assertRaises(DraftReviewConflict):
            review_reminder_is_current(reminder_id=uuid4(), at=utc(2024, 3, 25))

    def test_reminder_write_failure_is_not_reported_as_queued(self):
        draft = self.make_draft(utc(2024, 1, 1))
        with patch.object(QuerySet, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                queue_review_reminder(
                    draft_id=draft.pk, expected_review_at=utc(2024, 4, 1), at=utc(2024, 3, 25)
                )
        self.assertFalse(DraftReviewReminder.objects.exists())


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class DraftReviewReminderConcurrencyTests(TransactionTestCase):
    def test_concurrent_retries_queue_one_event(self):
        owner = Account.objects.create()
        draft = create_draft(owner=owner, content={"profile_type": "general"})
        now = django_timezone.now()
        due = now + timedelta(days=5)
        Draft.objects.filter(pk=draft.pk).update(review_due_at=due)
        barrier = Barrier(2)

        def queue():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                reminder, created = queue_review_reminder(
                    draft_id=draft.pk, expected_review_at=due, at=now
                )
                return reminder.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(queue) for _ in range(2)]
            first, second = [future.result(timeout=30) for future in futures]
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(DraftReviewReminder.objects.count(), 1)

    def test_concurrent_extension_never_makes_the_old_reminder_current(self):
        owner = Account.objects.create()
        draft = create_draft(owner=owner, content={"profile_type": "general"})
        now = django_timezone.now()
        due, new_due = now + timedelta(days=5), now + timedelta(days=15)
        Draft.objects.filter(pk=draft.pk).update(review_due_at=due)
        barrier = Barrier(2)

        def run(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    if action == "queue":
                        reminder, _ = queue_review_reminder(
                            draft_id=draft.pk, expected_review_at=due, at=now
                        )
                        return "queued", reminder.pk
                    extend_draft_review(
                        draft_id=draft.pk, expected_review_at=due, new_review_at=new_due
                    )
                    return "extended", None
                except DraftReviewConflict:
                    return "conflict", None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            queue_future = pool.submit(run, "queue")
            extend_future = pool.submit(run, "extend")
            queue_result = queue_future.result(timeout=30)
            extend_result = extend_future.result(timeout=30)
        self.assertEqual(extend_result[0], "extended")
        self.assertIn(queue_result[0], ("queued", "conflict"))
        if queue_result[0] == "queued":
            self.assertFalse(review_reminder_is_current(reminder_id=queue_result[1], at=now))
        else:
            self.assertFalse(DraftReviewReminder.objects.exists())
