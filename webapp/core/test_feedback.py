import os
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import DatabaseError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.settings import feedback_test_enabled
from core.feedback import create_test_feedback
from core.models import TestFeedback


class FeedbackConfigurationTests(SimpleTestCase):
    def test_flag_is_default_off_and_rejects_other_values(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(feedback_test_enabled())
        for value, expected in (("0", False), ("1", True)):
            with self.subTest(value=value), patch.dict(
                os.environ, {"ABOUTS_FEEDBACK_TEST_ENABLED": value}
            ):
                self.assertEqual(feedback_test_enabled(), expected)
        with patch.dict(os.environ, {"ABOUTS_FEEDBACK_TEST_ENABLED": "invalid"}):
            with self.assertRaises(ImproperlyConfigured):
                feedback_test_enabled()


@override_settings(ABOUTS_FEEDBACK_TEST_ENABLED=True, ABOUTS_CUSTOMER_SIGN_IN_ENABLED=True)
class TestFeedbackViewsTests(TestCase):
    def setUp(self):
        self.create_url = reverse("test-feedback-create")
        self.list_url = reverse("test-feedback-list")
        self.data = {
            "operation_id": str(uuid4()),
            "name": "Synthetic visitor",
            "contact_email": "visitor@example.com",
            "message": "Synthetic feedback",
        }

    def test_guest_can_submit_and_retry_one_undelivered_feedback(self):
        page = self.client.get(self.create_url)
        self.assertContains(page, "not sent to a support team")
        self.assertContains(self.client.get(reverse("index")), self.create_url)
        response = self.client.post(self.create_url, self.data)
        feedback = TestFeedback.objects.get()
        self.assertContains(response, str(feedback.pk))
        self.assertContains(response, "No email is sent")
        self.assertNotContains(response, self.data["contact_email"])
        self.assertNotContains(response, self.data["message"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        retry = self.client.post(self.create_url, self.data)
        self.assertContains(retry, str(feedback.pk))
        self.assertEqual(TestFeedback.objects.count(), 1)

    def test_changed_retry_is_rejected_without_overwriting(self):
        self.client.post(self.create_url, self.data)
        response = self.client.post(self.create_url, {**self.data, "message": "Different feedback"})
        self.assertContains(response, "could not be saved", status_code=409)
        self.assertEqual(TestFeedback.objects.get().message, self.data["message"])

    def test_only_synthetic_identity_and_reserved_email_are_accepted(self):
        for changes, field in (
            ({"name": "Real Person"}, "name"),
            ({"name": "  "}, "name"),
            ({"name": "Synthetic " + "x" * 100}, "name"),
            ({"contact_email": "person@real-domain.com"}, "contact_email"),
            ({"contact_email": "invalid"}, "contact_email"),
            ({"message": "  "}, "message"),
            ({"message": "x" * 10001}, "message"),
            ({"operation_id": "invalid"}, "operation_id"),
            ({"operation_id": ""}, "operation_id"),
        ):
            with self.subTest(changes=changes):
                response = self.client.post(self.create_url, {**self.data, **changes})
                self.assertIn(field, response.context["form"].errors)
                self.assertContains(response, 'id="feedback-form-errors"')
                if field != "operation_id":
                    self.assertContains(
                        response,
                        f'aria-describedby="id_{field}_helptext id_{field}_error"',
                    )
                    self.assertContains(response, f'id="id_{field}_error"')
        self.assertFalse(TestFeedback.objects.exists())
        for changes in (
            {"name": "Real Person"},
            {"contact_email": "person@real-domain.com"},
            {"message": "  "},
        ):
            with self.subTest(service_changes=changes), self.assertRaises(ValidationError):
                create_test_feedback(
                    **{
                        "operation_id": uuid4(), "name": "Synthetic visitor",
                        "contact_email": "visitor@example.com", "message": "Synthetic feedback",
                        **changes,
                    }
                )
        with self.assertRaises(ValueError):
            create_test_feedback(
                operation_id="invalid", name="Synthetic visitor",
                contact_email="visitor@example.com", message="Synthetic feedback",
            )

    def test_invalid_submission_escapes_and_preserves_input(self):
        response = self.client.post(
            self.create_url,
            {**self.data, "contact_email": "invalid", "message": "Synthetic <script>example</script>"},
        )
        self.assertContains(response, "Synthetic &lt;script&gt;example&lt;/script&gt;")
        self.assertNotContains(response, "Synthetic <script>example</script>")
        self.assertFalse(TestFeedback.objects.exists())

    def test_guest_submission_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(self.create_url, self.data).status_code, 403)
        self.assertFalse(TestFeedback.objects.exists())

    def test_uncertain_save_can_retry_with_the_same_reference(self):
        def commit_then_fail(**kwargs):
            create_test_feedback(**kwargs)
            raise DatabaseError("synthetic private detail")

        with self.assertLogs("core.feedback_views", level="ERROR") as logs:
            with patch("core.feedback_views.create_test_feedback", side_effect=commit_then_fail):
                response = self.client.post(self.create_url, self.data)
        self.assertContains(response, "could not be confirmed", status_code=503)
        self.assertContains(response, self.data["message"], status_code=503)
        self.assertNotContains(response, "synthetic private detail", status_code=503)
        self.assertNotIn("synthetic private detail", " ".join(logs.output))
        retry = self.client.post(self.create_url, self.data)
        self.assertContains(retry, str(TestFeedback.objects.get().pk))
        self.assertEqual(TestFeedback.objects.count(), 1)

    def test_staff_access_requires_active_staff_and_explicit_permission(self):
        self.client.post(self.create_url, self.data)
        feedback = TestFeedback.objects.get()
        detail_url = reverse("test-feedback-detail", args=[feedback.pk])
        self.assertRedirects(self.client.get(self.list_url), reverse("sign-in"))
        user = get_user_model().objects.create_user(username="synthetic-reviewer")
        permission = Permission.objects.get(content_type__app_label="core", codename="view_testfeedback")
        user.user_permissions.add(permission)
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.get(detail_url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("account")), self.list_url)
        user.is_staff = True
        user.save(update_fields=["is_staff"])
        staff_without_permission = get_user_model().objects.create_user(
            username="synthetic-unpermitted", is_staff=True
        )
        self.client.force_login(staff_without_permission)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("account")), self.list_url)
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse("account")), self.list_url)
        page = self.client.get(self.list_url)
        self.assertContains(page, str(feedback.pk))
        self.assertNotContains(page, self.data["contact_email"])
        self.assertNotContains(page, self.data["message"])
        detail = self.client.get(detail_url)
        self.assertContains(detail, self.data["contact_email"])
        self.assertContains(detail, self.data["message"])
        self.assertIn("no-store", detail.headers["Cache-Control"])
        self.assertEqual(detail.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(
            self.client.get(reverse("test-feedback-detail", args=[uuid4()])).status_code, 404
        )
        user.is_active = False
        user.save(update_fields=["is_active"])
        self.client.force_login(user)
        self.assertRedirects(self.client.get(self.list_url), reverse("sign-in"))

    def test_staff_list_paginates_without_exposing_feedback_content(self):
        TestFeedback.objects.bulk_create(
            [
                TestFeedback(
                    operation_id=uuid4(), name="Synthetic visitor",
                    contact_email="visitor@example.com", message=f"Synthetic message {index}",
                )
                for index in range(51)
            ]
        )
        TestFeedback.objects.update(created_at=timezone.now())
        staff = get_user_model().objects.create_superuser(
            username="synthetic-paging-admin", password="Synthetic!Passphrase2026"
        )
        self.client.force_login(staff)
        first = self.client.get(self.list_url)
        first_ids = {item.feedback_id for item in first.context["page"].records}
        self.assertEqual(len(first_ids), 50)
        self.assertNotContains(first, "visitor@example.com")
        self.assertNotContains(first, "Synthetic message")
        second = self.client.get(first.context["next_url"])
        second_ids = {item.feedback_id for item in second.context["page"].records}
        self.assertEqual(len(second_ids), 1)
        self.assertTrue(first_ids.isdisjoint(second_ids))
        self.assertIsNone(second.context["next_url"])
        self.assertEqual(self.client.get(self.list_url, {"before": "invalid"}).status_code, 400)

    def test_staff_detail_escapes_content_and_handles_database_failure(self):
        self.client.post(
            self.create_url,
            {
                **self.data,
                "name": "Synthetic <script>name</script>",
                "message": "Synthetic <script>example</script>",
            },
        )
        feedback = TestFeedback.objects.get()
        staff = get_user_model().objects.create_superuser(
            username="synthetic-admin", password="Synthetic!Passphrase2026"
        )
        self.client.force_login(staff)
        detail_url = reverse("test-feedback-detail", args=[feedback.pk])
        response = self.client.get(detail_url)
        self.assertContains(response, "Synthetic &lt;script&gt;name&lt;/script&gt;")
        self.assertNotContains(response, "Synthetic <script>name</script>")
        self.assertContains(response, "Synthetic &lt;script&gt;example&lt;/script&gt;")
        self.assertNotContains(response, "Synthetic <script>example</script>")
        with self.assertLogs("core.feedback_views", level="ERROR"):
            with patch("core.feedback_views.get_test_feedback", side_effect=DatabaseError("synthetic")):
                unavailable = self.client.get(detail_url)
        self.assertContains(unavailable, "temporarily unavailable", status_code=503)
        self.assertNotContains(unavailable, self.data["contact_email"], status_code=503)

    def test_staff_authentication_database_failure_uses_database_independent_response(self):
        with self.assertLogs("core.feedback_views", level="ERROR") as logs:
            with patch("django.contrib.auth.middleware.get_user", side_effect=DatabaseError("private")):
                response = self.client.get(self.list_url)
        self.assertContains(response, "temporarily unavailable", status_code=503)
        self.assertNotContains(response, "private", status_code=503)
        self.assertNotIn("private", " ".join(logs.output))

    @override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False)
    def test_staff_review_is_unavailable_without_customer_sign_in(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 404)
        self.assertEqual(
            self.client.get(reverse("test-feedback-detail", args=[uuid4()])).status_code, 404
        )
        self.assertEqual(self.client.get(self.create_url).status_code, 200)

    @override_settings(ABOUTS_FEEDBACK_TEST_ENABLED=False)
    def test_routes_and_navigation_are_disabled_by_default(self):
        self.assertEqual(self.client.get(self.create_url).status_code, 404)
        self.assertEqual(self.client.post(self.create_url, self.data).status_code, 404)
        self.assertEqual(self.client.get(self.list_url).status_code, 404)
        self.assertEqual(
            self.client.get(reverse("test-feedback-detail", args=[uuid4()])).status_code, 404
        )
        self.assertNotContains(self.client.get(reverse("index")), self.create_url)
        self.assertFalse(TestFeedback.objects.exists())
