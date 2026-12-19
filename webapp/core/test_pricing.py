from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from core.models import EconomyPrice
from core.pricing import EconomyPriceUnavailable, economy_price_at


class EconomyPricingTests(TestCase):
    def test_initial_economy_price_is_database_backed(self):
        price = economy_price_at(timezone.now())
        self.assertEqual(price.amount_paise, 99900)
        self.assertEqual(EconomyPrice.objects.filter(pk=price.pk).count(), 1)

    def test_scheduled_price_applies_at_its_effective_instant(self):
        now = timezone.now()
        effective = now + timedelta(days=1)
        scheduled = EconomyPrice.objects.create(amount_paise=120000, effective_at=effective)
        self.assertEqual(economy_price_at(effective - timedelta(microseconds=1)).amount_paise, 99900)
        self.assertEqual(economy_price_at(effective).pk, scheduled.pk)

    def test_missing_history_and_invalid_times_fail_explicitly(self):
        first = EconomyPrice.objects.order_by("effective_at").first()
        with self.assertRaises(EconomyPriceUnavailable):
            economy_price_at(first.effective_at - timedelta(microseconds=1))
        for value in (None, "2026-01-01", datetime(2026, 1, 1)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                economy_price_at(value)

    def test_database_rejects_negative_prices_and_duplicate_effective_instants(self):
        instant = timezone.now() + timedelta(days=1)
        EconomyPrice.objects.create(amount_paise=99900, effective_at=instant)
        with self.assertRaises(IntegrityError), transaction.atomic():
            EconomyPrice.objects.create(amount_paise=500, effective_at=instant)
        with self.assertRaises(IntegrityError), transaction.atomic():
            EconomyPrice.objects.create(amount_paise=-1, effective_at=instant + timedelta(seconds=1))
