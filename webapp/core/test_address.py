import re

from django.test import Client, SimpleTestCase, override_settings
from django.urls import get_resolver, reverse

from core.address import ProfileAddressForm


class ProfileAddressFormTests(SimpleTestCase):
    def test_normalizes_and_accepts_valid_boundaries(self):
        for value, expected in (
            ("AbC12", "abc12"),
            ("ab--c", "ab--c"),
            ("A" * 100, "a" * 100),
        ):
            with self.subTest(value=value):
                form = ProfileAddressForm({"name": value})
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["name"], expected)

    def test_rejects_bad_length_format_and_reserved_names(self):
        for value in (
            "",
            "abcd",
            "a" * 101,
            "-abcd",
            "abcd-",
            "ab_cd",
            "ab cd",
            " abcd",
            "abcd ",
            "ab.cd",
            "abéde",
            "ADMIN",
            "support",
            "billing",
            "templates",
            "address",
            "ACCOUNT",
        ):
            with self.subTest(value=value):
                form = ProfileAddressForm({"name": value})
                self.assertFalse(form.is_valid())
                self.assertIn("name", form.errors)

    def test_non_ascii_cannot_become_valid_after_lowercasing(self):
        for value in ("\u212aabcd", "abcd\u212a"):
            with self.subTest(value=value):
                form = ProfileAddressForm({"name": value})
                self.assertFalse(form.is_valid())
                self.assertIn("name", form.errors)
                self.assertIn("A-Z", form.errors["name"][0])

    def test_literal_top_level_routes_cannot_be_chosen_as_profile_addresses(self):
        routes = set()
        for pattern in get_resolver().url_patterns:
            prefix = str(pattern.pattern).split("/", 1)[0].lower()
            if re.fullmatch(r"[a-z0-9][a-z0-9-]{3,98}[a-z0-9]", prefix):
                routes.add(prefix)
        self.assertIn("account", routes)
        for route in routes:
            with self.subTest(route=route):
                form = ProfileAddressForm({"name": route})
                self.assertFalse(form.is_valid(), f"Top-level route {route!r} was not reserved")


@override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=False)
class ProfileAddressPageTests(SimpleTestCase):
    def test_format_check_is_public_and_does_not_claim_availability(self):
        url = reverse("address-format")
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "does not check availability or reserve an address")
        self.assertNotContains(page, " autofocus")
        self.assertIn("no-store", page.headers["Cache-Control"])

        result = self.client.post(url, {"name": "My-Profile"})
        self.assertContains(result, "my-profile")
        self.assertContains(result, "Availability has not been checked.")
        self.assertIn("no-store", result.headers["Cache-Control"])

    def test_invalid_input_is_preserved_and_explained(self):
        response = self.client.post(reverse("address-format"), {"name": "bad_name"})
        self.assertContains(response, 'value="bad_name"')
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(response, "Use only letters, numbers and hyphens")
        self.assertNotContains(response, "Availability has not been checked.")

    def test_non_ascii_input_is_preserved_and_not_reported_valid(self):
        response = self.client.post(reverse("address-format"), {"name": "\u212aabcd"})
        self.assertContains(response, 'value="\u212aabcd"')
        self.assertContains(response, "Letters must be A-Z.")
        self.assertContains(response, 'aria-describedby="address-hint address-error"')
        self.assertContains(response, 'aria-invalid="true" autofocus')
        self.assertIsNone(response.context["checked_name"])

    def test_csrf_is_required_for_post(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse("address-format"), {"name": "valid-name"})
        self.assertEqual(response.status_code, 403)

    def test_home_links_to_checker(self):
        self.assertContains(self.client.get(reverse("index")), reverse("address-format"))
