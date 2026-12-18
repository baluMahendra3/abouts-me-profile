from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from core.drafts import create_draft
from core.models import Account


class AccountIdentityTests(TestCase):
    def test_linking_existing_account_preserves_its_draft(self):
        account = Account.objects.create()
        draft = create_draft(owner=account, content={"profile_type": "general", "title": "Synthetic"})
        user = get_user_model().objects.create_user(username="synthetic-user")

        account.user = user
        account.save(update_fields=["user"])
        draft.refresh_from_db()

        self.assertEqual(draft.owner_id, account.pk)
        self.assertEqual(draft.content["title"], "Synthetic")
        self.assertEqual(user.profile_account.pk, account.pk)

    def test_user_cannot_be_linked_to_multiple_accounts(self):
        user = get_user_model().objects.create_user(username="synthetic-user")
        Account.objects.create(user=user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Account.objects.create(user=user)

    def test_linked_user_is_protected_from_deletion(self):
        user = get_user_model().objects.create_user(username="synthetic-user")
        Account.objects.create(user=user)
        with self.assertRaises(ProtectedError):
            user.delete()

    def test_default_login_route_is_not_exposed(self):
        self.assertEqual(self.client.get("/accounts/login/").status_code, 404)
