import os
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from config.settings import guest_support_test_enabled
from core.models import Account, Profile, SupportTicket, TicketNotification
from core.support_tickets import create_ticket


class GuestSupportConfigurationTests(SimpleTestCase):
    def test_flag_is_default_off_and_rejects_other_values(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(guest_support_test_enabled())
        for value, expected in (("0", False), ("1", True)):
            with self.subTest(value=value), patch.dict(
                os.environ, {"ABOUTS_GUEST_SUPPORT_TEST_ENABLED": value}
            ):
                self.assertEqual(guest_support_test_enabled(), expected)
        with patch.dict(os.environ, {"ABOUTS_GUEST_SUPPORT_TEST_ENABLED": "invalid"}):
            with self.assertRaises(ImproperlyConfigured):
                guest_support_test_enabled()


@override_settings(ABOUTS_GUEST_SUPPORT_TEST_ENABLED=True, ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False)
class GuestSupportTests(TestCase):
    def setUp(self):
        self.url = reverse("support-guest-create")
        self.data = {
            "operation_id": str(uuid4()),
            "contact_email": "visitor@example.com",
            "category": "Synthetic issue",
            "description": "Synthetic request",
            "priority": "normal",
        }

    def test_guest_can_create_and_retry_one_undelivered_ticket(self):
        page = self.client.get(self.url)
        self.assertContains(page, "not sent to a support team")
        self.assertContains(page, "example.com")
        self.assertContains(self.client.get(reverse("index")), self.url)
        response = self.client.post(self.url, self.data)
        self.assertContains(response, "not sent to a support team")
        self.assertContains(response, "No email is sent")
        ticket = SupportTicket.objects.get()
        self.assertIsNone(ticket.owner_id)
        self.assertIsNone(ticket.profile_id)
        self.assertContains(response, str(ticket.pk))
        self.assertNotContains(response, self.data["description"])
        self.assertNotContains(response, self.data["contact_email"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        retry = self.client.post(self.url, self.data)
        self.assertContains(retry, str(ticket.pk))
        self.assertEqual(SupportTicket.objects.count(), 1)
        self.assertEqual(TicketNotification.objects.filter(ticket=ticket).count(), 1)

    def test_reused_reference_with_changed_input_is_rejected(self):
        self.client.post(self.url, self.data)
        response = self.client.post(self.url, {**self.data, "description": "Different synthetic request"})
        self.assertContains(response, "could not be saved", status_code=409)
        self.assertEqual(SupportTicket.objects.count(), 1)

    def test_only_reserved_example_email_domains_are_accepted(self):
        for email in ("person@real-domain.com", "not-an-email"):
            with self.subTest(email=email):
                response = self.client.post(self.url, {**self.data, "contact_email": email})
                self.assertIn("contact_email", response.context["form"].errors)
                self.assertContains(response, 'id="support-form-errors"')
                self.assertContains(response, 'role="group" aria-labelledby="support-form-errors-title"')
                self.assertContains(response, 'id="id_contact_email_error"')
        self.assertFalse(SupportTicket.objects.exists())

    def test_other_reserved_example_domains_are_accepted(self):
        for domain in ("example.org", "example.net"):
            with self.subTest(domain=domain):
                response = self.client.post(
                    self.url,
                    {
                        **self.data, "operation_id": str(uuid4()),
                        "contact_email": f"visitor@{domain}",
                    },
                )
                self.assertContains(response, "Test ticket saved locally.")
        self.assertEqual(SupportTicket.objects.count(), 2)

    def test_guest_cannot_link_a_profile_by_submitting_its_id(self):
        profile = Profile.objects.create(owner=Account.objects.create())
        response = self.client.post(self.url, {**self.data, "profile_id": str(profile.pk)})
        self.assertContains(response, "do not support profile references", status_code=400)
        self.assertFalse(SupportTicket.objects.exists())

    def test_invalid_submission_escapes_and_preserves_input(self):
        response = self.client.post(
            self.url,
            {
                **self.data, "contact_email": "invalid",
                "description": "Synthetic <script>example</script>",
            },
        )
        self.assertContains(response, "Synthetic &lt;script&gt;example&lt;/script&gt;")
        self.assertNotContains(response, "Synthetic <script>example</script>")
        self.assertFalse(SupportTicket.objects.exists())

    def test_guest_creation_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(self.url, self.data).status_code, 403)
        self.assertFalse(SupportTicket.objects.exists())

    def test_uncertain_save_can_retry_with_the_same_reference(self):
        def commit_then_fail(**kwargs):
            create_ticket(**kwargs)
            raise DatabaseError("synthetic")

        with self.assertLogs("core.support_views", level="ERROR"):
            with patch("core.support_views.create_ticket", side_effect=commit_then_fail):
                response = self.client.post(self.url, self.data)
        self.assertContains(response, "could not be confirmed", status_code=503)
        self.assertContains(response, self.data["description"], status_code=503)
        retry = self.client.post(self.url, self.data)
        self.assertContains(retry, str(SupportTicket.objects.get().pk))
        self.assertEqual(SupportTicket.objects.count(), 1)

    @override_settings(ABOUTS_GUEST_SUPPORT_TEST_ENABLED=False)
    def test_guest_route_and_navigation_are_disabled_by_default(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 404)
        self.assertNotContains(self.client.get(reverse("index")), self.url)
        self.assertFalse(SupportTicket.objects.exists())
