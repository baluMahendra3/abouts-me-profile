import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DatabaseError, close_old_connections, connection, connections, transaction
from django.test import TestCase, TransactionTestCase

from core.drafts import create_draft
from core.models import Account
from identity.account_setup import begin_inactive_account_setup
from identity.credentials import IdentityLinkConflict, provision_inactive_password_identity
from identity.email_verification import EmailVerificationError, verify_email
from identity.models import CustomerActivation, EmailVerificationChallenge, VerifiedEmail


TEST_PASSWORD = "Synthetic!Passphrase2026"


class AccountSetupTests(TestCase):
    def setUp(self):
        self.account = Account.objects.create()

    def test_setup_creates_inactive_identity_and_challenge_without_changing_draft(self):
        draft = create_draft(
            owner=self.account, content={"profile_type": "general", "title": "Synthetic draft"}
        )
        token = begin_inactive_account_setup(
            account=self.account, password=TEST_PASSWORD, address="Alice@example.com"
        )
        self.account.refresh_from_db()
        draft.refresh_from_db()
        user = self.account.user
        self.assertIsNotNone(user)
        self.assertFalse(user.is_active)
        self.assertTrue(user.check_password(TEST_PASSWORD))
        challenge = EmailVerificationChallenge.objects.get(account=self.account)
        self.assertEqual(challenge.token_digest, hashlib.sha256(token.encode("ascii")).hexdigest())
        self.assertEqual(draft.content["title"], "Synthetic draft")
        verify_email(account=self.account, token=token)
        user.refresh_from_db()
        self.assertFalse(user.is_active)

    def test_invalid_password_or_email_leaves_no_identity_or_challenge(self):
        for password, address in (("short", "person@example.com"), (TEST_PASSWORD, "bad@@example.com")):
            with self.subTest(address=address), self.assertRaises(ValidationError):
                begin_inactive_account_setup(
                    account=self.account, password=password, address=address
                )
            self.assertIsNone(self.account.user_id)
            self.account.refresh_from_db()
            self.assertIsNone(self.account.user_id)
            self.assertEqual(get_user_model().objects.count(), 0)
            self.assertFalse(EmailVerificationChallenge.objects.exists())
            self.assertFalse(CustomerActivation.objects.exists())

    def test_challenge_write_failure_rolls_back_identity_and_preserves_caller(self):
        with patch.object(
            EmailVerificationChallenge.objects,
            "update_or_create",
            side_effect=DatabaseError("synthetic"),
        ):
            with self.assertRaises(DatabaseError):
                begin_inactive_account_setup(
                    account=self.account, password=TEST_PASSWORD, address="person@example.com"
                )
        self.assertIsNone(self.account.user_id)
        self.account.refresh_from_db()
        self.assertIsNone(self.account.user_id)
        self.assertEqual(get_user_model().objects.count(), 0)
        self.assertFalse(EmailVerificationChallenge.objects.exists())
        self.assertFalse(CustomerActivation.objects.exists())

    def test_outer_transaction_rollback_leaves_no_identity_or_challenge(self):
        with transaction.atomic():
            begin_inactive_account_setup(
                account=self.account, password=TEST_PASSWORD, address="person@example.com"
            )
            self.assertTrue(EmailVerificationChallenge.objects.filter(account=self.account).exists())
            transaction.set_rollback(True)
        self.assertIsNone(self.account.user_id)
        self.account.refresh_from_db()
        self.assertIsNone(self.account.user_id)
        self.assertEqual(get_user_model().objects.count(), 0)
        self.assertFalse(EmailVerificationChallenge.objects.exists())
        self.assertFalse(CustomerActivation.objects.exists())

    def test_existing_link_or_missing_account_is_not_replaced(self):
        original = provision_inactive_password_identity(
            account=self.account, password=TEST_PASSWORD
        )
        for account in (self.account, Account()):
            with self.subTest(account=account.pk), self.assertRaises(IdentityLinkConflict):
                begin_inactive_account_setup(
                    account=account, password=TEST_PASSWORD, address="person@example.com"
                )
        self.account.refresh_from_db()
        self.assertEqual(self.account.user_id, original.pk)
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertFalse(EmailVerificationChallenge.objects.exists())

    def test_repeated_setup_does_not_replace_the_original_challenge(self):
        token = begin_inactive_account_setup(
            account=self.account, password=TEST_PASSWORD, address="person@example.com"
        )
        self.assertIsNone(self.account.user_id)
        with self.assertRaises(IdentityLinkConflict):
            begin_inactive_account_setup(
                account=self.account, password=TEST_PASSWORD, address="new@example.com"
            )
        challenge = EmailVerificationChallenge.objects.get(account=self.account)
        self.assertEqual(challenge.address, "person@example.com")
        self.assertEqual(challenge.token_digest, hashlib.sha256(token.encode("ascii")).hexdigest())
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_existing_contact_records_are_not_overwritten_or_linked(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        challenge = EmailVerificationChallenge.objects.create(
            account=self.account,
            address="original@example.com",
            address_key="original@example.com",
            token_digest="0" * 64,
            issued_at=now,
            expires_at=now + timedelta(minutes=5),
        )
        other = Account.objects.create()
        verified = VerifiedEmail.objects.create(
            account=other, address="verified@example.com",
            address_key="verified@example.com", verified_at=now,
        )
        for account in (self.account, other):
            with self.subTest(account=account.pk), self.assertRaises(IdentityLinkConflict):
                begin_inactive_account_setup(
                    account=account, password=TEST_PASSWORD, address="new@example.com"
                )
        challenge.refresh_from_db()
        verified.refresh_from_db()
        self.assertEqual(challenge.address, "original@example.com")
        self.assertEqual(challenge.token_digest, "0" * 64)
        self.assertEqual(verified.address, "verified@example.com")
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_existing_verified_email_does_not_link_or_activate_another_identity(self):
        user = get_user_model().objects.create_user(username="other", is_active=False)
        other = Account.objects.create(user=user)
        VerifiedEmail.objects.create(
            account=other, address="person@example.com",
            address_key="person@example.com", verified_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
        token = begin_inactive_account_setup(
            account=self.account, password=TEST_PASSWORD, address="PERSON@example.com"
        )
        self.account.refresh_from_db()
        with self.assertRaises(EmailVerificationError):
            verify_email(account=self.account, token=token)
        self.assertNotEqual(self.account.user_id, user.pk)
        self.assertFalse(self.account.user.is_active)
        self.assertEqual(
            VerifiedEmail.objects.get(address_key="person@example.com").account_id, other.pk
        )


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class AccountSetupConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.account = Account.objects.create()

    def test_only_one_concurrent_setup_links_an_identity(self):
        barrier = Barrier(2)

        def run():
            close_old_connections()
            try:
                account = Account.objects.get(pk=self.account.pk)
                barrier.wait(timeout=10)
                try:
                    begin_inactive_account_setup(
                        account=account, password=TEST_PASSWORD, address="person@example.com"
                    )
                    return "success"
                except IdentityLinkConflict:
                    return "rejected"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run) for _ in range(2)]
            results = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(results, ["success", "rejected"])
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(EmailVerificationChallenge.objects.filter(account=self.account).count(), 1)
