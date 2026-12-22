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

from core.coupon_calculation import CouponNotEligible
from core.coupon_codes import CouponCodeUnavailable, CouponDiscountUnavailable, create_internal_coupon
from core.coupon_reservations import (
    CouponConflict,
    bind_coupon_charge,
    reserve_coupon_for_charge,
    reserve_coupon_code_for_charge,
    reserve_coupon_use,
    validate_locked_coupon_eligibility,
)
from core.models import (
    Account,
    Coupon,
    CouponChargeBinding,
    CouponEligibleAccount,
    CouponReservation,
    Profile,
)


class CouponReservationTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.profile = Profile.objects.create(owner=self.owner)
        self.coupon = Coupon.objects.create(
            expires_at=timezone.now() + timedelta(days=1), usage_limit=1, all_customers=True
        )

    def test_limit_counts_reservations_and_retry_is_idempotent(self):
        operation = uuid4()
        first, created = reserve_coupon_use(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=operation,
        )
        retry, retried = reserve_coupon_use(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=operation,
        )
        self.assertTrue(created)
        self.assertFalse(retried)
        self.assertEqual(first.pk, retry.pk)
        other_profile = Profile.objects.create(owner=self.owner)
        with self.assertRaises(CouponNotEligible):
            reserve_coupon_use(
                coupon_id=self.coupon.pk, owner=self.owner, profile_id=other_profile.pk,
                operation_id=uuid4(),
            )
        self.assertEqual(CouponReservation.objects.count(), 1)

    def test_selected_accounts_and_profile_ownership_are_enforced(self):
        self.coupon.all_customers = False
        self.coupon.save(update_fields=["all_customers"])
        with self.assertRaises(CouponNotEligible):
            reserve_coupon_use(
                coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
                operation_id=uuid4(),
            )
        CouponEligibleAccount.objects.create(coupon=self.coupon, account=self.owner)
        with self.assertRaises(CouponConflict):
            reserve_coupon_use(
                coupon_id=self.coupon.pk, owner=Account.objects.create(),
                profile_id=self.profile.pk, operation_id=uuid4(),
            )
        _, created = reserve_coupon_use(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=uuid4(),
        )
        self.assertTrue(created)

    def test_expiry_and_reused_operation_id_fail_closed(self):
        operation = uuid4()
        reserve_coupon_use(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=operation,
        )
        other_profile = Profile.objects.create(owner=self.owner)
        with self.assertRaises(CouponConflict):
            reserve_coupon_use(
                coupon_id=self.coupon.pk, owner=self.owner, profile_id=other_profile.pk,
                operation_id=operation,
            )
        self.coupon.expires_at = timezone.now()
        self.coupon.save(update_fields=["expires_at"])
        with self.assertRaises(CouponNotEligible):
            reserve_coupon_use(
                coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
                operation_id=uuid4(),
            )
        retry, created = reserve_coupon_use(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=operation,
        )
        self.assertFalse(created)
        self.assertEqual(retry.operation_id, operation)

    def test_database_failure_does_not_consume_capacity(self):
        with patch.object(QuerySet, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                reserve_coupon_use(
                    coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
                    operation_id=uuid4(),
                )
        self.assertFalse(CouponReservation.objects.exists())

    def test_missing_coupon_invalid_owner_and_operation_fail_explicitly(self):
        with self.assertRaises(CouponConflict):
            reserve_coupon_use(
                coupon_id=uuid4(), owner=self.owner, profile_id=self.profile.pk,
                operation_id=uuid4(),
            )
        with self.assertRaises(CouponConflict):
            reserve_coupon_use(
                coupon_id=self.coupon.pk, owner=Account(pk=None), profile_id=self.profile.pk,
                operation_id=uuid4(),
            )
        with self.assertRaises(ValueError):
            reserve_coupon_use(
                coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
                operation_id=None,
            )
        self.assertFalse(CouponReservation.objects.exists())

    def test_zero_limit_and_duplicate_eligibility_are_enforced(self):
        self.coupon.usage_limit = 0
        self.coupon.all_customers = False
        self.coupon.save(update_fields=["usage_limit", "all_customers"])
        CouponEligibleAccount.objects.create(coupon=self.coupon, account=self.owner)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CouponEligibleAccount.objects.create(coupon=self.coupon, account=self.owner)
        with self.assertRaises(CouponNotEligible):
            reserve_coupon_use(
                coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
                operation_id=uuid4(),
            )
        self.assertFalse(CouponReservation.objects.exists())

    def test_one_logical_charge_can_bind_only_one_reservation(self):
        first, _ = reserve_coupon_use(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=uuid4(),
        )
        other_coupon = Coupon.objects.create()
        second, _ = reserve_coupon_use(
            coupon_id=other_coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=uuid4(),
        )
        charge = uuid4()
        with transaction.atomic():
            binding, created = bind_coupon_charge(
                owner=self.owner, reservation_id=first.pk, charge_reference=charge
            )
            retry, retried = bind_coupon_charge(
                owner=self.owner, reservation_id=first.pk, charge_reference=charge
            )
        self.assertTrue(created)
        self.assertFalse(retried)
        self.assertEqual(binding.pk, retry.pk)
        with self.assertRaises(CouponConflict), transaction.atomic():
            bind_coupon_charge(owner=self.owner, reservation_id=second.pk, charge_reference=charge)
        with self.assertRaises(CouponConflict), transaction.atomic():
            bind_coupon_charge(owner=self.owner, reservation_id=first.pk, charge_reference=uuid4())
        self.assertEqual(CouponChargeBinding.objects.count(), 1)

    def test_binding_requires_owner_and_rolls_back_with_outer_transaction(self):
        reservation, _ = reserve_coupon_use(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=uuid4(),
        )
        with self.assertRaises(CouponConflict), transaction.atomic():
            bind_coupon_charge(
                owner=Account.objects.create(), reservation_id=reservation.pk,
                charge_reference=uuid4(),
            )
        with self.assertRaises(CouponConflict), transaction.atomic():
            bind_coupon_charge(
                owner=Account(pk=None), reservation_id=reservation.pk, charge_reference=uuid4()
            )
        with self.assertRaises(ValueError), transaction.atomic():
            bind_coupon_charge(
                owner=self.owner, reservation_id=reservation.pk, charge_reference=None
            )
        with self.assertRaisesMessage(RuntimeError, "synthetic"), transaction.atomic():
            bind_coupon_charge(
                owner=self.owner, reservation_id=reservation.pk, charge_reference=uuid4()
            )
            raise RuntimeError("synthetic")
        self.assertFalse(CouponChargeBinding.objects.exists())

    def test_binding_write_failure_is_not_reported_as_success(self):
        reservation, _ = reserve_coupon_use(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=uuid4(),
        )
        with patch.object(QuerySet, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"), transaction.atomic():
                bind_coupon_charge(
                    owner=self.owner, reservation_id=reservation.pk, charge_reference=uuid4()
                )
        self.assertFalse(CouponChargeBinding.objects.exists())

    def test_reserving_and_binding_retries_as_one_operation(self):
        operation, charge = uuid4(), uuid4()
        first = reserve_coupon_for_charge(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=operation, charge_reference=charge,
        )
        retry = reserve_coupon_for_charge(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=operation, charge_reference=charge,
        )
        self.assertTrue(first.reservation_created)
        self.assertTrue(first.binding_created)
        self.assertFalse(retry.reservation_created)
        self.assertFalse(retry.binding_created)
        self.assertEqual(first.reservation.pk, retry.reservation.pk)
        self.assertEqual(first.binding.pk, retry.binding.pk)

    def test_failed_binding_does_not_strand_new_capacity(self):
        charge = uuid4()
        reserve_coupon_for_charge(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=uuid4(), charge_reference=charge,
        )
        other = Coupon.objects.create(usage_limit=1)
        with self.assertRaises(CouponConflict):
            reserve_coupon_for_charge(
                coupon_id=other.pk, owner=self.owner, profile_id=self.profile.pk,
                operation_id=uuid4(), charge_reference=charge,
            )
        self.assertFalse(CouponReservation.objects.filter(coupon=other).exists())
        self.assertEqual(CouponChargeBinding.objects.count(), 1)

    def test_binding_error_rolls_back_new_reservation(self):
        with patch.object(CouponChargeBinding.objects, "get_or_create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                reserve_coupon_for_charge(
                    coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
                    operation_id=uuid4(), charge_reference=uuid4(),
                )
        self.assertFalse(CouponReservation.objects.exists())
        self.assertFalse(CouponChargeBinding.objects.exists())

    def test_conflicting_retry_preserves_existing_reservation_and_binding(self):
        operation, charge = uuid4(), uuid4()
        original = reserve_coupon_for_charge(
            coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
            operation_id=operation, charge_reference=charge,
        )
        with self.assertRaises(CouponConflict):
            reserve_coupon_for_charge(
                coupon_id=self.coupon.pk, owner=self.owner, profile_id=self.profile.pk,
                operation_id=operation, charge_reference=uuid4(),
            )
        self.assertTrue(CouponReservation.objects.filter(pk=original.reservation.pk).exists())
        self.assertEqual(
            CouponChargeBinding.objects.get(pk=original.binding.pk).charge_reference, charge
        )


class CouponCodeReservationTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.profile = Profile.objects.create(owner=self.owner)
        self.coupon, _ = create_internal_coupon(
            code="SAVE-20", expires_at=timezone.now() + timedelta(days=1),
            usage_limit=1, all_customers=True, operation_id=uuid4(), fixed_discount_paise=2000,
        )

    def reserve(self, *, code="SAVE-20", operation_id=None, charge_reference=None):
        return reserve_coupon_code_for_charge(
            code=code, owner=self.owner, profile_id=self.profile.pk,
            operation_id=operation_id or uuid4(), charge_reference=charge_reference or uuid4(),
        )

    def test_normalized_code_reserves_and_retries_without_a_charge(self):
        operation, charge = uuid4(), uuid4()
        first = self.reserve(code=" save-20 ", operation_id=operation, charge_reference=charge)
        retry = self.reserve(code="SAVE-20", operation_id=operation, charge_reference=charge)
        self.assertTrue(first.reservation_created)
        self.assertTrue(first.binding_created)
        self.assertFalse(retry.reservation_created)
        self.assertFalse(retry.binding_created)
        self.assertEqual(first.reservation.pk, retry.reservation.pk)
        self.assertEqual(first.binding.pk, retry.binding.pk)
        self.assertEqual(CouponReservation.objects.count(), 1)
        self.assertEqual(CouponChargeBinding.objects.count(), 1)

    def test_retry_after_expiry_is_not_a_fresh_eligibility_decision(self):
        operation, charge = uuid4(), uuid4()
        original = self.reserve(operation_id=operation, charge_reference=charge)
        self.coupon.expires_at = timezone.now()
        self.coupon.save(update_fields=["expires_at"])
        retry = self.reserve(operation_id=operation, charge_reference=charge)
        self.assertFalse(retry.reservation_created)
        self.assertEqual(retry.reservation.pk, original.reservation.pk)
        with self.assertRaises(CouponNotEligible):
            self.reserve()
        self.assertEqual(CouponReservation.objects.count(), 1)

    def test_code_change_does_not_duplicate_an_existing_reservation(self):
        operation, charge = uuid4(), uuid4()
        original = self.reserve(operation_id=operation, charge_reference=charge)
        self.coupon.code = "MOVED"
        self.coupon.save(update_fields=["code"])
        with self.assertRaises(CouponCodeUnavailable):
            self.reserve(operation_id=operation, charge_reference=charge)
        retry = self.reserve(code="MOVED", operation_id=operation, charge_reference=charge)
        self.assertFalse(retry.reservation_created)
        self.assertEqual(retry.reservation.pk, original.reservation.pk)
        self.assertEqual(CouponReservation.objects.count(), 1)

    def test_unknown_invalid_and_unconfigured_codes_do_not_reserve(self):
        Coupon.objects.create(code="UNCONFIGURED")
        for code, error in (
            ("UNKNOWN", CouponCodeUnavailable),
            ("bad code", CouponCodeUnavailable),
            ("UNCONFIGURED", CouponDiscountUnavailable),
        ):
            with self.subTest(code=code), self.assertRaises(error):
                self.reserve(code=code)
        self.assertFalse(CouponReservation.objects.exists())
        self.assertFalse(CouponChargeBinding.objects.exists())

    def test_expiry_limit_and_account_eligibility_are_enforced(self):
        self.coupon.expires_at = timezone.now()
        self.coupon.save(update_fields=["expires_at"])
        with self.assertRaises(CouponNotEligible):
            self.reserve()
        self.coupon.expires_at = timezone.now() + timedelta(days=1)
        self.coupon.all_customers = False
        self.coupon.save(update_fields=["expires_at", "all_customers"])
        with self.assertRaises(CouponNotEligible):
            self.reserve()
        CouponEligibleAccount.objects.create(coupon=self.coupon, account=self.owner)
        self.reserve()
        other_profile = Profile.objects.create(owner=self.owner)
        with self.assertRaises(CouponNotEligible):
            reserve_coupon_code_for_charge(
                code="SAVE-20", owner=self.owner, profile_id=other_profile.pk,
                operation_id=uuid4(), charge_reference=uuid4(),
            )
        self.assertEqual(CouponReservation.objects.count(), 1)

    def test_unowned_profile_and_conflicting_retries_fail_closed(self):
        operation, charge = uuid4(), uuid4()
        original = self.reserve(operation_id=operation, charge_reference=charge)
        other, _ = create_internal_coupon(
            code="OTHER", expires_at=None, usage_limit=None, all_customers=True,
            operation_id=uuid4(), fixed_discount_paise=100,
        )
        with self.assertRaises(CouponConflict):
            self.reserve(code=other.code, operation_id=operation, charge_reference=charge)
        with self.assertRaises(CouponConflict):
            self.reserve(operation_id=operation, charge_reference=uuid4())
        with self.assertRaises(CouponConflict):
            reserve_coupon_code_for_charge(
                code="SAVE-20", owner=Account.objects.create(), profile_id=self.profile.pk,
                operation_id=uuid4(), charge_reference=uuid4(),
            )
        self.assertEqual(CouponReservation.objects.count(), 1)
        self.assertEqual(CouponChargeBinding.objects.get().pk, original.binding.pk)

    def test_binding_failure_rolls_back_capacity(self):
        with patch.object(CouponChargeBinding.objects, "get_or_create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                self.reserve()
        self.assertFalse(CouponReservation.objects.exists())
        self.assertFalse(CouponChargeBinding.objects.exists())

    def test_coupon_lookup_database_failure_is_not_reported_as_unavailable(self):
        with patch.object(Coupon.objects, "select_for_update", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                self.reserve()
        self.assertFalse(CouponReservation.objects.exists())
        self.assertFalse(CouponChargeBinding.objects.exists())

    def test_invalid_operation_and_charge_references_are_rejected(self):
        for operation, charge in ((None, uuid4()), (uuid4(), None)):
            with self.subTest(operation=operation, charge=charge), self.assertRaises(ValueError):
                reserve_coupon_code_for_charge(
                    code="SAVE-20", owner=self.owner, profile_id=self.profile.pk,
                    operation_id=operation, charge_reference=charge,
                )
        self.assertFalse(CouponReservation.objects.exists())

    def test_invalid_owner_and_profile_are_rejected(self):
        for owner, profile_id in ((Account(pk=None), self.profile.pk), (self.owner, None)):
            with self.subTest(owner=owner.pk, profile_id=profile_id), self.assertRaises(CouponConflict):
                reserve_coupon_code_for_charge(
                    code="SAVE-20", owner=owner, profile_id=profile_id,
                    operation_id=uuid4(), charge_reference=uuid4(),
                )
        self.assertFalse(CouponReservation.objects.exists())


class CouponChargeBindingTransactionTests(TransactionTestCase):
    def test_locked_eligibility_requires_a_transaction_and_persisted_coupon(self):
        coupon = Coupon.objects.create()
        owner = Account.objects.create()
        with self.assertRaisesMessage(RuntimeError, "outer transaction"):
            validate_locked_coupon_eligibility(coupon=coupon, owner_id=owner.pk, at=timezone.now())
        with transaction.atomic():
            with self.assertRaises(CouponConflict):
                validate_locked_coupon_eligibility(
                    coupon=Coupon(), owner_id=owner.pk, at=timezone.now()
                )

    def test_binding_requires_an_outer_transaction(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        coupon = Coupon.objects.create()
        reservation, _ = reserve_coupon_use(
            coupon_id=coupon.pk, owner=owner, profile_id=profile.pk, operation_id=uuid4()
        )
        with self.assertRaisesMessage(RuntimeError, "outer transaction"):
            bind_coupon_charge(
                owner=owner, reservation_id=reservation.pk, charge_reference=uuid4()
            )
        self.assertFalse(CouponChargeBinding.objects.exists())


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class CouponReservationConcurrencyTests(TransactionTestCase):
    def test_competing_code_reservations_cannot_exceed_one_use(self):
        owner = Account.objects.create()
        profiles = [Profile.objects.create(owner=owner) for _ in range(2)]
        coupon, _ = create_internal_coupon(
            code="SAVE-20", expires_at=None, usage_limit=1, all_customers=True,
            operation_id=uuid4(), fixed_discount_paise=2000,
        )
        barrier = Barrier(2)

        def reserve(profile_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    reserve_coupon_code_for_charge(
                        code="save-20", owner=owner, profile_id=profile_id,
                        operation_id=uuid4(), charge_reference=uuid4(),
                    )
                    return "reserved"
                except CouponNotEligible:
                    return "unavailable"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve, profile.pk) for profile in profiles]
            self.assertCountEqual(
                [future.result(timeout=30) for future in futures], ["reserved", "unavailable"]
            )
        self.assertEqual(CouponReservation.objects.filter(coupon=coupon).count(), 1)
        self.assertEqual(CouponChargeBinding.objects.count(), 1)

    def test_concurrent_code_retries_share_one_reservation_and_binding(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        create_internal_coupon(
            code="SAVE-20", expires_at=None, usage_limit=1, all_customers=True,
            operation_id=uuid4(), percentage_discount=Decimal("10"),
        )
        operation, charge = uuid4(), uuid4()
        barrier = Barrier(2)

        def reserve():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                result = reserve_coupon_code_for_charge(
                    code="SAVE-20", owner=owner, profile_id=profile.pk,
                    operation_id=operation, charge_reference=charge,
                )
                return result.reservation.pk, result.binding.pk, result.reservation_created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve) for _ in range(2)]
            first, second = [future.result(timeout=30) for future in futures]
        self.assertEqual(first[:2], second[:2])
        self.assertCountEqual([first[2], second[2]], [True, False])
        self.assertEqual(CouponReservation.objects.count(), 1)
        self.assertEqual(CouponChargeBinding.objects.count(), 1)

    def test_competing_profiles_cannot_exceed_one_use(self):
        owner = Account.objects.create()
        profiles = [Profile.objects.create(owner=owner) for _ in range(2)]
        coupon = Coupon.objects.create(usage_limit=1, all_customers=True)
        barrier = Barrier(2)

        def reserve(profile_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    reserve_coupon_use(
                        coupon_id=coupon.pk, owner=owner, profile_id=profile_id,
                        operation_id=uuid4(),
                    )
                    return "reserved"
                except CouponNotEligible:
                    return "unavailable"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve, profile.pk) for profile in profiles]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(outcomes, ["reserved", "unavailable"])
        self.assertEqual(CouponReservation.objects.filter(coupon=coupon).count(), 1)

    def test_concurrent_retries_share_one_reservation(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        coupon = Coupon.objects.create(usage_limit=1, all_customers=True)
        operation = uuid4()
        barrier = Barrier(2)

        def reserve():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                reservation, created = reserve_coupon_use(
                    coupon_id=coupon.pk, owner=owner, profile_id=profile.pk,
                    operation_id=operation,
                )
                return reservation.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve) for _ in range(2)]
            first, second = [future.result(timeout=30) for future in futures]
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(CouponReservation.objects.count(), 1)

    def test_operation_id_cannot_be_reused_across_coupons(self):
        owner = Account.objects.create()
        profiles = [Profile.objects.create(owner=owner) for _ in range(2)]
        coupons = [Coupon.objects.create(all_customers=True) for _ in range(2)]
        operation = uuid4()
        barrier = Barrier(2)

        def reserve(index):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    reserve_coupon_use(
                        coupon_id=coupons[index].pk, owner=owner,
                        profile_id=profiles[index].pk, operation_id=operation,
                    )
                    return "reserved"
                except CouponConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve, index) for index in range(2)]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(outcomes, ["reserved", "conflict"])
        self.assertEqual(CouponReservation.objects.filter(operation_id=operation).count(), 1)

    def test_competing_coupon_bindings_cannot_share_a_charge(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        coupons = [Coupon.objects.create() for _ in range(2)]
        reservations = [
            reserve_coupon_use(
                coupon_id=coupon.pk, owner=owner, profile_id=profile.pk, operation_id=uuid4()
            )[0]
            for coupon in coupons
        ]
        charge = uuid4()
        barrier = Barrier(2)

        def bind(reservation_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    with transaction.atomic():
                        bind_coupon_charge(
                            owner=owner, reservation_id=reservation_id, charge_reference=charge
                        )
                    return "bound"
                except CouponConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(bind, reservation.pk) for reservation in reservations]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(outcomes, ["bound", "conflict"])
        self.assertEqual(CouponChargeBinding.objects.filter(charge_reference=charge).count(), 1)

    def test_competing_atomic_reservations_do_not_strand_losing_capacity(self):
        owner = Account.objects.create()
        profiles = [Profile.objects.create(owner=owner) for _ in range(2)]
        coupons = [Coupon.objects.create(usage_limit=1) for _ in range(2)]
        charge = uuid4()
        barrier = Barrier(2)

        def reserve(index):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    reserve_coupon_for_charge(
                        coupon_id=coupons[index].pk, owner=owner, profile_id=profiles[index].pk,
                        operation_id=uuid4(), charge_reference=charge,
                    )
                    return "reserved"
                except CouponConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve, index) for index in range(2)]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(outcomes, ["reserved", "conflict"])
        self.assertEqual(CouponReservation.objects.count(), 1)
        self.assertEqual(CouponChargeBinding.objects.filter(charge_reference=charge).count(), 1)
