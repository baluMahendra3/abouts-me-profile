from django.conf import settings


def customer_sign_in(request):
    return {
        "customer_sign_in_enabled": settings.ABOUTS_CUSTOMER_SIGN_IN_ENABLED,
    }
