import os
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from config.settings import BASE_DIR, database_settings, maintenance_mode_enabled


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

    def test_classic_examples_have_distinct_styles(self):
        business = self.client.get(reverse("template-preview", args=["business-classic"]))
        professional = self.client.get(reverse("template-preview", args=["professional-classic"]))
        self.assertContains(business, '<article class="example business-classic"')
        self.assertContains(professional, '<article class="example professional-classic"')
        self.assertContains(business, "Example only: this is not a published profile.")

    def test_professional_modern_has_its_own_example_style(self):
        professional = self.client.get(reverse("template-preview", args=["professional-modern"]))
        business = self.client.get(reverse("template-preview", args=["business-modern"]))
        self.assertContains(professional, '<article class="example professional-modern"')
        self.assertContains(business, '<article class="example business-modern"')

    def test_general_simple_has_its_own_example_style(self):
        response = self.client.get(reverse("template-preview", args=["general-simple"]))
        self.assertContains(response, '<article class="example general-simple"')
        self.assertContains(response, "Example only: this is not a published profile.")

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


class ServiceUnavailableTests(SimpleTestCase):
    @override_settings(ABOUTS_MAINTENANCE_MODE=True)
    def test_outage_message_returns_503_without_database_or_cache(self):
        for method, path in (("get", "/"), ("get", "/unknown"), ("post", "/address/")):
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, {"name": "synthetic"})
                self.assertEqual(response.status_code, 503)
                self.assertContains(response, "Service temporarily unavailable", status_code=503)
                self.assertContains(response, "Please try again later.", status_code=503)
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        response = self.client.head("/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.content, b"")

    @override_settings(ABOUTS_MAINTENANCE_MODE=False)
    def test_disabled_mode_preserves_normal_responses(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/unknown").status_code, 404)

    @override_settings(ABOUTS_MAINTENANCE_MODE=True, ALLOWED_HOSTS=["allowed.example"])
    def test_outage_mode_does_not_skip_host_validation(self):
        self.assertEqual(self.client.get("/", HTTP_HOST="invalid.example").status_code, 400)

    def test_configuration_is_explicit_and_disabled_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(maintenance_mode_enabled())
        with patch.dict(os.environ, {"ABOUTS_MAINTENANCE_MODE": "1"}, clear=True):
            self.assertTrue(maintenance_mode_enabled())
        with patch.dict(os.environ, {"ABOUTS_MAINTENANCE_MODE": "true"}, clear=True):
            with self.assertRaisesMessage(ImproperlyConfigured, "ABOUTS_MAINTENANCE_MODE"):
                maintenance_mode_enabled()
