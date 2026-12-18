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
        self.assertNotContains(self.client.get(url), "Sample text")

    def test_invalid_length_preserves_input_and_reports_error(self):
        response = self.client.post(
            reverse("try-template", args=["business-classic"]),
            {"title": "x" * 101, "description": "Unchanged description"},
        )
        self.assertContains(response, "Ensure this value has at most 100 characters")
        self.assertContains(response, "Unchanged description")
        self.assertContains(response, "Your entries remain in the form.")
        self.assertNotContains(response, 'aria-label="Temporary preview"')
        self.assertContains(response, '<label for="id_title">Business name:</label>', html=True)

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
