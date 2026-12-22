from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pyotp
from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import Client, TestCase, override_settings

from core.models import Account, ContactRequest, Draft, Profile
from identity.authenticator import begin_authenticator_enrollment, confirm_authenticator
from identity.email_verification import normalize_email
from identity.models import SignInLockoutNotice, VerifiedEmail


TEST_KEY = Fernet.generate_key().decode("ascii")
TEST_SECRET = "A" * 32
TEST_PASSWORD = "Synthetic!Passphrase2026"
TEST_ADDRESS = "synthetic@example.com"
TEST_AT = datetime.now(timezone.utc).replace(second=0, microsecond=0)


@override_settings(
    ABOUTS_CUSTOMER_SIGN_IN_ENABLED=True,
    ABOUTS_MFA_ENCRYPTION_KEY=TEST_KEY,
)
class CustomerSignInTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="synthetic", password=TEST_PASSWORD, is_active=True
        )
        self.account = Account.objects.create(user=self.user)
        VerifiedEmail.objects.create(
            account=self.account,
            address=TEST_ADDRESS,
            address_key=TEST_ADDRESS,
            verified_at=TEST_AT,
        )
        self.totp = pyotp.TOTP(TEST_SECRET)
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            begin_authenticator_enrollment(account=self.account)
        with patch("django.utils.timezone.now", return_value=TEST_AT):
            confirm_authenticator(account=self.account, code=self.totp.at(TEST_AT))
        self.sign_in_at = TEST_AT + timedelta(seconds=30)

    def sign_in(self, *, address=TEST_ADDRESS, password=TEST_PASSWORD, code=None):
        return self.client.post(
            "/account/sign-in/",
            {
                "email": address,
                "password": password,
                "authenticator_code": code or self.totp.at(self.sign_in_at),
            },
        )

    def test_sign_in_requires_all_three_factors_and_sets_session(self):
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            response = self.sign_in()
        self.assertIn("_auth_user_id", response.wsgi_request.session)
        self.assertIn("sessionid", response.cookies)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertRedirects(response, "/account/")
        account_response = self.client.get("/account/")
        self.assertEqual(account_response.status_code, 200)
        self.assertContains(account_response, "You are signed in.")
        self.assertContains(account_response, "/account/draft/")

    def test_sign_in_accepts_a_verified_international_email(self):
        address = "\u03b4\u03bf\u03ba\u03b9\u03bc\u03ae@b\u00fccher.example"
        normalized, key = normalize_email(address)
        VerifiedEmail.objects.filter(account=self.account).update(address=normalized, address_key=key)
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            response = self.sign_in(address=address)
        self.assertRedirects(response, "/account/")
        self.assertIn("_auth_user_id", self.client.session)

    def test_signed_in_user_can_save_a_private_draft(self):
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            self.sign_in()
        response = self.client.post(
            "/account/draft/",
            {
                "action": "create",
                "profile_type": "general",
                "template_slug": "general-simple",
                "title": "Synthetic profile",
                "role_or_category": "",
                "description": "A test description",
                "custom_text": "",
            },
        )
        self.assertRedirects(response, "/account/draft/")
        draft = Draft.objects.get(owner=self.account)
        self.assertEqual(draft.template_slug, "general-simple")
        self.assertEqual(draft.content["title"], "Synthetic profile")

    def test_signed_in_user_can_open_an_owned_contact_request(self):
        profile = Profile.objects.create(owner=self.account)
        contact = ContactRequest.objects.create(
            profile=profile, operation_id=uuid4(), visitor_name="Synthetic visitor",
            visitor_email="synthetic@example.com", message="Synthetic message",
        )
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            self.sign_in()
        response = self.client.get(f"/account/contacts/{contact.pk}/")
        self.assertContains(response, "Synthetic message")

    def test_signed_in_user_can_open_test_ticket_form(self):
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            self.sign_in()
        response = self.client.get("/account/support/new/")
        self.assertContains(response, "synthetic@example.com")
        self.assertContains(response, "not sent to a support team")

    def test_bad_password_or_missing_verified_email_has_same_generic_failure(self):
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            bad_password = self.sign_in(password="Wrong!Passphrase")
            unknown_email = self.sign_in(address="unknown@example.com")
        self.assertEqual(bad_password.status_code, 200)
        self.assertEqual(unknown_email.status_code, 200)
        self.assertContains(bad_password, "Email, password, or authenticator code was not accepted.")
        self.assertContains(unknown_email, "Email, password, or authenticator code was not accepted.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_failed_sign_in_does_not_render_the_authenticator_code_again(self):
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            response = self.sign_in(password="Wrong!Passphrase", code="123456")
        self.assertContains(response, "Email, password, or authenticator code was not accepted.")
        self.assertNotContains(response, 'value="123456"')
        invalid = self.sign_in(code="bad123")
        self.assertNotContains(invalid, 'value="bad123"')

    def test_validation_errors_link_to_affected_fields(self):
        response = self.sign_in(address="invalid", code="bad123")
        self.assertContains(response, 'id="sign-in-errors"')
        self.assertContains(response, 'role="group" aria-labelledby="sign-in-errors-title"')
        self.assertContains(response, 'href="#id_email"')
        self.assertContains(response, 'href="#id_authenticator_code"')
        self.assertNotContains(response, 'value="bad123"')

    def test_sign_in_rejects_replayed_authenticator_code(self):
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            first = self.sign_in()
            self.client.post("/account/sign-out/")
            replay = self.sign_in()
        self.assertEqual(first.status_code, 302)
        self.assertEqual(replay.status_code, 200)
        self.assertContains(replay, "Email, password, or authenticator code was not accepted.")

    def test_account_lockout_blocks_sign_in_until_the_window_expires(self):
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            for _ in range(5):
                response = self.sign_in(password="Wrong!Passphrase")
                self.assertContains(response, "Email, password, or authenticator code was not accepted.")
            blocked = self.sign_in()
        self.assertContains(blocked, "Email, password, or authenticator code was not accepted.")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(SignInLockoutNotice.objects.filter(lockout__account=self.account).count(), 1)

        after_lockout = self.sign_in_at + timedelta(minutes=30)
        with patch("django.utils.timezone.now", return_value=after_lockout):
            accepted = self.sign_in(code=self.totp.at(after_lockout))
        self.assertEqual(accepted.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    def test_database_failure_reports_unavailable_without_starting_a_session(self):
        with self.assertLogs("core.views", level="ERROR"):
            with patch(
                "core.views.authenticate_verified_email_password_and_authenticator",
                side_effect=DatabaseError("synthetic"),
            ):
                response = self.sign_in()
        self.assertContains(response, "Sign-in is temporarily unavailable", status_code=503)
        self.assertContains(response, 'id="sign-in-errors"', status_code=503)
        self.assertNotContains(response, TEST_PASSWORD, status_code=503)
        self.assertNotContains(response, 'name="authenticator_code"', status_code=503)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertIn("no-store", response.headers["Cache-Control"])
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            retry = self.sign_in()
        self.assertEqual(retry.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    def test_sign_out_requires_post_and_clears_session(self):
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            self.sign_in()
        self.assertEqual(self.client.get("/account/sign-out/").status_code, 405)
        response = self.client.post("/account/sign-out/")
        self.assertRedirects(response, "/account/sign-in/")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_sign_out_remains_available_to_clear_sessions_when_sign_in_is_disabled(self):
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            self.sign_in()
        with override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False):
            response = self.client.post("/account/sign-out/")
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_csrf_is_required_for_sign_in(self):
        client = Client(enforce_csrf_checks=True)
        with patch("identity.authenticator.pyotp.random_base32", return_value=TEST_SECRET):
            response = client.get("/account/sign-in/")
        token = response.cookies["csrftoken"].value
        data = {
            "email": TEST_ADDRESS,
            "password": TEST_PASSWORD,
            "authenticator_code": self.totp.at(self.sign_in_at),
        }
        rejected = client.post("/account/sign-in/", data)
        self.assertEqual(rejected.status_code, 403)
        with patch("django.utils.timezone.now", return_value=self.sign_in_at):
            accepted = client.post(
                "/account/sign-in/", data, HTTP_X_CSRFTOKEN=token
            )
        self.assertEqual(accepted.status_code, 302)


class CustomerSignInDisabledTests(TestCase):
    @override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False)
    def test_sign_in_is_not_exposed_by_default(self):
        self.assertEqual(self.client.get("/account/sign-in/").status_code, 404)
        self.assertEqual(self.client.get("/account/").status_code, 404)
        self.assertEqual(self.client.post("/account/sign-out/").status_code, 302)
