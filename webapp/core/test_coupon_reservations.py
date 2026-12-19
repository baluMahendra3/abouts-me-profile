from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, IntegrityError, close_old_connections, connection, connections, transaction
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core.coupon_calculation import CouponNotEligible
from core.coupon_reservations import (
    CouponConflict,
    bind_coupon_charge,
    reserve_coupon_for_charge,
    reserve_coupon_use,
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


class CouponChargeBindingTransactionTests(TransactionTestCase):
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
