from django.core.exceptions import ValidationError
from django.test import TestCase

from core.drafts import create_draft, open_or_create_draft
from core.models import Account, Draft


class OpenOrCreateDraftTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.content = {"profile_type": "general", "title": "Original example"}

    def test_creates_a_draft_when_the_owner_has_none(self):
        draft, created = open_or_create_draft(
            owner=self.owner, content=self.content, template_slug="general-simple"
        )
        self.assertTrue(created)
        self.assertEqual(draft.owner_id, self.owner.pk)
        self.assertEqual(draft.content["title"], "Original example")
        self.assertEqual(draft.template_slug, "general-simple")

    def test_returns_existing_draft_without_overwriting_it(self):
        original = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        original_updated_at = original.updated_at
        returned, created = open_or_create_draft(
            owner=self.owner,
            content={"profile_type": "business", "title": "Another example"},
            template_slug="business-modern",
        )
        original.refresh_from_db()
        self.assertFalse(created)
        self.assertEqual(returned.pk, original.pk)
        self.assertEqual(original.content["title"], "Original example")
        self.assertEqual(original.template_slug, "general-simple")
        self.assertEqual(original.revision, 0)
        self.assertEqual(original.updated_at, original_updated_at)
        self.assertEqual(Draft.objects.filter(owner=self.owner).count(), 1)

    def test_another_owner_does_not_receive_the_existing_draft(self):
        original = create_draft(owner=self.owner, content=self.content)
        other = Account.objects.create()
        returned, created = open_or_create_draft(owner=other, content=self.content)
        self.assertTrue(created)
        self.assertNotEqual(returned.pk, original.pk)
        self.assertEqual(returned.owner_id, other.pk)

    def test_existing_draft_is_returned_even_if_new_input_is_invalid(self):
        original = create_draft(owner=self.owner, content=self.content)
        returned, created = open_or_create_draft(
            owner=self.owner,
            content={"profile_type": "general", "title": "x" * 101},
            template_slug="unknown",
        )
        self.assertFalse(created)
        self.assertEqual(returned.pk, original.pk)
        original.refresh_from_db()
        self.assertEqual(original.content["title"], "Original example")
        self.assertEqual(original.revision, 0)

    def test_invalid_new_draft_is_rejected(self):
        with self.assertRaises(ValidationError):
            open_or_create_draft(
                owner=self.owner, content={"profile_type": "general", "title": "x" * 101}
            )
        with self.assertRaises(ValidationError):
            open_or_create_draft(owner=self.owner, content=self.content, template_slug="unknown")
        self.assertFalse(Draft.objects.filter(owner=self.owner).exists())
