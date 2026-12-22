from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from core.coupon_calculation import validate_coupon_eligibility
from core.coupon_codes import (
    CouponCodeUnavailable,
    internal_coupon_discount_configuration,
    normalize_coupon_code,
)
from core.models import (
    Account,
    Coupon,
    CouponChargeBinding,
    CouponEligibleAccount,
    CouponReservation,
    Profile,
)


class CouponConflict(Exception):
    pass


@dataclass(frozen=True)
class CouponChargeReservation:
    reservation: CouponReservation
    binding: CouponChargeBinding
    reservation_created: bool
    binding_created: bool


def validate_locked_coupon_eligibility(*, coupon: Coupon, owner_id: UUID, at: datetime) -> None:
    """Validate synthetic eligibility; the caller must lock the coupon in its transaction."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Coupon eligibility requires an outer transaction.")
    if (
        not isinstance(coupon, Coupon)
        or coupon._state.adding
        or not isinstance(coupon.pk, UUID)
        or not isinstance(owner_id, UUID)
    ):
        raise CouponConflict("Coupon reservation is unavailable or has changed.")
    eligible_accounts = None
    if not coupon.all_customers:
        eligible_accounts = (
            (owner_id,)
            if CouponEligibleAccount.objects.filter(coupon=coupon, account_id=owner_id).exists()
            else ()
        )
    validate_coupon_eligibility(
        at=at,
        expires_at=coupon.expires_at,
        usage_count=CouponReservation.objects.filter(coupon=coupon).count(),
        usage_limit=coupon.usage_limit,
        account_id=owner_id,
        eligible_accounts=eligible_accounts,
    )


def _matching_reservation(
    reservation: CouponReservation, *, coupon_id: UUID, owner_id: UUID, profile_id: UUID
) -> CouponReservation:
    if (
        reservation.coupon_id != coupon_id
        or reservation.owner_id != owner_id
        or reservation.profile_id != profile_id
    ):
        raise CouponConflict("Coupon reservation is unavailable or has changed.")
    return reservation


def reserve_coupon_use(
    *, coupon_id: UUID, owner: Account, profile_id: UUID, operation_id: UUID
) -> tuple[CouponReservation, bool]:
    """Reserve synthetic capacity only; this does not charge, consume or activate."""
    if not isinstance(operation_id, UUID):
        raise ValueError("Operation ID must be a UUID.")
    if (
        not isinstance(coupon_id, UUID)
        or not isinstance(profile_id, UUID)
        or not isinstance(owner, Account)
        or not isinstance(owner.pk, UUID)
    ):
        raise CouponConflict("Coupon reservation is unavailable or has changed.")
    owner_id = owner.pk
    with transaction.atomic():
        profile = (
            Profile.objects.select_for_update()
            .filter(pk=profile_id, owner_id=owner_id)
            .first()
        )
        coupon = Coupon.objects.select_for_update().filter(pk=coupon_id).first()
        if profile is None or coupon is None:
            raise CouponConflict("Coupon reservation is unavailable or has changed.")
        existing = CouponReservation.objects.filter(operation_id=operation_id).first()
        if existing is not None:
            return _matching_reservation(
                existing, coupon_id=coupon.pk, owner_id=owner_id, profile_id=profile.pk
            ), False
        validate_locked_coupon_eligibility(coupon=coupon, owner_id=owner_id, at=timezone.now())
        reservation, created = CouponReservation.objects.get_or_create(
            operation_id=operation_id,
            defaults={"coupon": coupon, "owner": owner, "profile": profile},
        )
        if not created:
            _matching_reservation(
                reservation, coupon_id=coupon.pk, owner_id=owner_id, profile_id=profile.pk
            )
        return reservation, created


def bind_coupon_charge(
    *, owner: Account, reservation_id: UUID, charge_reference: UUID
) -> tuple[CouponChargeBinding, bool]:
    """Bind synthetic capacity to one logical charge, not payment or activation."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Coupon charge binding requires an outer transaction.")
    if not isinstance(charge_reference, UUID):
        raise ValueError("Charge reference must be a UUID.")
    if (
        not isinstance(reservation_id, UUID)
        or not isinstance(owner, Account)
        or not isinstance(owner.pk, UUID)
    ):
        raise CouponConflict("Coupon reservation is unavailable or has changed.")
    with transaction.atomic():
        reservation = CouponReservation.objects.select_for_update().filter(
            pk=reservation_id, owner_id=owner.pk
        ).first()
        if reservation is None:
            raise CouponConflict("Coupon reservation is unavailable or has changed.")
        existing = CouponChargeBinding.objects.filter(reservation=reservation).first()
        if existing is not None:
            if existing.charge_reference != charge_reference:
                raise CouponConflict("Coupon reservation is unavailable or has changed.")
            return existing, False
        binding, created = CouponChargeBinding.objects.get_or_create(
            charge_reference=charge_reference, defaults={"reservation": reservation}
        )
        if not created and binding.reservation_id != reservation.pk:
            raise CouponConflict("Coupon reservation is unavailable or has changed.")
        return binding, created


def reserve_coupon_for_charge(
    *, coupon_id: UUID, owner: Account, profile_id: UUID, operation_id: UUID,
    charge_reference: UUID,
) -> CouponChargeReservation:
    """Reserve and bind synthetic capacity atomically, not a payment or activation."""
    if not isinstance(charge_reference, UUID):
        raise ValueError("Charge reference must be a UUID.")
    with transaction.atomic():
        reservation, reservation_created = reserve_coupon_use(
            coupon_id=coupon_id, owner=owner, profile_id=profile_id, operation_id=operation_id
        )
        binding, binding_created = bind_coupon_charge(
            owner=owner, reservation_id=reservation.pk, charge_reference=charge_reference
        )
        return CouponChargeReservation(
            reservation=reservation,
            binding=binding,
            reservation_created=reservation_created,
            binding_created=binding_created,
        )


def reserve_coupon_code_for_charge(
    *, code: object, owner: Account, profile_id: UUID, operation_id: UUID,
    charge_reference: UUID,
) -> CouponChargeReservation:
    """Resolve and reserve a synthetic code atomically, without charging or activating."""
    if not isinstance(operation_id, UUID):
        raise ValueError("Operation ID must be a UUID.")
    if not isinstance(charge_reference, UUID):
        raise ValueError("Charge reference must be a UUID.")
    if (
        not isinstance(profile_id, UUID)
        or not isinstance(owner, Account)
        or not isinstance(owner.pk, UUID)
    ):
        raise CouponConflict("Coupon reservation is unavailable or has changed.")
    normalized = normalize_coupon_code(code)
    with transaction.atomic():
        profile = (
            Profile.objects.select_for_update()
            .filter(pk=profile_id, owner_id=owner.pk)
            .first()
        )
        if profile is None:
            raise CouponConflict("Coupon reservation is unavailable or has changed.")
        coupon = Coupon.objects.select_for_update().filter(code=normalized).first()
        if coupon is None:
            raise CouponCodeUnavailable("Coupon is unavailable.")
        internal_coupon_discount_configuration(coupon)
        return reserve_coupon_for_charge(
            coupon_id=coupon.pk, owner=owner, profile_id=profile.pk,
            operation_id=operation_id, charge_reference=charge_reference,
        )
