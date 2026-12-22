from datetime import datetime, timezone as datetime_timezone
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Account, Profile, SupportTicket, TicketNotification
from core.support_tickets import (
    create_ticket,
    create_verified_account_ticket,
    get_owned_ticket,
    reopen_owned_ticket,
    set_owned_ticket_priority,
)
from identity.models import VerifiedEmail


@override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=True)
class SupportTicketViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="synthetic-owner")
        self.owner = Account.objects.create(user=self.user)
        VerifiedEmail.objects.create(
            account=self.owner, address="synthetic@example.com",
            address_key="synthetic@example.com", verified_at=timezone.now(),
        )
        self.profile = Profile.objects.create(owner=self.owner)
        self.ticket = create_ticket(
            owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(),
            contact_email="synthetic@example.com", category="Synthetic issue",
            description="Private synthetic details",
        )
        self.client.force_login(self.user)
        self.list_url = reverse("support-ticket-list")
        self.create_url = reverse("support-ticket-create")
        self.detail_url = reverse("support-ticket-detail", args=[self.ticket.pk])

    def test_owner_can_list_and_view_only_owned_tickets(self):
        other = Account.objects.create()
        create_ticket(
            owner=other, profile_id=None, operation_id=uuid4(),
            contact_email="other@example.com", category="Other issue",
            description="Other private details",
        )
        page = self.client.get(self.list_url)
        self.assertContains(page, "Synthetic issue")
        self.assertNotContains(page, "Other issue")
        self.assertNotContains(page, "Private synthetic details")
        self.assertIn("no-store", page.headers["Cache-Control"])
        self.assertEqual(page.headers["X-Robots-Tag"], "noindex, nofollow")
        detail = self.client.get(self.detail_url)
        self.assertContains(detail, "Private synthetic details")
        self.assertContains(detail, "not sent to a support team")
        self.assertIn("no-store", detail.headers["Cache-Control"])

    def test_other_accounts_cannot_view_owned_or_guest_tickets(self):
        guest = create_ticket(
            owner=None, profile_id=None, operation_id=uuid4(),
            contact_email="guest@example.com", category="Guest issue",
            description="Private guest details",
        )
        staff = get_user_model().objects.create_user(username="synthetic-staff", is_staff=True)
        Account.objects.create(user=staff)
        self.client.force_login(staff)
        self.assertNotContains(self.client.get(self.list_url), "Synthetic issue")
        denied = self.client.get(self.detail_url)
        self.assertNotContains(denied, "Private synthetic details", status_code=404)
        self.assertEqual(
            self.client.post(self.detail_url, {"revision": 0, "priority": "high"}).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("support-ticket-detail", args=[guest.pk])).status_code, 404
        )

    def test_owner_can_change_priority_and_stale_updates_conflict(self):
        response = self.client.post(self.detail_url, {"revision": 0, "priority": "high"})
        self.assertRedirects(response, self.detail_url)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.priority, self.ticket.revision), ("high", 1))
        self.assertEqual(
            TicketNotification.objects.filter(ticket=self.ticket, kind="priority_changed").count(), 1
        )
        stale = self.client.post(self.detail_url, {"revision": 0, "priority": "low"})
        self.assertContains(stale, "changed", status_code=409)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.priority, self.ticket.revision), ("high", 1))
        invalid = self.client.post(self.detail_url, {"revision": 1, "priority": "invalid"})
        self.assertEqual(invalid.status_code, 400)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.priority, self.ticket.revision), ("high", 1))

    def test_owner_can_reopen_a_resolved_test_ticket(self):
        self.ticket.status = SupportTicket.Status.RESOLVED
        self.ticket.save(update_fields=["status"])
        reopen_url = reverse("support-ticket-reopen", args=[self.ticket.pk])
        detail = self.client.get(self.detail_url)
        self.assertContains(detail, reopen_url)
        self.assertContains(detail, "Reopen this resolved test ticket")
        response = self.client.post(reopen_url, {"revision": 0})
        self.assertRedirects(response, self.detail_url)
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.status, self.ticket.revision), ("open", 1))
        event = TicketNotification.objects.get(ticket=self.ticket, kind="status_changed")
        self.assertEqual((event.status, event.revision), ("open", 1))
        self.assertNotContains(self.client.get(self.detail_url), "Reopen this resolved test ticket")

    def test_reopen_rejects_unresolved_stale_and_invalid_requests(self):
        reopen_url = reverse("support-ticket-reopen", args=[self.ticket.pk])
        self.assertContains(self.client.post(reopen_url, {"revision": 0}), "not resolved", status_code=409)
        self.ticket.status = SupportTicket.Status.RESOLVED
        self.ticket.save(update_fields=["status"])
        set_owned_ticket_priority(owner=self.owner, ticket_id=self.ticket.pk, expected_revision=0, priority="high")
        self.assertContains(self.client.post(reopen_url, {"revision": 0}), "changed", status_code=409)
        self.assertContains(self.client.post(reopen_url, {"revision": "invalid"}), "invalid", status_code=400)
        self.assertEqual(self.client.get(reopen_url).status_code, 405)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.status, self.ticket.revision), ("resolved", 1))
        self.assertFalse(TicketNotification.objects.filter(ticket=self.ticket, kind="status_changed").exists())

    def test_reopen_requires_owner_and_csrf(self):
        self.ticket.status = SupportTicket.Status.RESOLVED
        self.ticket.save(update_fields=["status"])
        reopen_url = reverse("support-ticket-reopen", args=[self.ticket.pk])
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(reopen_url, {"revision": 0}).status_code, 403)
        guest = SupportTicket.objects.create(
            owner=None, operation_id=uuid4(), contact_email="guest@example.com",
            category="Synthetic guest issue", description="Synthetic guest request",
            status=SupportTicket.Status.RESOLVED,
        )
        self.assertEqual(
            self.client.post(
                reverse("support-ticket-reopen", args=[guest.pk]), {"revision": 0}
            ).status_code,
            404,
        )
        other = get_user_model().objects.create_user(username="synthetic-reopen-other")
        Account.objects.create(user=other)
        self.client.force_login(other)
        self.assertEqual(self.client.post(reopen_url, {"revision": 0}).status_code, 404)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.status, self.ticket.revision), ("resolved", 0))

    def test_reopen_database_failure_reports_an_uncertain_outcome(self):
        self.ticket.status = SupportTicket.Status.RESOLVED
        self.ticket.save(update_fields=["status"])
        reopen_url = reverse("support-ticket-reopen", args=[self.ticket.pk])
        with self.assertLogs("core.support_views", level="ERROR"):
            with patch("core.support_views.reopen_owned_ticket", side_effect=DatabaseError):
                response = self.client.post(reopen_url, {"revision": 0})
        self.assertContains(response, "could not be confirmed", status_code=503)
        self.assertContains(response, self.detail_url, status_code=503)
        self.assertNotContains(response, "Reopen this resolved test ticket", status_code=503)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.status, self.ticket.revision), ("resolved", 0))

    def test_reopen_lookup_failure_is_reported_without_ticket_details(self):
        reopen_url = reverse("support-ticket-reopen", args=[self.ticket.pk])
        for target in ("customer_account", "get_owned_ticket"):
            with self.subTest(target=target), self.assertLogs("core.support_views", level="ERROR"):
                with patch(f"core.support_views.{target}", side_effect=DatabaseError):
                    response = self.client.post(reopen_url, {"revision": 0})
                self.assertContains(response, "temporarily unavailable", status_code=503)
                self.assertContains(response, 'id="support-reopen-error"', status_code=503)
                self.assertNotContains(response, "Private synthetic details", status_code=503)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.status, self.ticket.revision), ("open", 0))

    def test_reopen_unavailable_page_does_not_require_user_lookup(self):
        reopen_url = reverse("support-ticket-reopen", args=[self.ticket.pk])
        with self.assertLogs("core.support_views", level="ERROR"):
            with patch("core.support_views.customer_account", side_effect=DatabaseError):
                with patch("django.contrib.auth.get_user", side_effect=DatabaseError):
                    response = self.client.post(reopen_url, {"revision": 0})
        self.assertContains(response, "temporarily unavailable", status_code=503)
        self.assertContains(response, 'id="support-reopen-error"', status_code=503)

    def test_unconfirmed_reopen_is_not_repeated_after_commit(self):
        self.ticket.status = SupportTicket.Status.RESOLVED
        self.ticket.save(update_fields=["status"])
        reopen_url = reverse("support-ticket-reopen", args=[self.ticket.pk])

        def commit_then_fail(**kwargs):
            reopen_owned_ticket(**kwargs)
            raise DatabaseError("synthetic")

        with self.assertLogs("core.support_views", level="ERROR"):
            with patch("core.support_views.reopen_owned_ticket", side_effect=commit_then_fail):
                response = self.client.post(reopen_url, {"revision": 0})
        self.assertContains(response, "could not be confirmed", status_code=503)
        retry = self.client.post(reopen_url, {"revision": 0})
        self.assertContains(retry, "changed", status_code=409)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.status, self.ticket.revision), ("open", 1))
        self.assertEqual(TicketNotification.objects.filter(ticket=self.ticket, kind="status_changed").count(), 1)

    @override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False)
    def test_reopen_is_disabled_with_customer_signin(self):
        reopen_url = reverse("support-ticket-reopen", args=[self.ticket.pk])
        self.assertEqual(self.client.post(reopen_url, {"revision": 0}).status_code, 404)

    def test_owner_can_view_recorded_ticket_history(self):
        response = self.client.post(self.detail_url, {"revision": 0, "priority": "high"})
        self.assertRedirects(response, self.detail_url)
        detail = self.client.get(self.detail_url)
        self.assertContains(detail, "Recorded updates")
        self.assertContains(detail, "Priority changed")
        self.assertContains(detail, "do not prove any notification was delivered")
        self.assertEqual(
            [update.revision for update in detail.context["updates"].updates], [0, 1]
        )

    def test_ticket_and_history_use_the_same_current_snapshot(self):
        def read_then_change(*, owner, ticket_id):
            stale = get_owned_ticket(owner=owner, ticket_id=ticket_id)
            set_owned_ticket_priority(
                owner=owner, ticket_id=ticket_id, expected_revision=0, priority="high"
            )
            return stale

        with patch("core.support_views.get_owned_ticket", side_effect=read_then_change):
            response = self.client.get(self.detail_url)
        self.assertEqual(response.context["ticket"].priority, "high")
        self.assertEqual(response.context["ticket"].revision, 1)
        self.assertEqual(response.context["form"].initial["priority"], "high")
        self.assertEqual(response.context["form"].initial["revision"], 1)
        self.assertEqual(
            [update.revision for update in response.context["updates"].updates], [0, 1]
        )

    def test_ticket_history_is_bounded_and_paginated(self):
        TicketNotification.objects.bulk_create(
            [
                TicketNotification(
                    ticket=self.ticket, revision=revision, kind="priority_changed",
                    status="open", priority="normal",
                )
                for revision in range(1, 52)
            ]
        )
        first = self.client.get(self.detail_url)
        self.assertEqual([update.revision for update in first.context["updates"].updates], list(range(50)))
        self.assertIsNotNone(first.context["updates_next_url"])
        second = self.client.get(first.context["updates_next_url"])
        self.assertEqual([update.revision for update in second.context["updates"].updates], [50, 51])
        self.assertIsNone(second.context["updates_next_url"])

    def test_invalid_ticket_history_cursors_are_rejected(self):
        for value in ("invalid", "-2", "9223372036854775808", "1" * 100):
            with self.subTest(value=value):
                self.assertEqual(self.client.get(self.detail_url, {"after": value}).status_code, 400)
        self.assertEqual(self.client.get(self.detail_url, {"after": ["1", "2"]}).status_code, 400)

    def test_ticket_history_timestamps_are_explicitly_utc(self):
        instant = datetime(2026, 1, 1, 12, 0, tzinfo=datetime_timezone.utc)
        TicketNotification.objects.filter(ticket=self.ticket).update(created_at=instant)
        with timezone.override("Asia/Kolkata"):
            detail = self.client.get(self.detail_url)
        self.assertContains(detail, "1 Jan 2026, 12:00 UTC")

    def test_historical_ticket_without_events_is_not_backfilled_by_view(self):
        ticket = SupportTicket.objects.create(
            owner=self.owner, operation_id=uuid4(), contact_email="synthetic@example.com",
            category="Historical", description="Synthetic historical request",
        )
        detail = self.client.get(reverse("support-ticket-detail", args=[ticket.pk]))
        self.assertContains(detail, "No recorded updates are available on this page.")
        self.assertFalse(TicketNotification.objects.filter(ticket=ticket).exists())

    def test_priority_update_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(self.detail_url, {"revision": 0, "priority": "high"})
        self.assertEqual(response.status_code, 403)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.priority, self.ticket.revision), ("normal", 0))

    def test_priority_write_failure_has_uncertain_outcome(self):
        with self.assertLogs("core.support_views", level="ERROR"):
            with patch("core.support_views.set_owned_ticket_priority", side_effect=DatabaseError):
                response = self.client.post(self.detail_url, {"revision": 0, "priority": "high"})
        self.assertContains(response, "The update could not be confirmed.", status_code=503)
        self.assertNotContains(response, 'name="priority"', status_code=503)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.priority, self.ticket.revision), ("normal", 0))

    def test_sign_in_and_linked_account_are_required(self):
        self.client.logout()
        for url in (self.list_url, self.create_url, self.detail_url):
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), reverse("sign-in"))
        unlinked = get_user_model().objects.create_user(username="synthetic-unlinked")
        self.client.force_login(unlinked)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.get(self.create_url).status_code, 403)

    def test_verified_email_is_required_for_ticket_creation(self):
        user = get_user_model().objects.create_user(username="synthetic-unverified")
        Account.objects.create(user=user)
        self.client.force_login(user)
        response = self.client.get(self.create_url)
        self.assertContains(response, "verified email is required", status_code=403)
        response = self.client.post(
            self.create_url,
            {
                "operation_id": str(uuid4()), "category": "Example",
                "description": "Synthetic details", "priority": "normal",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(SupportTicket.objects.count(), 1)

    def test_create_and_retry_use_verified_email_and_one_ticket(self):
        form_page = self.client.get(self.create_url)
        for field in ("profile_id", "contact_email", "priority"):
            self.assertContains(form_page, f'aria-describedby="id_{field}_helptext"')
            self.assertContains(form_page, f'id="id_{field}_helptext"')
        operation_id = form_page.context["form"].initial["operation_id"]
        data = {
            "operation_id": str(operation_id), "profile_id": str(self.profile.pk),
            "category": "New synthetic issue", "description": "New synthetic details",
            "priority": "high", "contact_email": "synthetic@example.com",
        }
        response = self.client.post(self.create_url, data)
        ticket = SupportTicket.objects.get(operation_id=operation_id)
        self.assertRedirects(response, reverse("support-ticket-detail", args=[ticket.pk]))
        self.assertEqual(ticket.owner_id, self.owner.pk)
        self.assertEqual(ticket.profile_id, self.profile.pk)
        self.assertEqual(ticket.contact_email, "synthetic@example.com")
        self.assertEqual(ticket.priority, "high")
        retry = self.client.post(self.create_url, data)
        self.assertRedirects(retry, reverse("support-ticket-detail", args=[ticket.pk]))
        self.assertEqual(TicketNotification.objects.filter(ticket=ticket).count(), 1)
        self.assertEqual(SupportTicket.objects.filter(operation_id=operation_id).count(), 1)

        conflict = self.client.post(self.create_url, {**data, "description": "Different details"})
        self.assertContains(conflict, "Different details", status_code=409)
        ticket.refresh_from_db()
        self.assertEqual(ticket.description, "New synthetic details")

    def test_only_a_verified_email_from_the_owner_can_be_used(self):
        second = VerifiedEmail.objects.create(
            account=self.owner, address="second@example.com",
            address_key="second@example.com", verified_at=timezone.now(),
        )
        data = {
            "operation_id": str(uuid4()), "category": "Example",
            "description": "Synthetic details", "priority": "normal",
            "contact_email": "forged@example.com",
        }
        rejected = self.client.post(self.create_url, data)
        self.assertContains(rejected, "Enter a verified email from your account.")
        self.assertContains(rejected, 'id="support-form-errors"')
        self.assertContains(rejected, 'role="group" aria-labelledby="support-form-errors-title"')
        self.assertContains(rejected, 'id="id_contact_email_error"')
        self.assertEqual(SupportTicket.objects.count(), 1)
        data["contact_email"] = second.address
        response = self.client.post(self.create_url, data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            SupportTicket.objects.get(operation_id=data["operation_id"]).contact_email,
            second.address,
        )

    def test_other_owner_profile_is_rejected_without_writing(self):
        other_profile = Profile.objects.create(owner=Account.objects.create())
        data = {
            "operation_id": str(uuid4()), "profile_id": str(other_profile.pk),
            "category": "Example", "description": "Unsaved details", "priority": "normal",
            "contact_email": "synthetic@example.com",
        }
        response = self.client.post(self.create_url, data)
        self.assertContains(response, "Unsaved details", status_code=409)
        self.assertEqual(SupportTicket.objects.count(), 1)

    def test_missing_retry_identifier_does_not_discard_input(self):
        response = self.client.post(
            self.create_url,
            {
                "category": "Example", "description": "Keep these details", "priority": "normal",
                "contact_email": "synthetic@example.com",
            },
        )
        self.assertContains(response, "Ticket reference is missing.")
        self.assertContains(response, "Keep these details")
        self.assertEqual(SupportTicket.objects.count(), 1)

    def test_database_failure_retains_retry_identifier_and_input(self):
        operation_id = uuid4()
        data = {
            "operation_id": str(operation_id), "profile_id": "",
            "category": "Example", "description": "Keep these details", "priority": "normal",
            "contact_email": "synthetic@example.com",
        }
        with self.assertLogs("core.support_views", level="ERROR"):
            with patch("core.support_views.create_verified_account_ticket", side_effect=DatabaseError):
                response = self.client.post(self.create_url, data)
        self.assertContains(response, "could not be confirmed", status_code=503)
        self.assertContains(response, "Keep these details", status_code=503)
        self.assertContains(response, str(operation_id), status_code=503)
        retry = self.client.post(self.create_url, data)
        self.assertEqual(retry.status_code, 302)
        self.assertEqual(SupportTicket.objects.filter(operation_id=operation_id).count(), 1)

    def test_retry_after_an_unconfirmed_commit_does_not_duplicate_ticket(self):
        operation_id = uuid4()
        data = {
            "operation_id": str(operation_id), "profile_id": "",
            "category": "Example", "description": "Synthetic details", "priority": "normal",
            "contact_email": "synthetic@example.com",
        }

        def commit_then_fail(**kwargs):
            create_verified_account_ticket(**kwargs)
            raise DatabaseError("synthetic response failure")

        with self.assertLogs("core.support_views", level="ERROR"):
            with patch("core.support_views.create_verified_account_ticket", side_effect=commit_then_fail):
                response = self.client.post(self.create_url, data)
        self.assertContains(response, "could not be confirmed", status_code=503)
        self.assertEqual(SupportTicket.objects.filter(operation_id=operation_id).count(), 1)
        retry = self.client.post(self.create_url, data)
        ticket = SupportTicket.objects.get(operation_id=operation_id)
        self.assertRedirects(retry, reverse("support-ticket-detail", args=[ticket.pk]))
        self.assertEqual(SupportTicket.objects.filter(operation_id=operation_id).count(), 1)
        self.assertEqual(TicketNotification.objects.filter(ticket=ticket).count(), 1)

    def test_ticket_creation_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(
            self.create_url,
            {
                "operation_id": str(uuid4()), "category": "Example",
                "description": "Synthetic details", "priority": "normal",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(SupportTicket.objects.count(), 1)

    def test_ticket_pages_are_bounded_and_stable(self):
        tickets = [
            SupportTicket(
                owner=self.owner, operation_id=uuid4(), contact_email="synthetic@example.com",
                category="Example", description="Synthetic details",
            )
            for _ in range(51)
        ]
        SupportTicket.objects.bulk_create(tickets)
        SupportTicket.objects.filter(owner=self.owner).update(created_at=timezone.now())
        first = self.client.get(self.list_url)
        self.assertEqual(len(first.context["page"].tickets), 50)
        second = self.client.get(first.context["next_url"])
        self.assertEqual(len(second.context["page"].tickets), 2)
        self.assertIsNone(second.context["next_url"])
        self.assertEqual(
            {item.ticket_id for item in first.context["page"].tickets + second.context["page"].tickets},
            {self.ticket.pk, *(ticket.pk for ticket in tickets)},
        )

    def test_invalid_cursor_and_untrusted_ticket_text(self):
        self.assertEqual(
            self.client.get(self.list_url, {"before": "invalid", "id": str(uuid4())}).status_code,
            400,
        )
        self.ticket.category = "<script>synthetic</script>"
        self.ticket.description = "<img src=x onerror=alert(1)>"
        self.ticket.save(update_fields=["category", "description"])
        listing = self.client.get(self.list_url)
        detail = self.client.get(self.detail_url)
        self.assertContains(listing, "&lt;script&gt;synthetic&lt;/script&gt;")
        self.assertNotContains(listing, "<script>synthetic</script>")
        self.assertContains(detail, "&lt;img src=x onerror=alert(1)&gt;")
        self.assertNotContains(detail, "<img src=x onerror=alert(1)>")

    @override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False)
    def test_support_ui_is_disabled_with_customer_sign_in(self):
        for url in (self.list_url, self.create_url, self.detail_url):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
