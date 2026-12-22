import logging
from uuid import uuid4

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.customer_access import private_response
from core.feedback import (
    FeedbackConflict,
    FeedbackCursor,
    create_test_feedback,
    get_test_feedback,
    list_test_feedback,
    validate_synthetic_message,
    validate_synthetic_name,
)
from core.models import TestFeedback
from core.synthetic_inputs import normalize_synthetic_email
from core.web_pagination import next_page_url, read_page_cursor


logger = logging.getLogger(__name__)


class TestFeedbackForm(forms.Form):
    operation_id = forms.UUIDField(
        widget=forms.HiddenInput,
        error_messages={
            "required": "Feedback reference is missing. Copy your details and open a new form.",
            "invalid": "Feedback reference is invalid. Copy your details and open a new form.",
        },
    )
    name = forms.CharField(
        max_length=100, strip=False, label="Synthetic name",
        help_text="Start with Synthetic or Example. Do not enter a real name.",
    )
    contact_email = forms.CharField(
        max_length=254, label="Synthetic contact email",
        widget=forms.TextInput(attrs={"autocomplete": "off", "inputmode": "email"}),
        help_text="Use an address at example.com, example.org or example.net. No email is sent.",
    )
    message = forms.CharField(
        max_length=10000, strip=False, label="Synthetic feedback",
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text="Do not enter real personal information, passwords or payment details.",
    )

    def clean_name(self):
        return validate_synthetic_name(self.cleaned_data["name"])

    def clean_contact_email(self):
        return normalize_synthetic_email(self.cleaned_data["contact_email"])

    def clean_message(self):
        return validate_synthetic_message(self.cleaned_data["message"])


def _feedback_staff_access(request):
    if not settings.ABOUTS_FEEDBACK_TEST_ENABLED or not settings.ABOUTS_CUSTOMER_SIGN_IN_ENABLED:
        raise Http404("Test feedback review is not available.")
    if not request.user.is_authenticated:
        return redirect("sign-in")
    if not (
        request.user.is_active
        and request.user.is_staff
        and request.user.has_perm("core.view_testfeedback")
    ):
        return HttpResponseForbidden("Test feedback access denied.")
    return None


def _feedback_unavailable():
    return private_response(
        HttpResponse("Test feedback is temporarily unavailable. Try again later.", status=503)
    )


@never_cache
@require_http_methods(["GET", "POST"])
def test_feedback_create(request):
    if not settings.ABOUTS_FEEDBACK_TEST_ENABLED:
        raise Http404("Test feedback is not available.")
    form = TestFeedbackForm(
        request.POST if request.method == "POST" else None,
        initial={"operation_id": uuid4()},
    )
    feedback_id = None
    status = 200
    if request.method == "POST" and form.is_valid():
        try:
            feedback = create_test_feedback(
                operation_id=form.cleaned_data["operation_id"],
                name=form.cleaned_data["name"],
                contact_email=form.cleaned_data["contact_email"],
                message=form.cleaned_data["message"],
            )
        except FeedbackConflict:
            form.add_error(None, "The feedback could not be saved with these details.")
            status = 409
        except ValidationError:
            form.add_error(
                None, "The feedback could not be validated. Check the details and try again."
            )
            status = 400
        except DatabaseError:
            logger.error("Test feedback save failed due to a database error.")
            form.add_error(
                None,
                "The save could not be confirmed. Retry with the same details to avoid duplicates.",
            )
            status = 503
        else:
            feedback_id = feedback.pk
    return private_response(
        render(
            request, "core/test_feedback_create.html",
            {"form": form, "feedback_id": feedback_id}, status=status,
        )
    )


@never_cache
@require_http_methods(["GET"])
def test_feedback_list(request):
    try:
        denied = _feedback_staff_access(request)
        if denied is not None:
            return private_response(denied)
        try:
            cursor = read_page_cursor(request.GET)
        except ValidationError:
            return private_response(HttpResponseBadRequest("Invalid feedback cursor."))
        before = (
            FeedbackCursor(created_at=cursor.created_at, feedback_id=cursor.record_id)
            if cursor is not None else None
        )
        page = list_test_feedback(before)
    except DatabaseError:
        logger.error("Test feedback list failed due to a database error.")
        return _feedback_unavailable()
    next_url = (
        next_page_url(
            "test-feedback-list", page.next_cursor.created_at, page.next_cursor.feedback_id
        )
        if page.next_cursor is not None else None
    )
    return private_response(
        render(request, "core/test_feedback_list.html", {"page": page, "next_url": next_url})
    )


@never_cache
@require_http_methods(["GET"])
def test_feedback_detail(request, feedback_id):
    try:
        denied = _feedback_staff_access(request)
        if denied is not None:
            return private_response(denied)
        try:
            feedback = get_test_feedback(feedback_id)
        except TestFeedback.DoesNotExist:
            raise Http404("Test feedback not found.") from None
    except DatabaseError:
        logger.error("Test feedback lookup failed due to a database error.")
        return _feedback_unavailable()
    return private_response(
        render(request, "core/test_feedback_detail.html", {"feedback": feedback})
    )
