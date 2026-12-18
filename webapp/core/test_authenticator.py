import traceback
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
from identity.authenticator import (
    AuthenticatorError,
    begin_authenticator_enrollment,
    confirm_authenticator,
    verify_authenticator,
)
from identity.models import AuthenticatorDevice


TEST_KEY = Fernet.generate_key().decode("ascii")
TEST_SECRET = "A" * 32


@override_settings(ABOUTS_MFA_ENCRYPTION_KEY=TEST_KEY)
class AuthenticatorTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="synthetic-user", is_active=False
        )
        self.account = Account.objects.create(user=self.user)
        self.start = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.totp = pyotp.TOTP(TEST_SECRET)

    def enroll(self):
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            return begin_authenticator_enrollment(account=self.account)

    def confirm(self, code, at=None):
        with patch("identity.authenticator.timezone.now", return_value=at or self.start):
            return confirm_authenticator(account=self.account, code=code)

    def verify(self, code, at=None):
        with patch("identity.authenticator.timezone.now", return_value=at or self.start):
            return verify_authenticator(account=self.account, code=code)

    def test_enrollment_encrypts_secret_and_does_not_activate_identity(self):
        uri = self.enroll()
        parsed = pyotp.parse_uri(uri)
        self.assertIsInstance(parsed, pyotp.TOTP)
        self.assertEqual(parsed.secret, TEST_SECRET)
        device = AuthenticatorDevice.objects.get(account=self.account)
        self.assertNotIn(TEST_SECRET, device.encrypted_secret)
        self.assertIsNone(device.confirmed_at)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        with self.assertRaises(AuthenticatorError):
            self.verify(self.totp.at(self.start))

    def test_confirmation_and_verification_reject_replay(self):
        self.enroll()
        code = self.totp.at(self.start)
        self.confirm(code)
        device = AuthenticatorDevice.objects.get(account=self.account)
        self.assertEqual(device.confirmed_at, self.start)
        self.assertNotEqual(device.last_code_digest, code)
        with self.assertRaises(AuthenticatorError):
            self.verify(code)
        next_time = self.start + timedelta(seconds=30)
        self.verify(self.totp.at(next_time), at=next_time)
        with self.assertRaises(AuthenticatorError):
            self.verify(self.totp.at(next_time), at=next_time)
        with self.assertRaises(AuthenticatorError):
            self.verify(code, at=next_time)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_adjacent_clock_step_is_accepted_but_two_steps_are_rejected(self):
        self.enroll()
        with self.assertRaises(AuthenticatorError):
            self.confirm(self.totp.at(self.start + timedelta(seconds=60)))
        self.confirm(self.totp.at(self.start - timedelta(seconds=30)))
        self.verify(self.totp.at(self.start + timedelta(seconds=30)))

    def test_identical_codes_cannot_be_replayed_in_later_steps(self):
        self.enroll()
        with patch.object(pyotp.TOTP, "at", return_value="123456"):
            self.confirm("123456")
            with self.assertRaises(AuthenticatorError):
                self.verify("123456", at=self.start + timedelta(seconds=30))

    def test_invalid_codes_and_reenrollment_do_not_change_device(self):
        self.enroll()
        original = AuthenticatorDevice.objects.get(account=self.account).encrypted_secret
        for code in ("", "12345", "1234567", "\u0661" * 6, "abcdef", None):
            with self.subTest(code=code), self.assertRaises(AuthenticatorError):
                self.confirm(code)
        with self.assertRaises(AuthenticatorError):
            self.enroll()
        device = AuthenticatorDevice.objects.get(account=self.account)
        self.assertEqual(device.encrypted_secret, original)
        self.assertIsNone(device.confirmed_at)

    def test_confirmed_authenticator_cannot_be_replaced(self):
        self.enroll()
        self.confirm(self.totp.at(self.start))
        original = AuthenticatorDevice.objects.get(account=self.account).encrypted_secret
        with self.assertRaises(AuthenticatorError):
            self.enroll()
        device = AuthenticatorDevice.objects.get(account=self.account)
        self.assertEqual(device.encrypted_secret, original)
        self.assertEqual(device.confirmed_at, self.start)

    def test_another_account_cannot_confirm_or_use_the_device(self):
        self.enroll()
        other_user = get_user_model().objects.create_user(username="other", is_active=False)
        other = Account.objects.create(user=other_user)
        code = self.totp.at(self.start)
        with patch("identity.authenticator.timezone.now", return_value=self.start):
            with self.assertRaises(AuthenticatorError):
                confirm_authenticator(account=other, code=code)
            with self.assertRaises(AuthenticatorError):
                verify_authenticator(account=other, code=code)
        device = AuthenticatorDevice.objects.get(account=self.account)
        self.assertIsNone(device.confirmed_at)
        self.assertIsNone(device.last_used_counter)

    def test_failed_code_does_not_expose_secret_or_code(self):
        self.enroll()
        code = self.totp.at(self.start + timedelta(seconds=60))
        with self.assertRaises(AuthenticatorError) as error:
            self.confirm(code)
        trace = "".join(traceback.format_exception(error.exception))
        self.assertNotIn(TEST_SECRET, trace)
        self.assertNotIn(code, trace)

    def test_unlinked_account_and_bad_keys_fail_explicitly(self):
        with self.assertRaises(AuthenticatorError):
            begin_authenticator_enrollment(account=Account.objects.create())
        for key in (None, "", "invalid", "!!" + TEST_KEY, TEST_KEY.rstrip("=")):
            with self.subTest(key=key), override_settings(ABOUTS_MFA_ENCRYPTION_KEY=key):
                with self.assertRaises(ImproperlyConfigured):
                    begin_authenticator_enrollment(account=self.account)
        self.assertFalse(AuthenticatorDevice.objects.exists())

    def test_wrong_encryption_key_does_not_change_device(self):
        self.enroll()
        other_key = Fernet.generate_key().decode("ascii")
        with override_settings(ABOUTS_MFA_ENCRYPTION_KEY=other_key):
            with self.assertRaises(ImproperlyConfigured):
                self.confirm(self.totp.at(self.start))
        device = AuthenticatorDevice.objects.get(account=self.account)
        self.assertIsNone(device.confirmed_at)
        self.assertIsNone(device.last_used_counter)

    def test_invalid_key_does_not_appear_in_exception_trace(self):
        key = "synthetic-\u00e9-invalid-key"
        with override_settings(ABOUTS_MFA_ENCRYPTION_KEY=key):
            with self.assertRaises(ImproperlyConfigured) as error:
                begin_authenticator_enrollment(account=self.account)
        trace = "".join(traceback.format_exception(error.exception))
        self.assertNotIn(key, trace)

    def test_failed_confirmation_write_rolls_back(self):
        self.enroll()
        with patch.object(AuthenticatorDevice, "save", side_effect=DatabaseError("synthetic")):
            with self.assertRaises(DatabaseError):
                self.confirm(self.totp.at(self.start))
        device = AuthenticatorDevice.objects.get(account=self.account)
        self.assertIsNone(device.confirmed_at)
        self.assertIsNone(device.last_used_counter)


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
@override_settings(ABOUTS_MFA_ENCRYPTION_KEY=TEST_KEY)
class AuthenticatorConcurrencyTests(TransactionTestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="synthetic", is_active=False)
        self.account = Account.objects.create(user=user)
        self.start = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

    def run_in_parallel(self, action):
        barrier = Barrier(2)

        def run():
            close_old_connections()
            try:
                account = Account.objects.get(pk=self.account.pk)
                barrier.wait(timeout=10)
                try:
                    action(account)
                    return "success"
                except AuthenticatorError:
                    return "rejected"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run) for _ in range(2)]
            return [future.result(timeout=30) for future in futures]

    def test_only_one_concurrent_enrollment_succeeds(self):
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            results = self.run_in_parallel(
                lambda account: begin_authenticator_enrollment(account=account)
            )
        self.assertCountEqual(results, ["success", "rejected"])
        self.assertEqual(AuthenticatorDevice.objects.filter(account=self.account).count(), 1)

    def test_only_one_concurrent_use_of_a_code_succeeds(self):
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=self.account)
        totp = pyotp.TOTP(TEST_SECRET)
        with patch("identity.authenticator.timezone.now", return_value=self.start):
            confirm_authenticator(account=self.account, code=totp.at(self.start))
        next_time = self.start + timedelta(seconds=30)
        with patch("identity.authenticator.timezone.now", return_value=next_time):
            results = self.run_in_parallel(
                lambda account: verify_authenticator(account=account, code=totp.at(next_time))
            )
        self.assertCountEqual(results, ["success", "rejected"])
