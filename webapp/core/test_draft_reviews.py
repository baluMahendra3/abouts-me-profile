from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from core.draft_reviews import (
    DraftReviewConflict,
    drafts_due_for_review,
    extend_draft_review,
    initial_review_at,
    review_at,
)
from core.drafts import create_draft
from core.models import Account, Draft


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
