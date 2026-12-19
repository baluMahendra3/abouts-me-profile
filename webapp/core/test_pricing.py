from datetime import datetime, timedelta, timezone as datetime_timezone
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from core.models import EconomyPrice
from core.pricing import (
    EconomyPriceUnavailable,
    calculate_checkout_breakdown,
    economy_price_at,
    evaluate_price_lock,
)


class EconomyPricingTests(TestCase):
    def test_initial_economy_price_is_database_backed(self):
        price = economy_price_at(timezone.now())
        self.assertEqual(price.amount_paise, 99900)
        self.assertEqual(EconomyPrice.objects.filter(pk=price.pk).count(), 1)

    def test_scheduled_price_applies_at_its_effective_instant(self):
        now = timezone.now()
        effective = now + timedelta(days=1)
        scheduled = EconomyPrice.objects.create(amount_paise=120000, effective_at=effective)
        self.assertEqual(economy_price_at(effective - timedelta(microseconds=1)).amount_paise, 99900)
        self.assertEqual(economy_price_at(effective).pk, scheduled.pk)

    def test_missing_history_and_invalid_times_fail_explicitly(self):
        first = EconomyPrice.objects.order_by("effective_at").first()
        with self.assertRaises(EconomyPriceUnavailable):
            economy_price_at(first.effective_at - timedelta(microseconds=1))
        for value in (None, "2026-01-01", datetime(2026, 1, 1)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                economy_price_at(value)

    def test_database_rejects_negative_prices_and_duplicate_effective_instants(self):
        instant = timezone.now() + timedelta(days=1)
        EconomyPrice.objects.create(amount_paise=99900, effective_at=instant)
        with self.assertRaises(IntegrityError), transaction.atomic():
            EconomyPrice.objects.create(amount_paise=500, effective_at=instant)
        with self.assertRaises(IntegrityError), transaction.atomic():
            EconomyPrice.objects.create(amount_paise=-1, effective_at=instant + timedelta(seconds=1))


class CheckoutBreakdownTests(SimpleTestCase):
    def test_fixed_coupon_does_not_discount_tax_or_other_fees(self):
        result = calculate_checkout_breakdown(
            profile_price_paise=99900, fixed_discount_paise=150000, percentage_discount=None,
            tax_paise=18000, domain_fee_paise=20000, processing_fee_paise=100, agent_fee_paise=200,
        )
        self.assertEqual(
            (result.profile_price_paise, result.discount_paise, result.profile_charge_paise),
            (99900, 99900, 0),
        )
        self.assertEqual(
            (result.tax_paise, result.domain_fee_paise, result.processing_fee_paise,
             result.agent_fee_paise, result.total_paise),
            (18000, 20000, 100, 200, 38300),
        )

    def test_percentage_coupon_and_zero_total_are_calculated_exactly(self):
        result = calculate_checkout_breakdown(
            profile_price_paise=99900, fixed_discount_paise=None,
            percentage_discount=Decimal("12.5"), tax_paise=15734, domain_fee_paise=0,
            processing_fee_paise=0, agent_fee_paise=0,
        )
        self.assertEqual(
            (result.discount_paise, result.profile_charge_paise, result.total_paise),
            (12488, 87412, 103146),
        )
        zero = calculate_checkout_breakdown(
            profile_price_paise=99900, fixed_discount_paise=99900, percentage_discount=None,
            tax_paise=0, domain_fee_paise=0, processing_fee_paise=0, agent_fee_paise=0,
        )
        self.assertEqual(zero.total_paise, 0)

    def test_invalid_fees_or_multiple_coupons_fail_explicitly(self):
        values = {
            "profile_price_paise": 99900,
            "fixed_discount_paise": None,
            "percentage_discount": None,
            "tax_paise": 0,
            "domain_fee_paise": 0,
            "processing_fee_paise": 0,
            "agent_fee_paise": 0,
        }
        for change in (
            {"tax_paise": -1},
            {"domain_fee_paise": True},
            {"processing_fee_paise": 1.5},
            {"agent_fee_paise": None},
            {"fixed_discount_paise": 1, "percentage_discount": Decimal("1")},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                calculate_checkout_breakdown(**{**values, **change})


class PriceLockTests(SimpleTestCase):
    def test_expiry_requires_reconfirmation_at_exactly_fifteen_minutes(self):
        displayed = datetime(2026, 12, 19, 9, tzinfo=datetime_timezone.utc)
        before = evaluate_price_lock(
            displayed_at=displayed, at=displayed + timedelta(minutes=15, microseconds=-1),
            payment_started_at=None,
        )
        self.assertTrue(before.may_start)
        self.assertFalse(before.requires_reconfirmation)
        expired = evaluate_price_lock(
            displayed_at=displayed, at=displayed + timedelta(minutes=15),
            payment_started_at=None,
        )
        self.assertFalse(expired.may_start)
        self.assertTrue(expired.requires_reconfirmation)

    def test_payment_started_before_expiry_keeps_its_locked_price(self):
        displayed = datetime(2026, 12, 19, 9, tzinfo=datetime_timezone.utc)
        state = evaluate_price_lock(
            displayed_at=displayed, at=displayed + timedelta(hours=1),
            payment_started_at=displayed + timedelta(minutes=14),
        )
        self.assertFalse(state.may_start)
        self.assertTrue(state.started_in_time)
        self.assertFalse(state.requires_reconfirmation)

    def test_lock_uses_elapsed_time_across_offset_changes(self):
        before_offset = datetime_timezone(timedelta(hours=-5))
        after_offset = datetime_timezone(timedelta(hours=-4))
        displayed = datetime(2026, 3, 8, 1, 55, tzinfo=before_offset)
        at_expiry = datetime(2026, 3, 8, 3, 10, tzinfo=after_offset)
        state = evaluate_price_lock(displayed_at=displayed, at=at_expiry, payment_started_at=None)
        self.assertFalse(state.may_start)
        self.assertTrue(state.requires_reconfirmation)

    def test_invalid_or_late_start_times_fail_explicitly(self):
        displayed = datetime(2026, 12, 19, 9, tzinfo=datetime_timezone.utc)
        for at, started in (
            (displayed - timedelta(seconds=1), None),
            (displayed + timedelta(minutes=20), displayed + timedelta(minutes=15)),
            (displayed + timedelta(minutes=10), displayed + timedelta(minutes=11)),
            (displayed + timedelta(minutes=10), displayed - timedelta(seconds=1)),
            (datetime(2026, 12, 19, 9), None),
            (displayed + timedelta(minutes=10), datetime(2026, 12, 19, 9, 5)),
        ):
            with self.subTest(at=at, started=started), self.assertRaises(ValueError):
                evaluate_price_lock(displayed_at=displayed, at=at, payment_started_at=started)
