from django.conf import settings
from django.shortcuts import render
from django.utils.cache import add_never_cache_headers


class MaintenanceModeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not settings.ABOUTS_MAINTENANCE_MODE:
            return self.get_response(request)
        if settings.ABOUTS_HEALTH_ENDPOINTS_ENABLED and request.path_info == "/_health/live/":
            return self.get_response(request)
        request.get_host()
        response = render(request, "core/service_unavailable.html", status=503)
        add_never_cache_headers(response)
        response["X-Frame-Options"] = "DENY"
        return response
