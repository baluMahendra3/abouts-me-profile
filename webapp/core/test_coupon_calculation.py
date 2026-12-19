from decimal import Decimal, localcontext

from django.test import SimpleTestCase

from core.coupon_calculation import calculate_profile_charge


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
