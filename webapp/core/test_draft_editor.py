import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core.draft_editing import open_or_create_edited_draft, save_edited_draft
from core.drafts import create_draft, save_draft
from core.models import Account, Draft, Profile, ProfileAddress
from core.profile_snapshots import capture_profile_snapshot


class DraftChangeTrackingTests(SimpleTestCase):
    def test_change_events_do_not_repeat_an_already_observed_edit(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("requires Node.js for draft change tracking")
        template = Path(__file__).parent / "templates" / "core" / "draft_editor.html"
        source = template.read_text(encoding="utf-8")
        start = source.index("  function registerDraftChangeHandlers(form, onChange) {")
        end = source.index("\n  registerDraftChangeHandlers(form, changed);", start)
        script = """
const assert = require("node:assert/strict");
class HTMLInputElement {
  constructor(type, value = "", checked = false) {
    this.type = type; this.value = value; this.checked = checked;
  }
}
class HTMLSelectElement {
  constructor(value = "", multiple = false, selectedOptions = []) {
    this.value = value; this.multiple = multiple; this.selectedOptions = selectedOptions;
  }
}
class HTMLTextAreaElement {
  constructor(value = "") { this.value = value; }
}
""" + source[start:end] + """
const handlers = {};
const form = {addEventListener: (name, handler) => { handlers[name] = handler; }};
let count = 0;
registerDraftChangeHandlers(form, () => { count += 1; });
const emit = (name, target) => handlers[name]({target});
const text = new HTMLInputElement("text", "Synthetic");
emit("input", text); emit("change", text);
assert.equal(count, 1);
text.value = "Changed"; emit("change", text);
assert.equal(count, 2);
text.value = "First"; emit("input", text);
text.value = "Second"; emit("change", text);
assert.equal(count, 4);
const checkbox = new HTMLInputElement("checkbox", "on", true);
emit("input", checkbox); emit("change", checkbox);
assert.equal(count, 5);
checkbox.checked = false; emit("input", checkbox); emit("change", checkbox);
assert.equal(count, 6);
const select = new HTMLSelectElement("forest");
emit("change", select);
assert.equal(count, 7);
const multiple = new HTMLSelectElement("", true, [{value: "a"}]);
emit("input", multiple);
multiple.selectedOptions.push({value: "b"}); emit("change", multiple);
assert.equal(count, 9);
"""
        result = subprocess.run(
            [node, "-"], input=script, text=True, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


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
        self.assertContains(page, 'role="group" aria-label="Draft preview mode"')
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

    def test_general_preview_hides_retained_role_without_erasing_it(self):
        content = {**self.content, "role_or_category": "Retained synthetic role"}
        draft = create_draft(owner=self.owner, content=content, template_slug="general-simple")
        self.assertNotContains(self.client.get(reverse("draft-preview")), "Retained synthetic role")
        editor = self.client.get(self.url)
        self.assertContains(editor, 'value="Retained synthetic role"')
        self.assertContains(editor, "Shown only for professional and business profiles")

        for category, template in (
            ("professional", "professional-classic"),
            ("business", "business-classic"),
            ("general", "general-simple"),
        ):
            response = self.client.post(
                self.url,
                {
                    "action": "save", "revision": draft.revision,
                    "template_slug": template, **{**content, "profile_type": category},
                },
            )
            self.assertRedirects(response, self.url)
            draft.refresh_from_db()
            self.assertEqual(draft.content["role_or_category"], "Retained synthetic role")
            preview = self.client.get(reverse("draft-preview"))
            if category == "general":
                self.assertNotContains(preview, "Retained synthetic role")
            else:
                self.assertContains(preview, "Retained synthetic role")

    def test_saved_preview_uses_an_escaped_title_initial(self):
        draft = create_draft(owner=self.owner, content={**self.content, "title": "  \u00e9lodie"})
        response = self.client.get(reverse("draft-preview"))
        self.assertContains(response, '<div class="profile-avatar" aria-hidden="true">\u00c9</div>')
        draft.content["title"] = "<example>"
        draft.save(update_fields=["content"])
        response = self.client.get(reverse("draft-preview"))
        self.assertContains(response, '<div class="profile-avatar" aria-hidden="true">&lt;</div>')

    def test_business_classic_style_is_available_in_live_and_saved_previews(self):
        content = {**self.content, "profile_type": "business"}
        create_draft(owner=self.owner, content=content, template_slug="business-classic")
        editor = self.client.get(self.url)
        business = next(
            item for item in editor.context["live_preview_templates"]
            if item["slug"] == "business-classic"
        )
        self.assertEqual(business["style"], "business-classic")
        saved = self.client.get(reverse("draft-preview"))
        self.assertContains(saved, '<article class="example business-classic"')
        self.assertContains(saved, "This is not a published profile.")

    def test_business_modern_style_is_available_in_live_and_saved_previews(self):
        content = {**self.content, "profile_type": "business"}
        create_draft(owner=self.owner, content=content, template_slug="business-modern")
        editor = self.client.get(self.url)
        business = next(
            item for item in editor.context["live_preview_templates"]
            if item["slug"] == "business-modern"
        )
        self.assertEqual(business["style"], "business-modern")
        saved = self.client.get(reverse("draft-preview"))
        self.assertContains(saved, '<article class="example business-modern"')
        self.assertContains(saved, "This is not a published profile.")

    def test_general_simple_style_is_available_in_live_and_saved_previews(self):
        create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        editor = self.client.get(self.url)
        general = next(
            item for item in editor.context["live_preview_templates"]
            if item["slug"] == "general-simple"
        )
        self.assertEqual(general["style"], "general-simple")
        saved = self.client.get(reverse("draft-preview"))
        self.assertContains(saved, '<article class="example general-simple"')
        self.assertContains(saved, "This is not a published profile.")

    def test_professional_classic_style_is_available_in_live_and_saved_previews(self):
        content = {**self.content, "profile_type": "professional"}
        create_draft(owner=self.owner, content=content, template_slug="professional-classic")
        editor = self.client.get(self.url)
        professional = next(
            item for item in editor.context["live_preview_templates"]
            if item["slug"] == "professional-classic"
        )
        self.assertEqual(professional["style"], "professional-classic")
        saved = self.client.get(reverse("draft-preview"))
        self.assertContains(saved, '<article class="example professional-classic"')
        self.assertContains(saved, "This is not a published profile.")

    def test_professional_modern_style_is_available_in_live_and_saved_previews(self):
        content = {**self.content, "profile_type": "professional"}
        create_draft(owner=self.owner, content=content, template_slug="professional-modern")
        editor = self.client.get(self.url)
        professional = next(
            item for item in editor.context["live_preview_templates"]
            if item["slug"] == "professional-modern"
        )
        self.assertEqual(professional["style"], "professional-modern")
        saved = self.client.get(reverse("draft-preview"))
        self.assertContains(saved, '<article class="example professional-modern"')
        self.assertContains(saved, "This is not a published profile.")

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
        self.assertContains(response, 'id="draft-form-errors"')
        self.assertContains(response, 'role="group" aria-labelledby="draft-form-errors-title"')
        self.assertContains(response, 'href="#id_sections_group"')
        self.assertContains(response, 'id="id_sections_error"')
        self.assertContains(response, 'aria-describedby="id_sections_helptext id_sections_error"')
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

    def test_contact_text_is_saved_and_only_shown_in_selected_section(self):
        draft = create_draft(owner=self.owner, content=self.content)
        details = {
            "action": "save", "revision": 0, "sections_present": "1",
            "sections": ["contact"], "section_details_present": "1",
            "section_title_about": "About", "section_title_services": "Services",
            "section_title_achievements": "Achievements", "section_title_gallery": "Gallery",
            "section_title_contact": "Contact", "section_title_custom": "Custom text",
            "section_text_about": "", "section_text_services": "",
            "section_text_achievements": "", "section_text_contact": "Reach <example>",
            **self.content,
        }
        self.assertRedirects(self.client.post(self.url, details), self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.section_texts["contact"], "Reach <example>")
        preview = self.client.get(reverse("draft-preview"))
        self.assertContains(preview, "Reach &lt;example&gt;")
        self.assertNotContains(preview, "Reach <example>")
        stale = self.client.post(
            self.url, {**details, "section_text_contact": "Unsaved older contact"}
        )
        self.assertContains(stale, "Unsaved older contact", status_code=409)
        draft.refresh_from_db()
        self.assertEqual(draft.section_texts["contact"], "Reach <example>")
        self.assertRedirects(
            self.client.post(
                self.url,
                {
                    "action": "save", "revision": draft.revision,
                    "sections_present": "1", **self.content,
                },
            ),
            self.url,
        )
        draft.refresh_from_db()
        self.assertEqual(draft.section_texts["contact"], "Reach <example>")
        self.assertNotContains(self.client.get(reverse("draft-preview")), "Reach &lt;example&gt;")

    def test_older_editor_submission_preserves_contact_text(self):
        draft = create_draft(owner=self.owner, content=self.content)
        draft.section_texts = {"contact": "Retain contact text"}
        draft.save(update_fields=["section_texts"])
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "section_details_present": "1",
                "section_title_about": "About", "section_title_services": "Services",
                "section_title_achievements": "Achievements", "section_title_gallery": "Gallery",
                "section_title_contact": "Contact", "section_title_custom": "Custom text",
                "section_text_about": "", "section_text_services": "",
                "section_text_achievements": "", **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.section_texts["contact"], "Retain contact text")

    def test_oversized_contact_text_preserves_saved_draft(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "section_details_present": "1",
                "section_title_about": "About", "section_title_services": "Services",
                "section_title_achievements": "Achievements", "section_title_gallery": "Gallery",
                "section_title_contact": "Contact", "section_title_custom": "Custom text",
                "section_text_about": "", "section_text_services": "",
                "section_text_achievements": "", "section_text_contact": "x" * 2001,
                **{**self.content, "title": "Unsaved title"},
            },
        )
        self.assertIn("section_text_contact", response.context["form"].errors)
        self.assertContains(response, "Unsaved title")
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.section_texts, {})
        self.assertEqual(draft.revision, 0)

    def test_contact_actions_are_saved_and_only_previewed_when_selected(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "sections_present": "1",
                "sections": ["contact"], "contact_actions_present": "1",
                "contact_action_phone": "+91 123-456",
                "contact_action_email": "synthetic@example.com",
                "contact_action_website": "https://example.com/",
                "contact_action_social": "https://example.net/profile",
                **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft.refresh_from_db()
        self.assertEqual(draft.contact_actions["email"], "synthetic@example.com")
        preview = self.client.get(reverse("draft-preview"))
        self.assertEqual(preview.headers["Referrer-Policy"], "same-origin")
        for href in (
            "tel:+91123456", "mailto:synthetic@example.com",
            "https://example.com/", "https://example.net/profile",
        ):
            self.assertContains(preview, f'href="{href}"')
        stale = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "contact_actions_present": "1",
                "contact_action_phone": "", "contact_action_email": "older@example.com",
                "contact_action_website": "", "contact_action_social": "", **self.content,
            },
        )
        self.assertContains(stale, "older@example.com", status_code=409)
        draft.refresh_from_db()
        self.assertEqual(draft.contact_actions["email"], "synthetic@example.com")
        self.assertRedirects(
            self.client.post(
                self.url,
                {
                    "action": "save", "revision": draft.revision,
                    "sections_present": "1", **self.content,
                },
            ),
            self.url,
        )
        draft.refresh_from_db()
        self.assertEqual(draft.contact_actions["email"], "synthetic@example.com")
        preview = self.client.get(reverse("draft-preview"))
        self.assertNotContains(preview, "synthetic@example.com")
        self.assertNotContains(preview, "example.net/profile")

    def test_invalid_contact_actions_preserve_existing_draft(self):
        draft = create_draft(owner=self.owner, content=self.content)
        for field, value in (
            ("contact_action_website", "javascript:alert(1)"),
            ("contact_action_website", "https://@example.com/"),
            ("contact_action_website", "https://example.com:99999/"),
            ("contact_action_social", "https://user:pass@example.com/"),
            ("contact_action_email", "invalid-email"),
            ("contact_action_phone", "+1;123"),
        ):
            with self.subTest(field=field):
                response = self.client.post(
                    self.url,
                    {
                        "action": "save", "revision": 0, "contact_actions_present": "1",
                        "contact_action_phone": "", "contact_action_email": "",
                        "contact_action_website": "", "contact_action_social": "",
                        field: value, **{**self.content, "title": "Unsaved title"},
                    },
                )
                self.assertIn(field, response.context["form"].errors)
                self.assertContains(response, f'id="id_{field}_error"')
                self.assertContains(response, "Unsaved title")
                draft.refresh_from_db()
                self.assertEqual(draft.content, self.content)
                self.assertEqual(draft.contact_actions, {})
                self.assertEqual(draft.revision, 0)

    def test_formatted_phone_number_is_a_usable_contact_action(self):
        create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "sections_present": "1",
                "sections": ["contact"], "contact_actions_present": "1",
                "contact_action_phone": "(123) 456-7890", "contact_action_email": "",
                "contact_action_website": "", "contact_action_social": "", **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        self.assertContains(self.client.get(reverse("draft-preview")), 'href="tel:1234567890"')

    def test_international_contact_email_is_saved_and_linked(self):
        create_draft(owner=self.owner, content=self.content)
        address = "\u03b4\u03bf\u03ba\u03b9\u03bc\u03ae@b\u00fccher.example"
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "sections_present": "1",
                "sections": ["contact"], "contact_actions_present": "1",
                "contact_action_phone": "", "contact_action_email": address,
                "contact_action_website": "", "contact_action_social": "", **self.content,
            },
        )
        self.assertRedirects(response, self.url)
        draft = Draft.objects.get(owner=self.owner)
        self.assertEqual(draft.contact_actions["email"], address)
        preview = self.client.get(reverse("draft-preview"))
        self.assertContains(preview, f'href="mailto:{quote(address, safe="@")}"')

    def test_previously_valid_contact_emails_remain_readable(self):
        draft = create_draft(owner=self.owner, content=self.content)
        for address in ("user@localhost", "user@[127.0.0.1]"):
            with self.subTest(address=address):
                draft.contact_actions = {"email": address}
                draft.section_order = ["contact"]
                draft.save(update_fields=["contact_actions", "section_order"])
                self.assertEqual(self.client.get(self.url).status_code, 200)
                preview = self.client.get(reverse("draft-preview"))
                self.assertContains(preview, f'href="mailto:{quote(address, safe="@")}"')

    def test_contact_action_write_failure_rolls_back_other_changes(self):
        draft = create_draft(owner=self.owner, content=self.content)
        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_editing.set_draft_contact_actions", side_effect=DatabaseError):
                response = self.client.post(
                    self.url,
                    {
                        "action": "save", "revision": 0, "contact_actions_present": "1",
                        "contact_action_phone": "", "contact_action_website": "",
                        "contact_action_social": "",
                        "contact_action_email": "synthetic@example.com",
                        **{**self.content, "title": "Unsaved title"},
                    },
                )
        self.assertContains(response, "Unsaved title", status_code=503)
        draft.refresh_from_db()
        self.assertEqual(draft.content, self.content)
        self.assertEqual(draft.contact_actions, {})
        self.assertEqual(draft.revision, 0)

    def test_incomplete_contact_action_submission_does_not_remove_existing_actions(self):
        draft = create_draft(owner=self.owner, content=self.content)
        draft.contact_actions = {"email": "synthetic@example.com"}
        draft.save(update_fields=["contact_actions"])
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0, "contact_actions_present": "1",
                "contact_action_website": "https://example.com/", **self.content,
            },
        )
        self.assertEqual(response.status_code, 400)
        draft.refresh_from_db()
        self.assertEqual(draft.contact_actions, {"email": "synthetic@example.com"})
        self.assertEqual(draft.revision, 0)

    def test_invalid_stored_contact_actions_block_preview_and_report_autosave_error(self):
        draft = create_draft(owner=self.owner, content=self.content)
        draft.contact_actions = {"website": "javascript:alert(1)"}
        draft.save(update_fields=["contact_actions"])
        with self.assertLogs("core.draft_views", level="ERROR"):
            preview = self.client.get(reverse("draft-preview"))
            editor = self.client.get(self.url)
            autosave = self.client.post(
                self.url, {"action": "save", "autosave": "1", "revision": 0, **self.content}
            )
        self.assertContains(preview, "saved content is invalid", status_code=409)
        self.assertNotContains(preview, 'href="javascript:', status_code=409)
        self.assertContains(editor, "cannot be opened safely", status_code=409)
        self.assertEqual(autosave.status_code, 409)
        self.assertEqual(autosave.json()["status"], "invalid")
        draft.refresh_from_db()
        self.assertEqual(draft.contact_actions, {"website": "javascript:alert(1)"})
        self.assertEqual(draft.revision, 0)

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

    def test_autosave_reports_a_committed_but_unconfirmed_save(self):
        draft = create_draft(owner=self.owner, content=self.content)
        data = {
            "action": "save", "autosave": "1", "revision": 0,
            **{**self.content, "title": "Synthetic committed title"},
        }

        def save_then_fail(**kwargs):
            save_edited_draft(**kwargs)
            raise DatabaseError("synthetic private database detail")

        with self.assertLogs("core.draft_views", level="ERROR") as logs:
            with patch("core.draft_views.save_edited_draft", side_effect=save_then_fail):
                response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "error")
        self.assertIn("could not be confirmed", response.json()["errors"]["__all__"][0]["message"])
        self.assertNotIn("synthetic private database detail", " ".join(logs.output))
        draft.refresh_from_db()
        self.assertEqual((draft.content["title"], draft.revision), ("Synthetic committed title", 1))
        retry = self.client.post(self.url, data)
        self.assertEqual(retry.status_code, 409)
        self.assertIn("This save was not applied", retry.json()["errors"]["__all__"][0]["message"])

    def test_autosave_retries_a_committed_save_using_the_same_operation(self):
        draft = create_draft(owner=self.owner, content=self.content)
        operation_id = uuid4()
        data = {
            "action": "save", "autosave": "1", "revision": 0,
            "save_operation_id": str(operation_id), "draft_reference": str(draft.pk),
            **{**self.content, "title": "Synthetic committed title"},
        }

        def save_then_fail(**kwargs):
            save_edited_draft(**kwargs)
            raise DatabaseError("synthetic private database detail")

        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_views.save_edited_draft", side_effect=save_then_fail):
                for _ in range(2):
                    response = self.client.post(self.url, data)
                    self.assertEqual(response.status_code, 503)
        retry = self.client.post(self.url, data)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json()["status"], "saved")
        self.assertEqual(retry.json()["revision"], "1")
        self.assertNotEqual(UUID(retry.json()["next_save_operation_id"]), operation_id)
        draft.refresh_from_db()
        self.assertEqual((draft.content["title"], draft.revision), ("Synthetic committed title", 1))

    def test_autosave_retries_all_editor_fields_without_reapplying_changes(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        data = {
            "action": "save", "autosave": "1", "revision": 0,
            "save_operation_id": str(uuid4()), "draft_reference": str(draft.pk),
            "profile_type": "business", "title": "Synthetic business",
            "role_or_category": "Synthetic service", "description": "Synthetic description",
            "custom_text": "Synthetic custom text", "template_slug": "business-classic",
            "sections_present": "1", "sections": ["about", "contact"],
            "section_order_present": "1", "section_position_1": "contact",
            "section_position_2": "about", "section_details_present": "1",
            "section_title_about": "Introduction", "section_title_services": "Services",
            "section_title_achievements": "Achievements", "section_title_gallery": "Gallery",
            "section_title_contact": "Contact", "section_title_custom": "Custom text",
            "section_text_about": "Synthetic about", "section_text_services": "",
            "section_text_achievements": "", "section_text_contact": "Synthetic contact",
            "presentation_present": "1", "appearance_preset": "forest",
            "use_custom_search_title": "on", "search_title": "Synthetic title",
            "address_present": "1", "desired_address": "SYNTHETIC-NAME",
            "contact_actions_present": "1", "contact_action_phone": "",
            "contact_action_email": "visitor@example.com",
            "contact_action_website": "example.com", "contact_action_social": "",
        }
        first = self.client.post(self.url, data)
        self.assertEqual(first.status_code, 200)
        retry = self.client.post(self.url, data)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json()["revision"], first.json()["revision"])
        draft.refresh_from_db()
        self.assertEqual(str(draft.revision), first.json()["revision"])
        self.assertEqual(draft.template_slug, "business-classic")
        self.assertEqual(draft.section_order, ["contact", "about"])
        self.assertEqual(draft.section_texts["contact"], "Synthetic contact")
        self.assertEqual(draft.desired_address, "synthetic-name")
        self.assertEqual(draft.contact_actions["website"], "https://example.com")

    def test_existing_draft_forms_have_distinct_save_operation_ids(self):
        draft = create_draft(owner=self.owner, content=self.content)
        first = self.client.get(self.url)
        second = self.client.get(self.url)
        first_id = UUID(str(first.context["form"].initial["save_operation_id"]))
        second_id = UUID(str(second.context["form"].initial["save_operation_id"]))
        self.assertNotEqual(first_id, second_id)
        self.assertContains(first, 'name="save_operation_id"')
        self.assertEqual(first.context["form"].initial["draft_reference"], draft.pk)
        self.assertContains(first, 'name="draft_reference"')

    def test_retry_enabled_save_rejects_a_replaced_draft_reference(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": 0,
                "save_operation_id": str(uuid4()), "draft_reference": str(uuid4()),
                **{**self.content, "title": "Synthetic stale draft edit"},
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["status"], "conflict")
        draft.refresh_from_db()
        self.assertEqual((draft.content, draft.revision), (self.content, 0))

    def test_retry_enabled_save_requires_a_draft_reference(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": 0,
                "save_operation_id": str(uuid4()),
                **{**self.content, "title": "Synthetic missing reference"},
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("draft_reference", response.json()["errors"])
        draft.refresh_from_db()
        self.assertEqual((draft.content, draft.revision), (self.content, 0))

    def test_retry_enabled_save_cannot_target_another_owners_draft(self):
        draft = create_draft(owner=self.owner, content=self.content)
        other = Account.objects.create()
        other_draft = create_draft(owner=other, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": 0,
                "save_operation_id": str(uuid4()), "draft_reference": str(other_draft.pk),
                **{**self.content, "title": "Synthetic cross-owner edit"},
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["status"], "conflict")
        draft.refresh_from_db()
        other_draft.refresh_from_db()
        self.assertEqual((draft.content, draft.revision), (self.content, 0))
        self.assertEqual((other_draft.content, other_draft.revision), (self.content, 0))

    def test_manual_save_keeps_input_when_draft_reference_is_stale(self):
        draft = create_draft(owner=self.owner, content=self.content)
        stale_id = uuid4()
        response = self.client.post(
            self.url,
            {
                "action": "save", "revision": 0,
                "save_operation_id": str(uuid4()), "draft_reference": str(stale_id),
                **{**self.content, "title": "Synthetic retained edit"},
            },
        )
        self.assertContains(response, "Synthetic retained edit", status_code=409)
        self.assertContains(response, str(stale_id), status_code=409)
        self.assertContains(response, "This save was not applied", status_code=409)
        draft.refresh_from_db()
        self.assertEqual((draft.content, draft.revision), (self.content, 0))

    def test_manual_retry_after_an_unconfirmed_commit_does_not_save_twice(self):
        draft = create_draft(owner=self.owner, content=self.content)
        operation_id = uuid4()
        data = {
            "action": "save", "revision": 0, "save_operation_id": str(operation_id),
            "draft_reference": str(draft.pk),
            **{**self.content, "title": "Synthetic manual retry"},
        }

        def save_then_fail(**kwargs):
            save_edited_draft(**kwargs)
            raise DatabaseError("synthetic private database detail")

        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_views.save_edited_draft", side_effect=save_then_fail):
                response = self.client.post(self.url, data)
        self.assertContains(response, "Draft save could not be confirmed", status_code=503)
        self.assertContains(response, str(operation_id), status_code=503)
        self.assertContains(
            response, f'name="draft_reference" value="{draft.pk}"', status_code=503
        )
        retry = self.client.post(self.url, data)
        self.assertRedirects(retry, self.url, fetch_redirect_response=False)
        draft.refresh_from_db()
        self.assertEqual((draft.content["title"], draft.revision), ("Synthetic manual retry", 1))

    def test_manual_retry_with_changed_input_reports_conflict(self):
        draft = create_draft(owner=self.owner, content=self.content)
        operation_id = uuid4()
        data = {
            "action": "save", "revision": 0, "save_operation_id": str(operation_id),
            "draft_reference": str(draft.pk),
            **{**self.content, "title": "Synthetic first save"},
        }
        self.assertRedirects(self.client.post(self.url, data), self.url, fetch_redirect_response=False)
        retry = self.client.post(self.url, {**data, "title": "Synthetic changed retry"})
        self.assertContains(retry, "Synthetic changed retry", status_code=409)
        self.assertContains(retry, "This save was not applied", status_code=409)
        draft.refresh_from_db()
        self.assertEqual((draft.content["title"], draft.revision), ("Synthetic first save", 1))

    def test_invalid_save_operation_id_does_not_write(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": 0,
                "save_operation_id": "not-a-uuid", "draft_reference": str(draft.pk),
                **{**self.content, "title": "Synthetic invalid reference"},
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("save_operation_id", response.json()["errors"])
        draft.refresh_from_db()
        self.assertEqual((draft.content, draft.revision), (self.content, 0))

    def test_out_of_range_autosave_revision_is_rejected(self):
        draft = create_draft(owner=self.owner, content=self.content)
        response = self.client.post(
            self.url,
            {
                "action": "save", "autosave": "1", "revision": str(1 << 63),
                "save_operation_id": str(uuid4()), "draft_reference": str(draft.pk),
                **{**self.content, "title": "Synthetic invalid revision"},
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("revision", response.json()["errors"])
        draft.refresh_from_db()
        self.assertEqual((draft.content, draft.revision), (self.content, 0))

    def test_manual_save_reports_an_unconfirmed_commit_without_losing_input(self):
        draft = create_draft(owner=self.owner, content=self.content)
        data = {
            "action": "save", "revision": 0,
            **{**self.content, "title": "Synthetic committed title"},
        }

        def save_then_fail(**kwargs):
            save_edited_draft(**kwargs)
            raise DatabaseError("synthetic private database detail")

        with self.assertLogs("core.draft_views", level="ERROR") as logs:
            with patch("core.draft_views.save_edited_draft", side_effect=save_then_fail):
                response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.context.get("save_outcome_uncertain"))
        self.assertTrue(b"Draft save could not be confirmed" in response.content)
        self.assertContains(response, 'data-save-uncertain="true"', status_code=503)
        self.assertContains(
            response,
            '<p id="draft-save-state" role="status" aria-live="polite">'
            'Save status is uncertain. Keep a copy of your text and check the saved draft before retrying.'
            '</p>',
            html=True, status_code=503,
        )
        self.assertContains(response, "Synthetic committed title", status_code=503)
        self.assertNotContains(response, "synthetic private database detail", status_code=503)
        self.assertNotIn("synthetic private database detail", " ".join(logs.output))
        draft.refresh_from_db()
        self.assertEqual((draft.content["title"], draft.revision), ("Synthetic committed title", 1))

    def test_unconfirmed_creation_links_to_the_saved_draft(self):
        def create_then_fail(**kwargs):
            open_or_create_edited_draft(**kwargs)
            raise DatabaseError("synthetic private database detail")

        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_views.open_or_create_edited_draft", side_effect=create_then_fail):
                response = self.client.post(self.url, {"action": "create", **self.content})
        self.assertContains(response, "Draft save could not be confirmed", status_code=503)
        self.assertContains(response, "Check your saved draft in a new tab", status_code=503)
        self.assertContains(response, self.content["title"], status_code=503)
        self.assertEqual(Draft.objects.get(owner=self.owner).content, self.content)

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
        self.assertContains(
            response,
            '<p id="draft-save-state" role="status" aria-live="polite">'
            'Unsaved changes. Review the errors and save again.</p>',
            html=True,
        )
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
        self.assertContains(response, "could not be confirmed", status_code=503)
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
