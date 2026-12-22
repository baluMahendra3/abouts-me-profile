from urllib.parse import quote

from django.test import Client, SimpleTestCase
from django.urls import reverse


class TryTemplateTests(SimpleTestCase):
    def test_examples_link_to_unsaved_preview(self):
        for slug in (
            "professional-classic",
            "professional-modern",
            "business-classic",
            "business-modern",
            "general-simple",
        ):
            with self.subTest(slug=slug):
                example = self.client.get(reverse("template-preview", args=[slug]))
                self.assertContains(example, reverse("try-template", args=[slug]))
                response = self.client.get(reverse("try-template", args=[slug]))
                self.assertContains(response, "Nothing is saved or published.")
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
                self.assertContains(
                    response, '<meta name="robots" content="noindex, nofollow">', html=True
                )

    def test_editor_defaults_to_the_existing_custom_section(self):
        response = self.client.get(reverse("try-template", args=["general-simple"]))
        self.assertEqual(response.context["preview"]["sections"], ["custom"])
        self.assertContains(response, '<article class="example general-simple"')
        self.assertContains(response, 'id="try-section-custom"')
        self.assertContains(response, 'id="preview-custom-text"')
        self.assertContains(response, 'role="group" aria-label="Preview mode"')

    def test_business_classic_style_tracks_temporary_template_switching(self):
        url = reverse("try-template", args=["business-classic"])
        response = self.client.get(url)
        self.assertContains(response, '<article class="example business-classic"')
        switched = self.client.post(
            url,
            {"action": "switch", "target_template": "business-modern", "title": "Synthetic"},
        )
        self.assertContains(switched, '<article class="example business-modern"')
        self.assertContains(switched, "Synthetic")

    def test_business_modern_style_tracks_temporary_template_switching(self):
        url = reverse("try-template", args=["business-modern"])
        response = self.client.get(url)
        self.assertContains(response, '<article class="example business-modern"')
        switched = self.client.post(
            url,
            {"action": "switch", "target_template": "business-classic", "title": "Synthetic"},
        )
        self.assertContains(switched, '<article class="example business-classic"')
        self.assertContains(switched, "Synthetic")

    def test_professional_classic_style_tracks_temporary_template_switching(self):
        url = reverse("try-template", args=["professional-classic"])
        response = self.client.get(url)
        self.assertContains(response, '<article class="example professional-classic"')
        switched = self.client.post(
            url,
            {"action": "switch", "target_template": "professional-modern", "title": "Synthetic"},
        )
        self.assertContains(switched, '<article class="example professional-modern"')
        self.assertContains(switched, "Synthetic")

    def test_professional_modern_style_tracks_temporary_template_switching(self):
        url = reverse("try-template", args=["professional-modern"])
        response = self.client.get(url)
        self.assertContains(response, '<article class="example professional-modern"')
        switched = self.client.post(
            url,
            {"action": "switch", "target_template": "professional-classic", "title": "Synthetic"},
        )
        self.assertContains(switched, '<article class="example professional-classic"')
        self.assertContains(switched, "Synthetic")

    def test_editor_accepts_section_selection_from_example(self):
        response = self.client.get(
            reverse("try-template", args=["general-simple"]),
            {"sections_present": "1", "sections": ["about", "contact"]},
        )
        self.assertEqual(response.context["preview"]["sections"], ["about", "contact"])
        self.assertContains(response, 'id="try-section-custom" hidden')
        empty = self.client.get(
            reverse("try-template", args=["general-simple"]), {"sections_present": "1"}
        )
        self.assertEqual(empty.context["preview"]["sections"], [])

    def test_editor_rejects_invalid_section_selection_from_example(self):
        response = self.client.get(
            reverse("try-template", args=["general-simple"]),
            {"sections_present": "1", "sections": ["unknown"]},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_editor_preserves_selected_sections_and_hidden_text_when_switching(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {
                "action": "switch",
                "target_template": "business-modern",
                "title": "Synthetic business",
                "custom_text": "Preserve hidden text",
                "sections_present": "1",
                "sections": ["about", "contact"],
            },
        )
        self.assertEqual(response.context["preview"]["sections"], ["about", "contact"])
        self.assertContains(response, "Preserve hidden text")
        self.assertContains(response, 'id="try-section-custom" hidden')
        self.assertContains(response, "Try Business Modern")

    def test_editor_preserves_section_order_when_switching(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {
                "action": "switch",
                "target_template": "business-modern",
                "title": "Synthetic business",
                "sections_present": "1",
                "sections": ["contact", "about", "custom"],
            },
        )
        self.assertEqual(response.context["preview"]["sections"], ["contact", "about", "custom"])
        self.assertEqual(
            [slug for slug, _ in response.context["section_choices"][:3]],
            ["contact", "about", "custom"],
        )
        body = response.content.decode()
        self.assertLess(body.index('id="try-section-contact"'), body.index('id="try-section-about"'))
        self.assertLess(body.index('id="try-section-about"'), body.index('id="try-section-custom"'))
        self.assertContains(response, 'aria-label="Move Contact up"')

    def test_editor_preserves_and_escapes_section_text_when_switching(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {
                "action": "switch",
                "target_template": "business-modern",
                "title": "Synthetic business",
                "sections_present": "1",
                "sections": ["about", "achievements"],
                "about_text": "About <script>example</script>",
                "services_text": "Hidden services text",
                "achievements_text": "One\nTwo",
            },
        )
        self.assertEqual(response.context["preview"]["about_text"], "About <script>example</script>")
        self.assertContains(response, "About &lt;script&gt;example&lt;/script&gt;")
        self.assertNotContains(response, "About <script>example</script>")
        self.assertContains(response, "Hidden services text")
        self.assertContains(response, 'id="try-section-services" hidden')
        self.assertContains(response, "One<br>Two", html=True)
        self.assertContains(response, "Try Business Modern")

    def test_editor_reports_oversized_section_text_without_discarding_it(self):
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {"title": "Synthetic", "about_text": "a" * 2001, "services_text": "Keep this"},
        )
        self.assertIn("about_text", response.context["form"].errors)
        self.assertContains(response, 'href="#id_about_text"')
        self.assertContains(response, 'role="group" aria-labelledby="preview-errors-title"')
        self.assertContains(response, "Keep this")
        self.assertNotContains(response, 'aria-label="Temporary preview"')

    def test_temporary_contact_text_is_escaped_in_the_example(self):
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {
                "title": "Synthetic", "sections_present": "1", "sections": ["contact"],
                "contact_text": "Reach <example>",
            },
        )
        self.assertContains(response, "Reach &lt;example&gt;")
        self.assertNotContains(response, "Reach <example>")
        self.assertContains(response, 'id="preview-contact-text"')

    def test_temporary_contact_actions_appear_only_when_contact_is_selected(self):
        url = reverse("try-template", args=["general-simple"])
        data = {
            "title": "Synthetic", "sections_present": "1", "sections": ["contact"],
            "contact_action_phone": "+91 123-456",
            "contact_action_email": "synthetic@example.com",
            "contact_action_website": "example.com",
            "contact_action_social": "https://example.net/profile",
        }
        response = self.client.post(url, data)
        for href in (
            "tel:+91123456", "mailto:synthetic@example.com",
            "https://example.com", "https://example.net/profile",
        ):
            self.assertContains(response, f'href="{href}"')
        hidden = self.client.post(url, {**data, "sections": ["about"]})
        self.assertNotContains(hidden, 'href="mailto:synthetic@example.com"')
        self.assertNotContains(hidden, 'href="https://example.net/profile"')

    def test_temporary_example_rejects_unsafe_contact_url(self):
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {
                "title": "Synthetic", "contact_action_website": "javascript:alert(1)",
                "contact_action_email": "synthetic@example.com",
            },
        )
        self.assertIn("contact_action_website", response.context["form"].errors)
        self.assertContains(response, "synthetic@example.com")
        self.assertNotContains(response, 'href="javascript:')

    def test_temporary_example_supports_international_contact_email(self):
        address = "\u03b4\u03bf\u03ba\u03b9\u03bc\u03ae@b\u00fccher.example"
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {
                "title": "Synthetic", "sections_present": "1", "sections": ["contact"],
                "contact_action_email": address,
            },
        )
        self.assertContains(response, f'href="mailto:{quote(address, safe="@")}"')

    def test_editor_preserves_custom_section_names_when_switching(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {
                "action": "switch",
                "target_template": "business-modern",
                "title": "Synthetic business",
                "sections_present": "1",
                "sections": ["about", "custom"],
                "section_titles_present": "1",
                "section_title_about": "Our <story>",
                "section_title_services": "Services",
                "section_title_achievements": "Achievements",
                "section_title_gallery": "Gallery",
                "section_title_contact": "Reach us",
                "section_title_custom": "More",
            },
        )
        self.assertEqual(
            response.context["preview_section_choices"][:2],
            (("about", "Our <story>"), ("custom", "More")),
        )
        self.assertContains(response, "Our &lt;story&gt;")
        self.assertContains(response, 'value="Reach us"')
        self.assertNotContains(response, "Our <story>")
        self.assertContains(response, "Try Business Modern")

    def test_editor_rejects_blank_or_oversized_section_names(self):
        for value in ("   ", "x" * 101):
            with self.subTest(value=value):
                response = self.client.post(
                    reverse("try-template", args=["general-simple"]),
                    {"title": "Synthetic", "section_title_about": value},
                )
                self.assertIn("section_title_about", response.context["form"].errors)
                self.assertContains(response, 'href="#id_section_title_about"')
                self.assertContains(response, "Synthetic")
                self.assertNotContains(response, 'aria-label="Temporary preview"')

    def test_editor_rejects_missing_names_when_name_fields_are_present(self):
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {
                "title": "Synthetic",
                "section_titles_present": "1",
                "section_title_about": "Our story",
            },
        )
        self.assertIn("section_title_contact", response.context["form"].errors)
        self.assertContains(response, 'value="Our story"')
        self.assertNotContains(response, 'aria-label="Temporary preview"')

    def test_editor_allows_zero_sections_without_losing_custom_text(self):
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {"title": "Synthetic", "custom_text": "Keep this", "sections_present": "1"},
        )
        self.assertEqual(response.context["preview"]["sections"], [])
        self.assertContains(response, "Keep this")
        self.assertContains(response, 'id="try-section-custom" hidden')

    def test_editor_rejects_too_many_duplicate_or_unknown_sections(self):
        for sections in (
            ["about", "services", "achievements", "gallery", "contact", "custom"],
            ["about", "about"],
            ["unknown"],
        ):
            with self.subTest(sections=sections):
                response = self.client.post(
                    reverse("try-template", args=["general-simple"]),
                    {
                        "title": "Synthetic", "custom_text": "Keep this",
                        "sections_present": "1", "sections": sections,
                    },
                )
                self.assertIn("sections", response.context["form"].errors)
                self.assertContains(response, 'href="#id_sections_group"')
                self.assertContains(response, "Keep this")
                self.assertNotContains(response, 'aria-label="Temporary preview"')

    def test_editor_does_not_ignore_explicit_invalid_sections_without_marker(self):
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {"title": "Synthetic", "sections": ["unknown"]},
        )
        self.assertIn("sections", response.context["form"].errors)
        self.assertNotContains(response, 'aria-label="Temporary preview"')

    def test_post_displays_valid_escaped_content_without_persistence(self):
        url = reverse("try-template", args=["professional-modern"])
        response = self.client.post(
            url,
            {
                "profile_type": "unknown",
                "title": "<script>alert(1)</script>",
                "role_or_category": "Example role",
                "description": "First line\nSecond line",
                "custom_text": "Sample text",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "Example role")
        self.assertContains(response, '<label for="id_title">Name:</label>', html=True)
        self.assertContains(response, 'aria-describedby="id_title_helptext"')
        self.assertContains(response, "First line<br>Second line", html=True)
        self.assertContains(response, "Sample text")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertNotContains(self.client.get(url), "Sample text")

    def test_temporary_avatar_uses_an_escaped_title_initial(self):
        url = reverse("try-template", args=["general-simple"])
        for title, initial in (("  \u00e9lodie", "\u00c9"), ("<example>", "&lt;"), ("", "Y")):
            with self.subTest(title=title):
                response = self.client.post(url, {"title": title})
                self.assertContains(
                    response,
                    f'<div id="preview-avatar" class="profile-avatar" aria-hidden="true">{initial}</div>',
                )

    def test_preview_width_controls_preserve_choice_when_switching(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {
                "action": "switch",
                "target_template": "business-modern",
                "title": "Synthetic business",
                "preview_width": "desktop",
            },
        )
        self.assertContains(response, 'id="preview-width-controls"')
        self.assertContains(response, 'name="preview-width-choice" value="desktop" checked')
        self.assertContains(response, 'name="preview_width" value="desktop"')
        self.assertContains(response, "Synthetic business")
        self.assertContains(response, "Try Business Modern")

    def test_appearance_preset_survives_template_switch_and_preserves_text(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {
                "action": "switch",
                "target_template": "business-modern",
                "title": "Synthetic business",
                "appearance_preset": "forest",
            },
        )
        self.assertContains(response, 'data-preset="forest"')
        self.assertContains(response, '<option value="forest" selected>Forest</option>', html=True)
        self.assertContains(response, "Synthetic business")
        self.assertContains(response, "Try Business Modern")

    def test_invalid_appearance_is_rejected_without_losing_text(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {"title": "Synthetic business", "appearance_preset": "unknown"},
        )
        self.assertContains(response, "Select a valid choice")
        self.assertContains(response, "Synthetic business")
        self.assertNotContains(response, 'aria-label="Temporary preview"')

    def test_appearance_selection_survives_other_validation_errors(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {"title": "x" * 101, "appearance_preset": "warm"},
        )
        self.assertContains(response, "Ensure this value has at most 100 characters")
        self.assertContains(response, '<option value="warm" selected>Warm</option>', html=True)

    def test_search_preview_uses_limited_profile_text_by_default(self):
        title = "\u00e9" * 59 + " " + "x" * 40
        description = "d" * 199 + " " + "z" * 300
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {"title": title, "description": description},
        )
        self.assertEqual(response.context["search_preview"], (title[:60], description[:200]))
        self.assertContains(response, 'id="search-preview-title"')
        self.assertContains(response, "Search engines control their own results.")

    def test_custom_search_preview_survives_switch_and_escapes_text(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {
                "action": "switch",
                "target_template": "business-modern",
                "title": "Synthetic business",
                "use_custom_search_title": "on",
                "search_title": "<script>example</script>",
                "use_custom_search_description": "on",
                "search_description": "",
            },
        )
        self.assertEqual(response.context["search_preview"], ("<script>example</script>", ""))
        self.assertContains(response, "&lt;script&gt;example&lt;/script&gt;")
        self.assertNotContains(response, "<script>example</script>")
        self.assertContains(response, "Try Business Modern")

    def test_search_preview_rejects_overlong_custom_values_without_losing_text(self):
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {
                "title": "Synthetic title",
                "use_custom_search_title": "on",
                "search_title": "x" * 61,
                "use_custom_search_description": "on",
                "search_description": "y" * 201,
            },
        )
        self.assertContains(response, "Ensure this value has at most 60 characters")
        self.assertContains(response, "Ensure this value has at most 200 characters")
        self.assertContains(response, "Synthetic title")
        self.assertNotContains(response, 'aria-label="Temporary preview"')

    def test_social_preview_uses_profile_text_and_explains_missing_image(self):
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {
                "title": "<script>profile</script>",
                "description": "Synthetic description",
                "use_custom_search_title": "on",
                "search_title": "Different search title",
            },
        )
        self.assertContains(
            response,
            '<strong id="social-preview-title" class="preview-text">&lt;script&gt;profile&lt;/script&gt;</strong>',
        )
        self.assertContains(response, "&lt;script&gt;profile&lt;/script&gt;")
        self.assertContains(response, "Synthetic description")
        self.assertContains(response, "No image is available in this example.")
        self.assertNotContains(response, "<script>profile</script>")

    def test_invalid_preview_width_is_rejected_without_losing_text(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {"title": "Synthetic business", "preview_width": "invalid"},
        )
        self.assertContains(response, "Choose a valid preview width.")
        self.assertContains(response, "Synthetic business")
        self.assertNotContains(response, 'aria-label="Temporary preview"')

    def test_preview_width_survives_validation_errors(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {"title": "x" * 101, "preview_width": "mobile"},
        )
        self.assertContains(response, "Ensure this value has at most 100 characters")
        self.assertContains(response, 'name="preview_width" value="mobile"')

    def test_invalid_length_preserves_input_and_reports_error(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {"title": "x" * 101, "description": "Unchanged description"},
        )
        self.assertContains(response, "Ensure this value has at most 100 characters")
        self.assertContains(response, "Unchanged description")
        self.assertContains(response, "Your entries remain in the form.")
        self.assertNotContains(response, 'aria-label="Temporary preview"')
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertContains(response, '<label for="id_title">Business name:</label>', html=True)

    def test_validation_summary_links_to_invalid_fields(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {"title": "x" * 101, "description": "y" * 501},
        )
        self.assertContains(response, 'id="preview-errors"')
        self.assertContains(response, 'href="#id_title"')
        self.assertContains(response, 'href="#id_description"')
        self.assertContains(response, 'aria-describedby="id_title_helptext id_title_error"')
        self.assertContains(
            response, 'aria-describedby="id_description_helptext id_description_error"'
        )
        self.assertNotContains(
            self.client.get(reverse("try-template", args=["business-classic"])),
            'id="preview-errors"',
        )

    def test_general_example_ignores_injected_role(self):
        response = self.client.post(
            reverse("try-template", args=["general-simple"]),
            {"title": "Sample", "role_or_category": "Unexpected role"},
        )
        self.assertContains(response, "Sample")
        self.assertNotContains(response, "Unexpected role")

    def test_switch_preserves_content_and_updates_subsequent_form_target(self):
        response = self.client.post(
            reverse("try-template", args=["professional-classic"]),
            {
                "action": "switch",
                "target_template": "professional-modern",
                "title": "Synthetic name",
                "role_or_category": "Example role",
                "description": "First line\nSecond line",
                "custom_text": "Sample text",
            },
        )
        self.assertContains(response, "Try Professional Modern")
        self.assertContains(response, "Synthetic name")
        self.assertContains(response, "Example role")
        self.assertContains(response, "First line<br>Second line", html=True)
        self.assertContains(response, "Sample text")
        self.assertContains(response, f'action="{reverse("try-template", args=["professional-modern"])}"')

    def test_switch_rejects_other_categories_and_preserves_input(self):
        for target in ("business-modern", "unknown", ""):
            with self.subTest(target=target):
                response = self.client.post(
                    reverse("try-template", args=["professional-classic"]),
                    {
                        "action": "switch",
                        "target_template": target,
                        "title": "Unsaved name",
                        "description": "Unsaved text",
                    },
                )
                self.assertContains(response, "Choose an example in the same category.")
                self.assertContains(response, 'id="preview-errors"')
                self.assertContains(response, "Unsaved name")
                self.assertContains(response, "Unsaved text")
                self.assertContains(response, "Try Professional Classic")

    def test_switch_blocks_invalid_content_without_losing_it(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {
                "action": "switch",
                "target_template": "business-modern",
                "title": "x" * 101,
                "description": "Preserve this",
            },
        )
        self.assertContains(response, "Ensure this value has at most 100 characters")
        self.assertContains(response, "Preserve this")
        self.assertContains(response, "Try Business Classic")
        self.assertContains(
            response,
            '<option value="business-modern" selected>Business Modern</option>',
            html=True,
        )

    def test_invalid_switch_target_is_not_retained_as_a_choice(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {"action": "switch", "target_template": "professional-modern", "title": "x" * 101},
        )
        self.assertContains(
            response,
            '<option value="business-classic" selected>Business Classic</option>',
            html=True,
        )
        self.assertNotContains(response, 'value="professional-modern"')

    def test_unknown_template_and_missing_csrf_are_rejected(self):
        self.assertEqual(
            self.client.get(reverse("try-template", args=["unknown"])).status_code,
            404,
        )
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(
            client.post(reverse("try-template", args=["general-simple"]), {}).status_code,
            403,
        )
