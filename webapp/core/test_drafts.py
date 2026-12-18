from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import (
    IntegrityError,
    close_old_connections,
    connection,
    connections,
    transaction,
)
from django.db.models import F
from django.test import TestCase, TransactionTestCase

from core import drafts as draft_service
from core.drafts import (
    DraftWriteConflict,
    create_draft,
    save_draft,
    select_draft_sections,
    switch_draft_template,
)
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

    def test_select_and_switch_template_preserves_content(self):
        content = {**self.content, "profile_type": "professional", "role_or_category": "Example role"}
        draft = create_draft(owner=self.owner, content=content, template_slug="professional-classic")
        revision = switch_draft_template(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, template_slug="professional-modern"
        )
        draft.refresh_from_db()
        self.assertEqual(revision, 1)
        self.assertEqual(draft.template_slug, "professional-modern")
        self.assertEqual(draft.content, content)

    def test_legacy_unselected_draft_can_select_a_template(self):
        draft = create_draft(owner=self.owner, content=self.content)
        self.assertIsNone(draft.template_slug)
        switch_draft_template(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, template_slug="general-simple"
        )
        draft.refresh_from_db()
        self.assertEqual(draft.template_slug, "general-simple")
        self.assertEqual(draft.content, self.content)

    def test_incompatible_or_unknown_templates_do_not_change_draft(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        for slug in ("business-modern", "unknown", ""):
            with self.subTest(slug=slug), self.assertRaises(ValidationError):
                switch_draft_template(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0, template_slug=slug
                )
        with self.assertRaises(ValidationError):
            save_draft(
                owner=self.owner, draft_id=draft.pk, expected_revision=0,
                content={**self.content, "profile_type": "business"},
            )
        draft.refresh_from_db()
        self.assertEqual(draft.template_slug, "general-simple")
        self.assertEqual(draft.revision, 0)
        self.assertEqual(draft.content, self.content)

    def test_template_switch_rejects_stale_revision_and_other_owner(self):
        draft = create_draft(owner=self.owner, content=self.content)
        other = Account.objects.create()
        for owner, revision in ((self.owner, 1), (other, 0)):
            with self.subTest(owner=owner.pk, revision=revision), self.assertRaises(DraftWriteConflict):
                switch_draft_template(
                    owner=owner, draft_id=draft.pk, expected_revision=revision, template_slug="general-simple"
                )
        draft.refresh_from_db()
        self.assertIsNone(draft.template_slug)
        self.assertEqual(draft.revision, 0)

    def test_create_rejects_incompatible_template(self):
        with self.assertRaises(ValidationError):
            create_draft(owner=self.owner, content=self.content, template_slug="professional-classic")
        self.assertFalse(Draft.objects.filter(owner=self.owner).exists())

    def test_select_and_reorder_sections_preserves_all_draft_content(self):
        content = {**self.content, "custom_text": "Keep this custom text"}
        draft = create_draft(owner=self.owner, content=content, template_slug="general-simple")
        self.assertEqual(draft.section_order, [])

        revision = select_draft_sections(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            sections=["about", "services", "achievements", "gallery", "custom"],
        )
        self.assertEqual(revision, 1)
        revision = select_draft_sections(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            sections=["contact", "about"],
        )
        draft.refresh_from_db()
        self.assertEqual(draft.section_order, ["contact", "about"])
        self.assertEqual(draft.content, content)
        self.assertEqual(draft.template_slug, "general-simple")
        self.assertEqual(revision, 2)

        select_draft_sections(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision, sections=[]
        )
        draft.refresh_from_db()
        self.assertEqual(draft.section_order, [])
        self.assertEqual(draft.content["custom_text"], "Keep this custom text")

    def test_invalid_section_selections_do_not_change_the_draft(self):
        draft = create_draft(owner=self.owner, content=self.content)
        invalid = (
            ["about", "services", "achievements", "gallery", "contact", "custom"],
            ["about", "about"],
            ["unknown"],
            ["about", 1],
            "about",
        )
        for sections in invalid:
            with self.subTest(sections=sections), self.assertRaises(ValidationError):
                select_draft_sections(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0, sections=sections
                )
        draft.refresh_from_db()
        self.assertEqual(draft.section_order, [])
        self.assertEqual(draft.revision, 0)
        self.assertEqual(draft.content, self.content)

    def test_saving_and_switching_template_preserves_section_selection(self):
        content = {**self.content, "profile_type": "professional", "role_or_category": "Example"}
        draft = create_draft(owner=self.owner, content=content, template_slug="professional-classic")
        revision = select_draft_sections(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            sections=["gallery", "about", "custom"],
        )
        revision = save_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            content={**content, "title": "Updated"},
        )
        switch_draft_template(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            template_slug="professional-modern",
        )
        draft.refresh_from_db()
        self.assertEqual(draft.section_order, ["gallery", "about", "custom"])
        self.assertEqual(draft.content["title"], "Updated")
        self.assertEqual(draft.template_slug, "professional-modern")

    def test_section_selection_rejects_stale_revision_and_other_owner(self):
        draft = create_draft(owner=self.owner, content=self.content)
        other = Account.objects.create()
        for owner, revision in ((self.owner, 1), (other, 0)):
            with self.subTest(owner=owner.pk, revision=revision), self.assertRaises(DraftWriteConflict):
                select_draft_sections(
                    owner=owner, draft_id=draft.pk, expected_revision=revision, sections=["about"]
                )
        with self.assertRaises(ValueError):
            select_draft_sections(
                owner=self.owner, draft_id=draft.pk, expected_revision=-1, sections=["about"]
            )
        draft.refresh_from_db()
        self.assertEqual(draft.section_order, [])
        self.assertEqual(draft.content, self.content)

    def test_section_selection_detects_a_change_between_read_and_write(self):
        draft = create_draft(owner=self.owner, content=self.content)
        read_draft = draft_service._draft_at_revision

        def change_after_read(**kwargs):
            existing = read_draft(**kwargs)
            Draft.objects.filter(pk=existing.pk).update(revision=F("revision") + 1)
            return existing

        with patch("core.drafts._draft_at_revision", side_effect=change_after_read):
            with self.assertRaises(DraftWriteConflict):
                select_draft_sections(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0, sections=["about"]
                )
        draft.refresh_from_db()
        self.assertEqual(draft.section_order, [])
        self.assertEqual(draft.content, self.content)

    def test_switch_detects_a_change_between_read_and_write(self):
        draft = create_draft(owner=self.owner, content=self.content)
        read_draft = draft_service._draft_at_revision

        def change_after_read(**kwargs):
            existing = read_draft(**kwargs)
            Draft.objects.filter(pk=existing.pk).update(revision=F("revision") + 1)
            return existing

        with patch("core.drafts._draft_at_revision", side_effect=change_after_read):
            with self.assertRaises(DraftWriteConflict):
                switch_draft_template(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0, template_slug="general-simple"
                )
        draft.refresh_from_db()
        self.assertEqual(draft.revision, 1)
        self.assertIsNone(draft.template_slug)
        self.assertEqual(draft.content, self.content)


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class DraftConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.content = {
            "profile_type": "general",
            "title": "Synthetic example",
            "role_or_category": "",
            "description": "Original description",
            "custom_text": "Preserve this",
        }
        self.draft = create_draft(owner=self.owner, content=self.content)

    def run_competing_writes(self, first, second):
        barrier = Barrier(2)
        read_draft = draft_service._draft_at_revision

        def synchronized_read(**kwargs):
            draft = read_draft(**kwargs)
            barrier.wait(timeout=10)
            return draft

        def run(action):
            close_old_connections()
            try:
                try:
                    return "success", action()
                except DraftWriteConflict:
                    return "conflict", None
            finally:
                connections["default"].close()

        with patch("core.drafts._draft_at_revision", side_effect=synchronized_read):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(run, action) for action in (first, second)]
                return [future.result(timeout=30) for future in futures]

    def test_competing_section_changes_do_not_overwrite_each_other(self):
        results = self.run_competing_writes(
            lambda: select_draft_sections(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0, sections=["about"]
            ),
            lambda: select_draft_sections(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0, sections=["contact"]
            ),
        )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertIn(self.draft.section_order, (["about"], ["contact"]))
        self.assertEqual(self.draft.revision, 1)
        self.assertEqual(self.draft.content, self.content)

    def test_content_save_and_section_change_do_not_lose_each_other(self):
        updated = {**self.content, "title": "Updated"}
        results = self.run_competing_writes(
            lambda: save_draft(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0, content=updated
            ),
            lambda: select_draft_sections(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0, sections=["about"]
            ),
        )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.revision, 1)
        self.assertIn(
            (self.draft.content["title"], self.draft.section_order),
            (("Updated", []), ("Synthetic example", ["about"])),
        )
        self.assertEqual(self.draft.content["custom_text"], "Preserve this")
