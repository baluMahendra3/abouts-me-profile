from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
from uuid import uuid4

from django.test import SimpleTestCase

from core.coupon_calculation import (
    CouponNotEligible,
    calculate_profile_charge,
    validate_coupon_eligibility,
)


class CouponCalculationTests(SimpleTestCase):
    def test_fixed_discount_applies_only_to_the_profile_charge(self):
        result = calculate_profile_charge(99900, fixed_discount_paise=25000)
        self.assertEqual(
            (result.price_paise, result.discount_paise, result.charge_paise),
            (99900, 25000, 74900),
        )

    def test_fixed_discount_cannot_create_credit(self):
        result = calculate_profile_charge(99900, fixed_discount_paise=150000)
        self.assertEqual((result.discount_paise, result.charge_paise), (99900, 0))

    def test_percentage_supports_fractional_percent_and_half_paise(self):
        with localcontext() as context:
            context.prec = 2
            result = calculate_profile_charge(101, percentage_discount=Decimal("50"))
            self.assertEqual((result.discount_paise, result.charge_paise), (51, 50))
            result = calculate_profile_charge(99900, percentage_discount=Decimal("12.5"))
            self.assertEqual((result.discount_paise, result.charge_paise), (12488, 87412))
            result = calculate_profile_charge(1, percentage_discount=Decimal("49.99"))
            self.assertEqual((result.discount_paise, result.charge_paise), (0, 1))

    def test_zero_and_full_percentage_discounts(self):
        for percentage, expected in ((Decimal("0"), 500), (Decimal("100"), 0)):
            with self.subTest(percentage=percentage):
                result = calculate_profile_charge(500, percentage_discount=percentage)
                self.assertEqual(result.charge_paise, expected)

    def test_no_coupon_leaves_price_unchanged(self):
        result = calculate_profile_charge(500)
        self.assertEqual((result.discount_paise, result.charge_paise), (0, 500))

    def test_rejects_multiple_or_invalid_discounts(self):
        invalid = (
            {"fixed_discount_paise": 0, "percentage_discount": Decimal("0")},
            {"fixed_discount_paise": -1},
            {"fixed_discount_paise": True},
            {"fixed_discount_paise": 1.5},
            {"percentage_discount": Decimal("-0.01")},
            {"percentage_discount": Decimal("100.01")},
            {"percentage_discount": Decimal("NaN")},
            {"percentage_discount": Decimal("Infinity")},
            {"percentage_discount": 10},
        )
        for kwargs in invalid:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                calculate_profile_charge(500, **kwargs)

    def test_rejects_invalid_price(self):
        for price in (-1, True, 1.5, "500"):
            with self.subTest(price=price), self.assertRaises(ValueError):
                calculate_profile_charge(price)


class CouponEligibilityTests(SimpleTestCase):
    def setUp(self):
        self.account = uuid4()
        self.now = datetime(2026, 12, 19, tzinfo=timezone.utc)
        self.rules = {
            "at": self.now,
            "expires_at": self.now + timedelta(days=1),
            "usage_count": 1,
            "usage_limit": 2,
            "account_id": self.account,
            "eligible_accounts": {self.account},
        }

    def test_selected_account_is_eligible_before_expiry_and_limit(self):
        self.assertIsNone(validate_coupon_eligibility(**self.rules))
        self.assertIsNone(validate_coupon_eligibility(**{**self.rules, "eligible_accounts": None}))
        self.assertIsNone(
            validate_coupon_eligibility(
                **{**self.rules, "expires_at": None, "usage_limit": None}
            )
        )

    def test_expiry_limit_and_account_selection_fail_closed(self):
        for change in (
            {"expires_at": self.now},
            {"usage_count": 2},
            {"usage_count": 0, "usage_limit": 0},
            {"eligible_accounts": set()},
            {"account_id": uuid4()},
        ):
            with self.subTest(change=change), self.assertRaises(CouponNotEligible):
                validate_coupon_eligibility(**{**self.rules, **change})

    def test_invalid_facts_are_rejected(self):
        for change in (
            {"at": datetime(2026, 12, 19)},
            {"expires_at": datetime(2026, 12, 20)},
            {"usage_count": -1},
            {"usage_count": True},
            {"usage_limit": -1},
            {"usage_limit": True},
            {"account_id": None},
            {"eligible_accounts": {"not-a-uuid"}},
            {"eligible_accounts": ""},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_coupon_eligibility(**{**self.rules, **change})
