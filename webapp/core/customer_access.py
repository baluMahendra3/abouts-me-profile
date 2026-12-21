from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import Http404

from core.models import Account


def customer_account(request):
    if not settings.ABOUTS_CUSTOMER_SIGN_IN_ENABLED:
        raise Http404("Customer tools are not available.")
    if not request.user.is_authenticated:
        return None
    owner = Account.objects.filter(user=request.user).first()
    if owner is None:
        raise PermissionDenied("This account cannot access customer tools.")
    return owner


def private_response(response):
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "same-origin"
    return response
