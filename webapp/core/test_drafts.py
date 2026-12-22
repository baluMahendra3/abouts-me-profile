from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import (
    DatabaseError,
    IntegrityError,
    close_old_connections,
    connection,
    connections,
    transaction,
)
from django.db.models import F
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase, override_settings

from core import drafts as draft_service
from core import draft_reviews as review_service
from core.draft_reviews import DraftReviewConflict, extend_draft_review, review_at
from core.draft_editing import DraftEdits, open_or_create_edited_draft, save_edited_draft
from core.drafts import (
    DraftWriteConflict,
    create_draft,
    draft_search_metadata,
    draft_sections,
    open_or_create_draft,
    rename_draft_section,
    save_draft,
    set_draft_appearance,
    set_draft_contact_actions,
    set_draft_desired_address,
    set_draft_section_text,
    select_draft_sections,
    set_draft_search_metadata,
    switch_draft_template,
    validate_draft_content_for_publication,
)
from core.models import Account, Draft


class DraftEditingContractTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.content = {
            "profile_type": "general",
            "title": "Original",
            "role_or_category": "",
            "description": "Original description",
            "custom_text": "",
        }

    def edits(self, **changes):
        values = {
            "content": {**self.content, "title": "Changed"},
            "template_slug": None,
            "sections": None,
            "section_order": None,
            "section_titles": None,
            "section_texts": None,
            "presentation": None,
        }
        return DraftEdits(**{**values, **changes})

    def test_application_service_rejects_cross_owner_and_stale_edits(self):
        draft = create_draft(owner=self.owner, content=self.content)
        other = Account.objects.create()
        for owner, revision in ((other, 0), (self.owner, 1)):
            with self.subTest(owner=owner.pk, revision=revision):
                with self.assertRaises(DraftWriteConflict):
                    save_edited_draft(
                        owner=owner, draft_id=draft.pk, expected_revision=revision,
                        edits=self.edits(),
                    )
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.revision, 0)

    def test_incomplete_section_contract_rolls_back_content(self):
        draft = create_draft(owner=self.owner, content=self.content)
        for edits in (
            self.edits(section_order=("about",)),
            self.edits(section_titles={"about": "Name"}),
        ):
            with self.subTest(edits=edits), self.assertRaises(ValidationError):
                save_edited_draft(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0, edits=edits,
                )
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.revision, 0)

    def test_create_or_open_contract_does_not_replace_existing_draft(self):
        original = create_draft(owner=self.owner, content=self.content)
        returned, created = open_or_create_edited_draft(owner=self.owner, edits=self.edits())
        self.assertFalse(created)
        self.assertEqual(returned.pk, original.pk)
        original.refresh_from_db()
        self.assertEqual(original.content, self.content)
        self.assertEqual(original.revision, 0)

    def test_category_and_template_change_is_atomic_and_revision_checked(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        changes = self.edits(
            content={**self.content, "profile_type": "business", "role_or_category": "Example"},
            template_slug="business-modern",
        )
        revision = save_edited_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, edits=changes,
        )
        self.assertEqual(revision, 1)
        draft.refresh_from_db()
        self.assertEqual(draft.content["profile_type"], "business")
        self.assertEqual(draft.template_slug, "business-modern")
        with self.assertRaises(DraftWriteConflict):
            save_edited_draft(
                owner=self.owner, draft_id=draft.pk, expected_revision=0, edits=self.edits(),
            )
        draft.refresh_from_db()
        self.assertEqual(draft.content["profile_type"], "business")
        self.assertEqual(draft.template_slug, "business-modern")

    def test_category_change_rejects_an_incompatible_existing_template(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        changes = self.edits(content={**self.content, "profile_type": "business"})
        with self.assertRaises(ValidationError):
            save_edited_draft(
                owner=self.owner, draft_id=draft.pk, expected_revision=0, edits=changes,
            )
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.template_slug, "general-simple")
        self.assertEqual(draft.revision, 0)

    def test_matching_save_retry_returns_the_original_revision(self):
        draft = create_draft(owner=self.owner, content=self.content)
        operation_id = uuid4()
        changes = self.edits()
        first = save_edited_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            edits=changes, operation_id=operation_id,
        )
        retry = save_edited_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            edits=changes, operation_id=operation_id,
        )
        draft.refresh_from_db()
        self.assertEqual((first, retry, draft.revision), (1, 1, 1))
        self.assertEqual(draft.content["title"], "Changed")
        self.assertNotIn("Changed", draft.last_save_fingerprint)

    def test_retry_ignores_mapping_order_and_retains_all_saved_changes(self):
        draft = create_draft(owner=self.owner, content=self.content)
        operation_id = uuid4()
        changes = self.edits(sections=("about",), section_order=("about",))
        first = save_edited_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            edits=changes, operation_id=operation_id,
        )
        reordered = self.edits(
            content=dict(reversed(list(changes.content.items()))),
            sections=("about",), section_order=("about",),
        )
        retry = save_edited_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            edits=reordered, operation_id=operation_id,
        )
        draft.refresh_from_db()
        self.assertEqual((first, retry, draft.revision), (2, 2, 2))
        self.assertEqual(draft.section_order, ["about"])

    def test_save_retry_rejects_changed_input_and_other_owners(self):
        draft = create_draft(owner=self.owner, content=self.content)
        operation_id = uuid4()
        save_edited_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            edits=self.edits(), operation_id=operation_id,
        )
        for owner, revision, edits in (
            (self.owner, 0, self.edits(content={**self.content, "title": "Different"})),
            (self.owner, 1, self.edits()),
            (Account.objects.create(), 0, self.edits()),
        ):
            with self.subTest(owner=owner.pk, revision=revision), self.assertRaises(DraftWriteConflict):
                save_edited_draft(
                    owner=owner, draft_id=draft.pk, expected_revision=revision,
                    edits=edits, operation_id=operation_id,
                )
        draft.refresh_from_db()
        self.assertEqual((draft.content["title"], draft.revision), ("Changed", 1))

    def test_save_retry_does_not_hide_a_later_draft_change(self):
        draft = create_draft(owner=self.owner, content=self.content)
        operation_id = uuid4()
        save_edited_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            edits=self.edits(), operation_id=operation_id,
        )
        save_edited_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=1,
            edits=self.edits(content={**self.content, "title": "Later"}),
        )
        with self.assertRaises(DraftWriteConflict):
            save_edited_draft(
                owner=self.owner, draft_id=draft.pk, expected_revision=0,
                edits=self.edits(), operation_id=operation_id,
            )
        draft.refresh_from_db()
        self.assertEqual((draft.content["title"], draft.revision), ("Later", 2))

    def test_receipt_write_failure_rolls_back_the_draft(self):
        draft = create_draft(owner=self.owner, content=self.content)
        update = QuerySet.update

        def fail_receipt(queryset, **changes):
            if queryset.model is Draft and "last_save_operation_id" in changes:
                raise DatabaseError("synthetic failure")
            return update(queryset, **changes)

        with patch.object(QuerySet, "update", new=fail_receipt):
            with self.assertRaises(DatabaseError):
                save_edited_draft(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0,
                    edits=self.edits(), operation_id=uuid4(),
                )
        draft.refresh_from_db()
        self.assertEqual((draft.content, draft.revision), (self.content, 0))
        self.assertIsNone(draft.last_save_operation_id)

    def test_retry_accepts_a_configured_previous_secret(self):
        draft = create_draft(owner=self.owner, content=self.content)
        operation_id = uuid4()
        with override_settings(SECRET_KEY="synthetic-old-key", SECRET_KEY_FALLBACKS=[]):
            save_edited_draft(
                owner=self.owner, draft_id=draft.pk, expected_revision=0,
                edits=self.edits(), operation_id=operation_id,
            )
        with override_settings(
            SECRET_KEY="synthetic-new-key", SECRET_KEY_FALLBACKS=["synthetic-old-key"]
        ):
            revision = save_edited_draft(
                owner=self.owner, draft_id=draft.pk, expected_revision=0,
                edits=self.edits(), operation_id=operation_id,
            )
        self.assertEqual(revision, 1)
        with override_settings(SECRET_KEY="synthetic-new-key", SECRET_KEY_FALLBACKS=[]):
            with self.assertRaises(DraftWriteConflict):
                save_edited_draft(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0,
                    edits=self.edits(), operation_id=operation_id,
                )

    def test_retry_rejects_nonserializable_values_without_overwriting(self):
        draft = create_draft(owner=self.owner, content=self.content)
        operation_id = uuid4()
        save_edited_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            edits=self.edits(), operation_id=operation_id,
        )
        with self.assertRaises(ValidationError):
            save_edited_draft(
                owner=self.owner, draft_id=draft.pk, expected_revision=0,
                edits=self.edits(content={**self.content, "title": object()}),
                operation_id=operation_id,
            )
        draft.refresh_from_db()
        self.assertEqual((draft.content["title"], draft.revision), ("Changed", 1))

    def test_database_rejects_partial_save_receipts(self):
        draft = create_draft(owner=self.owner, content=self.content)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Draft.objects.filter(pk=draft.pk).update(last_save_operation_id=uuid4())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Draft.objects.filter(pk=draft.pk).update(
                last_save_operation_id=uuid4(), last_save_revision=1,
                last_save_fingerprint="synthetic-fingerprint",
            )
        draft.refresh_from_db()
        self.assertIsNone(draft.last_save_operation_id)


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

    def test_desired_address_is_unreserved_and_can_remain_incomplete(self):
        draft = create_draft(owner=self.owner, content=self.content)
        revision = set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="MY-"
        )
        draft.refresh_from_db()
        self.assertEqual(draft.desired_address, "my-")
        self.assertEqual(draft.content, self.content)
        other = Account.objects.create()
        other_draft = create_draft(owner=other, content=self.content)
        set_draft_desired_address(
            owner=other, draft_id=other_draft.pk, expected_revision=0, name="my-"
        )
        with self.assertRaises(DraftWriteConflict):
            set_draft_desired_address(
                owner=self.owner, draft_id=draft.pk, expected_revision=0, name="new-name"
            )
        with self.assertRaises(ValidationError):
            set_draft_desired_address(
                owner=self.owner, draft_id=draft.pk, expected_revision=revision, name="x" * 101
            )
        draft.refresh_from_db()
        self.assertEqual(draft.desired_address, "my-")
        self.assertEqual(draft.revision, revision)

    def test_invalid_unicode_draft_address_is_preserved_for_correction(self):
        draft = create_draft(owner=self.owner, content=self.content)
        revision = set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="\u00c4bc_"
        )
        draft.refresh_from_db()
        self.assertEqual(draft.desired_address, "\u00c4bc_")
        revision = set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision, name=""
        )
        draft.refresh_from_db()
        self.assertIsNone(draft.desired_address)
        self.assertEqual(draft.revision, revision)

    def test_appearance_choice_survives_content_and_template_edits(self):
        content = {**self.content, "profile_type": "professional", "role_or_category": "Example"}
        draft = create_draft(owner=self.owner, content=content, template_slug="professional-classic")
        self.assertEqual(draft.appearance_preset, "template-default")
        revision = set_draft_appearance(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, preset="forest"
        )
        updated = {**content, "title": "Changed"}
        revision = save_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision, content=updated
        )
        switch_draft_template(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            template_slug="professional-modern",
        )
        draft.refresh_from_db()
        self.assertEqual(draft.appearance_preset, "forest")
        self.assertEqual(draft.content, updated)
        self.assertEqual(draft.template_slug, "professional-modern")

    def test_section_text_survives_selection_and_template_changes(self):
        content = {**self.content, "profile_type": "professional", "role_or_category": "Example"}
        draft = create_draft(owner=self.owner, content=content, template_slug="professional-classic")
        revision = set_draft_section_text(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            section="about", text="About text",
        )
        revision = set_draft_section_text(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            section="services", text="Hidden services",
        )
        revision = select_draft_sections(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision, sections=["about"]
        )
        switch_draft_template(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            template_slug="professional-modern",
        )
        draft.refresh_from_db()
        self.assertEqual(draft.section_texts, {"about": "About text", "services": "Hidden services"})
        self.assertEqual(draft.section_order, ["about"])

    def test_invalid_or_stale_section_text_does_not_change_draft(self):
        draft = create_draft(owner=self.owner, content=self.content)
        revision = set_draft_section_text(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            section="about", text="a" * 2000,
        )
        for section, text in (("about", "a" * 2001), ("about", None), ("custom", "text")):
            with self.subTest(section=section), self.assertRaises(ValidationError):
                set_draft_section_text(
                    owner=self.owner, draft_id=draft.pk, expected_revision=revision,
                    section=section, text=text,
                )
        other = Account.objects.create()
        for owner, expected in ((self.owner, 0), (other, revision)):
            with self.subTest(owner=owner.pk), self.assertRaises(DraftWriteConflict):
                set_draft_section_text(
                    owner=owner, draft_id=draft.pk, expected_revision=expected,
                    section="about", text="Changed",
                )
        draft.refresh_from_db()
        self.assertEqual(draft.section_texts, {"about": "a" * 2000})
        self.assertEqual(draft.revision, revision)

    def test_contact_text_limit_is_enforced_without_losing_saved_text(self):
        draft = create_draft(owner=self.owner, content=self.content)
        revision = set_draft_section_text(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            section="contact", text="x" * 2000,
        )
        with self.assertRaises(ValidationError):
            set_draft_section_text(
                owner=self.owner, draft_id=draft.pk, expected_revision=revision,
                section="contact", text="x" * 2001,
            )
        draft.refresh_from_db()
        self.assertEqual(draft.section_texts["contact"], "x" * 2000)
        self.assertEqual(draft.revision, revision)

    def test_invalid_stored_section_text_blocks_content_validation(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        Draft.objects.filter(pk=draft.pk).update(section_texts={"about": "x" * 2001})
        with self.assertRaises(ValidationError):
            validate_draft_content_for_publication(
                owner=self.owner, draft_id=draft.pk, expected_revision=0
            )

    def test_appearance_rejects_invalid_or_unauthorized_writes(self):
        draft = create_draft(owner=self.owner, content=self.content)
        for preset in ("unknown", "", None):
            with self.subTest(preset=preset), self.assertRaises(ValidationError):
                set_draft_appearance(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0, preset=preset
                )
        other = Account.objects.create()
        for owner, revision in ((self.owner, 1), (other, 0)):
            with self.subTest(owner=owner.pk, revision=revision), self.assertRaises(DraftWriteConflict):
                set_draft_appearance(
                    owner=owner, draft_id=draft.pk, expected_revision=revision, preset="warm"
                )
        draft.refresh_from_db()
        self.assertEqual(draft.appearance_preset, "template-default")
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.revision, 0)

    def test_publication_content_check_rejects_invalid_stored_appearance(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        draft.appearance_preset = "unknown"
        with patch("core.drafts._draft_at_revision", return_value=draft):
            with self.assertRaises(ValidationError):
                validate_draft_content_for_publication(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0
                )
        draft.refresh_from_db()
        self.assertEqual(draft.appearance_preset, "template-default")
        self.assertEqual(draft.revision, 0)

    def test_search_metadata_defaults_to_limited_profile_text(self):
        title = "\u00e9" * 59 + " " + "x" * 40
        description = "d" * 199 + " " + "z" * 300
        draft = create_draft(
            owner=self.owner, content={**self.content, "title": title, "description": description}
        )
        self.assertEqual(draft_search_metadata(draft), (title[:60], description[:200]))
        self.assertTrue(draft_search_metadata(draft)[0].endswith(" "))
        self.assertTrue(draft_search_metadata(draft)[1].endswith(" "))

    def test_custom_search_metadata_survives_edits_and_can_return_to_defaults(self):
        content = {**self.content, "profile_type": "professional", "role_or_category": "Example"}
        draft = create_draft(owner=self.owner, content=content, template_slug="professional-classic")
        revision = set_draft_search_metadata(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            title="Custom title", description="",
        )
        updated = {**content, "title": "Changed title", "description": "Changed description"}
        revision = save_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision, content=updated
        )
        revision = switch_draft_template(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            template_slug="professional-modern",
        )
        draft.refresh_from_db()
        self.assertEqual(draft_search_metadata(draft), ("Custom title", ""))
        set_draft_search_metadata(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            title=None, description=None,
        )
        draft.refresh_from_db()
        self.assertEqual(draft_search_metadata(draft), ("Changed title", "Changed description"))
        self.assertEqual(draft.content, updated)

    def test_search_metadata_limits_and_invalid_inputs_preserve_existing_data(self):
        draft = create_draft(owner=self.owner, content=self.content)
        revision = set_draft_search_metadata(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            title="a" * 59 + " ", description="b" * 199 + " ",
        )
        invalid = (("a" * 61, "ok"), ("ok", "b" * 201), (1, "ok"), ("ok", []))
        for title, description in invalid:
            with self.subTest(title=title, description=description), self.assertRaises(ValidationError):
                set_draft_search_metadata(
                    owner=self.owner, draft_id=draft.pk, expected_revision=revision,
                    title=title, description=description,
                )
        draft.refresh_from_db()
        self.assertEqual(draft_search_metadata(draft), ("a" * 59 + " ", "b" * 199 + " "))
        self.assertEqual(draft.revision, revision)
        self.assertEqual(draft.content, self.content)

    def test_automatic_description_tracks_content_with_a_custom_title(self):
        draft = create_draft(owner=self.owner, content=self.content)
        revision = set_draft_search_metadata(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            title="Custom title", description=None,
        )
        save_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            content={**self.content, "description": "Updated description"},
        )
        draft.refresh_from_db()
        self.assertEqual(draft_search_metadata(draft), ("Custom title", "Updated description"))

    def test_search_metadata_rejects_stale_revision_and_other_owner(self):
        draft = create_draft(owner=self.owner, content=self.content)
        other = Account.objects.create()
        for owner, revision in ((self.owner, 1), (other, 0)):
            with self.subTest(owner=owner.pk, revision=revision), self.assertRaises(DraftWriteConflict):
                set_draft_search_metadata(
                    owner=owner, draft_id=draft.pk, expected_revision=revision,
                    title="Title", description="Description",
                )
        draft.refresh_from_db()
        self.assertEqual(draft_search_metadata(draft), ("Synthetic example", "Original description"))
        self.assertEqual(draft.revision, 0)

    def test_invalid_stored_search_metadata_is_not_silently_ignored(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        draft.search_title = 1
        with self.assertRaises(ValidationError):
            draft_search_metadata(draft)
        with patch("core.drafts._draft_at_revision", return_value=draft):
            with self.assertRaises(ValidationError):
                validate_draft_content_for_publication(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0
                )
        draft.refresh_from_db()
        self.assertIsNone(draft.search_title)
        self.assertEqual(draft.revision, 0)

    def test_complete_content_validation_accepts_each_profile_type_without_writing(self):
        examples = (
            ("general", "general-simple", ""),
            ("professional", "professional-classic", "Consultant"),
            ("business", "business-classic", "Retail"),
        )
        for profile_type, template, role in examples:
            with self.subTest(profile_type=profile_type):
                owner = Account.objects.create()
                content = {
                    **self.content,
                    "profile_type": profile_type,
                    "role_or_category": role,
                }
                draft = create_draft(owner=owner, content=content, template_slug=template)
                updated_at = draft.updated_at
                self.assertIsNone(
                    validate_draft_content_for_publication(
                        owner=owner, draft_id=draft.pk, expected_revision=0
                    )
                )
                draft.refresh_from_db()
                self.assertIsNone(owner.user_id)
                self.assertEqual(draft.content, content)
                self.assertEqual(draft.revision, 0)
                self.assertEqual(draft.updated_at, updated_at)

    def test_complete_content_validation_rejects_missing_required_fields(self):
        examples = (
            ("general", "general-simple", {"title", "description"}),
            ("professional", "professional-classic", {"title", "role_or_category", "description"}),
            ("business", "business-classic", {"title", "role_or_category", "description"}),
        )
        for profile_type, template, required in examples:
            with self.subTest(profile_type=profile_type):
                owner = Account.objects.create()
                draft = create_draft(
                    owner=owner,
                    content={"profile_type": profile_type, "title": "   "},
                    template_slug=template,
                )
                with self.assertRaises(ValidationError) as error:
                    validate_draft_content_for_publication(
                        owner=owner, draft_id=draft.pk, expected_revision=0
                    )
                self.assertEqual(set(error.exception.error_dict), required)
                draft.refresh_from_db()
                self.assertEqual(draft.revision, 0)
                self.assertEqual(draft.content["title"], "   ")

    def test_complete_content_validation_rejects_missing_or_mismatched_template(self):
        content = {**self.content, "description": "Complete description"}
        draft = create_draft(owner=self.owner, content=content)
        with self.assertRaises(ValidationError):
            validate_draft_content_for_publication(
                owner=self.owner, draft_id=draft.pk, expected_revision=0
            )
        Draft.objects.filter(pk=draft.pk).update(template_slug="business-classic")
        with self.assertRaises(ValidationError):
            validate_draft_content_for_publication(
                owner=self.owner, draft_id=draft.pk, expected_revision=0
            )
        draft.refresh_from_db()
        self.assertEqual(draft.content, content)
        self.assertEqual(draft.revision, 0)

    def test_complete_content_validation_rechecks_sections_and_stale_or_other_owner(self):
        draft = create_draft(
            owner=self.owner, content=self.content, template_slug="general-simple"
        )
        other = Account.objects.create()
        for owner, revision in ((self.owner, 1), (other, 0)):
            with self.subTest(owner=owner.pk, revision=revision), self.assertRaises(DraftWriteConflict):
                validate_draft_content_for_publication(
                    owner=owner, draft_id=draft.pk, expected_revision=revision
                )
        Draft.objects.filter(pk=draft.pk).update(section_order=["unknown"])
        with self.assertRaises(ValidationError):
            validate_draft_content_for_publication(
                owner=self.owner, draft_id=draft.pk, expected_revision=0
            )
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.revision, 0)

    def test_complete_content_validation_rechecks_persisted_text_limits(self):
        content = {**self.content, "profile_type": "professional", "role_or_category": "Example"}
        draft = create_draft(owner=self.owner, content=content, template_slug="professional-classic")
        for field, limit in (
            ("title", 100),
            ("role_or_category", 100),
            ("description", 500),
            ("custom_text", 2000),
        ):
            with self.subTest(field=field):
                invalid = {**content, field: "x" * (limit + 1)}
                Draft.objects.filter(pk=draft.pk).update(content=invalid)
                with self.assertRaises(ValidationError) as error:
                    validate_draft_content_for_publication(
                        owner=self.owner, draft_id=draft.pk, expected_revision=0
                    )
                self.assertIn(field, error.exception.error_dict)
                draft.refresh_from_db()
                self.assertEqual(draft.content, invalid)
                self.assertEqual(draft.revision, 0)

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

    def test_section_names_survive_reordering_hiding_and_template_switching(self):
        content = {**self.content, "profile_type": "professional", "role_or_category": "Example"}
        draft = create_draft(owner=self.owner, content=content, template_slug="professional-classic")
        revision = select_draft_sections(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            sections=["about", "custom"],
        )
        revision = rename_draft_section(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            section="about", title=" Our story ",
        )
        revision = rename_draft_section(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            section="custom", title="More",
        )
        revision = save_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision, content=content
        )
        revision = select_draft_sections(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision, sections=["custom"]
        )
        revision = switch_draft_template(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            template_slug="professional-modern",
        )
        select_draft_sections(
            owner=self.owner, draft_id=draft.pk, expected_revision=revision,
            sections=["custom", "about", "contact"],
        )
        draft.refresh_from_db()
        self.assertEqual(
            draft_sections(draft),
            [("custom", "More"), ("about", " Our story "), ("contact", "Contact")],
        )
        self.assertEqual(draft.content, content)

    def test_invalid_section_names_do_not_change_the_draft(self):
        draft = create_draft(owner=self.owner, content=self.content)
        invalid = (
            ("unknown", "Valid"),
            ("about", ""),
            ("about", "  "),
            ("about", "x" * 101),
            ("about", 1),
            ([], "Valid"),
        )
        for section, title in invalid:
            with self.subTest(section=section, title=title), self.assertRaises(ValidationError):
                rename_draft_section(
                    owner=self.owner, draft_id=draft.pk, expected_revision=0,
                    section=section, title=title,
                )
        draft.refresh_from_db()
        self.assertEqual(draft.section_titles, {})
        self.assertEqual(draft.revision, 0)
        self.assertEqual(draft.content, self.content)

    def test_section_name_accepts_the_exact_unicode_character_limit(self):
        draft = create_draft(owner=self.owner, content=self.content)
        name = "\u00e9" * 100
        rename_draft_section(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            section="about", title=name,
        )
        draft.refresh_from_db()
        self.assertEqual(draft.section_titles["about"], name)

    def test_section_rename_rejects_stale_revision_and_other_owner(self):
        draft = create_draft(owner=self.owner, content=self.content)
        other = Account.objects.create()
        for owner, revision in ((self.owner, 1), (other, 0)):
            with self.subTest(owner=owner.pk, revision=revision), self.assertRaises(DraftWriteConflict):
                rename_draft_section(
                    owner=owner, draft_id=draft.pk, expected_revision=revision,
                    section="about", title="Our story",
                )
        draft.refresh_from_db()
        self.assertEqual(draft.section_titles, {})
        self.assertEqual(draft.revision, 0)

    def test_corrupt_section_titles_are_not_silently_discarded(self):
        draft = create_draft(owner=self.owner, content=self.content)
        Draft.objects.filter(pk=draft.pk).update(section_titles={"unknown": "Keep"})
        with self.assertRaises(ValidationError):
            rename_draft_section(
                owner=self.owner, draft_id=draft.pk, expected_revision=0,
                section="about", title="Our story",
            )
        draft.refresh_from_db()
        self.assertEqual(draft.section_titles, {"unknown": "Keep"})
        self.assertEqual(draft.revision, 0)
        with self.assertRaises(ValidationError):
            draft_sections(draft)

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

    def run_in_parallel(self, first, second, conflict=DraftWriteConflict):
        def run(action):
            close_old_connections()
            try:
                try:
                    return "success", action()
                except conflict:
                    return "conflict", None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run, action) for action in (first, second)]
            return [future.result(timeout=30) for future in futures]

    def run_competing_writes(self, first, second):
        barrier = Barrier(2)
        read_draft = draft_service._draft_at_revision

        def synchronized_read(**kwargs):
            draft = read_draft(**kwargs)
            barrier.wait(timeout=10)
            return draft

        with patch("core.drafts._draft_at_revision", side_effect=synchronized_read):
            return self.run_in_parallel(first, second)

    def test_concurrent_matching_save_retries_share_one_revision(self):
        operation_id = uuid4()
        barrier = Barrier(2)
        changes = DraftEdits(
            content={**self.content, "title": "Synthetic retry"},
            template_slug=None, sections=None, section_order=None, section_titles=None,
            section_texts=None, presentation=None,
        )

        def save():
            barrier.wait(timeout=10)
            return save_edited_draft(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                edits=changes, operation_id=operation_id,
            )

        results = self.run_in_parallel(save, save)
        self.assertEqual(results, [("success", 1), ("success", 1)])
        self.draft.refresh_from_db()
        self.assertEqual((self.draft.content["title"], self.draft.revision), ("Synthetic retry", 1))

    def test_concurrent_conflicting_save_retries_do_not_overwrite(self):
        operation_id = uuid4()
        barrier = Barrier(2)

        def save(title):
            barrier.wait(timeout=10)
            changes = DraftEdits(
                content={**self.content, "title": title},
                template_slug=None, sections=None, section_order=None, section_titles=None,
                section_texts=None, presentation=None,
            )
            return save_edited_draft(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                edits=changes, operation_id=operation_id,
            )

        results = self.run_in_parallel(
            lambda: save("Synthetic first"), lambda: save("Synthetic second")
        )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertIn(self.draft.content["title"], ("Synthetic first", "Synthetic second"))
        self.assertEqual(self.draft.revision, 1)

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

    def test_content_and_desired_address_changes_do_not_overwrite_each_other(self):
        results = self.run_competing_writes(
            lambda: save_draft(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                content={**self.content, "title": "Updated"},
            ),
            lambda: set_draft_desired_address(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0, name="my-name",
            ),
        )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.revision, 1)
        self.assertIn(
            (self.draft.content["title"], self.draft.desired_address),
            (("Updated", None), ("Synthetic example", "my-name")),
        )
        self.assertEqual(self.draft.content["custom_text"], "Preserve this")

    def test_content_and_contact_action_changes_do_not_overwrite_each_other(self):
        results = self.run_competing_writes(
            lambda: save_draft(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                content={**self.content, "title": "Updated"},
            ),
            lambda: set_draft_contact_actions(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                actions={"email": "synthetic@example.com"},
            ),
        )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.revision, 1)
        self.assertIn(
            (self.draft.content["title"], self.draft.contact_actions),
            (("Updated", {}), ("Synthetic example", {"email": "synthetic@example.com"})),
        )
        self.assertEqual(self.draft.content["custom_text"], "Preserve this")

    def test_competing_category_changes_keep_content_and_template_consistent(self):
        def changes(category, template):
            return DraftEdits(
                content={**self.content, "profile_type": category},
                template_slug=template,
                sections=None,
                section_order=None,
                section_titles=None,
                section_texts=None,
                presentation=None,
            )

        results = self.run_competing_writes(
            lambda: save_edited_draft(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                edits=changes("business", "business-modern"),
            ),
            lambda: save_edited_draft(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                edits=changes("professional", "professional-modern"),
            ),
        )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.revision, 1)
        self.assertIn(
            (self.draft.content["profile_type"], self.draft.template_slug),
            (("business", "business-modern"), ("professional", "professional-modern")),
        )
        self.assertEqual(self.draft.content["custom_text"], "Preserve this")

    def test_competing_section_renames_do_not_overwrite_each_other(self):
        results = self.run_competing_writes(
            lambda: rename_draft_section(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                section="about", title="Our story",
            ),
            lambda: rename_draft_section(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                section="contact", title="Reach us",
            ),
        )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertIn(self.draft.section_titles, ({"about": "Our story"}, {"contact": "Reach us"}))
        self.assertEqual(self.draft.content, self.content)
        self.assertEqual(self.draft.revision, 1)

    def test_search_metadata_and_section_edits_do_not_overwrite_each_other(self):
        results = self.run_competing_writes(
            lambda: set_draft_search_metadata(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                title="Search title", description="Search description",
            ),
            lambda: select_draft_sections(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0, sections=["about"]
            ),
        )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.revision, 1)
        self.assertIn(
            (self.draft.search_title, self.draft.section_order),
            (("Search title", []), (None, ["about"])),
        )
        self.assertEqual(self.draft.content, self.content)

    def test_appearance_and_section_edits_do_not_overwrite_each_other(self):
        results = self.run_competing_writes(
            lambda: set_draft_appearance(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0, preset="forest"
            ),
            lambda: select_draft_sections(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0, sections=["about"]
            ),
        )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.revision, 1)
        self.assertIn(
            (self.draft.appearance_preset, self.draft.section_order),
            (("forest", []), ("template-default", ["about"])),
        )
        self.assertEqual(self.draft.content, self.content)

    def test_concurrent_open_or_create_returns_one_unmodified_draft(self):
        owner = Account.objects.create()
        barrier = Barrier(2)
        create = QuerySet.create

        def synchronized_create(queryset, **kwargs):
            if queryset.model is Draft:
                barrier.wait(timeout=10)
            return create(queryset, **kwargs)

        def open_draft(title):
            draft, created = open_or_create_draft(
                owner=owner, content={"profile_type": "general", "title": title}
            )
            return draft.pk, created, draft.content["title"]

        with patch.object(QuerySet, "create", new=synchronized_create):
            results = self.run_in_parallel(
                lambda: open_draft("First example"), lambda: open_draft("Second example")
            )
        self.assertEqual([status for status, _ in results], ["success", "success"])
        first, second = [value for _, value in results]
        if first is None or second is None:
            self.fail("Both concurrent calls must return a draft.")
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(first[2], second[2])
        stored = Draft.objects.get(owner=owner)
        self.assertEqual(stored.content["title"], first[2])
        self.assertEqual(Draft.objects.filter(owner=owner).count(), 1)

    def test_concurrent_review_extensions_do_not_overwrite_each_other(self):
        original_due = review_at(self.draft)
        first_due = original_due + timedelta(days=1)
        second_due = original_due + timedelta(days=2)
        barrier = Barrier(2)
        current_review_at = review_service.review_at

        def synchronized_review_at(draft):
            due = current_review_at(draft)
            barrier.wait(timeout=10)
            return due

        with patch("core.draft_reviews.review_at", side_effect=synchronized_review_at):
            results = self.run_in_parallel(
                lambda: extend_draft_review(
                    draft_id=self.draft.pk, expected_review_at=original_due,
                    new_review_at=first_due,
                ),
                lambda: extend_draft_review(
                    draft_id=self.draft.pk, expected_review_at=original_due,
                    new_review_at=second_due,
                ),
                conflict=DraftReviewConflict,
            )
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.draft.refresh_from_db()
        self.assertIn(self.draft.review_due_at, (first_due, second_due))
        self.assertEqual(self.draft.revision, 0)
        self.assertEqual(self.draft.content, self.content)
