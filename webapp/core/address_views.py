import logging

from django.conf import settings
from django.db import DatabaseError
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from core.address import ProfileAddressForm
from core.address_reservations import address_is_available


logger = logging.getLogger(__name__)


@never_cache
@require_http_methods(["GET", "POST"])
def address_format(request):
    form = ProfileAddressForm(request.POST if request.method == "POST" else None)
    checked_name = None
    available = None
    availability_error = False
    status = 200
    if request.method == "POST" and form.is_valid():
        checked_name = form.cleaned_data["name"]
        if settings.ABOUTS_ADDRESS_AVAILABILITY_ENABLED:
            try:
                available = address_is_available(checked_name)
            except DatabaseError:
                logger.error("Address availability check failed due to a database error.")
                availability_error = True
                status = 503
    return render(
        request,
        "core/address.html",
        {
            "form": form,
            "checked_name": checked_name,
            "availability_enabled": settings.ABOUTS_ADDRESS_AVAILABILITY_ENABLED,
            "available": available,
            "availability_error": availability_error,
        },
        status=status,
    )


@never_cache
@require_POST
def address_availability(request):
    if not settings.ABOUTS_ADDRESS_AVAILABILITY_ENABLED:
        raise Http404("Address availability is not available.")
    form = ProfileAddressForm(request.POST)
    if not form.is_valid():
        response = JsonResponse(
            {"status": "invalid", "errors": list(form.errors.get("name", []))}, status=400
        )
    else:
        name = form.cleaned_data["name"]
        try:
            available = address_is_available(name)
        except DatabaseError:
            logger.error("Address availability check failed due to a database error.")
            response = JsonResponse({"status": "error"}, status=503)
        else:
            response = JsonResponse(
                {"status": "not_reserved" if available else "reserved", "name": name}
            )
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response
