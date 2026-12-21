import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import Http404, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


logger = logging.getLogger(__name__)


def _health_response(status, *, code=200):
    response = JsonResponse({"status": status}, status=code)
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


def _require_health_endpoints():
    if not settings.ABOUTS_HEALTH_ENDPOINTS_ENABLED:
        raise Http404("Health endpoints are not available.")


@never_cache
@require_safe
def liveness(request):
    _require_health_endpoints()
    request.get_host()
    return _health_response("live")


@never_cache
@require_safe
def database_connectivity(request):
    _require_health_endpoints()
    request.get_host()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            result = cursor.fetchone()
    except DatabaseError:
        logger.error("Database connectivity check failed.")
        return _health_response("unavailable", code=503)
    if result != (1,):
        logger.error("Database connectivity check returned an unexpected result.")
        return _health_response("unavailable", code=503)
    return _health_response("available")
