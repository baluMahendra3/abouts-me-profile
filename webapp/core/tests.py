import os
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase
from django.urls import reverse

from config.settings import BASE_DIR, database_settings


class FoundationTests(SimpleTestCase):
    def test_index_explains_the_platform_is_not_available(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Profile creation is not available yet.")

    def test_unknown_path_is_not_found(self):
        self.assertEqual(self.client.get("/not-a-page").status_code, 404)

    def test_public_catalog_links_to_five_examples(self):
        response = self.client.get(reverse("template-catalog"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Profile creation and template selection are not available yet.")
        expected = (
            ("professional-classic", "Professional Classic"),
            ("professional-modern", "Professional Modern"),
            ("business-classic", "Business Classic"),
            ("business-modern", "Business Modern"),
            ("general-simple", "General Simple"),
        )
        self.assertEqual(len(response.context["templates"]), 5)
        categories = [item["category"] for item in response.context["templates"]]
        self.assertCountEqual(
            categories, ["Professional", "Professional", "Business", "Business", "General"]
        )
        for slug, name in expected:
            with self.subTest(slug=slug):
                self.assertContains(response, reverse("template-preview", args=[slug]))
                self.assertContains(response, name)
                preview = self.client.get(reverse("template-preview", args=[slug]))
                self.assertEqual(preview.status_code, 200)
                self.assertContains(preview, name)
                self.assertContains(preview, "Example only")
                self.assertContains(preview, 'id="contact"')

    def test_home_links_to_catalog(self):
        response = self.client.get(reverse("index"))
        self.assertContains(response, reverse("template-catalog"))

    def test_shared_navigation_and_skip_link_are_available_on_public_pages(self):
        for url in (
            reverse("index"),
            reverse("template-catalog"),
            reverse("try-template", args=["general-simple"]),
            reverse("address-format"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(
                    response,
                    '<a class="skip-link" href="#main-content">Skip to main content</a>',
                    html=True,
                )
                self.assertContains(response, '<nav aria-label="Main navigation">')
                self.assertContains(response, '<main id="main-content" tabindex="-1">')
                self.assertContains(response, reverse("template-catalog"))
                self.assertContains(response, reverse("address-format"))

    def test_unrecognized_template_is_not_found(self):
        response = self.client.get(reverse("template-preview", args=["unknown"]))
        self.assertEqual(response.status_code, 404)

    def test_example_section_chooser_has_static_fallback(self):
        response = self.client.get(reverse("template-preview", args=["business-classic"]))
        self.assertContains(response, 'id="section-chooser"')
        self.assertContains(response, 'id="section-chooser" class="section-chooser" hidden')
        self.assertContains(response, '<section id="custom" hidden>')
        self.assertContains(response, '<li data-section-link="custom" hidden>')
        self.assertContains(response, '<section id="about">')
        self.assertContains(response, '<section id="contact">')


class DatabaseConfigurationTests(SimpleTestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_local_development_uses_sqlite(self):
        self.assertEqual(
            database_settings(),
            {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": BASE_DIR / "local.sqlite3",
            },
        )

    @patch.dict(
        os.environ,
        {
            "ABOUTS_DB_ENGINE": "postgresql",
            "ABOUTS_DB_NAME": "test_database",
            "ABOUTS_DB_USER": "test_user",
            "ABOUTS_DB_PASSWORD": "test_password",
            "ABOUTS_DB_HOST": "localhost",
        },
        clear=True,
    )
    def test_postgresql_requires_explicit_connection_settings(self):
        config = database_settings()
        self.assertEqual(config["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(config["NAME"], "test_database")
        self.assertEqual(config["PORT"], "5432")

    @patch.dict(os.environ, {"ABOUTS_DB_ENGINE": "postgresql"}, clear=True)
    def test_missing_postgresql_settings_fail_explicitly(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "ABOUTS_DB_NAME"):
            database_settings()

    @patch.dict(os.environ, {"ABOUTS_DB_ENGINE": "unsupported"}, clear=True)
    def test_unknown_database_engine_fails_explicitly(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "ABOUTS_DB_ENGINE"):
            database_settings()
