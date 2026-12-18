from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from core.drafts import DraftWriteConflict, create_draft, save_draft
from core.models import Account, Draft


class DraftStorageTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.content = {
            "profile_type": "general",
            "title": "Synthetic example",
            "role_or_category": "",
            "description": "Original description",
            "custom_text": "",
        }

    def test_one_draft_per_owner_is_enforced_by_database(self):
        first = create_draft(owner=self.owner, content=self.content)
        with self.assertRaises(IntegrityError), transaction.atomic():
            create_draft(owner=self.owner, content=self.content)
        other = Account.objects.create()
        second = create_draft(owner=other, content=self.content)
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(Draft.objects.filter(owner=self.owner).count(), 1)

    def test_save_uses_revision_and_rejects_stale_or_other_owner(self):
        draft = create_draft(owner=self.owner, content=self.content)
        changed = {**self.content, "title": "Updated"}
        self.assertEqual(
            save_draft(owner=self.owner, draft_id=draft.pk, expected_revision=0, content=changed),
            1,
        )
        other = Account.objects.create()
        for owner, revision in ((self.owner, 0), (other, 1)):
            with self.subTest(owner=owner.pk, revision=revision):
                with self.assertRaises(DraftWriteConflict):
                    save_draft(
                        owner=owner, draft_id=draft.pk, expected_revision=revision, content=self.content
                    )
        draft.refresh_from_db()
        self.assertEqual(draft.revision, 1)
        self.assertEqual(draft.content["title"], "Updated")
        self.assertEqual(draft.content["description"], "Original description")

    def test_invalid_content_and_revision_do_not_overwrite_existing_draft(self):
        draft = create_draft(owner=self.owner, content=self.content)
        invalid = (
            {**self.content, "title": "x" * 101},
            {**self.content, "unexpected": "must not be discarded"},
            {**self.content, "title": 42},
            {"profile_type": "general", "title": "Partial update"},
        )
        for content in invalid:
            with self.subTest(content=content), self.assertRaises(ValidationError):
                save_draft(owner=self.owner, draft_id=draft.pk, expected_revision=0, content=content)
        with self.assertRaises(ValueError):
            save_draft(owner=self.owner, draft_id=draft.pk, expected_revision=-1, content=self.content)
        draft.refresh_from_db()
        self.assertEqual(draft.revision, 0)
        self.assertEqual(draft.content["title"], "Synthetic example")
        self.assertEqual(draft.content["description"], "Original description")

    def test_incomplete_content_can_start_a_draft(self):
        draft = create_draft(owner=self.owner, content={"profile_type": "general"})
        self.assertEqual(draft.content["title"], "")
