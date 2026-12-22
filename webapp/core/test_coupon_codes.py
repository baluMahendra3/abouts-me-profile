from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, IntegrityError, close_old_connections, connection, connections, transaction
from django.db.models.query import QuerySet
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone

from core.coupon_calculation import CouponNotEligible
from core.coupon_codes import (
    CouponCodeUnavailable,
    CouponDiscountUnavailable,
    calculate_internal_coupon_discount,
    create_internal_coupon,
    find_internal_coupon_by_code,
    internal_coupon_discount_configuration,
    normalize_coupon_code,
)
from core.coupon_reservations import reserve_coupon_use
from core.models import Account, Coupon, CouponReservation, Profile


class CouponCodeNormalizationTests(SimpleTestCase):
    def test_normalizes_ascii_case_and_outer_whitespace(self):
        self.assertEqual(normalize_coupon_code("  save-20  "), "SAVE-20")
        self.assertEqual(normalize_coupon_code("a"), "A")
        self.assertEqual(normalize_coupon_code("a" * 64), "A" * 64)

    def test_rejects_malformed_codes_without_echoing_them(self):
        for value in (None, "", " ", "-SAVE", "SAVE-", "SAVE CODE", "a" * 65, "S\u00c4VE"):
            with self.subTest(value=value), self.assertRaises(CouponCodeUnavailable) as error:
                normalize_coupon_code(value)
            self.assertEqual(str(error.exception), "Coupon is unavailable.")


