from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from core.drafts import create_draft, save_draft
from core.models import Account, Draft, Profile, ProfileAddress
from core.profile_snapshots import capture_profile_snapshot


@override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=True)
class DraftEditorTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="synthetic-editor", password="Synthetic!Passphrase2026"
        )
        self.owner = Account.objects.create(user=self.user)
        self.client.force_login(self.user)
        self.url = reverse("draft-editor")
        self.content = {
            "profile_type": "general",
            "title": "Synthetic profile",
            "role_or_category": "",
            "description": "Original description",
            "custom_text": "Original text",
        }

    def test_create_and_save_incomplete_private_draft(self):
        response = self.client.post(self.url, {"action": "create", **self.content})
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        draft = Draft.objects.get(owner=self.owner)
        self.assertEqual(draft.content, self.content)
        self.assertIsNone(draft.template_slug)
        page = self.client.get(self.url)
        self.assertContains(page, "Your draft was saved.")
        self.assertIn("no-store", page.headers["Cache-Control"])
        self.assertEqual(page.headers["X-Robots-Tag"], "noindex, nofollow")

        updated = {**self.content, "title": "", "description": "Saved revision"}
        response = self.client.post(
            self.url, {"action": "save", "revision": 0, **updated}
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.content, updated)
        self.assertEqual(draft.revision, 1)

    def test_desired_address_saves_without_reserving_and_omission_preserves_it(self):
        response = self.client.post(
            self.url,
            {
                "action": "create", "address_present": "1", "desired_address": "MY-",
                **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft = Draft.objects.get(owner=self.owner)
        self.assertEqual(draft.desired_address, "my-")
        self.assertFalse(ProfileAddress.objects.exists())
        response = self.client.post(
            self.url,
            {"action": "save", "revision": draft.revision, **self.content},
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.desired_address, "my-")
        self.assertFalse(ProfileAddress.objects.exists())

    @override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=True)
    def test_editor_offers_live_address_check_only_when_enabled(self):
        create_draft(owner=self.owner, content=self.content)
        response = self.client.get(self.url)
        self.assertContains(response, 'id="draft-address-live-status"')
        self.assertContains(response, reverse("address-availability"))
        self.assertFalse(ProfileAddress.objects.exists())
        with override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=False):
            disabled = self.client.get(self.url)
        self.assertNotContains(disabled, 'id="draft-address-live-status"')
        self.assertContains(disabled, "Availability checks are disabled")

    def test_oversized_desired_address_retains_input_without_overwriting(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "address_present": "1",
                "desired_address": "x" * 101, **{**self.content, "title": "Unsaved title"},
            },
        )
        self.assertContains(response, "Unsaved title")
        self.assertIn("desired_address", response.context["form"].errors)
        draft.refresh_from_db()
        self.assertIsNone(draft.desired_address)
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.revision, 0)

    def test_address_write_failure_rolls_back_other_draft_changes(self):
        draft = create_draft(owner=self.owner, content=self.content)
        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_editing.set_draft_desired_address", side_effect=DatabaseError):
                response = self.client.post(
                    self.url,
                    {
                        "action": "save", "revision": 0, "address_present": "1",
                        "desired_address": "desired-name",
                        **{**self.content, "title": "Unsaved title"},
                    },
                )
        self.assertContains(response, "Unsaved title", status_code=503)
        self.assertContains(response, "desired-name", status_code=503)
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertIsNone(draft.desired_address)
        self.assertEqual(draft.revision, 0)

    def test_authentication_and_linked_account_are_required(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("sign-in"))
        self.client.post(self.url, {"action": "create", **self.content})
        self.assertFalse(Draft.objects.exists())

        unlinked = get_user_model().objects.create_user(username="synthetic-unlinked")
        self.client.force_login(unlinked)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(
            self.client.post(self.url, {"action": "create", **self.content}).status_code,
            403,
        )
        self.assertFalse(Draft.objects.exists())

    def test_existing_draft_is_not_overwritten_by_another_create(self):
        existing = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url, {"action": "create", **{**self.content, "title": "Unsaved new text"}}
        )
        self.assertContains(response, "Unsaved new text", status_code=409)
        self.assertContains(response, "already have a draft", status_code=409)
        self.assertContains(response, "Open your existing draft", status_code=409)
        existing.refresh_from_db()
        self.assertEqual(existing.content, self.content)
        self.assertEqual(existing.revision, 0)
        self.assertEqual(Draft.objects.count(), 1)

    def test_concurrent_create_preserves_unsaved_input(self):
        existing = create_draft(owner=self.owner, content=self.content)
        with patch("core.draft_views.Draft.objects.filter") as lookup:
            lookup.return_value.first.return_value = None
            with patch(
                "core.draft_editing.open_or_create_draft", return_value=(existing, False)
            ):
                response = self.client.post(
                    self.url, {"action": "create", **{**self.content, "title": "Retry text"}}
                )
        self.assertContains(response, "Retry text", status_code=409)
        self.assertContains(response, "already have a draft", status_code=409)
        existing.refresh_from_db()
        self.assertEqual(existing.content, self.content)

    def test_stale_save_keeps_submitted_text_and_does_not_overwrite(self):
        draft = create_draft(owner=self.owner, content=self.content)
        save_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            content={**self.content, "title": "Newer saved text"},
        )
        response = self.client.post(
            self.url,
            {"action": "save", "revision": 0, **{**self.content, "title": "Unsaved older text"}},
        )
        self.assertContains(response, "Unsaved older text", status_code=409)
        self.assertContains(response, "changed since you opened it", status_code=409)
        draft.refresh_from_db()
        self.assertEqual(draft.content["title"], "Newer saved text")
        self.assertEqual(draft.revision, 1)

    def test_owner_is_taken_from_session_not_submitted_ids(self):
        other = Account.objects.create()
        other_draft = create_draft(owner=other, content=self.content)
        own = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save",
                "revision": 0,
                **{**self.content, "title": "Own change"},
                "owner": str(other.pk),
                "draft_id": str(other_draft.pk),
            },
        )
        self.assertRedirects(response, self.url)
        own.refresh_from_db()
        other_draft.refresh_from_db()
        self.assertEqual(own.content["profile_type"], "general")
        self.assertEqual(own.content["title"], "Own change")
        self.assertEqual(other_draft.content, self.content)
        self.assertEqual(other_draft.revision, 0)

    def test_cross_category_switch_preserves_other_draft_data(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        draft.section_order = ["about"]
        draft.section_titles = {"about": "Introduction"}
        draft.section_texts = {"about": "Preserved about", "services": "Hidden services"}
        draft.appearance_preset = "forest"
        draft.search_title = "Custom search"
        draft.desired_address = "wanted-name"
        draft.target_profile = Profile.objects.create(owner=self.owner)
        draft.save(
            update_fields=[
                "section_order", "section_titles", "section_texts",
                "appearance_preset", "search_title", "desired_address", "target_profile",
            ]
        )
        snapshot = capture_profile_snapshot(
            owner=self.owner, profile_id=draft.target_profile_id, draft_id=draft.pk,
            expected_revision=0, operation_id=uuid4(),
        )
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "template_slug": "business-modern",
                **{**self.content, "profile_type": "business", "role_or_category": "Example"},
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.content["profile_type"], "business")
        self.assertEqual(draft.template_slug, "business-modern")
        self.assertEqual(draft.content["custom_text"], self.content["custom_text"])
        self.assertEqual(draft.section_order, ["about"])
        self.assertEqual(draft.section_titles, {"about": "Introduction"})
        self.assertEqual(draft.section_texts["services"], "Hidden services")
        self.assertEqual(draft.appearance_preset, "forest")
        self.assertEqual(draft.search_title, "Custom search")
        self.assertEqual(draft.desired_address, "wanted-name")
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.data["content"]["profile_type"], "general")
        self.assertEqual(snapshot.data["template_slug"], "general-simple")

    def test_cross_category_switch_requires_compatible_template(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        response = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": 0,
                **{**self.content, "profile_type": "business"},
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("template_slug", response.json()["errors"])
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.template_slug, "general-simple")
        self.assertEqual(draft.revision, 0)

    def test_cross_category_switch_without_an_existing_template(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0,
                **{**self.content, "profile_type": "business"},
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.content["profile_type"], "business")
        self.assertIsNone(draft.template_slug)
        self.assertEqual(draft.content["custom_text"], self.content["custom_text"])

    def test_selecting_and_switching_compatible_templates_preserves_content(self):
        content = {**self.content, "profile_type": "business", "role_or_category": "Example"}
        response = self.client.post(
            self.url, {"action": "create", "template_slug": "business-classic", **content}
        )
        self.assertRedirects(response, self.url)
        draft = Draft.objects.get(owner=self.owner)
        self.assertEqual(draft.template_slug, "business-classic")
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "template_slug": "business-modern",
                **{**content, "title": "Changed name"},
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.template_slug, "business-modern")
        self.assertEqual(draft.content["title"], "Changed name")
        self.assertEqual(draft.content["custom_text"], content["custom_text"])

    def test_incompatible_template_is_rejected_without_losing_entered_text(self):
        response = self.client.post(
            self.url,
            {"action": "create", "template_slug": "business-modern", **self.content},
        )
        self.assertContains(response, "Synthetic profile", status_code=200)
        self.assertContains(response, "Choose a template in the selected category.")
        self.assertFalse(Draft.objects.exists())

    def test_template_change_failure_rolls_back_content_save(self):
        content = {**self.content, "profile_type": "business", "role_or_category": "Example"}
        draft = create_draft(owner=self.owner, content=content, template_slug="business-classic")
        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_editing.save_draft_with_template", side_effect=DatabaseError):
                response = self.client.post(
                    self.url,
                    {
                        "action": "save", "revision": 0, "template_slug": "business-modern",
                        **{**content, "title": "Unsaved change"},
                    },
                )
        self.assertContains(response, "Unsaved change", status_code=503)
        draft.refresh_from_db()
        self.assertEqual(draft.content, content)
        self.assertEqual(draft.template_slug, "business-classic")
        self.assertEqual(draft.revision, 0)

    def test_selecting_sections_preserves_hidden_text_and_existing_order(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        draft.section_order = ["services", "about"]
        draft.section_texts = {"about": "Saved about", "services": "Hidden services"}
        draft.save(update_fields=["section_order", "section_texts"])
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "template_slug": "general-simple",
                "sections_present": "1", "sections": ["about", "services", "custom"],
                **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.section_order, ["services", "about", "custom"])
        self.assertEqual(draft.section_texts["services"], "Hidden services")
        preview = self.client.get(reverse("draft-preview"))
        self.assertContains(preview, "Original text")
        self.assertContains(preview, "Hidden services")

    def test_section_selection_is_limited_and_rejected_without_overwriting(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "sections_present": "1",
                "sections": ["about", "services", "achievements", "gallery", "contact", "custom"],
                **{**self.content, "title": "Unsaved title"},
            },
        )
        self.assertContains(response, "Unsaved title")
        self.assertContains(response, "Choose no more than 5 sections.")
        self.assertContains(response, 'href="#id_sections_group"')
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.section_order, [])

    def test_hiding_a_section_does_not_remove_its_saved_text(self):
        draft = create_draft(owner=self.owner, content=self.content)
        draft.section_order = ["about"]
        draft.section_texts = {"about": "Keep this text"}
        draft.save(update_fields=["section_order", "section_texts"])
        response = self.client.post(
            self.url, {"action": "save", "revision": 0, "sections_present": "1", **self.content}
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.section_order, [])
        self.assertEqual(draft.section_texts, {"about": "Keep this text"})
        self.assertNotContains(self.client.get(reverse("draft-preview")), "Keep this text")

    def test_section_write_failure_rolls_back_creation(self):
        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_editing.select_draft_sections", side_effect=DatabaseError):
                response = self.client.post(
                    self.url,
                    {
                        "action": "create", "sections_present": "1",
                        "sections": ["custom"], **self.content,
                    },
                )
        self.assertContains(response, self.content["title"], status_code=503)
        self.assertFalse(Draft.objects.filter(owner=self.owner).exists())
        self.assertNotContains(response, "Open your existing draft", status_code=503)

    def test_creation_saves_selected_sections(self):
        response = self.client.post(
            self.url,
            {"action": "create", "sections_present": "1", "sections": ["custom"], **self.content},
        )
        self.assertRedirects(response, self.url)
        draft = Draft.objects.get(owner=self.owner)
        self.assertEqual(draft.section_order, ["custom"])
        self.assertContains(self.client.get(reverse("draft-preview")), "Original text")

    def test_section_names_and_text_save_without_losing_hidden_content(self):
        draft = create_draft(owner=self.owner, content=self.content)
        draft.section_order = ["about"]
        draft.section_titles = {"services": "Private services"}
        draft.section_texts = {"services": "Hidden services text"}
        draft.save(update_fields=["section_order", "section_titles", "section_texts"])
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "sections_present": "1",
                "sections": ["about"], "section_details_present": "1",
                "section_title_about": "Introduction",
                "section_title_services": "Private services",
                "section_title_achievements": "Achievements",
                "section_title_gallery": "Gallery",
                "section_title_contact": "Contact",
                "section_title_custom": "Custom text",
                "section_text_about": "Saved introduction",
                "section_text_services": "Hidden services text",
                "section_text_achievements": "",
                **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.section_titles["about"], "Introduction")
        self.assertEqual(draft.section_titles["services"], "Private services")
        self.assertEqual(draft.section_texts["about"], "Saved introduction")
        self.assertEqual(draft.section_texts["services"], "Hidden services text")
        preview = self.client.get(reverse("draft-preview"))
        self.assertContains(preview, "Introduction")
        self.assertContains(preview, "Saved introduction")
        self.assertNotContains(preview, "Hidden services text")

    def test_section_detail_validation_preserves_other_input(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "section_details_present": "1",
                "section_title_about": " ",
                "section_title_services": "Services",
                "section_title_achievements": "Achievements",
                "section_title_gallery": "Gallery",
                "section_title_contact": "Contact",
                "section_title_custom": "Custom text",
                "section_text_about": "Unsaved introduction",
                "section_text_services": "",
                "section_text_achievements": "",
                **self.content,
            },
        )
        self.assertContains(response, "Unsaved introduction")
        self.assertContains(response, "Section name must not be blank.")
        draft.refresh_from_db()
        self.assertEqual(draft.section_titles, {})
        self.assertEqual(draft.revision, 0)

    def test_section_text_failure_rolls_back_content_and_section_names(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_editing.set_draft_section_text", side_effect=DatabaseError):
                response = self.client.post(
                    self.url,
                    {
                        "action": "save", "revision": 0, "section_details_present": "1",
                        "template_slug": "business-modern",
                        "section_title_about": "Introduction",
                        "section_title_services": "Services",
                        "section_title_achievements": "Achievements",
                        "section_title_gallery": "Gallery",
                        "section_title_contact": "Contact",
                        "section_title_custom": "Custom text",
                        "section_text_about": "Unsaved introduction",
                        "section_text_services": "",
                        "section_text_achievements": "",
                        **{**self.content, "title": "Unsaved title", "profile_type": "business"},
                    },
                )
        self.assertContains(response, "Unsaved introduction", status_code=503)
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.section_titles, {})
        self.assertEqual(draft.section_texts, {})
        self.assertEqual(draft.template_slug, "general-simple")
        self.assertEqual(draft.revision, 0)

    def test_saves_appearance_and_search_overrides_and_can_restore_defaults(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "presentation_present": "1",
                "appearance_preset": "forest", "use_custom_search_title": "on",
                "search_title": "A custom search title",
                "use_custom_search_description": "on",
                "search_description": "A custom search description",
                **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.appearance_preset, "forest")
        self.assertEqual(draft.search_title, "A custom search title")
        self.assertEqual(draft.search_description, "A custom search description")
        preview = self.client.get(reverse("draft-preview"))
        self.assertContains(preview, "A custom search title")
        self.assertContains(preview, 'data-preset="forest"')

        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": draft.revision, "presentation_present": "1",
                "appearance_preset": "forest", **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertIsNone(draft.search_title)
        self.assertIsNone(draft.search_description)
        self.assertContains(self.client.get(reverse("draft-preview")), "Synthetic profile")

    def test_presentation_validation_does_not_discard_draft_text(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "presentation_present": "1",
                "appearance_preset": "unknown", "use_custom_search_title": "on",
                "search_title": "x" * 61, **{**self.content, "title": "Unsaved title"},
            },
        )
        self.assertContains(response, "Unsaved title")
        self.assertTrue(response.context["form"].errors)
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.revision, 0)

    def test_search_metadata_failure_rolls_back_appearance_and_content(self):
        draft = create_draft(owner=self.owner, content=self.content)
        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_editing.set_draft_search_metadata", side_effect=DatabaseError):
                response = self.client.post(
                    self.url,
                    {
                        "action": "save", "revision": 0, "presentation_present": "1",
                        "appearance_preset": "forest", "use_custom_search_title": "on",
                        "search_title": "Unsaved search title",
                        **{**self.content, "title": "Unsaved title"},
                    },
                )
        self.assertContains(response, "Unsaved search title", status_code=503)
        draft.refresh_from_db()
        self.assertEqual(draft.appearance_preset, "template-default")
        self.assertIsNone(draft.search_title)
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.revision, 0)

    def test_creation_saves_section_details_and_presentation_together(self):
        response = self.client.post(
            self.url,
            {
                "action": "create", "sections_present": "1", "sections": ["about", "custom"],
                "section_order_present": "1", "section_position_1": "custom",
                "section_position_2": "about",
                "section_details_present": "1",
                "section_title_about": "Introduction",
                "section_title_services": "Services",
                "section_title_achievements": "Achievements",
                "section_title_gallery": "Gallery",
                "section_title_contact": "Contact",
                "section_title_custom": "Custom text",
                "section_text_about": "Synthetic introduction",
                "section_text_services": "",
                "section_text_achievements": "",
                "presentation_present": "1", "appearance_preset": "forest",
                "use_custom_search_title": "on", "search_title": "",
                **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft = Draft.objects.get(owner=self.owner)
        self.assertEqual(draft.section_order, ["custom", "about"])
        self.assertEqual(draft.section_titles["about"], "Introduction")
        self.assertEqual(draft.section_texts["about"], "Synthetic introduction")
        self.assertEqual(draft.appearance_preset, "forest")
        self.assertEqual(draft.search_title, "")
        self.assertIsNone(draft.search_description)
        preview = self.client.get(reverse("draft-preview"))
        self.assertContains(preview, "Synthetic introduction")
        self.assertContains(preview, "Original text")
        self.assertEqual(preview.context["search_preview"][0], "")

    def test_owner_can_reorder_selected_sections_without_losing_content(self):
        draft = create_draft(owner=self.owner, content=self.content)
        draft.section_order = ["about", "services", "custom"]
        draft.section_texts = {"about": "Keep about", "services": "Keep services"}
        draft.save(update_fields=["section_order", "section_texts"])
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "sections_present": "1",
                "sections": ["about", "services", "custom"], "section_order_present": "1",
                "section_position_1": "custom", "section_position_2": "about",
                **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.section_order, ["custom", "about", "services"])
        self.assertEqual(draft.section_texts["about"], "Keep about")
        page = self.client.get(self.url)
        self.assertEqual(page.context["form"].initial["section_position_1"], "custom")
        preview = self.client.get(reverse("draft-preview")).content.decode()
        self.assertLess(preview.index('id="section-custom"'), preview.index('id="section-about"'))

    def test_duplicate_section_positions_are_rejected_without_overwriting(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "sections_present": "1",
                "sections": ["about", "custom"], "section_order_present": "1",
                "section_position_1": "about", "section_position_2": "about",
                **{**self.content, "title": "Unsaved title"},
            },
        )
        self.assertContains(response, "Unsaved title")
        self.assertContains(response, "Choose each section at most once in the order.")
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.revision, 0)

    def test_autosave_returns_current_revision_for_the_next_edit(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": 0,
                "presentation_present": "1", "appearance_preset": "forest",
                "use_custom_search_title": "on", "search_title": "Search title",
                **{**self.content, "title": "First autosave"},
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "saved")
        draft.refresh_from_db()
        self.assertEqual(payload["revision"], str(draft.revision))
        self.assertGreater(draft.revision, 1)
        self.assertEqual(draft.search_title, "Search title")
        next_response = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": payload["revision"],
                **{**self.content, "title": "Second autosave"},
            },
        )
        self.assertEqual(next_response.json()["status"], "saved")
        draft.refresh_from_db()
        self.assertEqual(draft.content["title"], "Second autosave")

    def test_autosave_conflict_and_validation_return_explicit_errors(self):
        draft = create_draft(owner=self.owner, content=self.content)
        save_draft(
            owner=self.owner, draft_id=draft.pk, expected_revision=0,
            content={**self.content, "title": "Newer saved text"},
        )
        conflict = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": 0,
                **{**self.content, "title": "Unsaved older text"},
            },
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["status"], "conflict")
        invalid = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": 1,
                **{**self.content, "title": "x" * 101},
            },
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.json()["status"], "invalid")
        self.assertIn("title", invalid.json()["errors"])
        draft.refresh_from_db()
        self.assertEqual(draft.content["title"], "Newer saved text")
        self.assertEqual(draft.revision, 1)

    def test_autosave_reports_database_error_and_expired_session(self):
        draft = create_draft(owner=self.owner, content=self.content)
        data = {
            "action": "save", "autosave": "1", "revision": 0,
            **{**self.content, "title": "Unsaved change"},
        }
        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_editing.save_draft_with_template", side_effect=DatabaseError):
                failed = self.client.post(self.url, data)
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(failed.json()["status"], "error")
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.client.logout()
        expired = self.client.post(self.url, data)
        self.assertEqual(expired.status_code, 401)
        self.assertEqual(expired.json()["status"], "authentication_required")

    def test_validation_and_database_error_preserve_entered_text(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0,
                **{**self.content, "title": "x" * 101, "description": "Unsaved description"},
            },
        )
        self.assertContains(response, "Unsaved description", status_code=200)
        self.assertTrue(response.context["form"].errors)
        self.assertContains(response, 'data-has-unsaved="true"')
        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_editing.save_draft_with_template", side_effect=DatabaseError("synthetic")):
                response = self.client.post(
                    self.url,
                    {
                        "action": "save", "revision": 0,
                        **{**self.content, "title": "Retry after failure"},
                    },
                )
        self.assertContains(response, "Retry after failure", status_code=503)
        self.assertContains(response, "could not be saved", status_code=503)
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.revision, 0)

    def test_csrf_is_required_to_create_a_draft(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(self.url, {"action": "create", **self.content})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Draft.objects.exists())

    def test_saved_content_is_escaped(self):
        create_draft(owner=self.owner, content={**self.content, "title": "<script>synthetic</script>"})
        response = self.client.get(self.url)
        self.assertContains(response, "&lt;script&gt;synthetic&lt;/script&gt;")
        self.assertNotContains(response, "<script>synthetic</script>")
        self.assertContains(response, 'aria-label="Live social sharing example"')
        self.assertContains(response, "No image is available in this preview.")

    def test_editor_exposes_private_live_preview_configuration(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        draft.section_order = ["custom", "about"]
        draft.save(update_fields=["section_order"])
        response = self.client.get(self.url)
        self.assertContains(response, 'id="draft-live-preview"')
        self.assertEqual(response.context["live_preview_template"], "general-simple")
        self.assertEqual(response.context["live_preview_order"], ["custom", "about"])
        self.assertEqual(len(response.context["live_preview_templates"]), 5)
        self.assertEqual(
            set(response.context["live_preview_templates"][0]),
            {"slug", "name", "category", "style"},
        )
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_new_draft_preview_does_not_create_or_publish_a_draft(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'id="draft-live-preview"')
        self.assertContains(response, "Live preview requires JavaScript")
        self.assertIsNone(response.context["live_preview_template"])
        self.assertEqual(response.context["live_preview_order"], [])
        self.assertFalse(Draft.objects.filter(owner=self.owner).exists())

    def test_preview_shows_only_saved_selected_content_and_is_private(self):
        draft = create_draft(
            owner=self.owner,
            content={**self.content, "title": "<script>synthetic</script>"},
            template_slug="general-simple",
        )
        draft.section_order = ["about"]
        draft.section_texts = {"about": "Visible about", "services": "Hidden services"}
        draft.save(update_fields=["section_order", "section_texts"])
        response = self.client.get(reverse("draft-preview"))
        self.assertContains(response, "&lt;script&gt;synthetic&lt;/script&gt;")
        self.assertNotContains(response, "<script>synthetic</script>")
        self.assertContains(response, 'aria-label="Private social sharing preview"')
        self.assertContains(response, "Visible about")
        self.assertNotContains(response, "Hidden services")
        self.assertNotContains(response, "Original text")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")

        draft.section_order = ["custom"]
        draft.save(update_fields=["section_order"])
        response = self.client.get(reverse("draft-preview"))
        self.assertContains(response, "Original text")
        self.assertNotContains(response, "Visible about")

        other_user = get_user_model().objects.create_user(username="synthetic-other")
        Account.objects.create(user=other_user)
        self.client.force_login(other_user)
        self.assertRedirects(self.client.get(reverse("draft-preview")), self.url)

    def test_preview_reports_invalid_stored_sections_without_rendering_content(self):
        draft = create_draft(owner=self.owner, content=self.content)
        draft.section_order = ["unsupported"]
        draft.save(update_fields=["section_order"])
        with self.assertLogs("core.draft_views", level="ERROR"):
            response = self.client.get(reverse("draft-preview"))
        self.assertContains(response, "saved content is invalid", status_code=409)
        self.assertNotContains(response, "Original text", status_code=409)

    def test_preview_requires_authentication_and_disabled_flag_hides_it(self):
        self.client.logout()
        self.assertRedirects(self.client.get(reverse("draft-preview")), reverse("sign-in"))
        self.client.force_login(self.user)
        with override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False):
            self.assertEqual(self.client.get(reverse("draft-preview")).status_code, 404)

    @override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False)
    def test_editor_is_not_exposed_when_sign_in_is_disabled(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(
            self.client.post(self.url, {"action": "create", **self.content}).status_code, 404
        )
        self.assertFalse(Draft.objects.exists())
