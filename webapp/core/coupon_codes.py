import re
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.coupon_calculation import ProfileCharge, calculate_profile_charge
from core.models import Coupon


class CouponCodeUnavailable(Exception):
    pass


class CouponDiscountUnavailable(Exception):
    pass


def normalize_coupon_code(value: object) -> str:
    if not isinstance(value, str):
        raise CouponCodeUnavailable("Coupon is unavailable.")
    code = value.strip()
    if not code.isascii():
        raise CouponCodeUnavailable("Coupon is unavailable.")
    code = code.upper()
    if re.fullmatch(r"[A-Z0-9](?:[A-Z0-9-]{0,62}[A-Z0-9])?", code) is None:
        raise CouponCodeUnavailable("Coupon is unavailable.")
    return code


def _validate_discount_configuration(
    fixed_discount_paise: int | None, percentage_discount: Decimal | None
) -> Decimal | None:
    if fixed_discount_paise is not None and percentage_discount is not None:
        raise ValueError("Only one coupon discount may be configured.")
    if fixed_discount_paise is not None and (
        type(fixed_discount_paise) is not int
        or not 0 <= fixed_discount_paise <= (1 << 63) - 1
    ):
        raise ValueError("Fixed discount must be a non-negative database integer.")
    if percentage_discount is not None:
        if (
            not isinstance(percentage_discount, Decimal)
            or not percentage_discount.is_finite()
            or not Decimal(0) <= percentage_discount <= Decimal(100)
        ):
            raise ValueError("Percentage discount must be a finite decimal from 0 to 100.")
        parts = percentage_discount.as_tuple()
        if not isinstance(parts.exponent, int):
            raise ValueError("Percentage discount must be finite.")
        if percentage_discount.is_zero():
            return Decimal(0)
        if parts.exponent < -4:
            if any(parts.digits[parts.exponent + 4:]):
                raise ValueError("Percentage discount supports at most four decimal places.")
            return Decimal((parts.sign, parts.digits[:parts.exponent + 4], -4))
    return percentage_discount


def create_internal_coupon(
    *, code: object, expires_at: datetime | None, usage_limit: int | None,
    all_customers: bool, operation_id: UUID, fixed_discount_paise: int | None = None,
    percentage_discount: Decimal | None = None,
) -> tuple[Coupon, bool]:
    """Create or retry a synthetic coupon without granting eligibility or authorizing payment."""
    if not isinstance(operation_id, UUID):
        raise ValueError("Coupon operation ID must be a UUID.")
    normalized = normalize_coupon_code(code)
    if expires_at is not None and (
        not isinstance(expires_at, datetime) or timezone.is_naive(expires_at)
    ):
        raise ValueError("Coupon expiry must be timezone-aware.")
    if usage_limit is not None and (
        type(usage_limit) is not int or not 0 <= usage_limit <= (1 << 63) - 1
    ):
        raise ValueError("Coupon usage limit must be a non-negative database integer.")
    if type(all_customers) is not bool:
        raise ValueError("Coupon eligibility scope must be true or false.")
    percentage_discount = _validate_discount_configuration(fixed_discount_paise, percentage_discount)
    try:
        with transaction.atomic():
            coupon, created = Coupon.objects.get_or_create(
                creation_operation_id=operation_id,
                defaults={
                    "code": normalized,
                    "expires_at": expires_at,
                    "usage_limit": usage_limit,
                    "all_customers": all_customers,
                    "fixed_discount_paise": fixed_discount_paise,
                    "percentage_discount": percentage_discount,
                },
            )
    except IntegrityError:
        if Coupon.objects.filter(code=normalized).exists():
            raise CouponCodeUnavailable("Coupon is unavailable.") from None
        raise
    if not created and (
        coupon.code != normalized
        or coupon.expires_at != expires_at
        or coupon.usage_limit != usage_limit
        or coupon.all_customers != all_customers
        or coupon.fixed_discount_paise != fixed_discount_paise
        or coupon.percentage_discount != percentage_discount
    ):
        raise CouponCodeUnavailable("Coupon is unavailable.")
    return coupon, created


def internal_coupon_discount_configuration(coupon: Coupon) -> tuple[int | None, Decimal | None]:
    """Validate stored synthetic discount configuration without authorizing its use."""
    if (
        not isinstance(coupon, Coupon)
        or coupon._state.adding
        or not isinstance(coupon.pk, UUID)
        or (coupon.fixed_discount_paise is None and coupon.percentage_discount is None)
    ):
        raise CouponDiscountUnavailable("Coupon discount is unavailable.")
    percentage = _validate_discount_configuration(
        coupon.fixed_discount_paise, coupon.percentage_discount
    )
    return coupon.fixed_discount_paise, percentage


def calculate_internal_coupon_discount(*, coupon_id: UUID, price_paise: int) -> ProfileCharge:
    """Calculate synthetic profile discount only, without checking eligibility or reserving."""
    if not isinstance(coupon_id, UUID):
        raise CouponDiscountUnavailable("Coupon discount is unavailable.")
    coupon = Coupon.objects.filter(pk=coupon_id).only(
        "fixed_discount_paise", "percentage_discount"
    ).first()
    if coupon is None:
        raise CouponDiscountUnavailable("Coupon discount is unavailable.")
    fixed, percentage = internal_coupon_discount_configuration(coupon)
    return calculate_profile_charge(
        price_paise,
        fixed_discount_paise=fixed,
        percentage_discount=percentage,
    )


def find_internal_coupon_by_code(value: object) -> UUID:
    """Resolve a synthetic code at a point in time, not an eligibility or reservation decision."""
    code = normalize_coupon_code(value)
    coupon_id = Coupon.objects.filter(code=code).values_list("pk", flat=True).first()
    if coupon_id is None:
        raise CouponCodeUnavailable("Coupon is unavailable.")
    return coupon_id
