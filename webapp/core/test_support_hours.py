from datetime import date, datetime, timedelta, timezone

from django.test import SimpleTestCase

from core.support_hours import response_deadline


IST = timezone(timedelta(hours=5, minutes=30))


class SupportHoursTests(SimpleTestCase):
    def test_deadline_counts_only_open_hours(self):
        opened = datetime(2026, 12, 18, 17, tzinfo=IST)
        expected = datetime(2026, 12, 22, 17, tzinfo=IST)
        self.assertEqual(response_deadline(opened_at=opened, holidays=set()), expected)

    def test_weekends_holidays_and_closing_time_are_excluded(self):
        opened = datetime(2026, 12, 18, 17, tzinfo=IST)
        expected = datetime(2026, 12, 23, 17, tzinfo=IST)
        self.assertEqual(
            response_deadline(opened_at=opened, holidays={date(2026, 12, 21)}), expected
        )
        closed = datetime(2026, 12, 18, 18, tzinfo=IST)
        self.assertEqual(
            response_deadline(opened_at=closed, holidays=set()),
            datetime(2026, 12, 22, 18, tzinfo=IST),
        )

    def test_naive_times_and_invalid_holiday_entries_fail(self):
        with self.assertRaises(ValueError):
            response_deadline(opened_at=datetime(2026, 12, 18), holidays=set())
        with self.assertRaises(ValueError):
            response_deadline(
                opened_at=datetime(2026, 12, 18, tzinfo=IST),
                holidays={datetime(2026, 12, 21)},
            )
        with self.assertRaises(ValueError):
            response_deadline(opened_at=datetime(2026, 12, 18, tzinfo=IST), holidays=None)

    def test_timezone_conversion_and_year_boundary(self):
        opened_utc = datetime(2026, 12, 30, 11, 30, tzinfo=timezone.utc)
        holidays = {date(2026, 12, 31), date(2027, 1, 1)}
        self.assertEqual(
            response_deadline(opened_at=opened_utc, holidays=holidays),
            datetime(2027, 1, 5, 11, 30, tzinfo=timezone.utc),
        )
