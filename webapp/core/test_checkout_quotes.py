from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, IntegrityError, close_old_connections, connection, connections, transaction
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core.checkout_quotes import (
    QuoteConflict,
    create_internal_coupon_quote,
    create_internal_quote,
    internal_quote_state,
)
from core.coupon_calculation import CouponNotEligible
from core.coupon_codes import CouponCodeUnavailable, CouponDiscountUnavailable, create_internal_coupon
from core.coupon_reservations import reserve_coupon_use
from core.models import (
    Account,
    Coupon,
    CouponChargeBinding,
    CouponEligibleAccount,
    CouponReservation,
    EconomyPrice,
    InternalPriceQuote,
    Profile,
)


class InternalPriceQuoteTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.profile = Profile.objects.create(owner=self.owner)
        self.now = timezone.now()
        self.fees = {
            "tax_paise": 1000,
            "domain_fee_paise": 10,
            "processing_fee_paise": 20,
            "agent_fee_paise": 30,
        }

    def test_quote_records_price_total_and_fifteen_minute_window(self):
        with patch("core.checkout_quotes.timezone.now", return_value=self.now):
            quote, created = create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
            )
        self.assertTrue(created)
        self.assertEqual(
            (quote.profile_price_paise, quote.total_paise, quote.currency),
            (99900, 100960, "INR"),
        )
        self.assertEqual(quote.expires_at, self.now + timedelta(minutes=15))
        with patch("core.checkout_quotes.timezone.now", return_value=quote.expires_at):
            state = internal_quote_state(owner=self.owner, quote_id=quote.pk)
        self.assertTrue(state.requires_reconfirmation)
        self.assertFalse(state.may_start)

    def test_retry_keeps_old_quote_and_new_operation_uses_new_price(self):
        operation = uuid4()
        with patch("core.checkout_quotes.timezone.now", return_value=self.now):
            original, _ = create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation, **self.fees
            )
        later = self.now + timedelta(minutes=20)
        EconomyPrice.objects.create(amount_paise=120000, effective_at=later)
        with patch("core.checkout_quotes.timezone.now", return_value=later):
            retry, created = create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation, **self.fees
            )
            newer, _ = create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
            )
            state = internal_quote_state(owner=self.owner, quote_id=retry.pk)
        self.assertFalse(created)
        self.assertEqual((retry.pk, retry.profile_price_paise), (original.pk, 99900))
        self.assertTrue(state.requires_reconfirmation)
        self.assertEqual(newer.profile_price_paise, 120000)

    def test_owner_inputs_and_operation_reuse_are_checked(self):
        operation = uuid4()
        quote, _ = create_internal_quote(
            owner=self.owner, profile_id=self.profile.pk, operation_id=operation, **self.fees
        )
        with self.assertRaises(QuoteConflict):
            create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation,
                **{**self.fees, "tax_paise": 1001},
            )
        with self.assertRaises(ValueError):
            create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation,
                **{**self.fees, "tax_paise": True},
            )
        other = Account.objects.create()
        with self.assertRaises(QuoteConflict):
            internal_quote_state(owner=other, quote_id=quote.pk)
        with self.assertRaises(QuoteConflict):
            create_internal_quote(
                owner=other, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
            )
        self.assertEqual(InternalPriceQuote.objects.count(), 1)

    def test_corrupt_totals_and_out_of_range_amounts_fail_explicitly(self):
        quote, _ = create_internal_quote(
            owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
        )
        InternalPriceQuote.objects.filter(pk=quote.pk).update(total_paise=1)
        with self.assertRaises(QuoteConflict):
            internal_quote_state(owner=self.owner, quote_id=quote.pk)
        with self.assertRaises(ValueError):
            create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(),
                **{**self.fees, "tax_paise": 9223372036854775807},
            )
        self.assertEqual(InternalPriceQuote.objects.count(), 1)

    def test_inconsistent_quote_owner_is_rejected(self):
        quote, _ = create_internal_quote(
            owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
        )
        other = Account.objects.create()
        InternalPriceQuote.objects.filter(pk=quote.pk).update(owner=other)
        with self.assertRaises(QuoteConflict):
            internal_quote_state(owner=other, quote_id=quote.pk)

    def test_quote_write_failure_does_not_create_a_quote(self):
        with patch.object(QuerySet, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                create_internal_quote(
                    owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
                )
        self.assertFalse(InternalPriceQuote.objects.exists())


class InternalCouponQuoteTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.profile = Profile.objects.create(owner=self.owner)
        self.now = timezone.now()
        self.fees = {
            "tax_paise": 1000, "domain_fee_paise": 10,
            "processing_fee_paise": 20, "agent_fee_paise": 30,
        }
        self.coupon, _ = create_internal_coupon(
            code="SAVE-20", expires_at=self.now + timedelta(days=1), usage_limit=1,
            all_customers=True, operation_id=uuid4(), fixed_discount_paise=25000,
        )

    def quote(self, *, code="SAVE-20", operation_id=None, **fees):
        return create_internal_coupon_quote(
            owner=self.owner, profile_id=self.profile.pk, operation_id=operation_id or uuid4(),
            coupon_code=code, **(fees or self.fees),
        )

    def test_fixed_discount_affects_only_profile_charge_and_reserves_nothing(self):
        with patch("core.checkout_quotes.timezone.now", return_value=self.now):
            quote, created = self.quote(code=" save-20 ")
        self.assertTrue(created)
        self.assertEqual(
            (quote.profile_price_paise, quote.discount_paise, quote.total_paise),
            (99900, 25000, 75960),
        )
        self.assertEqual(quote.coupon_id, self.coupon.pk)
        self.assertEqual(quote.coupon_code_snapshot, "SAVE-20")
        self.assertEqual(quote.fixed_discount_paise_snapshot, 25000)
        self.assertEqual(quote.expires_at, self.now + timedelta(minutes=15))
        self.assertFalse(CouponReservation.objects.exists())
        self.assertFalse(CouponChargeBinding.objects.exists())

    def test_full_percentage_discount_does_not_remove_other_fees(self):
        coupon, _ = create_internal_coupon(
            code="FREE", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=uuid4(), percentage_discount=Decimal("100"),
        )
        quote, _ = self.quote(code="FREE")
        self.assertEqual(quote.coupon_id, coupon.pk)
        self.assertEqual((quote.discount_paise, quote.total_paise), (99900, 1060))
        free, _ = self.quote(
            code="FREE", tax_paise=0, domain_fee_paise=0,
            processing_fee_paise=0, agent_fee_paise=0,
        )
        self.assertEqual(free.total_paise, 0)
        self.assertFalse(CouponReservation.objects.exists())

    def test_fractional_percentage_and_oversized_fixed_discount(self):
        create_internal_coupon(
            code="FRACTION", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=uuid4(), percentage_discount=Decimal("12.5"),
        )
        fractional, _ = self.quote(code="FRACTION")
        self.assertEqual((fractional.discount_paise, fractional.total_paise), (12488, 88472))
        create_internal_coupon(
            code="LARGE", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=uuid4(), fixed_discount_paise=150000,
        )
        capped, _ = self.quote(code="LARGE")
        self.assertEqual((capped.discount_paise, capped.total_paise), (99900, 1060))
        self.assertFalse(CouponReservation.objects.exists())

    def test_coupon_quote_rejects_invalid_or_overflowing_fees(self):
        for tax in (True, -1, 1 << 63):
            with self.subTest(tax=tax), self.assertRaises(ValueError):
                self.quote(tax_paise=tax, domain_fee_paise=0, processing_fee_paise=0, agent_fee_paise=0)
        with self.assertRaises(ValueError):
            self.quote(
                tax_paise=(1 << 63) - 1, domain_fee_paise=0,
                processing_fee_paise=0, agent_fee_paise=0,
            )
        self.assertFalse(InternalPriceQuote.objects.exists())
        create_internal_coupon(
            code="FREE", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=uuid4(), percentage_discount=Decimal("100"),
        )
        maximum, _ = self.quote(
            code="FREE", tax_paise=(1 << 63) - 1, domain_fee_paise=0,
            processing_fee_paise=0, agent_fee_paise=0,
        )
        self.assertEqual(maximum.total_paise, (1 << 63) - 1)

    def test_retry_preserves_original_snapshot_after_price_or_coupon_changes(self):
        operation = uuid4()
        with patch("core.checkout_quotes.timezone.now", return_value=self.now):
            original, _ = self.quote(operation_id=operation)
        later = self.now + timedelta(minutes=20)
        self.coupon.code = "MOVED"
        self.coupon.fixed_discount_paise = 100
        self.coupon.save(update_fields=["code", "fixed_discount_paise"])
        EconomyPrice.objects.create(amount_paise=120000, effective_at=later)
        with patch("core.checkout_quotes.timezone.now", return_value=later):
            retry, created = self.quote(code="SAVE-20", operation_id=operation)
            newer, _ = self.quote(code="MOVED")
            state = internal_quote_state(owner=self.owner, quote_id=retry.pk)
        self.assertFalse(created)
        self.assertEqual(retry.pk, original.pk)
        self.assertEqual((retry.coupon_code_snapshot, retry.discount_paise), ("SAVE-20", 25000))
        self.assertEqual((newer.profile_price_paise, newer.discount_paise), (120000, 100))
        self.assertTrue(state.requires_reconfirmation)
        self.assertFalse(CouponReservation.objects.exists())

    def test_expiry_capacity_and_selected_account_are_checked_without_reserving(self):
        self.coupon.expires_at = self.now
        self.coupon.save(update_fields=["expires_at"])
        with patch("core.checkout_quotes.timezone.now", return_value=self.now):
            with self.assertRaises(CouponNotEligible):
                self.quote()
        self.coupon.expires_at = self.now + timedelta(days=1)
        self.coupon.all_customers = False
        self.coupon.save(update_fields=["expires_at", "all_customers"])
        with self.assertRaises(CouponNotEligible):
            self.quote()
        CouponEligibleAccount.objects.create(coupon=self.coupon, account=self.owner)
        quote, created = self.quote()
        self.assertTrue(created)
        self.assertEqual(quote.coupon_id, self.coupon.pk)
        self.assertFalse(CouponReservation.objects.exists())
        reserve_coupon_use(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=uuid4(),
        )
        with self.assertRaises(CouponNotEligible):
            self.quote()
        self.assertEqual(InternalPriceQuote.objects.count(), 1)
        self.assertEqual(CouponReservation.objects.count(), 1)

    def test_invalid_inputs_and_cross_type_operation_reuse_fail_closed(self):
        for code, error in (("bad code", CouponCodeUnavailable), ("MISSING", CouponCodeUnavailable)):
            with self.subTest(code=code), self.assertRaises(error):
                self.quote(code=code)
        Coupon.objects.create(code="UNCONFIGURED")
        with self.assertRaises(CouponDiscountUnavailable):
            self.quote(code="UNCONFIGURED")
        operation = uuid4()
        quote, _ = self.quote(operation_id=operation)
        with self.assertRaises(QuoteConflict):
            self.quote(code="OTHER", operation_id=operation)
        with self.assertRaises(QuoteConflict):
            self.quote(operation_id=operation, **{**self.fees, "tax_paise": 1001})
        with self.assertRaises(QuoteConflict):
            create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation, **self.fees
            )
        plain_operation = uuid4()
        create_internal_quote(
            owner=self.owner, profile_id=self.profile.pk, operation_id=plain_operation, **self.fees
        )
        with self.assertRaises(QuoteConflict):
            self.quote(operation_id=plain_operation)
        other = Account.objects.create()
        with self.assertRaises(QuoteConflict):
            internal_quote_state(owner=other, quote_id=quote.pk)
        self.assertEqual(InternalPriceQuote.objects.count(), 2)

    def test_corrupt_discount_and_database_failure_are_not_successful(self):
        quote, _ = self.quote()
        InternalPriceQuote.objects.filter(pk=quote.pk).update(discount_paise=1)
        with self.assertRaises(QuoteConflict):
            internal_quote_state(owner=self.owner, quote_id=quote.pk)
        invalid_code, _ = self.quote()
        InternalPriceQuote.objects.filter(pk=invalid_code.pk).update(coupon_code_snapshot="BAD CODE")
        with self.assertRaises(QuoteConflict):
            internal_quote_state(owner=self.owner, quote_id=invalid_code.pk)
        with patch.object(QuerySet, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                self.quote()
        self.assertEqual(InternalPriceQuote.objects.count(), 2)
        self.assertFalse(CouponReservation.objects.exists())

    def test_database_rejects_invalid_coupon_quote_shapes(self):
        quote, _ = self.quote()
        for changes in (
            {"coupon_code_snapshot": None},
            {"coupon_code_snapshot": "save-20"},
            {"percentage_discount_snapshot": Decimal("10")},
            {"discount_paise": 99901},
        ):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                InternalPriceQuote.objects.filter(pk=quote.pk).update(**changes)
        quote.refresh_from_db()
        self.assertEqual((quote.coupon_code_snapshot, quote.discount_paise), ("SAVE-20", 25000))


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class InternalPriceQuoteConcurrencyTests(TransactionTestCase):
    def setUp(self):
        EconomyPrice.objects.create(
            amount_paise=99900, effective_at=timezone.now() - timedelta(days=1)
        )

    def test_concurrent_coupon_quote_retries_share_one_snapshot(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        create_internal_coupon(
            code="SAVE-20", expires_at=None, usage_limit=1, all_customers=True,
            operation_id=uuid4(), fixed_discount_paise=25000,
        )
        operation = uuid4()
        barrier = Barrier(2)

        def create():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                quote, created = create_internal_coupon_quote(
                    owner=owner, profile_id=profile.pk, operation_id=operation,
                    coupon_code="SAVE-20", tax_paise=1000, domain_fee_paise=0,
                    processing_fee_paise=0, agent_fee_paise=0,
                )
                return quote.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create) for _ in range(2)]
            first, second = [future.result(timeout=30) for future in futures]
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(InternalPriceQuote.objects.count(), 1)
        self.assertFalse(CouponReservation.objects.exists())

    def test_concurrent_retries_create_one_quote(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        operation = uuid4()
        barrier = Barrier(2)

        def create():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                quote, created = create_internal_quote(
                    owner=owner, profile_id=profile.pk, operation_id=operation,
                    tax_paise=1000, domain_fee_paise=0, processing_fee_paise=0, agent_fee_paise=0,
                )
                return quote.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create) for _ in range(2)]
            first, second = [future.result(timeout=30) for future in futures]
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(InternalPriceQuote.objects.count(), 1)

    def test_operation_id_cannot_be_reused_across_profiles(self):
        owner = Account.objects.create()
        profiles = [Profile.objects.create(owner=owner) for _ in range(2)]
        operation = uuid4()
        barrier = Barrier(2)

        def create(profile_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    create_internal_quote(
                        owner=owner, profile_id=profile_id, operation_id=operation,
                        tax_paise=1000, domain_fee_paise=0, processing_fee_paise=0, agent_fee_paise=0,
                    )
                    return "created"
                except QuoteConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create, profile.pk) for profile in profiles]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(outcomes, ["created", "conflict"])
        self.assertEqual(InternalPriceQuote.objects.count(), 1)
