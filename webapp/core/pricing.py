from datetime import datetime

from django.utils import timezone

from core.models import EconomyPrice


class EconomyPriceUnavailable(Exception):
    pass


def economy_price_at(instant: datetime) -> EconomyPrice:
    """Return a historical profile price, not a quote, tax calculation or authorization."""
    if not isinstance(instant, datetime) or timezone.is_naive(instant):
        raise ValueError("Price lookup requires a timezone-aware datetime.")
    price = EconomyPrice.objects.filter(effective_at__lte=instant).order_by("-effective_at").first()
    if price is None:
        raise EconomyPriceUnavailable("No Economy price is available for this time.")
    return price
