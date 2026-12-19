from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, close_old_connections, connection, connections
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core.checkout_quotes import QuoteConflict, create_internal_quote, internal_quote_state
from core.models import Account, EconomyPrice, InternalPriceQuote, Profile


class InternalPriceQuoteTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.profile = Profile.objects.create(owner=self.owner)
        self.now = timezone.now()
        self.fees = {
            "tax_paise": 1000,
            "domain_fee_paise": 10,
            "processing_fee_paise": 20,
            "agent_fee_paise": 30,
        }

    def test_quote_records_price_total_and_fifteen_minute_window(self):
        with patch("core.checkout_quotes.timezone.now", return_value=self.now):
            quote, created = create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
            )
        self.assertTrue(created)
        self.assertEqual(
            (quote.profile_price_paise, quote.total_paise, quote.currency),
            (99900, 100960, "INR"),
        )
        self.assertEqual(quote.expires_at, self.now + timedelta(minutes=15))
        with patch("core.checkout_quotes.timezone.now", return_value=quote.expires_at):
            state = internal_quote_state(owner=self.owner, quote_id=quote.pk)
        self.assertTrue(state.requires_reconfirmation)
        self.assertFalse(state.may_start)

    def test_retry_keeps_old_quote_and_new_operation_uses_new_price(self):
        operation = uuid4()
        with patch("core.checkout_quotes.timezone.now", return_value=self.now):
            original, _ = create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation, **self.fees
            )
        later = self.now + timedelta(minutes=20)
        EconomyPrice.objects.create(amount_paise=120000, effective_at=later)
        with patch("core.checkout_quotes.timezone.now", return_value=later):
            retry, created = create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation, **self.fees
            )
            newer, _ = create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
            )
            state = internal_quote_state(owner=self.owner, quote_id=retry.pk)
        self.assertFalse(created)
        self.assertEqual((retry.pk, retry.profile_price_paise), (original.pk, 99900))
        self.assertTrue(state.requires_reconfirmation)
        self.assertEqual(newer.profile_price_paise, 120000)

    def test_owner_inputs_and_operation_reuse_are_checked(self):
        operation = uuid4()
        quote, _ = create_internal_quote(
            owner=self.owner, profile_id=self.profile.pk, operation_id=operation, **self.fees
        )
        with self.assertRaises(QuoteConflict):
            create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation,
                **{**self.fees, "tax_paise": 1001},
            )
        with self.assertRaises(ValueError):
            create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation,
                **{**self.fees, "tax_paise": True},
            )
        other = Account.objects.create()
        with self.assertRaises(QuoteConflict):
            internal_quote_state(owner=other, quote_id=quote.pk)
        with self.assertRaises(QuoteConflict):
            create_internal_quote(
                owner=other, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
            )
        self.assertEqual(InternalPriceQuote.objects.count(), 1)

    def test_corrupt_totals_and_out_of_range_amounts_fail_explicitly(self):
        quote, _ = create_internal_quote(
            owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
        )
        InternalPriceQuote.objects.filter(pk=quote.pk).update(total_paise=1)
        with self.assertRaises(QuoteConflict):
            internal_quote_state(owner=self.owner, quote_id=quote.pk)
        with self.assertRaises(ValueError):
            create_internal_quote(
                owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(),
                **{**self.fees, "tax_paise": 9223372036854775807},
            )
        self.assertEqual(InternalPriceQuote.objects.count(), 1)

    def test_inconsistent_quote_owner_is_rejected(self):
        quote, _ = create_internal_quote(
            owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
        )
        other = Account.objects.create()
        InternalPriceQuote.objects.filter(pk=quote.pk).update(owner=other)
        with self.assertRaises(QuoteConflict):
            internal_quote_state(owner=other, quote_id=quote.pk)

    def test_quote_write_failure_does_not_create_a_quote(self):
        with patch.object(QuerySet, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                create_internal_quote(
                    owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.fees
                )
        self.assertFalse(InternalPriceQuote.objects.exists())


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class InternalPriceQuoteConcurrencyTests(TransactionTestCase):
    def setUp(self):
        EconomyPrice.objects.create(
            amount_paise=99900, effective_at=timezone.now() - timedelta(days=1)
        )

    def test_concurrent_retries_create_one_quote(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        operation = uuid4()
        barrier = Barrier(2)

        def create():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                quote, created = create_internal_quote(
                    owner=owner, profile_id=profile.pk, operation_id=operation,
                    tax_paise=1000, domain_fee_paise=0, processing_fee_paise=0, agent_fee_paise=0,
                )
                return quote.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create) for _ in range(2)]
            first, second = [future.result(timeout=30) for future in futures]
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(InternalPriceQuote.objects.count(), 1)

    def test_operation_id_cannot_be_reused_across_profiles(self):
        owner = Account.objects.create()
        profiles = [Profile.objects.create(owner=owner) for _ in range(2)]
        operation = uuid4()
        barrier = Barrier(2)

        def create(profile_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    create_internal_quote(
                        owner=owner, profile_id=profile_id, operation_id=operation,
                        tax_paise=1000, domain_fee_paise=0, processing_fee_paise=0, agent_fee_paise=0,
                    )
                    return "created"
                except QuoteConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create, profile.pk) for profile in profiles]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(outcomes, ["created", "conflict"])
        self.assertEqual(InternalPriceQuote.objects.count(), 1)
