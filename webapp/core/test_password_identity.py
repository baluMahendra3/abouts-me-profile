from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.test import TestCase
from django.utils import timezone

from core.drafts import create_draft
from core.models import Account
from identity.credentials import IdentityLinkConflict, provision_inactive_password_identity
from identity.models import (
    AuthenticatorDevice,
    CustomerActivation,
    EmailVerificationChallenge,
    VerifiedEmail,
)


class PasswordIdentityTests(TestCase):
    def setUp(self):
        self.account = Account.objects.create()
        self.password = "Synthetic!Passphrase2026"

    def test_provision_hashes_password_and_keeps_identity_inactive(self):
        draft = create_draft(
            owner=self.account, content={"profile_type": "general", "title": "Synthetic draft"}
        )
        user = provision_inactive_password_identity(account=self.account, password=self.password)

        self.account.refresh_from_db()
        draft.refresh_from_db()
        self.assertEqual(self.account.user_id, user.pk)
        self.assertFalse(user.is_active)
        self.assertNotEqual(user.password, self.password)
        self.assertTrue(user.check_password(self.password))
        marker = CustomerActivation.objects.get(user=user)
        self.assertEqual(marker.account_id, self.account.pk)
        self.assertIsNone(marker.completed_at)
        self.assertIsNone(authenticate(username=user.username, password=self.password))
        self.assertEqual(draft.owner_id, self.account.pk)
        self.assertEqual(draft.content["title"], "Synthetic draft")

    def test_weak_or_oversized_passwords_do_not_create_identity(self):
        cases = (
            ("short", "password_too_short"),
            ("password", "password_too_common"),
            ("12345678", "password_entirely_numeric"),
            ("x" * 1025, "password_too_long"),
        )
        for password, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(ValidationError) as error:
                    provision_inactive_password_identity(account=self.account, password=password)
                self.assertIn(code, [item.code for item in error.exception.error_list])
        self.account.refresh_from_db()
        self.assertIsNone(self.account.user_id)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_existing_link_is_not_replaced_and_new_identity_rolls_back(self):
        original = provision_inactive_password_identity(account=self.account, password=self.password)
        before = get_user_model().objects.count()

        with self.assertRaises(IdentityLinkConflict):
            provision_inactive_password_identity(account=self.account, password=self.password)

        self.account.refresh_from_db()
        self.assertEqual(self.account.user_id, original.pk)
        self.assertEqual(get_user_model().objects.count(), before)

    def test_missing_account_does_not_leave_an_orphan_identity(self):
        missing_account = Account()
        with self.assertRaises(IdentityLinkConflict):
            provision_inactive_password_identity(account=missing_account, password=self.password)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_activation_marker_failure_rolls_back_identity_and_link(self):
        with patch.object(CustomerActivation.objects, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaises(DatabaseError):
                provision_inactive_password_identity(account=self.account, password=self.password)
        self.account.refresh_from_db()
        self.assertIsNone(self.account.user_id)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_existing_identity_evidence_blocks_new_provisioning(self):
        now = timezone.now()
        for kind in ("verified", "challenge", "authenticator", "marker"):
            account = Account.objects.create()
            if kind == "verified":
                VerifiedEmail.objects.create(
                    account=account, address="existing@example.com",
                    address_key="existing@example.com", verified_at=now,
                )
            elif kind == "challenge":
                EmailVerificationChallenge.objects.create(
                    account=account, address="pending@example.com",
                    address_key="pending@example.com", token_digest="0" * 64,
                    issued_at=now, expires_at=now + timedelta(minutes=5),
                )
            elif kind == "authenticator":
                AuthenticatorDevice.objects.create(
                    account=account, encrypted_secret="synthetic", confirmed_at=now
                )
            else:
                user = get_user_model().objects.create_user(
                    username="synthetic-marker-user", is_active=False
                )
                CustomerActivation.objects.create(account=account, user=user)
            before = get_user_model().objects.count()
            with self.subTest(kind=kind), self.assertRaises(IdentityLinkConflict):
                provision_inactive_password_identity(account=account, password=self.password)
            account.refresh_from_db()
            self.assertIsNone(account.user_id)
            self.assertEqual(get_user_model().objects.count(), before)
