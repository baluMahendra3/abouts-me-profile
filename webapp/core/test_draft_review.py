from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.urls import reverse

from core.drafts import create_draft, set_draft_desired_address
from core.models import Account, Draft, Profile, ProfileAddress, ProfileSnapshot


@override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=True, ABOUTS_ADDRESS_AVAILABILITY_ENABLED=False)
class DraftReviewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="synthetic-review-owner")
        self.owner = Account.objects.create(user=self.user)
        self.client.force_login(self.user)
        self.url = reverse("draft-review")
        self.content = {
            "profile_type": "general",
            "title": "Synthetic title",
            "role_or_category": "",
            "description": "Synthetic description",
            "custom_text": "",
        }

    def test_missing_draft_redirects_without_creating_one(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("draft-editor"))
        self.assertFalse(Draft.objects.filter(owner=self.owner).exists())

    def test_incomplete_content_and_address_are_explained(self):
        draft = create_draft(owner=self.owner, content={"profile_type": "general"})
        response = self.client.get(self.url)
        self.assertContains(response, "Content needs attention")
        self.assertContains(response, "Choose a template.")
        self.assertContains(response, f'{reverse("draft-editor")}#id_title')
        self.assertContains(response, f'{reverse("draft-editor")}#id_template_slug')
        self.assertContains(response, "Choose an address before publication")
        self.assertContains(response, f'{reverse("draft-editor")}#id_desired_address')
        self.assertContains(response, "This review does not publish or reserve anything.")
        draft.refresh_from_db()
        self.assertEqual(draft.revision, 0)
        self.assertFalse(ProfileAddress.objects.exists())
        self.assertFalse(ProfileSnapshot.objects.exists())
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertContains(self.client.get(reverse("draft-editor")), self.url)

    def test_valid_content_and_address_do_not_imply_publication_readiness(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        revision = set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="Free-Name"
        )
        response = self.client.get(self.url)
        self.assertContains(response, "Content checks passed")
        self.assertContains(response, "Address format is valid")
        self.assertContains(response, "Availability and reservation were not checked")
        self.assertContains(response, "Mobile verification, payment and publication are not implemented")
        draft.refresh_from_db()
        self.assertEqual(draft.revision, revision)
        self.assertFalse(ProfileAddress.objects.exists())
        self.assertFalse(ProfileSnapshot.objects.exists())

    def test_incomplete_address_is_reported_without_discarding_it(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        set_draft_desired_address(owner=self.owner, draft_id=draft.pk, expected_revision=0, name="MY-")
        response = self.client.get(self.url)
        self.assertContains(response, "Address needs attention")
        self.assertContains(response, "Ensure this value has at least 5 characters")
        self.assertContains(response, f'{reverse("draft-editor")}#id_desired_address')
        draft.refresh_from_db()
        self.assertEqual(draft.desired_address, "my-")

    @override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=True)
    def test_non_ascii_address_is_reported_without_discarding_or_checking_it(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="\u212aabcd"
        )
        with patch("core.draft_views.draft_address_reservation_status") as availability:
            response = self.client.get(self.url)
        availability.assert_not_called()
        self.assertContains(response, "Address needs attention")
        self.assertContains(response, f'{reverse("draft-editor")}#id_desired_address')
        draft.refresh_from_db()
        self.assertEqual(draft.desired_address, "\u212aabcd")
        self.assertFalse(ProfileAddress.objects.exists())

    @override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=True)
    def test_available_address_is_only_a_point_in_time_check(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="free-name"
        )
        response = self.client.get(self.url)
        self.assertContains(response, "Address format is valid.")
        self.assertContains(response, "not currently reserved")
        self.assertContains(response, "point-in-time check, not a reservation")
        self.assertFalse(ProfileAddress.objects.exists())
        draft.refresh_from_db()
        self.assertEqual(draft.revision, 1)

    @override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=True)
    def test_address_reserved_for_the_target_profile_is_recognized(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        profile = Profile.objects.create(owner=self.owner)
        ProfileAddress.objects.create(profile=profile, name="taken-name")
        draft.target_profile = profile
        draft.save(update_fields=["target_profile"])
        set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="taken-name"
        )
        response = self.client.get(self.url)
        self.assertContains(response, "already reserved for this profile")
        self.assertEqual(ProfileAddress.objects.count(), 1)

    @override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=True)
    def test_address_reserved_by_another_profile_does_not_reveal_its_owner(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        other_profile = Profile.objects.create(owner=Account.objects.create())
        ProfileAddress.objects.create(profile=other_profile, name="taken-name")
        draft.target_profile = other_profile
        draft.save(update_fields=["target_profile"])
        set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="taken-name"
        )
        response = self.client.get(self.url)
        self.assertContains(response, "This address is reserved.")
        self.assertNotContains(response, "already reserved for this profile")
        self.assertNotContains(response, str(other_profile.owner_id))

    def test_availability_is_not_checked_when_disabled(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="free-name"
        )
        with patch("core.draft_views.draft_address_reservation_status") as availability:
            response = self.client.get(self.url)
        availability.assert_not_called()
        self.assertContains(response, "Availability and reservation were not checked.")

    @override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=True)
    def test_invalid_address_does_not_trigger_availability_check(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="my-"
        )
        with patch("core.draft_views.draft_address_reservation_status") as availability:
            response = self.client.get(self.url)
        availability.assert_not_called()
        self.assertContains(response, "Address needs attention")

    @override_settings(ABOUTS_ADDRESS_AVAILABILITY_ENABLED=True)
    def test_availability_database_error_is_explicit(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        set_draft_desired_address(
            owner=self.owner, draft_id=draft.pk, expected_revision=0, name="free-name"
        )
        with self.assertLogs("core.draft_views", level="ERROR"):
            with patch("core.draft_views.draft_address_reservation_status", side_effect=DatabaseError):
                response = self.client.get(self.url)
        self.assertContains(response, "Address availability could not be checked", status_code=503)
        self.assertNotContains(response, "not currently reserved", status_code=503)
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_existing_profile_without_new_choice_is_not_told_to_choose_a_new_address(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        draft.target_profile = Profile.objects.create(owner=self.owner)
        draft.save(update_fields=["target_profile"])
        response = self.client.get(self.url)
        self.assertContains(response, "No new address choice is saved")
        self.assertNotContains(response, "Choose an address before publication")

    def test_review_uses_session_owner_and_is_read_only(self):
        draft = create_draft(owner=self.owner, content=self.content, template_slug="general-simple")
        other_user = get_user_model().objects.create_user(username="synthetic-other")
        Account.objects.create(user=other_user)
        self.client.force_login(other_user)
        response = self.client.get(self.url, {"draft_id": str(draft.pk)})
        self.assertRedirects(response, reverse("draft-editor"))
        self.assertEqual(self.client.post(self.url).status_code, 405)
        draft.refresh_from_db()
        self.assertEqual(draft.revision, 0)

    def test_authentication_and_linked_account_are_required(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), reverse("sign-in"))
        unlinked = get_user_model().objects.create_user(username="synthetic-unlinked-review")
        self.client.force_login(unlinked)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    @override_settings(ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False)
    def test_review_is_disabled_with_customer_signin(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)
