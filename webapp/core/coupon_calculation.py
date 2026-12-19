from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.utils import timezone


class CouponNotEligible(Exception):
    pass


@dataclass(frozen=True)
class ProfileCharge:
    price_paise: int
    discount_paise: int
    charge_paise: int


def validate_coupon_eligibility(
    *, at: datetime, expires_at: datetime | None, usage_count: int,
    usage_limit: int | None, account_id: UUID, eligible_accounts: Collection[UUID] | None,
) -> None:
    """Check trusted facts only; this does not reserve or consume a coupon."""
    if not isinstance(at, datetime) or timezone.is_naive(at):
        raise ValueError("Eligibility time must be timezone-aware.")
    if expires_at is not None and (
        not isinstance(expires_at, datetime) or timezone.is_naive(expires_at)
    ):
        raise ValueError("Coupon expiry must be timezone-aware.")
    if type(usage_count) is not int or usage_count < 0:
        raise ValueError("Coupon usage count must be a non-negative integer.")
    if usage_limit is not None and (type(usage_limit) is not int or usage_limit < 0):
        raise ValueError("Coupon usage limit must be a non-negative integer.")
    if not isinstance(account_id, UUID):
        raise ValueError("Coupon account must be a UUID.")
    if eligible_accounts is not None and (
        isinstance(eligible_accounts, (str, bytes))
        or not isinstance(eligible_accounts, Collection)
        or any(not isinstance(item, UUID) for item in eligible_accounts)
    ):
        raise ValueError("Eligible accounts must be a collection of UUIDs.")
    if (
        (expires_at is not None and at >= expires_at)
        or (usage_limit is not None and usage_count >= usage_limit)
        or (eligible_accounts is not None and account_id not in eligible_accounts)
    ):
        raise CouponNotEligible("Coupon is unavailable.")


def calculate_profile_charge(
    price_paise: int, *, fixed_discount_paise: int | None = None,
    percentage_discount: Decimal | None = None,
) -> ProfileCharge:
    """Calculate a provisional profile-only charge, not coupon eligibility or tax."""
    if type(price_paise) is not int or price_paise < 0:
        raise ValueError("Profile price must be a non-negative integer number of paise.")
    if fixed_discount_paise is not None and percentage_discount is not None:
        raise ValueError("Only one coupon discount may be applied.")

    discount = 0
    if fixed_discount_paise is not None:
        if type(fixed_discount_paise) is not int or fixed_discount_paise < 0:
            raise ValueError("Fixed discount must be a non-negative integer number of paise.")
        discount = min(price_paise, fixed_discount_paise)
    elif percentage_discount is not None:
        if (
            not isinstance(percentage_discount, Decimal)
            or not percentage_discount.is_finite()
            or not Decimal(0) <= percentage_discount <= Decimal(100)
        ):
            raise ValueError("Percentage discount must be a finite decimal from 0 to 100.")
        numerator, denominator = percentage_discount.as_integer_ratio()
        denominator *= 100
        discount, remainder = divmod(price_paise * numerator, denominator)
        if remainder * 2 >= denominator:
            discount += 1

    return ProfileCharge(price_paise, discount, price_paise - discount)
