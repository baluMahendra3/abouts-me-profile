from uuid import UUID

from django.db import transaction
from django.utils import timezone

from core.coupon_codes import (
    CouponCodeUnavailable,
    internal_coupon_discount_configuration,
    normalize_coupon_code,
)
from core.coupon_reservations import validate_locked_coupon_eligibility
from core.models import Account, Coupon, InternalPriceQuote, Profile
from core.pricing import PriceLockState, calculate_checkout_breakdown, economy_price_at, evaluate_price_lock


MAX_DATABASE_AMOUNT = 9223372036854775807


class QuoteConflict(Exception):
    pass


def _owner_id(owner: Account) -> UUID:
    if not isinstance(owner, Account) or not isinstance(owner.pk, UUID):
        raise QuoteConflict("Price quote is unavailable or has changed.")
    return owner.pk


def _validated_quote(quote: InternalPriceQuote) -> None:
    if quote.profile.owner_id != quote.owner_id:
        raise QuoteConflict("Price quote is unavailable or has changed.")
    if quote.coupon_id is None:
        if (
            quote.coupon_code_snapshot is not None
            or quote.fixed_discount_paise_snapshot is not None
            or quote.percentage_discount_snapshot is not None
            or quote.discount_paise != 0
        ):
            raise QuoteConflict("Price quote is unavailable or has changed.")
    else:
        if (
            quote.coupon_code_snapshot is None
            or (quote.fixed_discount_paise_snapshot is None)
            == (quote.percentage_discount_snapshot is None)
        ):
            raise QuoteConflict("Price quote is unavailable or has changed.")
        try:
            if normalize_coupon_code(quote.coupon_code_snapshot) != quote.coupon_code_snapshot:
                raise QuoteConflict("Price quote is unavailable or has changed.")
        except CouponCodeUnavailable:
            raise QuoteConflict("Price quote is unavailable or has changed.") from None
    breakdown = calculate_checkout_breakdown(
        profile_price_paise=quote.profile_price_paise,
        fixed_discount_paise=quote.fixed_discount_paise_snapshot,
        percentage_discount=quote.percentage_discount_snapshot,
        tax_paise=quote.tax_paise,
        domain_fee_paise=quote.domain_fee_paise,
        processing_fee_paise=quote.processing_fee_paise,
        agent_fee_paise=quote.agent_fee_paise,
    )
    window = evaluate_price_lock(
        displayed_at=quote.displayed_at, at=quote.displayed_at, payment_started_at=None
    )
    if (
        quote.currency != "INR"
        or quote.discount_paise != breakdown.discount_paise
        or quote.total_paise != breakdown.total_paise
        or quote.total_paise > MAX_DATABASE_AMOUNT
        or quote.expires_at != window.expires_at
    ):
        raise QuoteConflict("Price quote is unavailable or has changed.")


def _matching_quote(
    quote: InternalPriceQuote, *, owner_id: UUID, profile_id: UUID,
    fees: tuple[int, int, int, int], coupon_code: str | None = None,
) -> InternalPriceQuote:
    if (
        quote.owner_id != owner_id
        or quote.profile_id != profile_id
        or quote.coupon_code_snapshot != coupon_code
        or (quote.tax_paise, quote.domain_fee_paise, quote.processing_fee_paise, quote.agent_fee_paise)
        != fees
    ):
        raise QuoteConflict("Price quote is unavailable or has changed.")
    _validated_quote(quote)
    return quote


def _validated_fees(
    *, tax_paise: int, domain_fee_paise: int, processing_fee_paise: int, agent_fee_paise: int
) -> tuple[int, int, int, int]:
    calculate_checkout_breakdown(
        profile_price_paise=0, fixed_discount_paise=None, percentage_discount=None,
        tax_paise=tax_paise, domain_fee_paise=domain_fee_paise,
        processing_fee_paise=processing_fee_paise, agent_fee_paise=agent_fee_paise,
    )
    return tax_paise, domain_fee_paise, processing_fee_paise, agent_fee_paise


