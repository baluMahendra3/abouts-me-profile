from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

import pyotp
from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError, close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings

from core.models import Account
from identity.authenticator import begin_authenticator_enrollment, confirm_authenticator
from identity.models import SignInFailure, SignInLockout, SignInLockoutNotice
from identity.password_authentication import check_password_and_authenticator


TEST_KEY = Fernet.generate_key().decode("ascii")
TEST_SECRET = "A" * 32
TEST_PASSWORD = "Synthetic!Passphrase2026"


@override_settings(ABOUTS_MFA_ENCRYPTION_KEY=TEST_KEY)
class PasswordAuthenticationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="synthetic", password=TEST_PASSWORD, is_active=True
        )
        self.account = Account.objects.create(user=self.user)
        self.start = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.totp = pyotp.TOTP(TEST_SECRET)
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=self.account)
        with patch("django.utils.timezone.now", return_value=self.start):
            confirm_authenticator(account=self.account, code=self.totp.at(self.start))
        self.at = self.start + timedelta(seconds=30)

    def check(self, password, code, at=None):
        with patch("django.utils.timezone.now", return_value=at or self.at):
            return check_password_and_authenticator(
                account=self.account, password=password, code=code
            )

    def test_password_and_fresh_authenticator_are_both_required(self):
        code = self.totp.at(self.at)
        self.assertFalse(self.check("Wrong!Passphrase", code))
        self.assertFalse(self.check(TEST_PASSWORD, self.totp.at(self.at + timedelta(seconds=60))))
        self.assertTrue(self.check(TEST_PASSWORD, code))
        self.assertFalse(self.check(TEST_PASSWORD, code))
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 3)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.last_login)

    def test_five_failures_lock_even_a_valid_attempt_until_expiry(self):
        code = self.totp.at(self.at)
        for _ in range(5):
            self.assertFalse(self.check("Wrong!Passphrase", code))
        self.assertFalse(self.check(TEST_PASSWORD, code))
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 5)
        self.assertEqual(SignInLockout.objects.filter(account=self.account).count(), 1)
        expiry = self.at + timedelta(minutes=30)
        self.assertTrue(self.check(TEST_PASSWORD, self.totp.at(expiry), at=expiry))

    def test_inactive_identity_is_never_accepted_or_activated(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        with patch("identity.password_authentication._consume_dummy_password_work") as dummy:
            self.assertFalse(self.check(TEST_PASSWORD, self.totp.at(self.at)))
        dummy.assert_called_once_with(TEST_PASSWORD)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 1)

    def test_missing_authenticator_cannot_satisfy_the_factor(self):
        user = get_user_model().objects.create_user(
            username="other", password=TEST_PASSWORD, is_active=True
        )
        account = Account.objects.create(user=user)
        with patch("django.utils.timezone.now", return_value=self.at):
            self.assertFalse(
                check_password_and_authenticator(
                    account=account, password=TEST_PASSWORD, code=self.totp.at(self.at)
                )
            )
        self.assertEqual(SignInFailure.objects.filter(account=account).count(), 1)

    def test_invalid_password_inputs_count_as_failures(self):
        for password in (None, "x" * 1025):
            with self.subTest(password=password):
                with patch("identity.password_authentication._consume_dummy_password_work") as dummy:
                    self.assertFalse(self.check(password, self.totp.at(self.at)))
                dummy.assert_called_once_with(password)
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 2)

    def test_locked_identity_performs_dummy_password_work(self):
        SignInLockout.objects.create(
            account=self.account, started_at=self.at, locked_until=self.at + timedelta(minutes=30)
        )
        with patch("identity.password_authentication._consume_dummy_password_work") as dummy:
            self.assertFalse(self.check(TEST_PASSWORD, self.totp.at(self.at)))
        dummy.assert_called_once_with(TEST_PASSWORD)
        self.assertFalse(SignInFailure.objects.filter(account=self.account).exists())

    def test_wrong_password_does_not_repeat_password_hashing(self):
        with patch("identity.password_authentication._consume_dummy_password_work") as dummy:
            self.assertFalse(self.check("Wrong!Passphrase", self.totp.at(self.at)))
        dummy.assert_not_called()
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 1)

    def test_dummy_hash_error_is_explicit_after_failure_record(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        with patch(
            "identity.password_authentication._consume_dummy_password_work",
            side_effect=RuntimeError("synthetic"),
        ):
            with self.assertRaises(RuntimeError):
                self.check(TEST_PASSWORD, self.totp.at(self.at))
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 1)

    def test_missing_encryption_key_fails_explicitly_without_recording_a_failure(self):
        with override_settings(ABOUTS_MFA_ENCRYPTION_KEY=None):
            with self.assertRaises(ImproperlyConfigured):
                self.check(TEST_PASSWORD, self.totp.at(self.at))
        self.assertFalse(SignInFailure.objects.filter(account=self.account).exists())

    def test_failure_record_error_is_not_treated_as_success(self):
        with patch.object(SignInFailure.objects, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaises(DatabaseError):
                self.check("Wrong!Passphrase", self.totp.at(self.at))
        self.assertFalse(SignInFailure.objects.filter(account=self.account).exists())

    def test_notice_write_error_is_not_treated_as_success(self):
        code = self.totp.at(self.at)
        for _ in range(4):
            self.assertFalse(self.check("Wrong!Passphrase", code))
        with patch.object(SignInLockoutNotice.objects, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaises(DatabaseError):
                self.check("Wrong!Passphrase", code)
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 4)
        self.assertFalse(SignInLockout.objects.filter(account=self.account).exists())
        self.assertFalse(SignInLockoutNotice.objects.exists())


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
@override_settings(ABOUTS_MFA_ENCRYPTION_KEY=TEST_KEY)
class PasswordAuthenticationConcurrencyTests(TransactionTestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username="synthetic", password=TEST_PASSWORD, is_active=True
        )
        self.account = Account.objects.create(user=user)
        self.start = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.totp = pyotp.TOTP(TEST_SECRET)
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=self.account)
        with patch("django.utils.timezone.now", return_value=self.start):
            confirm_authenticator(account=self.account, code=self.totp.at(self.start))

    def test_concurrent_use_of_one_authenticator_code_succeeds_once(self):
        barrier = Barrier(2)
        at = self.start + timedelta(seconds=30)
        code = self.totp.at(at)

        def run():
            close_old_connections()
            try:
                account = Account.objects.get(pk=self.account.pk)
                barrier.wait(timeout=10)
                return check_password_and_authenticator(
                    account=account, password=TEST_PASSWORD, code=code
                )
            finally:
                connections["default"].close()

        with patch("django.utils.timezone.now", return_value=at):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(run) for _ in range(2)]
                results = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(results, [True, False])
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 1)
