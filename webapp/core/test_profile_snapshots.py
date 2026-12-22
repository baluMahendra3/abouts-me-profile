import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, close_old_connections, connection, connections
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase

from core.drafts import (
    create_draft,
    draft_search_metadata,
    open_or_create_draft,
    rename_draft_section,
    save_draft,
    select_draft_sections,
    set_draft_appearance,
    set_draft_contact_actions,
    set_draft_desired_address,
    set_draft_section_text,
    set_draft_search_metadata,
)
from core.models import Account, Draft, Profile, ProfileAddress, ProfileSnapshot
from core.profile_snapshots import (
    ProfileSnapshotConflict,
    capture_profile_snapshot,
    create_profile,
    open_draft_from_snapshot,
    preview_profile_snapshot,
)


def synthetic_snapshot(*, profile, content):
    return ProfileSnapshot.objects.create(
        profile=profile,
        sequence=1,
        source_draft_id=uuid4(),
        source_revision=5,
        data={
            "schema_version": 1,
            "content": content,
            "template_slug": "general-simple",
            "section_order": ["about", "custom"],
            "section_titles": {"about": "Our story"},
            "appearance_preset": "forest",
            "search_title": content["title"],
            "search_description": "Custom search description",
            "search_title_override": None,
            "search_description_override": "Custom search description",
        },
    )


class ProfileSnapshotTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.content = {
            "profile_type": "general",
            "title": "Synthetic title",
            "role_or_category": "",
            "description": "Synthetic description",
            "custom_text": "Synthetic custom text",
        }
        self.draft = create_draft(
            owner=self.owner, content=self.content, template_slug="general-simple"
        )
        self.profile = create_profile(owner=self.owner)

    def test_owner_can_have_multiple_non_public_profile_records(self):
        other = create_profile(owner=self.owner)
        self.assertNotEqual(self.profile.pk, other.pk)
        self.assertEqual(Profile.objects.filter(owner=self.owner).count(), 2)
        with self.assertRaises(ProfileSnapshotConflict):
            create_profile(owner=Account())

    def test_snapshot_captures_content_and_settings_without_changing_draft(self):
        revision = select_draft_sections(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
            sections=["about", "custom"],
        )
        revision = rename_draft_section(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision,
            section="about", title="Our story",
        )
        revision = set_draft_appearance(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision, preset="forest"
        )
        revision = set_draft_search_metadata(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision,
            title="Search title", description=None,
        )
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk,
            draft_id=self.draft.pk, expected_revision=revision, operation_id=uuid4(),
        )
        self.draft.refresh_from_db()
        self.assertEqual(snapshot.sequence, 1)
        self.assertEqual(snapshot.profile_id, self.profile.pk)
        self.assertEqual(snapshot.source_draft_id, self.draft.pk)
        self.assertEqual(snapshot.source_revision, revision)
        self.assertEqual(snapshot.data["schema_version"], 3)
        self.assertEqual(snapshot.data["content"], self.content)
        self.assertEqual(snapshot.data["template_slug"], "general-simple")
        self.assertEqual(snapshot.data["section_order"], ["about", "custom"])
        self.assertEqual(snapshot.data["section_titles"], {"about": "Our story"})
        self.assertEqual(snapshot.data["section_texts"], {})
        self.assertIsNone(snapshot.data["desired_address"])
        self.assertEqual(snapshot.data["appearance_preset"], "forest")
        self.assertEqual(snapshot.data["search_title"], "Search title")
        self.assertEqual(snapshot.data["search_description"], "Synthetic description")
        self.assertEqual(snapshot.data["search_title_override"], "Search title")
        self.assertIsNone(snapshot.data["search_description_override"])
        self.assertEqual(self.draft.revision, revision)
        self.assertEqual(self.draft.content, self.content)

    def test_later_draft_edits_do_not_change_an_existing_snapshot(self):
        first = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=0, operation_id=uuid4(),
        )
        updated = {**self.content, "title": "Updated"}
        revision = save_draft(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0, content=updated
        )
        second = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk,
            draft_id=self.draft.pk, expected_revision=revision, operation_id=uuid4(),
        )
        first.refresh_from_db()
        self.assertEqual(first.sequence, 1)
        self.assertEqual(first.data["content"]["title"], "Synthetic title")
        self.assertEqual(second.sequence, 2)
        self.assertEqual(second.data["content"]["title"], "Updated")
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.content, updated)

    def test_preview_omits_unselected_text_and_general_profile_role(self):
        private = {
            **self.content,
            "role_or_category": "Hidden role",
            "custom_text": "Hidden custom text",
        }
        revision = save_draft(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0, content=private
        )
        revision = select_draft_sections(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision, sections=["about"]
        )
        revision = rename_draft_section(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision,
            section="about", title="Our story",
        )
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=revision, operation_id=uuid4(),
        )
        preview = preview_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
        )
        self.assertEqual(preview["sections"], [{"slug": "about", "title": "Our story", "text": ""}])
        self.assertNotIn("Hidden role", json.dumps(preview))
        self.assertNotIn("Hidden custom text", json.dumps(preview))
        self.assertEqual(preview["title"], "Synthetic title")
        self.assertEqual(preview["description"], "Synthetic description")

    def test_section_text_snapshot_preview_excludes_unselected_sections(self):
        revision = set_draft_section_text(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
            section="about", text="Visible about",
        )
        revision = set_draft_section_text(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision,
            section="services", text="Hidden services",
        )
        revision = select_draft_sections(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision, sections=["about"]
        )
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=revision, operation_id=uuid4(),
        )
        preview = preview_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
        )
        self.assertEqual(preview["sections"], [{"slug": "about", "title": "About", "text": "Visible about"}])
        self.assertNotIn("Hidden services", json.dumps(preview))
        self.assertEqual(snapshot.data["section_texts"]["services"], "Hidden services")

    def test_contact_text_snapshot_uses_new_schema_and_respects_selection(self):
        revision = set_draft_section_text(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
            section="contact", text="Synthetic contact",
        )
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=revision, operation_id=uuid4(),
        )
        self.assertEqual(snapshot.data["schema_version"], 4)
        self.assertNotIn(
            "Synthetic contact",
            json.dumps(preview_profile_snapshot(
                owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
            )),
        )
        revision = set_draft_desired_address(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision, name="my-"
        )
        revision = select_draft_sections(
            owner=self.owner, draft_id=self.draft.pk,
            expected_revision=revision, sections=["contact"],
        )
        selected = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=revision, operation_id=uuid4(),
        )
        preview = preview_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, snapshot_id=selected.pk
        )
        self.assertEqual(preview["sections"][0]["text"], "Synthetic contact")
        restored_owner = Account.objects.create()
        restored_profile = Profile.objects.create(owner=restored_owner)
        restored_snapshot = ProfileSnapshot.objects.create(
            profile=restored_profile, sequence=1, source_draft_id=uuid4(),
            source_revision=revision, data=selected.data,
        )
        restored, created = open_draft_from_snapshot(
            owner=restored_owner, profile_id=restored_profile.pk,
            snapshot_id=restored_snapshot.pk,
        )
        self.assertTrue(created)
        self.assertEqual(restored.section_texts["contact"], "Synthetic contact")
        self.assertEqual(restored.desired_address, "my-")

    def test_legacy_snapshot_rejects_new_contact_text_schema(self):
        snapshot = synthetic_snapshot(profile=self.profile, content=self.content)
        snapshot.data["schema_version"] = 3
        snapshot.data["section_texts"] = {"contact": "Synthetic contact"}
        snapshot.data["desired_address"] = None
        snapshot.save(update_fields=["data"])
        with self.assertRaises(ValidationError):
            preview_profile_snapshot(
                owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
            )

    def test_contact_actions_snapshot_restore_and_private_projection(self):
        revision = set_draft_contact_actions(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
            actions={"email": "synthetic@example.com"},
        )
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=revision, operation_id=uuid4(),
        )
        self.assertEqual(snapshot.data["schema_version"], 5)
        hidden = preview_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
        )
        self.assertNotIn("synthetic@example.com", json.dumps(hidden))
        revision = select_draft_sections(
            owner=self.owner, draft_id=self.draft.pk,
            expected_revision=revision, sections=["contact"],
        )
        selected = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=revision, operation_id=uuid4(),
        )
        preview = preview_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, snapshot_id=selected.pk
        )
        self.assertIn("mailto:synthetic@example.com", json.dumps(preview))
        restored_owner = Account.objects.create()
        restored_profile = Profile.objects.create(owner=restored_owner)
        restored_snapshot = ProfileSnapshot.objects.create(
            profile=restored_profile, sequence=1, source_draft_id=uuid4(),
            source_revision=revision, data=selected.data,
        )
        restored, created = open_draft_from_snapshot(
            owner=restored_owner, profile_id=restored_profile.pk,
            snapshot_id=restored_snapshot.pk,
        )
        self.assertTrue(created)
        self.assertEqual(restored.contact_actions, {"email": "synthetic@example.com"})

    def test_international_contact_email_survives_snapshot_restore(self):
        address = "\u03b4\u03bf\u03ba\u03b9\u03bc\u03ae@b\u00fccher.example"
        revision = set_draft_contact_actions(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
            actions={"email": address},
        )
        revision = select_draft_sections(
            owner=self.owner, draft_id=self.draft.pk,
            expected_revision=revision, sections=["contact"],
        )
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=revision, operation_id=uuid4(),
        )
        preview = preview_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
        )
        self.assertEqual(preview["contact_actions"][0]["href"], f"mailto:{quote(address, safe='@')}")
        restored_owner = Account.objects.create()
        restored_profile = Profile.objects.create(owner=restored_owner)
        restored_snapshot = ProfileSnapshot.objects.create(
            profile=restored_profile, sequence=1, source_draft_id=uuid4(),
            source_revision=revision, data=snapshot.data,
        )
        restored, created = open_draft_from_snapshot(
            owner=restored_owner, profile_id=restored_profile.pk,
            snapshot_id=restored_snapshot.pk,
        )
        self.assertTrue(created)
        self.assertEqual(restored.contact_actions, {"email": address})

    def test_preview_preserves_selected_order_names_and_empty_sections(self):
        revision = select_draft_sections(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
            sections=["custom", "contact"],
        )
        revision = rename_draft_section(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision,
            section="contact", title="Reach us",
        )
        revision = set_draft_search_metadata(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=revision,
            title="Search title", description="Search description",
        )
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=revision, operation_id=uuid4(),
        )
        preview = preview_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
        )
        self.assertEqual(
            preview["sections"],
            [
                {"slug": "custom", "title": "Custom text", "text": "Synthetic custom text"},
                {"slug": "contact", "title": "Reach us", "text": ""},
            ],
        )
        self.assertEqual(preview["search_title"], "Search title")
        self.assertEqual(preview["search_description"], "Search description")
        preview["sections"][0]["title"] = "Changed locally"
        snapshot.refresh_from_db()
        self.assertNotIn("Changed locally", json.dumps(snapshot.data))

    def test_preview_includes_role_for_professional_profiles(self):
        owner = Account.objects.create()
        content = {**self.content, "profile_type": "professional", "role_or_category": "Consultant"}
        draft = create_draft(owner=owner, content=content, template_slug="professional-classic")
        profile = create_profile(owner=owner)
        snapshot = capture_profile_snapshot(
            owner=owner, profile_id=profile.pk, draft_id=draft.pk,
            expected_revision=0, operation_id=uuid4(),
        )
        preview = preview_profile_snapshot(
            owner=owner, profile_id=profile.pk, snapshot_id=snapshot.pk
        )
        self.assertEqual(preview["role_or_category"], "Consultant")

    def test_preview_rejects_other_owner_or_corrupt_snapshot(self):
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=0, operation_id=uuid4(),
        )
        other = Account.objects.create()
        with self.assertRaises(ProfileSnapshotConflict):
            preview_profile_snapshot(
                owner=other, profile_id=self.profile.pk, snapshot_id=snapshot.pk
            )
        snapshot.data["schema_version"] = 99
        snapshot.save(update_fields=["data"])
        with self.assertRaises(ValidationError):
            preview_profile_snapshot(
                owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
            )

    def test_incomplete_content_cannot_be_snapshotted(self):
        owner = Account.objects.create()
        draft = create_draft(owner=owner, content={"profile_type": "general"})
        profile = create_profile(owner=owner)
        with self.assertRaises(ValidationError):
            capture_profile_snapshot(
                owner=owner, profile_id=profile.pk, draft_id=draft.pk,
                expected_revision=0, operation_id=uuid4(),
            )
        self.assertFalse(ProfileSnapshot.objects.filter(profile=profile).exists())
        draft.refresh_from_db()
        self.assertEqual(draft.revision, 0)

    def test_missing_other_owner_and_stale_inputs_are_rejected(self):
        other = Account.objects.create()
        cases = (
            (other, self.profile.pk, self.draft.pk, 0),
            (self.owner, uuid4(), self.draft.pk, 0),
            (self.owner, self.profile.pk, uuid4(), 0),
            (self.owner, self.profile.pk, self.draft.pk, 1),
        )
        for owner, profile_id, draft_id, revision in cases:
            with self.subTest(owner=owner.pk, revision=revision), self.assertRaises(ProfileSnapshotConflict):
                capture_profile_snapshot(
                    owner=owner, profile_id=profile_id,
                    draft_id=draft_id, expected_revision=revision, operation_id=uuid4(),
                )
        with self.assertRaises(ValueError):
            capture_profile_snapshot(
                owner=self.owner, profile_id=self.profile.pk,
                draft_id=self.draft.pk, expected_revision=-1, operation_id=uuid4(),
            )
        self.assertFalse(ProfileSnapshot.objects.exists())

    def test_snapshot_write_failure_does_not_change_profile_or_draft(self):
        with patch.object(ProfileSnapshot.objects, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaises(DatabaseError):
                capture_profile_snapshot(
                    owner=self.owner, profile_id=self.profile.pk,
                    draft_id=self.draft.pk, expected_revision=0, operation_id=uuid4(),
                )
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.content, self.content)
        self.assertEqual(self.draft.revision, 0)
        self.assertFalse(ProfileSnapshot.objects.exists())

    def test_retry_returns_same_snapshot_even_after_draft_changes(self):
        operation_id = uuid4()
        first = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=0, operation_id=operation_id,
        )
        save_draft(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
            content={**self.content, "title": "Updated"},
        )
        retried = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=0, operation_id=operation_id,
        )
        self.assertEqual(retried.pk, first.pk)
        self.assertEqual(retried.data["content"]["title"], "Synthetic title")
        self.assertEqual(ProfileSnapshot.objects.filter(profile=self.profile).count(), 1)

    def test_reused_or_invalid_operation_ids_do_not_create_other_snapshots(self):
        operation_id = uuid4()
        capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=0, operation_id=operation_id,
        )
        other_profile = create_profile(owner=self.owner)
        for profile_id, draft_id, revision in (
            (self.profile.pk, self.draft.pk, 1),
            (self.profile.pk, uuid4(), 0),
            (other_profile.pk, self.draft.pk, 0),
        ):
            with self.subTest(profile_id=profile_id, revision=revision), self.assertRaises(ProfileSnapshotConflict):
                capture_profile_snapshot(
                    owner=self.owner, profile_id=profile_id, draft_id=draft_id,
                    expected_revision=revision, operation_id=operation_id,
                )
        with self.assertRaises(ValueError):
            capture_profile_snapshot(
                owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
                expected_revision=0, operation_id=None,  # type: ignore[arg-type]
            )
        self.assertEqual(ProfileSnapshot.objects.count(), 1)

    def test_unrelated_integrity_failure_is_not_hidden(self):
        with patch.object(ProfileSnapshot.objects, "create", side_effect=IntegrityError("synthetic")):
            with self.assertRaises(IntegrityError):
                capture_profile_snapshot(
                    owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
                    expected_revision=0, operation_id=uuid4(),
                )
        self.assertFalse(ProfileSnapshot.objects.exists())

    def test_existing_draft_is_returned_without_overwrite_even_for_invalid_target(self):
        returned, created = open_draft_from_snapshot(
            owner=self.owner, profile_id=uuid4(), snapshot_id=uuid4()
        )
        self.assertFalse(created)
        self.assertEqual(returned.pk, self.draft.pk)
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.content, self.content)
        self.assertIsNone(self.draft.target_profile_id)

    def test_snapshot_restores_new_draft_and_preserves_automatic_metadata(self):
        owner = Account.objects.create()
        profile = create_profile(owner=owner)
        snapshot = synthetic_snapshot(profile=profile, content=self.content)
        draft, created = open_draft_from_snapshot(
            owner=owner, profile_id=profile.pk, snapshot_id=snapshot.pk
        )
        self.assertTrue(created)
        self.assertEqual(draft.target_profile_id, profile.pk)
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.section_order, ["about", "custom"])
        self.assertEqual(draft.section_titles, {"about": "Our story"})
        self.assertEqual(draft.section_texts, {})
        self.assertIsNone(draft.desired_address)
        self.assertEqual(draft.appearance_preset, "forest")
        self.assertIsNone(draft.search_title)
        self.assertEqual(draft.search_description, "Custom search description")
        self.assertEqual(draft.revision, 0)
        save_draft(
            owner=owner, draft_id=draft.pk, expected_revision=0,
            content={**self.content, "title": "Changed title"},
        )
        draft.refresh_from_db()
        snapshot.refresh_from_db()
        self.assertEqual(draft_search_metadata(draft), ("Changed title", "Custom search description"))
        self.assertEqual(snapshot.data["content"]["title"], "Synthetic title")

    def test_version_two_snapshot_restores_selected_and_hidden_section_text(self):
        owner = Account.objects.create()
        profile = create_profile(owner=owner)
        snapshot = synthetic_snapshot(profile=profile, content=self.content)
        snapshot.data["schema_version"] = 2
        snapshot.data["section_texts"] = {"about": "About", "services": "Hidden services"}
        snapshot.save(update_fields=["data"])
        draft, created = open_draft_from_snapshot(
            owner=owner, profile_id=profile.pk, snapshot_id=snapshot.pk
        )
        self.assertTrue(created)
        self.assertEqual(draft.section_texts, {"about": "About", "services": "Hidden services"})
        self.assertEqual(draft.section_order, ["about", "custom"])
        self.assertIsNone(draft.desired_address)

    def test_snapshot_retains_desired_address_without_exposing_or_reserving_it(self):
        revision = set_draft_desired_address(
            owner=self.owner, draft_id=self.draft.pk, expected_revision=0, name="MY-"
        )
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=revision, operation_id=uuid4(),
        )
        self.assertEqual(snapshot.data["desired_address"], "my-")
        preview = preview_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
        )
        self.assertNotIn("desired_address", preview)
        other_owner = Account.objects.create()
        other_profile = create_profile(owner=other_owner)
        copy = ProfileSnapshot.objects.create(
            profile=other_profile, sequence=1, source_draft_id=uuid4(),
            source_revision=revision, data=snapshot.data,
        )
        restored, created = open_draft_from_snapshot(
            owner=other_owner, profile_id=other_profile.pk, snapshot_id=copy.pk
        )
        self.assertTrue(created)
        self.assertEqual(restored.desired_address, "my-")
        self.assertFalse(ProfileAddress.objects.exists())

    def test_snapshot_rejects_invalid_desired_address_metadata(self):
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=self.profile.pk, draft_id=self.draft.pk,
            expected_revision=0, operation_id=uuid4(),
        )
        for value in ("x" * 101, 42, "UPPERCASE"):
            with self.subTest(value=value):
                snapshot.data["desired_address"] = value
                snapshot.save(update_fields=["data"])
                with self.assertRaises(ValidationError):
                    preview_profile_snapshot(
                        owner=self.owner, profile_id=self.profile.pk, snapshot_id=snapshot.pk
                    )

    def test_snapshot_restore_rejects_other_owner_and_malformed_data(self):
        owner = Account.objects.create()
        profile = create_profile(owner=owner)
        snapshot = synthetic_snapshot(profile=profile, content=self.content)
        other = Account.objects.create()
        with self.assertRaises(ProfileSnapshotConflict):
            open_draft_from_snapshot(owner=other, profile_id=profile.pk, snapshot_id=snapshot.pk)
        snapshot.data["search_title_override"] = "x" * 61
        snapshot.save(update_fields=["data"])
        with self.assertRaises(ValidationError):
            open_draft_from_snapshot(owner=owner, profile_id=profile.pk, snapshot_id=snapshot.pk)
        self.assertFalse(Draft.objects.filter(owner=owner).exists())
        self.assertFalse(Draft.objects.filter(owner=other).exists())

    def test_snapshot_restore_rejects_inconsistent_or_unknown_schema(self):
        for change in (
            {"schema_version": 3},
            {"schema_version": 2},
            {"schema_version": 2, "section_texts": {"unknown": "Invalid"}},
            {"schema_version": 2, "section_texts": {"about": "x" * 2001}},
            {"schema_version": 2, "section_texts": []},
            {"search_title": "Inconsistent title"},
            {"unexpected": "value"},
        ):
            with self.subTest(change=change):
                owner = Account.objects.create()
                profile = create_profile(owner=owner)
                snapshot = synthetic_snapshot(profile=profile, content=self.content)
                snapshot.data.update(change)
                snapshot.save(update_fields=["data"])
                with self.assertRaises(ValidationError):
                    open_draft_from_snapshot(
                        owner=owner, profile_id=profile.pk, snapshot_id=snapshot.pk
                    )
                self.assertFalse(Draft.objects.filter(owner=owner).exists())

    def test_bound_draft_cannot_be_captured_into_another_profile(self):
        other_profile = create_profile(owner=self.owner)
        Draft.objects.filter(pk=self.draft.pk).update(target_profile=self.profile)
        with self.assertRaises(ProfileSnapshotConflict):
            capture_profile_snapshot(
                owner=self.owner, profile_id=other_profile.pk,
                draft_id=self.draft.pk, expected_revision=0, operation_id=uuid4(),
            )
        self.assertFalse(ProfileSnapshot.objects.filter(profile=other_profile).exists())


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class ProfileSnapshotConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.content = {
            "profile_type": "general",
            "title": "Synthetic title",
            "role_or_category": "",
            "description": "Synthetic description",
            "custom_text": "",
        }
        self.draft = create_draft(
            owner=self.owner, content=self.content, template_slug="general-simple"
        )
        self.profile = create_profile(owner=self.owner)

    def run_concurrent_captures(self, profile_ids, operation_id):
        barrier = Barrier(2)

        def run(profile_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    snapshot = capture_profile_snapshot(
                        owner=self.owner, profile_id=profile_id, draft_id=self.draft.pk,
                        expected_revision=0, operation_id=operation_id,
                    )
                    return "success", snapshot.pk
                except ProfileSnapshotConflict:
                    return "conflict", None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run, profile_id) for profile_id in profile_ids]
            return [future.result(timeout=30) for future in futures]

    def test_concurrent_retries_share_one_snapshot(self):
        results = self.run_concurrent_captures(
            (self.profile.pk, self.profile.pk), uuid4()
        )
        self.assertEqual([status for status, _ in results], ["success", "success"])
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(ProfileSnapshot.objects.filter(profile=self.profile).count(), 1)

    def test_concurrent_operation_id_reuse_across_profiles_is_rejected(self):
        other = create_profile(owner=self.owner)
        results = self.run_concurrent_captures((self.profile.pk, other.pk), uuid4())
        self.assertCountEqual([status for status, _ in results], ["success", "conflict"])
        self.assertEqual(ProfileSnapshot.objects.count(), 1)

    def test_snapshot_and_concurrent_save_never_mix_revisions(self):
        barrier = Barrier(2)

        def capture():
            return capture_profile_snapshot(
                owner=self.owner, profile_id=self.profile.pk,
                draft_id=self.draft.pk, expected_revision=0, operation_id=uuid4(),
            )

        def save():
            return save_draft(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                content={**self.content, "title": "Updated"},
            )

        def run(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    return "success", action()
                except ProfileSnapshotConflict:
                    return "conflict", None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            snapshot_future = pool.submit(run, capture)
            save_future = pool.submit(run, save)
            snapshot_result = snapshot_future.result(timeout=30)
            save_result = save_future.result(timeout=30)
        self.assertEqual(save_result[0], "success")
        self.assertIn(snapshot_result[0], ("success", "conflict"))
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.content["title"], "Updated")
        if snapshot_result[0] == "success":
            snapshot = ProfileSnapshot.objects.get(profile=self.profile)
            self.assertEqual(snapshot.source_revision, 0)
            self.assertEqual(snapshot.data["content"]["title"], "Synthetic title")
        else:
            self.assertFalse(ProfileSnapshot.objects.filter(profile=self.profile).exists())

    def test_snapshot_and_section_edit_never_mix_revisions(self):
        barrier = Barrier(2)

        def capture():
            return capture_profile_snapshot(
                owner=self.owner, profile_id=self.profile.pk,
                draft_id=self.draft.pk, expected_revision=0, operation_id=uuid4(),
            )

        def save():
            return set_draft_section_text(
                owner=self.owner, draft_id=self.draft.pk, expected_revision=0,
                section="about", text="New text",
            )

        def run(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    return "success", action()
                except ProfileSnapshotConflict:
                    return "conflict", None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            snapshot_future = pool.submit(run, capture)
            save_future = pool.submit(run, save)
            snapshot_result = snapshot_future.result(timeout=30)
            save_result = save_future.result(timeout=30)
        self.assertEqual(save_result[0], "success")
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.section_texts, {"about": "New text"})
        if snapshot_result[0] == "success":
            snapshot = ProfileSnapshot.objects.get(profile=self.profile)
            self.assertEqual(snapshot.source_revision, 0)
            self.assertEqual(snapshot.data["section_texts"], {})
        else:
            self.assertEqual(snapshot_result[0], "conflict")
            self.assertFalse(ProfileSnapshot.objects.filter(profile=self.profile).exists())

    def test_concurrent_restore_creates_only_one_draft(self):
        owner = Account.objects.create()
        profile = create_profile(owner=owner)
        snapshot = synthetic_snapshot(profile=profile, content=self.content)
        barrier = Barrier(2)

        def run():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                draft, created = open_draft_from_snapshot(
                    owner=owner, profile_id=profile.pk, snapshot_id=snapshot.pk
                )
                return draft.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run) for _ in range(2)]
            first, second = [future.result(timeout=30) for future in futures]
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(Draft.objects.filter(owner=owner).count(), 1)

    def test_concurrent_restore_and_new_draft_return_one_existing_draft(self):
        owner = Account.objects.create()
        profile = create_profile(owner=owner)
        snapshot = synthetic_snapshot(profile=profile, content=self.content)
        barrier = Barrier(2)
        create = QuerySet.create

        def synchronized_create(queryset, **kwargs):
            if queryset.model is Draft:
                barrier.wait(timeout=10)
            return create(queryset, **kwargs)

        def run(action):
            close_old_connections()
            try:
                draft, created = action()
                return draft.pk, created, draft.content["title"]
            finally:
                connections["default"].close()

        with patch.object(QuerySet, "create", new=synchronized_create):
            with ThreadPoolExecutor(max_workers=2) as pool:
                restore = pool.submit(
                    run, lambda: open_draft_from_snapshot(
                        owner=owner, profile_id=profile.pk, snapshot_id=snapshot.pk
                    )
                )
                fresh = pool.submit(
                    run, lambda: open_or_create_draft(
                        owner=owner, content={"profile_type": "general", "title": "New draft"}
                    )
                )
                first, second = restore.result(timeout=30), fresh.result(timeout=30)
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(first[2], second[2])
        self.assertIn(first[2], ("Synthetic title", "New draft"))
        self.assertEqual(Draft.objects.filter(owner=owner).count(), 1)
