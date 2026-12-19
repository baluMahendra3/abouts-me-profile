from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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


@dataclass(frozen=True)
class PriceLockState:
    expires_at: datetime
    may_start: bool
    requires_reconfirmation: bool
    started_in_time: bool


def evaluate_price_lock(
    *, displayed_at: datetime, at: datetime, payment_started_at: datetime | None
) -> PriceLockState:
    """Evaluate supplied synthetic times; this does not establish a payment or a durable lock."""
    for value in (displayed_at, at, payment_started_at):
        if value is not None and (not isinstance(value, datetime) or timezone.is_naive(value)):
            raise ValueError("Price-lock times must be timezone-aware.")
    if not isinstance(displayed_at, datetime) or not isinstance(at, datetime):
        raise ValueError("Price-lock times must be timezone-aware.")
    displayed = displayed_at.astimezone(UTC)
    current = at.astimezone(UTC)
    expires = displayed + timedelta(minutes=15)
    if current < displayed:
        raise ValueError("Evaluation time cannot precede price display.")
    if payment_started_at is not None:
        started = payment_started_at.astimezone(UTC)
        if not displayed <= started < expires or started > current:
            raise ValueError("Payment must start within the confirmed price-lock window.")
        return PriceLockState(expires, False, False, True)
    may_start = current < expires
    return PriceLockState(expires, may_start, not may_start, False)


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
