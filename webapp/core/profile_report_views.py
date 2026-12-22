import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.http import (
    HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, HttpResponseNotFound,
)
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.customer_access import private_response
from core.models import TestProfileReport
from core.profile_reports import ReportCursor, get_test_profile_report, list_test_profile_reports
from core.web_pagination import next_page_url, read_page_cursor


logger = logging.getLogger(__name__)


def _report_staff_access(request):
    if not (
        settings.ABOUTS_PROFILE_REPORT_TEST_ENABLED
        and settings.ABOUTS_CUSTOMER_SIGN_IN_ENABLED
    ):
        return HttpResponseNotFound("Test profile reports are not available.")
    if not request.user.is_authenticated:
        return redirect("sign-in")
    if not (
        request.user.is_active
        and request.user.is_staff
        and request.user.has_perm("core.view_testprofilereport")
    ):
        return HttpResponseForbidden("Test profile-report access denied.")
    return None


def _reports_unavailable():
    return private_response(
        HttpResponse("Test profile reports are temporarily unavailable. Try again later.", status=503)
    )


@never_cache
@require_http_methods(["GET"])
def test_profile_report_list(request):
    try:
        denied = _report_staff_access(request)
        if denied is not None:
            return private_response(denied)
        try:
            cursor = read_page_cursor(request.GET)
        except ValidationError:
            return private_response(HttpResponseBadRequest("Invalid report cursor."))
        before = (
            ReportCursor(created_at=cursor.created_at, report_id=cursor.record_id)
            if cursor is not None else None
        )
        page = list_test_profile_reports(reviewer_id=request.user.pk, before=before)
        next_url = (
            next_page_url(
                "test-profile-report-list", page.next_cursor.created_at, page.next_cursor.report_id
            )
            if page.next_cursor is not None else None
        )
        return private_response(
            render(
                request, "core/test_profile_report_list.html",
                {"page": page, "next_url": next_url},
            )
        )
    except DatabaseError:
        logger.error("Test profile-report list failed due to a database error.")
        return _reports_unavailable()


@never_cache
@require_http_methods(["GET"])
def test_profile_report_detail(request, report_id):
    try:
        denied = _report_staff_access(request)
        if denied is not None:
            return private_response(denied)
        try:
            report = get_test_profile_report(reviewer_id=request.user.pk, report_id=report_id)
        except TestProfileReport.DoesNotExist:
            return private_response(HttpResponseNotFound("Test profile report not found."))
        return private_response(
            render(request, "core/test_profile_report_detail.html", {"report": report})
        )
    except DatabaseError:
        logger.error("Test profile-report lookup failed due to a database error.")
        return _reports_unavailable()
