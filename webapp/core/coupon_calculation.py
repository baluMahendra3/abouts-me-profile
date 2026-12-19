from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class ProfileCharge:
    price_paise: int
    discount_paise: int
    charge_paise: int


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
