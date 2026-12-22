from django.conf import settings


def customer_sign_in(request):
    return {
        "customer_sign_in_enabled": settings.ABOUTS_CUSTOMER_SIGN_IN_ENABLED,
        "guest_support_test_enabled": settings.ABOUTS_GUEST_SUPPORT_TEST_ENABLED,
        "feedback_test_enabled": settings.ABOUTS_FEEDBACK_TEST_ENABLED,
        "profile_report_test_enabled": settings.ABOUTS_PROFILE_REPORT_TEST_ENABLED,
    }
