from django.test import SimpleTestCase

from core.profile_content import EconomyProfileContentForm


class EconomyProfileContentTests(SimpleTestCase):
    def test_incomplete_draft_is_allowed_for_each_profile_type(self):
        for profile_type in ("professional", "business", "general"):
            with self.subTest(profile_type=profile_type):
                form = EconomyProfileContentForm({"profile_type": profile_type})
                self.assertTrue(form.is_valid(), form.errors)

    def test_completed_profiles_require_fields_by_type(self):
        for profile_type in ("professional", "business", "general"):
            with self.subTest(profile_type=profile_type):
                form = EconomyProfileContentForm(
                    {"profile_type": profile_type}, require_complete=True
                )
                self.assertFalse(form.is_valid())
                self.assertIn("title", form.errors)
                self.assertIn("description", form.errors)
                self.assertEqual(
                    "role_or_category" in form.errors,
                    profile_type in ("professional", "business"),
                )

        for profile_type in ("professional", "business", "general"):
            with self.subTest(profile_type=profile_type):
                form = EconomyProfileContentForm(
                    {
                        "profile_type": profile_type,
                        "title": "Title",
                        "role_or_category": "Role",
                        "description": "Description",
                    },
                    require_complete=True,
                )
                self.assertTrue(form.is_valid(), form.errors)

    def test_required_fields_reject_whitespace_without_trimming_content(self):
        form = EconomyProfileContentForm(
            {
                "profile_type": "professional",
                "title": "  A title  ",
                "role_or_category": "   ",
                "description": "Description",
            },
            require_complete=True,
        )
        self.assertFalse(form.is_valid())
        self.assertEqual(form.cleaned_data["title"], "  A title  ")
        self.assertIn("role_or_category", form.errors)

    def test_length_limits_count_spaces_in_drafts_and_completed_content(self):
        limits = {
            "title": 100,
            "role_or_category": 100,
            "description": 500,
            "custom_text": 2000,
        }
        for require_complete in (False, True):
            for field, limit in limits.items():
                with self.subTest(require_complete=require_complete, field=field):
                    content = {
                        "profile_type": "professional",
                        "title": "Title",
                        "role_or_category": "Role",
                        "description": "Description",
                        field: "x" * (limit - 1) + " ",
                    }
                    form = EconomyProfileContentForm(
                        content, require_complete=require_complete
                    )
                    self.assertTrue(form.is_valid(), form.errors)
                    self.assertEqual(len(form.cleaned_data[field]), limit)
                    content[field] += " "
                    form = EconomyProfileContentForm(
                        content, require_complete=require_complete
                    )
                    self.assertFalse(form.is_valid())
                    self.assertIn(field, form.errors)

    def test_invalid_or_missing_profile_type_is_rejected(self):
        for profile_type in ("", "unknown"):
            with self.subTest(profile_type=profile_type):
                form = EconomyProfileContentForm({"profile_type": profile_type})
                self.assertFalse(form.is_valid())
                self.assertIn("profile_type", form.errors)
