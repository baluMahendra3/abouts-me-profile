from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.utils import timezone

from core.coupon_calculation import calculate_profile_charge
from core.models import EconomyPrice


class EconomyPriceUnavailable(Exception):
    pass


@dataclass(frozen=True)
class CheckoutBreakdown:
    profile_price_paise: int
    discount_paise: int
    profile_charge_paise: int
    tax_paise: int
    domain_fee_paise: int
    processing_fee_paise: int
    agent_fee_paise: int
    total_paise: int


def calculate_checkout_breakdown(
    *, profile_price_paise: int, fixed_discount_paise: int | None,
    percentage_discount: Decimal | None, tax_paise: int, domain_fee_paise: int,
    processing_fee_paise: int, agent_fee_paise: int,
) -> CheckoutBreakdown:
    """Sum supplied synthetic amounts; this does not calculate tax or authorize payment."""
    for name, value in (
        ("Tax", tax_paise),
        ("Domain fee", domain_fee_paise),
        ("Processing fee", processing_fee_paise),
        ("Agent fee", agent_fee_paise),
    ):
        if type(value) is not int or value < 0:
            raise ValueError(f"{name} must be a non-negative integer number of paise.")
    profile = calculate_profile_charge(
        profile_price_paise,
        fixed_discount_paise=fixed_discount_paise,
        percentage_discount=percentage_discount,
    )
    return CheckoutBreakdown(
        profile_price_paise=profile.price_paise,
        discount_paise=profile.discount_paise,
        profile_charge_paise=profile.charge_paise,
        tax_paise=tax_paise,
        domain_fee_paise=domain_fee_paise,
        processing_fee_paise=processing_fee_paise,
        agent_fee_paise=agent_fee_paise,
        total_paise=(
            profile.charge_paise + tax_paise + domain_fee_paise + processing_fee_paise
            + agent_fee_paise
        ),
    )


def economy_price_at(instant: datetime) -> EconomyPrice:
    """Return a historical profile price, not a quote, tax calculation or authorization."""
    if not isinstance(instant, datetime) or timezone.is_naive(instant):
        raise ValueError("Price lookup requires a timezone-aware datetime.")
    price = EconomyPrice.objects.filter(effective_at__lte=instant).order_by("-effective_at").first()
    if price is None:
        raise EconomyPriceUnavailable("No Economy price is available for this time.")
    return price
