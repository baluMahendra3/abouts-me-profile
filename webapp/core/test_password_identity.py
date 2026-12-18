from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from core.drafts import create_draft
from core.models import Account
from identity.credentials import IdentityLinkConflict, provision_inactive_password_identity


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
