import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import (
    DatabaseError, IntegrityError, close_old_connections, connection, connections, transaction,
)
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.settings import profile_report_test_enabled
from core.models import Account, Profile, TestProfileReport
from core.profile_reports import ReportConflict, create_test_profile_report


class TestProfileReportTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.profile = Profile.objects.create(owner=self.owner)
        self.values = {
            "profile_id": self.profile.pk,
            "operation_id": uuid4(),
            "reason": TestProfileReport.Reason.IMPERSONATION,
            "details": "Synthetic report details.",
            "contact_email": "reporter@example.com",
        }

    def create_report(self, **changes):
        return create_test_profile_report(**{**self.values, **changes})

    def test_supported_reasons_are_saved_and_matching_retry_is_idempotent(self):
        for reason in TestProfileReport.Reason:
            with self.subTest(reason=reason):
                report = self.create_report(operation_id=uuid4(), reason=reason)
                retry = self.create_report(
                    operation_id=report.operation_id,
                    reason=reason,
                    contact_email="reporter@EXAMPLE.COM",
                )
                self.assertEqual(report.pk, retry.pk)
                self.assertEqual(report.reason, reason)
                self.assertEqual(report.contact_email, "reporter@example.com")
        self.assertEqual(TestProfileReport.objects.count(), 4)

    def test_changed_retry_does_not_overwrite_the_report(self):
        report = self.create_report()
        other_profile = Profile.objects.create(owner=self.owner)
        for change in (
            {"profile_id": other_profile.pk},
            {"reason": TestProfileReport.Reason.OTHER},
            {"details": "Different synthetic details."},
            {"contact_email": "other@example.com"},
        ):
            with self.subTest(change=change), self.assertRaises(ReportConflict):
                self.create_report(**change)
        report.refresh_from_db()
        self.assertEqual(report.profile_id, self.profile.pk)
        self.assertEqual(report.reason, TestProfileReport.Reason.IMPERSONATION)
        self.assertEqual(report.details, self.values["details"])
        self.assertEqual(report.contact_email, self.values["contact_email"])
        self.assertEqual(TestProfileReport.objects.count(), 1)

    def test_invalid_input_is_rejected_without_a_report(self):
        for change in (
            {"reason": "unknown"},
            {"reason": ""},
            {"reason": None},
            {"details": ""},
            {"details": "  "},
            {"details": None},
            {"details": "x" * 10001},
            {"contact_email": "not-an-email"},
            {"contact_email": "person@real-domain.com"},
        ):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                self.create_report(**change)
        for change in ({"profile_id": "not-a-uuid"}, {"operation_id": "not-a-uuid"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.create_report(**change)
        with self.assertRaises(ReportConflict):
            self.create_report(profile_id=uuid4())
        self.assertFalse(TestProfileReport.objects.exists())

    def test_details_accept_the_maximum_length(self):
        report = self.create_report(details="x" * 10000)
        self.assertEqual(len(report.details), 10000)

    def test_database_failure_does_not_return_a_saved_report(self):
        with patch.object(TestProfileReport.objects, "get_or_create", side_effect=DatabaseError):
            with self.assertRaises(DatabaseError):
                self.create_report()
        self.assertFalse(TestProfileReport.objects.exists())

    def test_database_rejects_unknown_reasons(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            TestProfileReport.objects.create(
                profile=self.profile, operation_id=uuid4(), reason="unknown",
                details="Synthetic details", contact_email="reporter@example.com",
            )
        self.assertFalse(TestProfileReport.objects.exists())


class ProfileReportConfigurationTests(SimpleTestCase):
    def test_flag_is_disabled_by_default_and_rejects_invalid_values(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(profile_report_test_enabled())
        with patch.dict(os.environ, {"ABOUTS_PROFILE_REPORT_TEST_ENABLED": "1"}, clear=True):
            self.assertTrue(profile_report_test_enabled())
        with patch.dict(os.environ, {"ABOUTS_PROFILE_REPORT_TEST_ENABLED": "true"}, clear=True):
            with self.assertRaises(ImproperlyConfigured):
                profile_report_test_enabled()


@override_settings(ABOUTS_PROFILE_REPORT_TEST_ENABLED=True, ABOUTS_CUSTOMER_SIGN_IN_ENABLED=True)
class TestProfileReportReviewTests(TestCase):
    def setUp(self):
        self.profile = Profile.objects.create(owner=Account.objects.create())
        self.report = create_test_profile_report(
            profile_id=self.profile.pk, operation_id=uuid4(),
            reason=TestProfileReport.Reason.IMPERSONATION,
            details="Synthetic <script>report</script>", contact_email="reporter@example.com",
        )
        self.list_url = reverse("test-profile-report-list")
        self.detail_url = reverse("test-profile-report-detail", args=[self.report.pk])
        self.reviewer = get_user_model().objects.create_user(
            username="synthetic-reviewer", is_staff=True
        )
        permission = Permission.objects.get(
            content_type__app_label="core", codename="view_testprofilereport"
        )
        self.reviewer.user_permissions.add(permission)

    def test_review_requires_active_staff_with_explicit_permission(self):
        self.assertRedirects(self.client.get(self.list_url), reverse("sign-in"))
        user = get_user_model().objects.create_user(username="synthetic-other")
        permission = Permission.objects.get(
            content_type__app_label="core", codename="view_testprofilereport"
        )
        user.user_permissions.add(permission)
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("account")), self.list_url)
        unpermitted = get_user_model().objects.create_user(
            username="synthetic-unpermitted", is_staff=True
        )
        self.client.force_login(unpermitted)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)
        self.client.force_login(self.reviewer)
        self.assertContains(self.client.get(reverse("account")), self.list_url)
        self.assertEqual(self.client.get(self.list_url).status_code, 200)
        self.reviewer.is_active = False
        self.reviewer.save(update_fields=["is_active"])
        self.client.force_login(self.reviewer)
        self.assertRedirects(self.client.get(self.list_url), reverse("sign-in"))

    def test_owner_cannot_review_their_own_report_even_with_permission(self):
        own_profile = Profile.objects.create(owner=Account.objects.create(user=self.reviewer))
        own_report = create_test_profile_report(
            profile_id=own_profile.pk, operation_id=uuid4(),
            reason=TestProfileReport.Reason.OTHER,
            details="Synthetic private report", contact_email="owner-test@example.com",
        )
        self.client.force_login(self.reviewer)
        listing = self.client.get(self.list_url)
        self.assertContains(listing, str(self.report.pk))
        self.assertNotContains(listing, str(own_report.pk))
        own_detail = self.client.get(reverse("test-profile-report-detail", args=[own_report.pk]))
        self.assertNotContains(own_detail, "owner-test@example.com", status_code=404)
        self.assertNotContains(own_detail, "Synthetic private report", status_code=404)
        self.assertIn("no-store", own_detail.headers["Cache-Control"])
        self.assertEqual(own_detail.headers["X-Robots-Tag"], "noindex, nofollow")
        self.reviewer.is_superuser = True
        self.reviewer.save(update_fields=["is_superuser"])
        self.client.force_login(self.reviewer)
        self.assertNotContains(self.client.get(self.list_url), str(own_report.pk))
        self.assertEqual(
            self.client.get(reverse("test-profile-report-detail", args=[own_report.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("test-profile-report-detail", args=[uuid4()])).status_code, 404
        )

    def test_detail_is_private_and_escapes_report_content(self):
        self.client.force_login(self.reviewer)
        listing = self.client.get(self.list_url)
        self.assertContains(listing, str(self.report.pk))
        self.assertNotContains(listing, "reporter@example.com")
        self.assertNotContains(listing, "Synthetic")
        detail = self.client.get(self.detail_url)
        self.assertContains(detail, "reporter@example.com")
        self.assertContains(detail, "Synthetic &lt;script&gt;report&lt;/script&gt;")
        self.assertNotContains(detail, "Synthetic <script>report</script>")
        self.assertIn("no-store", detail.headers["Cache-Control"])
        self.assertEqual(detail.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(detail.headers["Referrer-Policy"], "same-origin")
        self.assertEqual(self.client.post(self.detail_url).status_code, 405)

    def test_inbox_paginates_without_disclosing_report_details(self):
        TestProfileReport.objects.bulk_create(
            [
                TestProfileReport(
                    profile=self.profile, operation_id=uuid4(),
                    reason=TestProfileReport.Reason.OTHER,
                    details=f"Synthetic report {index}", contact_email="reporter@example.com",
                )
                for index in range(51)
            ]
        )
        TestProfileReport.objects.update(created_at=timezone.now())
        self.client.force_login(self.reviewer)
        first = self.client.get(self.list_url)
        first_ids = {item.report_id for item in first.context["page"].records}
        self.assertEqual(len(first_ids), 50)
        self.assertNotContains(first, "reporter@example.com")
        second = self.client.get(first.context["next_url"])
        second_ids = {item.report_id for item in second.context["page"].records}
        self.assertEqual(len(second_ids), 2)
        self.assertTrue(first_ids.isdisjoint(second_ids))
        self.assertIsNone(second.context["next_url"])
        self.assertEqual(self.client.get(self.list_url, {"before": "invalid"}).status_code, 400)

    def test_database_outages_return_generic_private_responses(self):
        self.client.force_login(self.reviewer)
        for url, target in (
            (self.list_url, "core.profile_report_views.list_test_profile_reports"),
            (self.detail_url, "core.profile_report_views.get_test_profile_report"),
            (self.list_url, "django.contrib.auth.middleware.get_user"),
            (self.list_url, "core.profile_report_views.render"),
        ):
            with self.subTest(target=target), self.assertLogs("core.profile_report_views", level="ERROR") as logs:
                with patch(target, side_effect=DatabaseError("synthetic private database detail")):
                    response = self.client.get(url)
                self.assertContains(response, "temporarily unavailable", status_code=503)
                self.assertNotContains(response, "reporter@example.com", status_code=503)
                self.assertNotContains(response, "synthetic private database detail", status_code=503)
                self.assertNotIn("synthetic private database detail", " ".join(logs.output))
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")

    @override_settings(ABOUTS_PROFILE_REPORT_TEST_ENABLED=False)
    def test_disabled_review_has_no_routes_or_account_link(self):
        self.client.force_login(self.reviewer)
        for url in (self.list_url, self.detail_url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 404)
            self.assertIn("no-store", response.headers["Cache-Control"])
            self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertNotContains(self.client.get(reverse("account")), self.list_url)

    @override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False)
    def test_review_requires_customer_sign_in_feature(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 404)
        self.assertEqual(self.client.get(self.detail_url).status_code, 404)


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class TestProfileReportConcurrencyTests(TransactionTestCase):
    def run_concurrent_reports(self, submissions):
        barrier = Barrier(2)
        operation_id = uuid4()

        def create(submission):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    report = create_test_profile_report(
                        operation_id=operation_id, reason=TestProfileReport.Reason.OTHER,
                        contact_email="reporter@example.com", **submission,
                    )
                    return "saved", report.pk
                except ReportConflict:
                    return "conflict", None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create, submission) for submission in submissions]
            return [future.result(timeout=30) for future in futures]

    def test_matching_concurrent_retries_save_one_report(self):
        profile = Profile.objects.create(owner=Account.objects.create())
        submission = {"profile_id": profile.pk, "details": "Synthetic report"}
        first, second = self.run_concurrent_reports([submission, submission])
        self.assertEqual(first[0], "saved")
        self.assertEqual(first, second)
        self.assertEqual(TestProfileReport.objects.count(), 1)

    def test_conflicting_concurrent_retries_save_only_one_report(self):
        owner = Account.objects.create()
        profiles = [Profile.objects.create(owner=owner) for _ in range(2)]
        outcomes = self.run_concurrent_reports([
            {"profile_id": profiles[0].pk, "details": "Synthetic first report"},
            {"profile_id": profiles[1].pk, "details": "Synthetic second report"},
        ])
        self.assertCountEqual([status for status, _ in outcomes], ["saved", "conflict"])
        self.assertEqual(TestProfileReport.objects.count(), 1)