def create_internal_quote(
    *, owner: Account, profile_id: UUID, operation_id: UUID, tax_paise: int,
    domain_fee_paise: int, processing_fee_paise: int, agent_fee_paise: int,
) -> tuple[InternalPriceQuote, bool]:
    """Create a synthetic no-coupon quote; this does not authorize or start a payment."""
    if not isinstance(operation_id, UUID):
        raise ValueError("Operation ID must be a UUID.")
    owner_id = _owner_id(owner)
    if not isinstance(profile_id, UUID):
        raise QuoteConflict("Price quote is unavailable or has changed.")
    fees = _validated_fees(
        tax_paise=tax_paise, domain_fee_paise=domain_fee_paise,
        processing_fee_paise=processing_fee_paise, agent_fee_paise=agent_fee_paise,
    )
    with transaction.atomic():
        profile = Profile.objects.select_for_update().filter(pk=profile_id, owner_id=owner_id).first()
        if profile is None:
            raise QuoteConflict("Price quote is unavailable or has changed.")
        existing = InternalPriceQuote.objects.filter(operation_id=operation_id).first()
        if existing is not None:
            return _matching_quote(existing, owner_id=owner_id, profile_id=profile_id, fees=fees), False
        displayed = timezone.now()
        price = economy_price_at(displayed)
        breakdown = calculate_checkout_breakdown(
            profile_price_paise=price.amount_paise, fixed_discount_paise=None,
            percentage_discount=None, tax_paise=tax_paise, domain_fee_paise=domain_fee_paise,
            processing_fee_paise=processing_fee_paise, agent_fee_paise=agent_fee_paise,
        )
        if breakdown.total_paise > MAX_DATABASE_AMOUNT:
            raise ValueError("Quote total exceeds the supported database amount.")
        window = evaluate_price_lock(displayed_at=displayed, at=displayed, payment_started_at=None)
        quote, created = InternalPriceQuote.objects.get_or_create(
            operation_id=operation_id,
            defaults={
                "owner": owner, "profile": profile, "price_source": price,
                "profile_price_paise": breakdown.profile_price_paise,
                "tax_paise": tax_paise, "domain_fee_paise": domain_fee_paise,
                "processing_fee_paise": processing_fee_paise, "agent_fee_paise": agent_fee_paise,
                "total_paise": breakdown.total_paise, "currency": "INR",
                "displayed_at": displayed, "expires_at": window.expires_at,
            },
        )
        return _matching_quote(quote, owner_id=owner_id, profile_id=profile_id, fees=fees), created


def create_internal_coupon_quote(
    *, owner: Account, profile_id: UUID, operation_id: UUID, coupon_code: object,
    tax_paise: int, domain_fee_paise: int, processing_fee_paise: int, agent_fee_paise: int,
) -> tuple[InternalPriceQuote, bool]:
    """Create a synthetic coupon quote, without reserving or starting payment."""
    if not isinstance(operation_id, UUID):
        raise ValueError("Operation ID must be a UUID.")
    owner_id = _owner_id(owner)
    if not isinstance(profile_id, UUID):
        raise QuoteConflict("Price quote is unavailable or has changed.")
    normalized = normalize_coupon_code(coupon_code)
    fees = _validated_fees(
        tax_paise=tax_paise, domain_fee_paise=domain_fee_paise,
        processing_fee_paise=processing_fee_paise, agent_fee_paise=agent_fee_paise,
    )
    with transaction.atomic():
        profile = Profile.objects.select_for_update().filter(pk=profile_id, owner_id=owner_id).first()
        if profile is None:
            raise QuoteConflict("Price quote is unavailable or has changed.")
        existing = InternalPriceQuote.objects.filter(operation_id=operation_id).first()
        if existing is not None:
            return _matching_quote(
                existing, owner_id=owner_id, profile_id=profile_id, fees=fees, coupon_code=normalized
            ), False
        coupon = Coupon.objects.select_for_update().filter(code=normalized).first()
        if coupon is None:
            raise CouponCodeUnavailable("Coupon is unavailable.")
        fixed, percentage = internal_coupon_discount_configuration(coupon)
        displayed = timezone.now()
        validate_locked_coupon_eligibility(coupon=coupon, owner_id=owner_id, at=displayed)
        price = economy_price_at(displayed)
        breakdown = calculate_checkout_breakdown(
            profile_price_paise=price.amount_paise,
            fixed_discount_paise=fixed, percentage_discount=percentage,
            tax_paise=tax_paise, domain_fee_paise=domain_fee_paise,
            processing_fee_paise=processing_fee_paise, agent_fee_paise=agent_fee_paise,
        )
        if breakdown.total_paise > MAX_DATABASE_AMOUNT:
            raise ValueError("Quote total exceeds the supported database amount.")
        window = evaluate_price_lock(displayed_at=displayed, at=displayed, payment_started_at=None)
        quote, created = InternalPriceQuote.objects.get_or_create(
            operation_id=operation_id,
            defaults={
                "owner": owner, "profile": profile, "price_source": price,
                "coupon": coupon, "coupon_code_snapshot": normalized,
                "fixed_discount_paise_snapshot": fixed, "percentage_discount_snapshot": percentage,
                "profile_price_paise": breakdown.profile_price_paise,
                "discount_paise": breakdown.discount_paise,
                "tax_paise": tax_paise, "domain_fee_paise": domain_fee_paise,
                "processing_fee_paise": processing_fee_paise, "agent_fee_paise": agent_fee_paise,
                "total_paise": breakdown.total_paise, "currency": "INR",
                "displayed_at": displayed, "expires_at": window.expires_at,
            },
        )
        return _matching_quote(
            quote, owner_id=owner_id, profile_id=profile_id, fees=fees, coupon_code=normalized
        ), created


def internal_quote_state(*, owner: Account, quote_id: UUID) -> PriceLockState:
    """Check a synthetic quote's window without establishing payment or authorization."""
    quote = InternalPriceQuote.objects.filter(pk=quote_id, owner_id=_owner_id(owner)).first()
    if quote is None:
        raise QuoteConflict("Price quote is unavailable or has changed.")
    _validated_quote(quote)
    return evaluate_price_lock(
        displayed_at=quote.displayed_at, at=timezone.now(), payment_started_at=None
    )