class CouponCodeLookupTests(TestCase):
    def test_create_normalizes_code_and_rejects_duplicates(self):
        expiry = timezone.now() + timedelta(days=1)
        operation = uuid4()
        coupon, created = create_internal_coupon(
            code=" save-20 ", expires_at=expiry, usage_limit=3, all_customers=False,
            operation_id=operation,
        )
        self.assertTrue(created)
        self.assertEqual(
            (coupon.code, coupon.expires_at, coupon.usage_limit, coupon.all_customers),
            ("SAVE-20", expiry, 3, False),
        )
        retry, retried = create_internal_coupon(
            code="SAVE-20", expires_at=expiry, usage_limit=3, all_customers=False,
            operation_id=operation,
        )
        self.assertFalse(retried)
        self.assertEqual(retry.pk, coupon.pk)
        with self.assertRaises(CouponCodeUnavailable):
            create_internal_coupon(
                code="SAVE-20", expires_at=None, usage_limit=None, all_customers=True,
                operation_id=uuid4(),
            )
        with self.assertRaises(CouponCodeUnavailable):
            create_internal_coupon(
                code="DIFFERENT", expires_at=expiry, usage_limit=3, all_customers=False,
                operation_id=operation,
            )
        with self.assertRaises(CouponCodeUnavailable):
            create_internal_coupon(
                code="SAVE-20", expires_at=expiry, usage_limit=4, all_customers=False,
                operation_id=operation,
            )
        self.assertEqual(Coupon.objects.count(), 1)
        coupon.refresh_from_db()
        self.assertEqual((coupon.expires_at, coupon.usage_limit, coupon.all_customers), (expiry, 3, False))

    def test_create_rejects_invalid_configuration_without_writing(self):
        cases = (
            {"code": "bad code", "expires_at": None, "usage_limit": None, "all_customers": True},
            {"code": "VALID", "expires_at": None, "usage_limit": -1, "all_customers": True},
            {"code": "VALID", "expires_at": None, "usage_limit": True, "all_customers": True},
            {"code": "VALID", "expires_at": None, "usage_limit": 1 << 63, "all_customers": True},
            {"code": "VALID", "expires_at": None, "usage_limit": None, "all_customers": 1},
            {"code": "VALID", "expires_at": datetime(2026, 1, 1), "usage_limit": None, "all_customers": True},
        )
        for data in cases:
            with self.subTest(data=data), self.assertRaises((CouponCodeUnavailable, ValueError)):
                create_internal_coupon(operation_id=uuid4(), **data)
        with self.assertRaises(ValueError):
            create_internal_coupon(
                code="VALID", expires_at=None, usage_limit=None, all_customers=True,
                operation_id=None,
            )
        self.assertFalse(Coupon.objects.exists())

    def test_create_accepts_maximum_supported_usage_limit(self):
        coupon, created = create_internal_coupon(
            code="MAX", expires_at=None, usage_limit=(1 << 63) - 1, all_customers=True,
            operation_id=uuid4(),
        )
        self.assertTrue(created)
        self.assertEqual(coupon.usage_limit, (1 << 63) - 1)

    def test_fixed_discount_configuration_and_idempotent_retry(self):
        operation = uuid4()
        coupon, created = create_internal_coupon(
            code="FIXED", expires_at=None, usage_limit=2, all_customers=True,
            operation_id=operation, fixed_discount_paise=25000,
        )
        self.assertTrue(created)
        retry, retried = create_internal_coupon(
            code="fixed", expires_at=None, usage_limit=2, all_customers=True,
            operation_id=operation, fixed_discount_paise=25000,
        )
        self.assertFalse(retried)
        self.assertEqual(retry.pk, coupon.pk)
        charge = calculate_internal_coupon_discount(coupon_id=coupon.pk, price_paise=99900)
        self.assertEqual((charge.discount_paise, charge.charge_paise), (25000, 74900))
        capped = calculate_internal_coupon_discount(coupon_id=coupon.pk, price_paise=100)
        self.assertEqual((capped.discount_paise, capped.charge_paise), (100, 0))
        with self.assertRaises(CouponCodeUnavailable):
            create_internal_coupon(
                code="FIXED", expires_at=None, usage_limit=2, all_customers=True,
                operation_id=operation, fixed_discount_paise=25001,
            )
        self.assertFalse(CouponReservation.objects.exists())

    def test_percentage_discount_uses_existing_rounding_and_can_be_free(self):
        operation = uuid4()
        coupon, _ = create_internal_coupon(
            code="PERCENT", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=operation, percentage_discount=Decimal("12.50000"),
        )
        retry, retried = create_internal_coupon(
            code="PERCENT", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=operation, percentage_discount=Decimal("12.5"),
        )
        self.assertFalse(retried)
        self.assertEqual(retry.pk, coupon.pk)
        charge = calculate_internal_coupon_discount(coupon_id=coupon.pk, price_paise=99900)
        self.assertEqual((charge.discount_paise, charge.charge_paise), (12488, 87412))
        free, _ = create_internal_coupon(
            code="FREE", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=uuid4(), percentage_discount=Decimal("100"),
        )
        charge = calculate_internal_coupon_discount(coupon_id=free.pk, price_paise=99900)
        self.assertEqual(charge.charge_paise, 0)
        self.assertFalse(CouponReservation.objects.exists())

    def test_zero_with_extreme_decimal_exponent_is_stored_safely(self):
        coupon, _ = create_internal_coupon(
            code="ZERO", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=uuid4(), percentage_discount=Decimal("0E-1000000"),
        )
        self.assertGreaterEqual(coupon.percentage_discount.as_tuple().exponent, -4)
        coupon.refresh_from_db()
        self.assertEqual(coupon.percentage_discount, Decimal(0))
        charge = calculate_internal_coupon_discount(coupon_id=coupon.pk, price_paise=500)
        self.assertEqual((charge.discount_paise, charge.charge_paise), (0, 500))

    def test_percentage_precision_and_fixed_amount_boundaries(self):
        precise, _ = create_internal_coupon(
            code="PRECISE", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=uuid4(), percentage_discount=Decimal("0.0001"),
        )
        charge = calculate_internal_coupon_discount(
            coupon_id=precise.pk, price_paise=100000000
        )
        self.assertEqual((charge.discount_paise, charge.charge_paise), (100, 99999900))
        maximum, _ = create_internal_coupon(
            code="MAX-FIXED", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=uuid4(), fixed_discount_paise=(1 << 63) - 1,
        )
        charge = calculate_internal_coupon_discount(coupon_id=maximum.pk, price_paise=100)
        self.assertEqual((charge.discount_paise, charge.charge_paise), (100, 0))

    def test_invalid_discount_configuration_is_rejected_without_writing(self):
        cases = (
            {"fixed_discount_paise": -1},
            {"fixed_discount_paise": True},
            {"fixed_discount_paise": 1 << 63},
            {"percentage_discount": 10},
            {"percentage_discount": Decimal("NaN")},
            {"percentage_discount": Decimal("Infinity")},
            {"percentage_discount": Decimal("-0.0001")},
            {"percentage_discount": Decimal("100.0001")},
            {"percentage_discount": Decimal("0.00001")},
            {"percentage_discount": Decimal("1E-1000000")},
            {"fixed_discount_paise": 1, "percentage_discount": Decimal("1")},
        )
        for config in cases:
            with self.subTest(config=config), self.assertRaises(ValueError):
                create_internal_coupon(
                    code="INVALID", expires_at=None, usage_limit=None, all_customers=True,
                    operation_id=uuid4(), **config,
                )
        self.assertFalse(Coupon.objects.exists())

    def test_unconfigured_and_missing_discount_are_not_treated_as_free(self):
        coupon = Coupon.objects.create()
        for coupon_id in (coupon.pk, uuid4(), None):
            with self.subTest(coupon_id=coupon_id), self.assertRaises(CouponDiscountUnavailable):
                calculate_internal_coupon_discount(coupon_id=coupon_id, price_paise=99900)
        with self.assertRaises(CouponDiscountUnavailable):
            internal_coupon_discount_configuration(Coupon(fixed_discount_paise=100))

    def test_database_rejects_conflicting_and_out_of_range_discounts(self):
        for values in (
            {"fixed_discount_paise": 1, "percentage_discount": Decimal("1")},
            {"fixed_discount_paise": -1},
            {"percentage_discount": Decimal("-0.01")},
            {"percentage_discount": Decimal("100.01")},
        ):
            with self.subTest(values=values), self.assertRaises(IntegrityError), transaction.atomic():
                Coupon.objects.create(**values)

    def test_unrelated_integrity_errors_are_not_hidden(self):
        with patch.object(QuerySet, "create", side_effect=IntegrityError("synthetic")):
            with self.assertRaisesMessage(IntegrityError, "synthetic"):
                create_internal_coupon(
                    code="SAVE-20", expires_at=None, usage_limit=None, all_customers=True,
                    operation_id=uuid4(),
                )

    def test_lookup_is_case_insensitive_and_does_not_reserve_or_authorize(self):
        coupon = Coupon.objects.create(
            code="SAVE-20", expires_at=timezone.now() - timedelta(seconds=1),
            fixed_discount_paise=100,
        )
        self.assertEqual(find_internal_coupon_by_code(" save-20 "), coupon.pk)
        charge = calculate_internal_coupon_discount(coupon_id=coupon.pk, price_paise=500)
        self.assertEqual(charge.charge_paise, 400)
        self.assertFalse(CouponReservation.objects.exists())
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        with self.assertRaises(CouponNotEligible):
            reserve_coupon_use(
                coupon_id=coupon.pk, owner=owner, profile_id=profile.pk, operation_id=uuid4()
            )
        self.assertFalse(CouponReservation.objects.exists())

    def test_unknown_codes_and_legacy_coupons_fail_generically(self):
        Coupon.objects.create()
        Coupon.objects.create()
        with self.assertRaises(CouponCodeUnavailable) as error:
            find_internal_coupon_by_code("MISSING")
        self.assertEqual(str(error.exception), "Coupon is unavailable.")
        self.assertEqual(Coupon.objects.filter(code__isnull=True).count(), 2)

    def test_lookup_database_failure_is_not_reported_as_unavailability(self):
        with patch.object(QuerySet, "first", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                find_internal_coupon_by_code("SAVE-20")
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                calculate_internal_coupon_discount(coupon_id=uuid4(), price_paise=100)

    def test_database_enforces_unique_canonical_codes(self):
        operation = uuid4()
        Coupon.objects.create(code="SAVE-20", creation_operation_id=operation)
        for code in ("SAVE-20", "save-20", ""):
            with self.subTest(code=code), self.assertRaises(IntegrityError), transaction.atomic():
                Coupon.objects.create(code=code)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Coupon.objects.create(code="OTHER", creation_operation_id=operation)


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class CouponCodeConcurrencyTests(TransactionTestCase):
    def test_conflicting_discount_retries_do_not_overwrite_configuration(self):
        barrier = Barrier(2)
        operation = uuid4()

        def create(config):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    create_internal_coupon(
                        code="SAVE-20", expires_at=None, usage_limit=1,
                        all_customers=True, operation_id=operation, **config,
                    )
                    return "created"
                except CouponCodeUnavailable:
                    return "unavailable"
            finally:
                connections["default"].close()

        configs = ({"fixed_discount_paise": 100}, {"percentage_discount": Decimal("20")})
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create, config) for config in configs]
            self.assertCountEqual(
                [future.result(timeout=30) for future in futures], ["created", "unavailable"]
            )
        coupon = Coupon.objects.get(code="SAVE-20")
        self.assertIn(
            (coupon.fixed_discount_paise, coupon.percentage_discount),
            ((100, None), (None, Decimal("20"))),
        )

    def test_concurrent_retries_share_one_creation(self):
        barrier = Barrier(2)
        operation = uuid4()

        def create():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                coupon, created = create_internal_coupon(
                    code="SAVE-20", expires_at=None, usage_limit=1,
                    all_customers=True, operation_id=operation,
                )
                return coupon.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create) for _ in range(2)]
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual(results[0][0], results[1][0])
        self.assertCountEqual([created for _, created in results], [True, False])
        self.assertEqual(Coupon.objects.filter(code="SAVE-20").count(), 1)

    def test_competing_creations_have_one_winner(self):
        barrier = Barrier(2)

        def create(code):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    create_internal_coupon(
                        code=code, expires_at=None, usage_limit=1, all_customers=True,
                        operation_id=uuid4(),
                    )
                    return "created"
                except CouponCodeUnavailable:
                    return "unavailable"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create, code) for code in ("save-20", "SAVE-20")]
            self.assertCountEqual(
                [future.result(timeout=30) for future in futures], ["created", "unavailable"]
            )
        self.assertEqual(Coupon.objects.filter(code="SAVE-20").count(), 1)
