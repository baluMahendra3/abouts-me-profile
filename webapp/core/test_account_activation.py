from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

import pyotp
from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError, close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Account
from identity.account_activation import AccountActivationError, activate_verified_account
from identity.account_setup import begin_inactive_account_setup
from identity.authenticator import begin_authenticator_enrollment, confirm_authenticator
from identity.email_verification import issue_email_verification, verify_email
from identity.models import CustomerActivation
from identity.password_authentication import check_verified_email_password_and_authenticator


TEST_KEY = Fernet.generate_key().decode("ascii")
TEST_SECRET = "A" * 32
TEST_PASSWORD = "Synthetic!Passphrase2026"
TEST_ADDRESS = "synthetic@example.com"


@override_settings(ABOUTS_MFA_ENCRYPTION_KEY=TEST_KEY)
class AccountActivationTests(TestCase):
    def setUp(self):
        self.account = Account.objects.create()
        self.token = begin_inactive_account_setup(
            account=self.account, password=TEST_PASSWORD, address=TEST_ADDRESS
        )
        self.account.refresh_from_db()
        self.user = self.account.user
        self.now = timezone.now().replace(microsecond=0)
        self.totp = pyotp.TOTP(TEST_SECRET)

    def verify_email(self):
        verify_email(account=self.account, token=self.token)

    def enroll_authenticator(self, *, confirm=True):
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=self.account)
        if confirm:
            with patch("django.utils.timezone.now", return_value=self.now):
                confirm_authenticator(account=self.account, code=self.totp.at(self.now))

    def test_activation_requires_verified_email_and_confirmed_authenticator(self):
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=self.account)
        self.verify_email()
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=self.account)
        self.enroll_authenticator(confirm=False)
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=self.account)
        self.user.refresh_from_db()
        marker = CustomerActivation.objects.get(user=self.user)
        self.assertFalse(self.user.is_active)
        self.assertIsNone(marker.completed_at)

    def test_activation_is_idempotent_and_enables_only_factor_checked_signin(self):
        self.verify_email()
        self.enroll_authenticator()
        user, activated = activate_verified_account(account=self.account)
        self.assertTrue(activated)
        self.assertEqual(user.pk, self.user.pk)
        marker = CustomerActivation.objects.get(user=self.user)
        self.assertIsNotNone(marker.completed_at)
        completed_at = marker.completed_at
        retried, activated_again = activate_verified_account(account=self.account)
        self.assertFalse(activated_again)
        self.assertEqual(retried.pk, user.pk)
        marker.refresh_from_db()
        self.assertEqual(marker.completed_at, completed_at)
        at = self.now + timedelta(seconds=60)
        while self.totp.at(at) == self.totp.at(self.now):
            at += timedelta(seconds=30)
        with patch("django.utils.timezone.now", return_value=at):
            self.assertTrue(
                check_verified_email_password_and_authenticator(
                    address=TEST_ADDRESS, password=TEST_PASSWORD, code=self.totp.at(at)
                )
            )
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertIsNone(self.user.last_login)

    def test_disabled_completed_account_is_not_reactivated(self):
        self.verify_email()
        self.enroll_authenticator()
        activate_verified_account(account=self.account)
        self.user.refresh_from_db()
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=self.account)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertIsNotNone(CustomerActivation.objects.get(user=self.user).completed_at)

    @override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=True)
    def test_activated_identity_can_use_the_gated_signin_flow(self):
        self.verify_email()
        self.enroll_authenticator()
        activate_verified_account(account=self.account)
        at = self.now + timedelta(seconds=60)
        while self.totp.at(at) == self.totp.at(self.now):
            at += timedelta(seconds=30)
        with patch("django.utils.timezone.now", return_value=at):
            response = self.client.post(
                reverse("sign-in"),
                {
                    "email": TEST_ADDRESS,
                    "password": TEST_PASSWORD,
                    "authenticator_code": self.totp.at(at),
                },
            )
        self.assertRedirects(response, reverse("account"))
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))

    def test_unmanaged_inactive_account_is_not_activated(self):
        legacy = get_user_model().objects.create_user(
            username="synthetic-legacy", password=TEST_PASSWORD, is_active=False
        )
        account = Account.objects.create(user=legacy)
        token = issue_email_verification(account=account, address="legacy@example.com")
        verify_email(account=account, token=token)
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=account)
        with patch("django.utils.timezone.now", return_value=self.now):
            confirm_authenticator(account=account, code=self.totp.at(self.now))
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=account)
        legacy.refresh_from_db()
        self.assertFalse(legacy.is_active)
        self.assertFalse(CustomerActivation.objects.filter(user=legacy).exists())

    def test_activation_marker_cannot_be_used_with_a_different_account(self):
        self.verify_email()
        self.enroll_authenticator()
        Account.objects.filter(pk=self.account.pk).update(user=None)
        other = Account.objects.create(user=self.user)
        token = issue_email_verification(account=other, address="other@example.com")
        verify_email(account=other, token=token)
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=other)
        with patch("django.utils.timezone.now", return_value=self.now):
            confirm_authenticator(account=other, code=self.totp.at(self.now))
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=other)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_staff_or_inconsistent_pending_identity_is_rejected(self):
        self.verify_email()
        self.enroll_authenticator()
        for field in ("is_staff", "is_superuser"):
            setattr(self.user, field, True)
            self.user.save(update_fields=[field])
            with self.subTest(field=field), self.assertRaises(AccountActivationError):
                activate_verified_account(account=self.account)
            setattr(self.user, field, False)
            self.user.save(update_fields=[field])
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=self.account)
        self.assertIsNone(CustomerActivation.objects.get(user=self.user).completed_at)

    def test_unusable_password_cannot_activate_a_password_identity(self):
        self.verify_email()
        self.enroll_authenticator()
        self.user.set_unusable_password()
        self.user.save(update_fields=["password"])
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=self.account)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_unreadable_authenticator_secret_prevents_activation(self):
        self.verify_email()
        self.enroll_authenticator()
        for key in (None, Fernet.generate_key().decode("ascii")):
            with self.subTest(key_present=key is not None):
                with override_settings(ABOUTS_MFA_ENCRYPTION_KEY=key):
                    with self.assertRaises(ImproperlyConfigured):
                        activate_verified_account(account=self.account)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertIsNone(CustomerActivation.objects.get(user=self.user).completed_at)

    def test_marker_write_failure_rolls_back_user_activation(self):
        self.verify_email()
        self.enroll_authenticator()
        with patch.object(CustomerActivation, "save", side_effect=DatabaseError("synthetic")):
            with self.assertRaises(DatabaseError):
                activate_verified_account(account=self.account)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertIsNone(CustomerActivation.objects.get(user=self.user).completed_at)

    def test_naive_activation_time_is_rejected_without_state_change(self):
        self.verify_email()
        self.enroll_authenticator()
        with patch("identity.account_activation.timezone.now", return_value=datetime(2026, 1, 1)):
            with self.assertRaises(ImproperlyConfigured):
                activate_verified_account(account=self.account)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertIsNone(CustomerActivation.objects.get(user=self.user).completed_at)

    def test_missing_or_unlinked_account_is_rejected(self):
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=Account())
        with self.assertRaises(AccountActivationError):
            activate_verified_account(account=Account.objects.create())


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
@override_settings(ABOUTS_MFA_ENCRYPTION_KEY=TEST_KEY)
class AccountActivationConcurrencyTests(TransactionTestCase):
    def test_concurrent_activation_has_one_transition(self):
        account = Account.objects.create()
        token = begin_inactive_account_setup(
            account=account, password=TEST_PASSWORD, address=TEST_ADDRESS
        )
        verify_email(account=account, token=token)
        now = timezone.now().replace(microsecond=0)
        totp = pyotp.TOTP(TEST_SECRET)
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=account)
        with patch("django.utils.timezone.now", return_value=now):
            confirm_authenticator(account=account, code=totp.at(now))
        barrier = Barrier(2)

        def activate():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                user, created = activate_verified_account(account=account)
                return user.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(activate) for _ in range(2)]
            first, second = [future.result(timeout=30) for future in futures]
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(CustomerActivation.objects.filter(user_id=first[0]).count(), 1)
