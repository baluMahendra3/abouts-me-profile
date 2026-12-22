from django.conf import settings
from django.core.checks import Error, Tags, register


@register(Tags.security, deploy=True)
def release_readiness_checks(app_configs, **kwargs):
    errors = [
        Error(
            "Release 1 is not launch-ready: signup, payment and publication are incomplete.",
            hint="Complete the release gates and independently review deployment readiness.",
            id="abouts.E001",
        )
    ]
    for enabled, identifier, message in (
        (
            settings.ABOUTS_CUSTOMER_SIGN_IN_ENABLED,
            "abouts.E002",
            "Development customer sign-in and account tools are enabled.",
        ),
        (
            settings.ABOUTS_ADDRESS_AVAILABILITY_ENABLED,
            "abouts.E003",
            "Development address availability checks are enabled.",
        ),
        (
            settings.ABOUTS_GUEST_SUPPORT_TEST_ENABLED,
            "abouts.E004",
            "Guest test-ticket creation is enabled.",
        ),
        (
            settings.ABOUTS_FEEDBACK_TEST_ENABLED,
            "abouts.E005",
            "Test feedback collection is enabled.",
        ),
        (
            settings.ABOUTS_PROFILE_REPORT_TEST_ENABLED,
            "abouts.E006",
            "Test profile-report review is enabled.",
        ),
    ):
        if enabled:
            errors.append(Error(message, hint="Disable this development-only feature.", id=identifier))
    return errors
