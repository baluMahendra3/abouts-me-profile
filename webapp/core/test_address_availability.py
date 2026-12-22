import os
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from config.settings import address_availability_enabled
from core.models import Account, Profile, ProfileAddress


class AddressAvailabilityConfigurationTests(TestCase):
    def test_flag_is_strict_and_defaults_off(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(address_availability_enabled())
        for value, expected in (("0", False), ("1", True)):
            with self.subTest(value=value), patch.dict(
                os.environ, {"ABOUTS_ADDRESS_AVAILABILITY_ENABLED": value}
            ):
                self.assertIs(address_availability_enabled(), expected)
        with patch.dict(os.environ, {"ABOUTS_ADDRESS_AVAILABILITY_ENABLED": "invalid"}):
            with self.assertRaises(ImproperlyConfigured):
                address_availability_enabled()


@override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=True)
class AddressAvailabilityViewTests(TestCase):
    def setUp(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        ProfileAddress.objects.create(profile=profile, name="taken-name")
        self.form_url = reverse("address-format")
        self.check_url = reverse("address-availability")

    def test_manual_check_is_point_in_time_and_does_not_reserve(self):
        free = self.client.post(self.form_url, {"name": "Free-Name"})
        self.assertContains(free, "free-name")
        self.assertContains(free, "not currently reserved in this development database")
        self.assertContains(free, "not a reservation or guarantee")
        self.assertContains(free, 'id="address-manual-result"')
        self.assertFalse(ProfileAddress.objects.filter(name="free-name").exists())
        taken = self.client.post(self.form_url, {"name": "TAKEN-NAME"})
        self.assertContains(taken, "currently reserved in this development database")
        self.assertEqual(ProfileAddress.objects.count(), 1)

    def test_live_check_normalizes_and_rejects_invalid_input(self):
        manual_invalid = self.client.post(self.form_url, {"name": "bad_name"})
        self.assertContains(manual_invalid, 'aria-invalid="true"')
        self.assertContains(manual_invalid, "address-hint address-error address-live-status")
        free = self.client.post(self.check_url, {"name": "Free-Name"})
        self.assertEqual(free.json(), {"status": "not_reserved", "name": "free-name"})
        self.assertIn("no-store", free.headers["Cache-Control"])
        taken = self.client.post(self.check_url, {"name": "TAKEN-NAME"})
        self.assertEqual(taken.json(), {"status": "reserved", "name": "taken-name"})
        with patch("core.address_views.address_is_available") as availability:
            for name in ("bad_name", "admin", "account", "abcd", "\u212aabcd"):
                with self.subTest(name=name):
                    invalid = self.client.post(self.check_url, {"name": name})
                    self.assertEqual(invalid.status_code, 400)
                    self.assertEqual(invalid.json()["status"], "invalid")
            availability.assert_not_called()
        self.assertEqual(ProfileAddress.objects.count(), 1)

    def test_database_failure_never_claims_an_address_is_available(self):
        with self.assertLogs("core.address_views", level="ERROR") as logs:
            with patch("core.address_views.address_is_available", side_effect=DatabaseError("synthetic secret")):
                manual = self.client.post(self.form_url, {"name": "free-name"})
                live = self.client.post(self.check_url, {"name": "free-name"})
        self.assertContains(manual, "Availability could not be checked", status_code=503)
        self.assertContains(manual, 'value="free-name"', status_code=503)
        self.assertTrue(manual.context["availability_error"])
        self.assertIsNone(manual.context["available"])
        self.assertEqual(live.status_code, 503)
        self.assertEqual(live.json()["status"], "error")
        self.assertNotContains(live, "synthetic secret", status_code=503)
        self.assertNotIn("synthetic secret", " ".join(logs.output))

    def test_existing_route_conflict_is_not_changed_by_validation(self):
        profile = Profile.objects.create(owner=Account.objects.create())
        reservation = ProfileAddress.objects.create(profile=profile, name="account")
        response = self.client.post(self.check_url, {"name": "ACCOUNT"})
        self.assertEqual(response.status_code, 400)
        reservation.refresh_from_db()
        self.assertEqual(reservation.name, "account")
        self.assertEqual(ProfileAddress.objects.count(), 2)

    def test_live_check_requires_post_and_csrf(self):
        self.assertEqual(self.client.get(self.check_url).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(self.check_url, {"name": "free-name"}).status_code, 403)

    @override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=False)
    def test_disabled_mode_keeps_existing_format_only_behavior(self):
        with patch("core.address_views.address_is_available") as availability:
            result = self.client.post(self.form_url, {"name": "Free-Name"})
        self.assertContains(result, "Availability has not been checked.")
        availability.assert_not_called()
        self.assertEqual(self.client.post(self.check_url, {"name": "free-name"}).status_code, 404)
