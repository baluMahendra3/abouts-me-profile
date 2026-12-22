from datetime import datetime, timezone as datetime_timezone
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.contact_requests import ContactConflict, set_contact_form_enabled, set_contact_read_state
from core.models import Account, ContactRequest, Profile


@override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=True)
class ContactInboxViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="synthetic-owner")
        self.owner = Account.objects.create(user=self.user)
        self.profile = Profile.objects.create(owner=self.owner)
        self.contact = ContactRequest.objects.create(
            profile=self.profile,
            operation_id=uuid4(),
            visitor_name="Synthetic visitor",
            visitor_email="synthetic@example.com",
            message="Private synthetic message",
        )
        self.client.force_login(self.user)
        self.inbox_url = reverse("contact-inbox")
        self.detail_url = reverse("contact-detail", args=[self.contact.pk])
        self.settings_url = reverse("contact-settings")
        self.profile_settings_url = reverse("contact-profile-settings", args=[self.profile.pk])

    def test_owner_can_list_and_view_only_owned_requests(self):
        self.assertContains(self.client.get(reverse("account")), self.inbox_url)
        other_owner = Account.objects.create()
        other_profile = Profile.objects.create(owner=other_owner)
        ContactRequest.objects.create(
            profile=other_profile, operation_id=uuid4(), visitor_name="Other visitor",
            visitor_email="other@example.com", message="Other private message",
        )
        response = self.client.get(self.inbox_url)
        self.assertContains(response, "Synthetic visitor")
        self.assertNotContains(response, "Other visitor")
        self.assertNotContains(response, "synthetic@example.com")
        self.assertNotContains(response, "Private synthetic message")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")

        detail = self.client.get(self.detail_url)
        self.assertContains(detail, "synthetic@example.com")
        self.assertContains(detail, "Private synthetic message")
        self.assertIn("no-store", detail.headers["Cache-Control"])
        self.assertEqual(detail.headers["X-Robots-Tag"], "noindex, nofollow")
        self.contact.refresh_from_db()
        self.assertFalse(self.contact.is_read)

    def test_owner_can_change_contact_form_setting_without_enabling_public_form(self):
        response = self.client.get(self.settings_url)
        self.assertContains(response, str(self.profile.pk))
        self.assertContains(response, self.profile_settings_url)
        setting = self.client.get(self.profile_settings_url)
        self.assertContains(setting, "Public contact forms are not available yet.")
        self.assertContains(setting, "Disabled")
        response = self.client.post(
            self.profile_settings_url, {"revision": 0, "state": "enabled"}
        )
        self.assertRedirects(response, self.profile_settings_url)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.contact_form_enabled)
        self.assertEqual(self.profile.contact_form_revision, 1)

        stale = self.client.post(
            self.profile_settings_url, {"revision": 0, "state": "disabled"}
        )
        self.assertContains(stale, "changed", status_code=409)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.contact_form_enabled)
        response = self.client.post(
            self.profile_settings_url, {"revision": 1, "state": "disabled"}
        )
        self.assertRedirects(response, self.profile_settings_url)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.contact_form_enabled)
        self.assertEqual(self.profile.contact_form_revision, 2)

    def test_contact_settings_are_owner_scoped_and_csrf_protected(self):
        other_user = get_user_model().objects.create_user(username="synthetic-other")
        other_owner = Account.objects.create(user=other_user)
        other_profile = Profile.objects.create(owner=other_owner)
        other_url = reverse("contact-profile-settings", args=[other_profile.pk])
        self.assertNotContains(self.client.get(self.settings_url), str(other_profile.pk))
        self.assertEqual(self.client.get(other_url).status_code, 404)
        self.assertEqual(
            self.client.post(other_url, {"revision": 0, "state": "enabled"}).status_code, 404
        )
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(
            self.profile_settings_url, {"revision": 0, "state": "enabled"}
        )
        self.assertEqual(response.status_code, 403)
        other_profile.refresh_from_db()
        self.assertFalse(other_profile.contact_form_enabled)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.contact_form_enabled)

    def test_contact_settings_pages_are_bounded_and_stable(self):
        profiles = [Profile(owner=self.owner) for _ in range(51)]
        Profile.objects.bulk_create(profiles)
        Profile.objects.filter(owner=self.owner).update(created_at=timezone.now())
        first = self.client.get(self.settings_url)
        self.assertEqual(len(first.context["profiles"]), 50)
        self.assertIsNotNone(first.context["next_url"])
        second = self.client.get(first.context["next_url"])
        self.assertEqual(len(second.context["profiles"]), 2)
        self.assertIsNone(second.context["next_url"])
        self.assertEqual(
            {profile.pk for profile in first.context["profiles"] + second.context["profiles"]},
            {self.profile.pk, *(profile.pk for profile in profiles)},
        )

    def test_invalid_contact_settings_do_not_change_profile(self):
        for data in (
            {"revision": -1, "state": "enabled"},
            {"revision": str(1 << 64), "state": "enabled"},
            {"revision": 0, "state": "invalid"},
        ):
            with self.subTest(data=data):
                self.assertEqual(self.client.post(self.profile_settings_url, data).status_code, 400)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.contact_form_enabled)
        self.assertEqual(self.profile.contact_form_revision, 0)

    def test_contact_setting_write_error_has_uncertain_outcome(self):
        with self.assertLogs("core.contact_views", level="ERROR"):
            with patch("core.contact_views.set_contact_form_enabled", side_effect=DatabaseError):
                response = self.client.post(
                    self.profile_settings_url, {"revision": 0, "state": "enabled"}
                )
        self.assertContains(response, "The update could not be confirmed.", status_code=503)
        self.assertNotContains(response, 'name="state"', status_code=503)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.contact_form_enabled)

    def test_uncertain_setting_update_requires_checking_fresh_state(self):
        def update_then_fail(**kwargs):
            set_contact_form_enabled(**kwargs)
            raise DatabaseError("synthetic private database detail")

        with self.assertLogs("core.contact_views", level="ERROR") as logs:
            with patch("core.contact_views.set_contact_form_enabled", side_effect=update_then_fail):
                response = self.client.post(
                    self.profile_settings_url, {"revision": 0, "state": "enabled"}
                )
        self.assertContains(response, "Unknown until checked", status_code=503)
        self.assertContains(response, 'Check current setting', status_code=503)
        self.assertContains(response, f'href="{self.profile_settings_url}"', status_code=503)
        self.assertNotContains(response, 'name="state"', status_code=503)
        self.assertNotContains(response, "synthetic private database detail", status_code=503)
        self.assertNotIn("synthetic private database detail", " ".join(logs.output))
        latest = self.client.get(self.profile_settings_url)
        self.assertContains(latest, "Enabled")
        self.profile.refresh_from_db()
        self.assertEqual(
            (self.profile.contact_form_enabled, self.profile.contact_form_revision), (True, 1)
        )

    def test_received_time_is_explicitly_utc(self):
        instant = datetime(2026, 1, 1, 12, 0, tzinfo=datetime_timezone.utc)
        ContactRequest.objects.filter(pk=self.contact.pk).update(created_at=instant)
        with timezone.override("Asia/Kolkata"):
            listing = self.client.get(self.inbox_url)
            detail = self.client.get(self.detail_url)
        self.assertContains(listing, "1 Jan 2026, 12:00 UTC")
        self.assertContains(detail, "1 Jan 2026, 12:00 UTC")

    def test_sign_in_and_linked_account_are_required(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.inbox_url), reverse("sign-in"))
        self.assertRedirects(self.client.get(self.detail_url), reverse("sign-in"))
        self.assertRedirects(
            self.client.post(self.detail_url, {"revision": 0, "state": "read"}),
            reverse("sign-in"),
        )
        unlinked = get_user_model().objects.create_user(username="synthetic-unlinked")
        self.client.force_login(unlinked)
        self.assertEqual(self.client.get(self.inbox_url).status_code, 403)
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)

    def test_other_accounts_and_staff_cannot_read_or_change_a_request(self):
        staff = get_user_model().objects.create_user(username="synthetic-staff", is_staff=True)
        Account.objects.create(user=staff)
        self.client.force_login(staff)
        self.assertNotContains(self.client.get(self.inbox_url), "Synthetic visitor")
        denied = self.client.get(self.detail_url)
        self.assertNotContains(denied, "Private synthetic message", status_code=404)
        self.assertNotContains(denied, "synthetic@example.com", status_code=404)
        self.assertEqual(
            self.client.post(self.detail_url, {"revision": 0, "state": "read"}).status_code,
            404,
        )
        self.contact.refresh_from_db()
        self.assertFalse(self.contact.is_read)
        self.assertEqual(self.contact.revision, 0)

    def test_owner_can_mark_read_and_unread_and_stale_changes_conflict(self):
        response = self.client.post(self.detail_url, {"revision": 0, "state": "read"})
        self.assertRedirects(response, self.detail_url)
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.is_read, self.contact.revision), (True, 1))

        stale = self.client.post(self.detail_url, {"revision": 0, "state": "unread"})
        self.assertContains(stale, "changed", status_code=409)
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.is_read, self.contact.revision), (True, 1))
        response = self.client.post(self.detail_url, {"revision": 1, "state": "unread"})
        self.assertRedirects(response, self.detail_url)
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.is_read, self.contact.revision), (False, 2))

    def test_invalid_state_and_revision_do_not_change_request(self):
        for data in (
            {"revision": -1, "state": "read"},
            {"revision": str(1 << 64), "state": "read"},
            {"revision": 0, "state": "invalid"},
            {"state": "read"},
        ):
            with self.subTest(data=data):
                response = self.client.post(self.detail_url, data)
                self.assertEqual(response.status_code, 400)
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.is_read, self.contact.revision), (False, 0))

    def test_write_failure_is_reported_without_claiming_success(self):
        with self.assertLogs("core.contact_views", level="ERROR"):
            with patch("core.contact_views.set_contact_read_state", side_effect=DatabaseError):
                response = self.client.post(self.detail_url, {"revision": 0, "state": "read"})
        self.assertContains(response, "The update could not be confirmed.", status_code=503)
        self.assertNotContains(response, 'name="state"', status_code=503)
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.is_read, self.contact.revision), (False, 0))

    def test_uncertain_read_update_requires_checking_fresh_state(self):
        def update_then_fail(**kwargs):
            set_contact_read_state(**kwargs)
            raise DatabaseError("synthetic private database detail")

        with self.assertLogs("core.contact_views", level="ERROR") as logs:
            with patch("core.contact_views.set_contact_read_state", side_effect=update_then_fail):
                response = self.client.post(self.detail_url, {"revision": 0, "state": "read"})
        self.assertContains(response, "Unknown until checked", status_code=503)
        self.assertContains(response, "Check current read state", status_code=503)
        self.assertContains(response, f'href="{self.detail_url}"', status_code=503)
        self.assertNotContains(response, 'name="state"', status_code=503)
        self.assertNotContains(response, "synthetic private database detail", status_code=503)
        self.assertNotIn("synthetic private database detail", " ".join(logs.output))
        latest = self.client.get(self.detail_url)
        self.assertContains(latest, "Mark unread")
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.is_read, self.contact.revision), (True, 1))

    def test_contact_pages_report_lookup_outages_without_private_details(self):
        for url, target in (
            (self.inbox_url, "core.contact_views.list_owned_contact_requests"),
            (self.detail_url, "core.contact_views.get_owned_contact_request"),
            (self.settings_url, "core.contact_views.Profile.objects.filter"),
            (self.profile_settings_url, "core.contact_views._owned_profile"),
            (self.inbox_url, "core.contact_views.render"),
        ):
            with self.subTest(url=url), self.assertLogs("core.contact_views", level="ERROR") as logs:
                with patch(target, side_effect=DatabaseError("synthetic private database detail")):
                    response = self.client.get(url)
                self.assertContains(response, "temporarily unavailable", status_code=503)
                self.assertNotContains(response, "synthetic private database detail", status_code=503)
                self.assertNotContains(response, "Private synthetic message", status_code=503)
                self.assertNotIn("synthetic private database detail", " ".join(logs.output))
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
                self.assertEqual(response.headers["Referrer-Policy"], "same-origin")

    def test_contact_pages_report_authentication_lookup_outages(self):
        for method, url, data in (
            ("get", self.inbox_url, {}),
            ("get", self.detail_url, {}),
            ("get", self.settings_url, {}),
            ("get", self.profile_settings_url, {}),
            ("post", self.detail_url, {"revision": 0, "state": "read"}),
            ("post", self.profile_settings_url, {"revision": 0, "state": "enabled"}),
        ):
            with self.subTest(method=method, url=url), self.assertLogs("core.contact_views", level="ERROR"):
                with patch("django.contrib.auth.get_user", side_effect=DatabaseError):
                    response = getattr(self.client, method)(url, data)
                self.assertContains(response, "temporarily unavailable", status_code=503)
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        self.contact.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertFalse(self.contact.is_read)
        self.assertFalse(self.profile.contact_form_enabled)

    def test_outage_while_reloading_a_conflict_is_handled(self):
        for url, lookup, record, update, state in (
            (
                self.detail_url, "core.contact_views._owned_contact", self.contact,
                "core.contact_views.set_contact_read_state", "read",
            ),
            (
                self.profile_settings_url, "core.contact_views._owned_profile", self.profile,
                "core.contact_views.set_contact_form_enabled", "enabled",
            ),
        ):
            with self.subTest(url=url), self.assertLogs("core.contact_views", level="ERROR"):
                with patch(lookup, side_effect=[record, DatabaseError]):
                    with patch(update, side_effect=ContactConflict):
                        response = self.client.post(url, {"revision": 0, "state": state})
                self.assertContains(response, "temporarily unavailable", status_code=503)
                self.assertNotContains(response, "Private synthetic message", status_code=503)

    def test_post_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(self.detail_url, {"revision": 0, "state": "read"})
        self.assertEqual(response.status_code, 403)
        self.contact.refresh_from_db()
        self.assertFalse(self.contact.is_read)

    def test_owner_inbox_pages_are_stable_for_equal_timestamps(self):
        contacts = [
            ContactRequest(
                profile=self.profile, operation_id=uuid4(), visitor_name="Synthetic visitor",
                visitor_email="synthetic@example.com", message="Synthetic message",
            )
            for _ in range(51)
        ]
        ContactRequest.objects.bulk_create(contacts)
        ContactRequest.objects.filter(profile=self.profile).update(created_at=timezone.now())
        first = self.client.get(self.inbox_url)
        self.assertEqual(len(first.context["page"].requests), 50)
        self.assertIsNotNone(first.context["next_url"])
        second = self.client.get(first.context["next_url"])
        self.assertEqual(len(second.context["page"].requests), 2)
        self.assertIsNone(second.context["next_url"])
        self.assertEqual(
            {item.request_id for item in first.context["page"].requests + second.context["page"].requests},
            {self.contact.pk, *(contact.pk for contact in contacts)},
        )

    def test_invalid_cursors_are_rejected(self):
        for query in (
            {"before": "not-a-date", "id": str(uuid4())},
            {"before": datetime(2026, 1, 1).isoformat(), "id": str(uuid4())},
            {"before": "0001-01-01T00:00:00+23:59", "id": str(uuid4())},
            {"before": timezone.now().isoformat(), "id": "not-a-uuid"},
            {"before": timezone.now().isoformat()},
            {"before": [timezone.now().isoformat(), timezone.now().isoformat()], "id": str(uuid4())},
        ):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(self.inbox_url, query).status_code, 400)

    def test_visitor_content_is_escaped(self):
        self.contact.visitor_name = "<script>synthetic</script>"
        self.contact.message = "<img src=x onerror=alert(1)>"
        self.contact.save(update_fields=["visitor_name", "message"])
        listing = self.client.get(self.inbox_url)
        detail = self.client.get(self.detail_url)
        self.assertContains(listing, "&lt;script&gt;synthetic&lt;/script&gt;")
        self.assertNotContains(listing, "<script>synthetic</script>")
        self.assertContains(detail, "&lt;img src=x onerror=alert(1)&gt;")
        self.assertNotContains(detail, "<img src=x onerror=alert(1)>")

    @override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False)
    def test_inbox_is_disabled_with_customer_sign_in(self):
        self.assertEqual(self.client.get(self.inbox_url).status_code, 404)
        self.assertEqual(self.client.get(self.detail_url).status_code, 404)
        self.assertEqual(
            self.client.post(self.detail_url, {"revision": 0, "state": "read"}).status_code,
            404,
        )
        self.assertEqual(self.client.get(self.settings_url).status_code, 404)
        self.assertEqual(self.client.get(self.profile_settings_url).status_code, 404)
