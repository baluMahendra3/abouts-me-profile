from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

import pyotp
from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings

from core.models import Account
from identity.authenticator import begin_authenticator_enrollment, confirm_authenticator
from identity.email_verification import issue_email_verification, verify_email
from identity.models import SignInFailure, SignInLockout, SignInLockoutNotice, VerifiedEmail
from identity.password_authentication import check_verified_email_password_and_authenticator


TEST_KEY = Fernet.generate_key().decode("ascii")
TEST_SECRET = "A" * 32
TEST_PASSWORD = "Synthetic!Passphrase2026"


@override_settings(ABOUTS_MFA_ENCRYPTION_KEY=TEST_KEY)
class VerifiedEmailPasswordTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="synthetic", password=TEST_PASSWORD, is_active=True
        )
        self.account = Account.objects.create(user=self.user)
        token = issue_email_verification(account=self.account, address="User@b\u00fccher.example")
        verify_email(account=self.account, token=token)
        self.start = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.totp = pyotp.TOTP(TEST_SECRET)
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=self.account)
        with patch("django.utils.timezone.now", return_value=self.start):
            confirm_authenticator(account=self.account, code=self.totp.at(self.start))
        self.at = self.start + timedelta(seconds=30)

    def check(self, address, password, code, at=None):
        with patch("django.utils.timezone.now", return_value=at or self.at):
            return check_verified_email_password_and_authenticator(
                address=address, password=password, code=code
            )

    def test_verified_email_normalizes_case_and_internationalized_domain(self):
        self.assertTrue(
            self.check("user@xn--bcher-kva.example", TEST_PASSWORD, self.totp.at(self.at))
        )
        self.user.refresh_from_db()
        self.assertIsNone(self.user.last_login)

    def test_invalid_unknown_and_unverified_addresses_return_generic_failure(self):
        other_user = get_user_model().objects.create_user(
            username="other", password=TEST_PASSWORD, is_active=True
        )
        other = Account.objects.create(user=other_user)
        issue_email_verification(account=other, address="pending@example.com")
        for address in (None, "bad@@example.com", "unknown@example.com", "pending@example.com"):
            with self.subTest(address=address):
                self.assertFalse(self.check(address, TEST_PASSWORD, self.totp.at(self.at)))
        self.assertFalse(SignInFailure.objects.exists())

    def test_unlinked_verified_email_is_not_accepted(self):
        account = Account.objects.create()
        VerifiedEmail.objects.create(
            account=account, address="unlinked@example.com", address_key="unlinked@example.com",
            verified_at=self.start,
        )
        self.assertFalse(self.check("unlinked@example.com", TEST_PASSWORD, self.totp.at(self.at)))
        self.assertFalse(SignInFailure.objects.exists())

    def test_email_ownership_is_rechecked_after_account_lock(self):
        select_for_update = Account.objects.select_for_update

        def change_before_account_lock():
            VerifiedEmail.objects.filter(account=self.account).update(
                address_key="changed@example.com"
            )
            return select_for_update()

        with patch.object(Account.objects, "select_for_update", side_effect=change_before_account_lock):
            self.assertFalse(
                self.check("User@b\u00fccher.example", TEST_PASSWORD, self.totp.at(self.at))
            )
        self.assertFalse(SignInFailure.objects.exists())

    def test_wrong_password_or_code_records_failure_for_verified_account(self):
        self.assertFalse(self.check("USER@b\u00fccher.example", "wrong", self.totp.at(self.at)))
        self.assertFalse(
            self.check(
                "user@xn--bcher-kva.example", TEST_PASSWORD,
                self.totp.at(self.at + timedelta(seconds=60)),
            )
        )
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 2)

    def test_inactive_identity_is_not_accepted(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.assertFalse(self.check("User@b\u00fccher.example", TEST_PASSWORD, self.totp.at(self.at)))
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 1)

    def test_verified_email_check_enforces_lockout_without_duplicate_notices(self):
        for _ in range(5):
            self.assertFalse(self.check("User@b\u00fccher.example", "wrong", self.totp.at(self.at)))
        self.assertFalse(
            self.check("User@b\u00fccher.example", TEST_PASSWORD, self.totp.at(self.at))
        )
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 5)
        self.assertEqual(SignInLockout.objects.filter(account=self.account).count(), 1)
        self.assertEqual(SignInLockoutNotice.objects.filter(lockout__account=self.account).count(), 1)
        expiry = self.at + timedelta(minutes=30)
        self.assertTrue(
            self.check("User@b\u00fccher.example", TEST_PASSWORD, self.totp.at(expiry), at=expiry)
        )


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
@override_settings(ABOUTS_MFA_ENCRYPTION_KEY=TEST_KEY)
class VerifiedEmailPasswordConcurrencyTests(TransactionTestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username="synthetic", password=TEST_PASSWORD, is_active=True
        )
        self.account = Account.objects.create(user=user)
        token = issue_email_verification(account=self.account, address="user@example.com")
        verify_email(account=self.account, token=token)
        self.start = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.totp = pyotp.TOTP(TEST_SECRET)
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=self.account)
        with patch("django.utils.timezone.now", return_value=self.start):
            confirm_authenticator(account=self.account, code=self.totp.at(self.start))

    def test_concurrent_use_of_one_code_succeeds_once(self):
        barrier = Barrier(2)
        at = self.start + timedelta(seconds=30)
        code = self.totp.at(at)

        def run():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return check_verified_email_password_and_authenticator(
                    address="USER@example.com", password=TEST_PASSWORD, code=code
                )
            finally:
                connections["default"].close()

        with patch("django.utils.timezone.now", return_value=at):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(run) for _ in range(2)]
                results = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(results, [True, False])
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 1)


class DummyPasswordWorkTransactionTests(TransactionTestCase):
    def test_inactive_verified_identity_hashes_after_its_transaction(self):
        user = get_user_model().objects.create_user(
            username="inactive", password=TEST_PASSWORD, is_active=False
        )
        account = Account.objects.create(user=user)
        VerifiedEmail.objects.create(
            account=account, address="person@example.com", address_key="person@example.com",
            verified_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
        atomic_states = []
        with patch(
            "identity.password_authentication._consume_dummy_password_work",
            side_effect=lambda password: atomic_states.append(connection.in_atomic_block),
        ):
            result = check_verified_email_password_and_authenticator(
                address="person@example.com", password=TEST_PASSWORD, code="123456"
            )
        self.assertFalse(result)
        self.assertEqual(atomic_states, [False])
        self.assertEqual(SignInFailure.objects.filter(account=account).count(), 1)

    def test_locked_verified_identity_hashes_after_its_transaction(self):
        user = get_user_model().objects.create_user(
            username="locked", password=TEST_PASSWORD, is_active=True
        )
        account = Account.objects.create(user=user)
        now = datetime.now(timezone.utc)
        VerifiedEmail.objects.create(
            account=account, address="person@example.com", address_key="person@example.com",
            verified_at=now,
        )
        SignInLockout.objects.create(
            account=account, started_at=now, locked_until=now + timedelta(minutes=30)
        )
        atomic_states = []
        with patch(
            "identity.password_authentication._consume_dummy_password_work",
            side_effect=lambda password: atomic_states.append(connection.in_atomic_block),
        ):
            result = check_verified_email_password_and_authenticator(
                address="person@example.com", password=TEST_PASSWORD, code="123456"
            )
        self.assertFalse(result)
        self.assertEqual(atomic_states, [False])
        self.assertFalse(SignInFailure.objects.filter(account=account).exists())
