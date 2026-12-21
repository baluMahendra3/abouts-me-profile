import os
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.urls import reverse

from config.settings import health_endpoints_enabled
from core.address import ProfileAddressForm


class HealthConfigurationTests(TestCase):
    def test_flag_is_strict_and_defaults_off(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(health_endpoints_enabled())
        for value, expected in (("0", False), ("1", True)):
            with self.subTest(value=value), patch.dict(os.environ, {"ABOUTS_HEALTH_ENDPOINTS_ENABLED": value}):
                self.assertIs(health_endpoints_enabled(), expected)
        with patch.dict(os.environ, {"ABOUTS_HEALTH_ENDPOINTS_ENABLED": "invalid"}):
            with self.assertRaises(ImproperlyConfigured):
                health_endpoints_enabled()


@override_settings(ABOUTS_HEALTH_ENDPOINTS_ENABLED=True)
class HealthEndpointTests(TestCase):
    def test_health_prefix_cannot_be_a_profile_address(self):
        prefix = reverse("health-live").split("/")[1]
        self.assertFalse(ProfileAddressForm({"name": prefix}).is_valid())

    def test_liveness_is_independent_of_the_database_and_not_cached(self):
        with patch("core.health.connection.cursor", side_effect=AssertionError("database used")):
            response = self.client.get(reverse("health-live"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "live"})
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_database_check_reports_only_connectivity(self):
        response = self.client.get(reverse("health-database"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "available"})
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_database_failure_is_explicit_without_exposing_error_details(self):
        with self.assertLogs("core.health", level="ERROR") as logs:
            with patch("core.health.connection.cursor", side_effect=DatabaseError("synthetic secret")):
                response = self.client.get(reverse("health-database"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertNotContains(response, "synthetic secret", status_code=503)
        self.assertNotIn("synthetic secret", " ".join(logs.output))

    def test_unexpected_database_result_is_not_reported_as_healthy(self):
        with patch("core.health.connection.cursor") as factory:
            factory.return_value.__enter__.return_value.fetchone.return_value = (2,)
            with self.assertLogs("core.health", level="ERROR"):
                response = self.client.get(reverse("health-database"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})

    def test_only_safe_methods_are_allowed(self):
        for name in ("health-live", "health-database"):
            with self.subTest(name=name):
                self.assertEqual(self.client.head(reverse(name)).status_code, 200)
                self.assertEqual(self.client.post(reverse(name)).status_code, 405)

    @override_settings(ABOUTS_MAINTENANCE_MODE=True)
    def test_liveness_remains_available_during_maintenance(self):
        with patch("core.health.connection.cursor", side_effect=AssertionError("database used")):
            live = self.client.get(reverse("health-live"))
            database = self.client.get(reverse("health-database"))
        self.assertEqual(live.status_code, 200)
        self.assertEqual(live.json(), {"status": "live"})
        self.assertEqual(database.status_code, 503)

    @override_settings(ABOUTS_MAINTENANCE_MODE=True, ALLOWED_HOSTS=["allowed.example"])
    def test_maintenance_liveness_still_validates_host(self):
        response = self.client.get(reverse("health-live"), HTTP_HOST="invalid.example")
        self.assertEqual(response.status_code, 400)
        allowed = self.client.get(reverse("health-live"), HTTP_HOST="allowed.example")
        self.assertEqual(allowed.status_code, 200)

    @override_settings(ABOUTS_MAINTENANCE_MODE=True, ABOUTS_HEALTH_ENDPOINTS_ENABLED=False)
    def test_disabled_liveness_does_not_bypass_maintenance(self):
        response = self.client.get(reverse("health-live"))
        self.assertEqual(response.status_code, 503)

    @override_settings(ABOUTS_HEALTH_ENDPOINTS_ENABLED=False)
    def test_endpoints_are_disabled_by_default(self):
        self.assertEqual(self.client.get(reverse("health-live")).status_code, 404)
        self.assertEqual(self.client.get(reverse("health-database")).status_code, 404)
