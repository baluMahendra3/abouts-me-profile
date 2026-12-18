import hashlib
import traceback
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError
from django.test import TestCase
from email_validator import EmailNotValidError

from core.drafts import create_draft
from core.models import Account
from identity.email_verification import (
    EmailVerificationError,
    issue_email_verification,
    verify_email,
)
from identity.models import EmailVerificationChallenge, VerifiedEmail


class EmailVerificationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="synthetic-user", is_active=False
        )
        self.account = Account.objects.create(user=self.user)
        self.start = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

    def _issue(self, address="Alice@example.com", at=None, account=None):
        with patch("identity.email_verification.timezone.now", return_value=at or self.start):
            return issue_email_verification(account=account or self.account, address=address)

    def _verify(self, token, at=None, account=None):
        with patch("identity.email_verification.timezone.now", return_value=at or self.start):
            return verify_email(account=account or self.account, token=token)

    def test_issue_stores_only_digest_and_verifies_without_activating_user(self):
        draft = create_draft(
            owner=self.account, content={"profile_type": "general", "title": "Synthetic draft"}
        )
        token = self._issue("Alice@Example.com")
        challenge = EmailVerificationChallenge.objects.get(account=self.account)
        self.assertNotEqual(challenge.token_digest, token)
        self.assertEqual(challenge.token_digest, hashlib.sha256(token.encode("ascii")).hexdigest())
        self.assertEqual(challenge.expires_at - challenge.issued_at, timedelta(minutes=5))

        verified = self._verify(token, at=self.start + timedelta(minutes=4, seconds=59))
        challenge.refresh_from_db()
        self.user.refresh_from_db()
        draft.refresh_from_db()
        self.assertEqual(verified.address, "Alice@example.com")
        self.assertEqual(verified.address_key, "alice@example.com")
        self.assertIsNotNone(challenge.consumed_at)
        self.assertFalse(self.user.is_active)
        self.assertEqual(draft.content["title"], "Synthetic draft")

    def test_exact_expiry_is_rejected_without_consuming_the_token(self):
        token = self._issue()
        with self.assertRaises(EmailVerificationError):
            self._verify(token, at=self.start + timedelta(minutes=5))
        challenge = EmailVerificationChallenge.objects.get(account=self.account)
        self.assertIsNone(challenge.consumed_at)
        self.assertFalse(VerifiedEmail.objects.exists())

    def test_resend_invalidates_previous_token_and_success_cannot_be_replayed(self):
        first = self._issue()
        second = self._issue("new@example.com", at=self.start + timedelta(minutes=1))
        self.assertNotEqual(first, second)
        with self.assertRaises(EmailVerificationError):
            self._verify(first, at=self.start + timedelta(minutes=1))
        verified = self._verify(second, at=self.start + timedelta(minutes=1))
        self.assertEqual(verified.address, "new@example.com")
        with self.assertRaises(EmailVerificationError):
            self._verify(second, at=self.start + timedelta(minutes=1))
        self.assertEqual(VerifiedEmail.objects.filter(account=self.account).count(), 1)

    def test_case_and_internationalized_domain_share_a_unique_identity(self):
        self._verify(self._issue("User@b\u00fccher.example"))
        other_user = get_user_model().objects.create_user(username="other", is_active=False)
        other = Account.objects.create(user=other_user)
        token = self._issue("user@xn--bcher-kva.example", account=other)
        with self.assertRaises(EmailVerificationError):
            self._verify(token, account=other)
        self.assertFalse(VerifiedEmail.objects.filter(account=other).exists())
        self.assertIsNone(EmailVerificationChallenge.objects.get(account=other).consumed_at)

    def test_international_local_part_is_supported(self):
        address = "\u092a\u0930\u0940\u0915\u094d\u0937\u093e@example.com"
        verified = self._verify(self._issue(address))
        self.assertEqual(verified.address, address)
        self.assertEqual(verified.address_key, address)

    def test_international_local_part_uses_case_insensitive_matching(self):
        self._verify(self._issue("Stra\u00dfe@example.com"))
        other_user = get_user_model().objects.create_user(username="other", is_active=False)
        other = Account.objects.create(user=other_user)
        token = self._issue("STRASSE@example.com", account=other)
        with self.assertRaises(EmailVerificationError):
            self._verify(token, account=other)
        self.assertEqual(VerifiedEmail.objects.count(), 1)

    def test_invalid_input_and_unlinked_account_are_rejected(self):
        for address in ("bad@@example.com", " " * 255, ""):
            with self.subTest(address=address), self.assertRaises(ValidationError):
                self._issue(address)
        unlinked = Account.objects.create()
        with self.assertRaises(EmailVerificationError):
            self._issue(account=unlinked)
        for token in ("bad", "a" * 44, "\u00e9" * 43):
            with self.subTest(token=token), self.assertRaises(EmailVerificationError):
                self._verify(token)
        self.assertFalse(EmailVerificationChallenge.objects.exists())

    def test_invalid_address_does_not_expose_input_in_exception_trace(self):
        with patch(
            "identity.email_verification.validate_email",
            side_effect=EmailNotValidError("synthetic bad address: private@example.com"),
        ):
            with self.assertRaises(ValidationError) as error:
                self._issue("private@example.com")
        trace = "".join(traceback.format_exception(error.exception))
        self.assertNotIn("private@example.com", trace)

    def test_other_account_cannot_use_token(self):
        token = self._issue()
        other_user = get_user_model().objects.create_user(username="other", is_active=False)
        other = Account.objects.create(user=other_user)
        with self.assertRaises(EmailVerificationError):
            self._verify(token, account=other)
        self.assertFalse(VerifiedEmail.objects.exists())
        self.assertIsNone(EmailVerificationChallenge.objects.get(account=self.account).consumed_at)

    def test_failed_consumption_rolls_back_verified_email(self):
        token = self._issue()
        with patch.object(EmailVerificationChallenge, "save", side_effect=DatabaseError("synthetic")):
            with self.assertRaises(DatabaseError):
                self._verify(token)
        self.assertFalse(VerifiedEmail.objects.exists())
        self.assertIsNone(EmailVerificationChallenge.objects.get(account=self.account).consumed_at)

    def test_unrelated_integrity_errors_are_not_silenced(self):
        token = self._issue()
        with patch.object(VerifiedEmail.objects, "create", side_effect=IntegrityError("synthetic")):
            with self.assertRaises(IntegrityError):
                self._verify(token)

    def test_duplicate_email_does_not_expose_address_in_exception_trace(self):
        self._verify(self._issue("private@example.com"))
        other_user = get_user_model().objects.create_user(username="other", is_active=False)
        other = Account.objects.create(user=other_user)
        token = self._issue("private@example.com", account=other)
        duplicate = IntegrityError("duplicate key: private@example.com")
        with patch.object(VerifiedEmail.objects, "create", side_effect=duplicate):
            with self.assertRaises(EmailVerificationError) as error:
                self._verify(token, account=other)
        trace = "".join(traceback.format_exception(error.exception))
        self.assertNotIn("private@example.com", trace)
