import logging
from functools import wraps

from django import forms
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.contact_requests import (
    ContactConflict,
    ContactListCursor,
    get_owned_contact_request,
    list_owned_contact_requests,
    set_contact_form_enabled,
    set_contact_read_state,
)
from core.customer_access import customer_account, private_response
from core.models import Profile
from core.pagination import before_created_at
from core.web_pagination import next_page_url, read_page_cursor


logger = logging.getLogger(__name__)
CONTACT_SETTINGS_PAGE_SIZE = 50


def _handle_contact_database_errors(view):
    @wraps(view)
    def guarded(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except DatabaseError:
            logger.error("Contact %s failed due to a database error.", view.__name__)
            return private_response(
                HttpResponse(
                    "Contact information is temporarily unavailable. "
                    "If you attempted an update, check its current state before trying again.",
                    status=503,
                )
            )

    return guarded


class ContactStateForm(forms.Form):
    revision = forms.IntegerField(min_value=0, max_value=(1 << 63) - 1)
    state = forms.ChoiceField(choices=(("read", "Read"), ("unread", "Unread")))


class ContactFormSettingForm(ContactStateForm):
    state = forms.ChoiceField(choices=(("enabled", "Enabled"), ("disabled", "Disabled")))


def _owned_contact(owner, request_id):
    try:
        return get_owned_contact_request(owner=owner, request_id=request_id)
    except ContactConflict:
        raise Http404("Contact request not found.") from None


def _owned_profile(owner, profile_id):
    profile = Profile.objects.filter(pk=profile_id, owner=owner).first()
    if profile is None:
        raise Http404("Profile not found.")
    return profile


@never_cache
@require_http_methods(["GET"])
@_handle_contact_database_errors
def contact_inbox(request):
    owner = customer_account(request)
    if owner is None:
        return redirect("sign-in")
    try:
        cursor = read_page_cursor(request.GET)
    except ValidationError:
        return private_response(HttpResponseBadRequest("Invalid inbox cursor."))
    before = (
        ContactListCursor(created_at=cursor.created_at, request_id=cursor.record_id)
        if cursor is not None else None
    )
    page = list_owned_contact_requests(owner=owner, before=before)
    next_url = None
    if page.next_cursor is not None:
        next_url = next_page_url(
            "contact-inbox", page.next_cursor.created_at, page.next_cursor.request_id
        )
    return private_response(
        render(request, "core/contact_inbox.html", {"page": page, "next_url": next_url})
    )


@never_cache
@require_http_methods(["GET", "POST"])
@_handle_contact_database_errors
def contact_detail(request, request_id):
    owner = customer_account(request)
    if owner is None:
        return redirect("sign-in")
    contact = _owned_contact(owner, request_id)
    form = ContactStateForm(request.POST if request.method == "POST" else None)
    status = 200
    outcome_uncertain = False
    if request.method == "POST":
        if form.is_valid():
            try:
                set_contact_read_state(
                    owner=owner, request_id=request_id,
                    expected_revision=form.cleaned_data["revision"],
                    is_read=form.cleaned_data["state"] == "read",
                )
            except ContactConflict:
                contact = _owned_contact(owner, request_id)
                form.add_error(None, "This request changed. Review its current state and try again.")
                status = 409
            except DatabaseError:
                logger.error("Contact read-state update failed due to a database error.")
                form.add_error(
                    None, "The update could not be confirmed. Check its current state before trying again."
                )
                status = 503
                outcome_uncertain = True
            else:
                return redirect("contact-detail", request_id=request_id)
        else:
            status = 400
    return private_response(
        render(
            request, "core/contact_detail.html",
            {"contact": contact, "form": form, "outcome_uncertain": outcome_uncertain},
            status=status,
        )
    )


@never_cache
@require_http_methods(["GET"])
@_handle_contact_database_errors
def contact_settings(request):
    owner = customer_account(request)
    if owner is None:
        return redirect("sign-in")
    try:
        cursor = read_page_cursor(request.GET)
    except ValidationError:
        return private_response(HttpResponseBadRequest("Invalid settings cursor."))
    profiles = Profile.objects.filter(owner=owner)
    if cursor is not None:
        profiles = profiles.filter(before_created_at(cursor.created_at, cursor.record_id))
    rows = list(profiles.order_by("-created_at", "-id").only(
        "id", "created_at", "contact_form_enabled",
    )[:CONTACT_SETTINGS_PAGE_SIZE + 1])
    visible = rows[:CONTACT_SETTINGS_PAGE_SIZE]
    next_url = (
        next_page_url("contact-settings", visible[-1].created_at, visible[-1].pk)
        if len(rows) > CONTACT_SETTINGS_PAGE_SIZE else None
    )
    return private_response(
        render(request, "core/contact_settings.html", {"profiles": visible, "next_url": next_url})
    )


@never_cache
@require_http_methods(["GET", "POST"])
@_handle_contact_database_errors
def contact_profile_settings(request, profile_id):
    owner = customer_account(request)
    if owner is None:
        return redirect("sign-in")
    profile = _owned_profile(owner, profile_id)
    form = ContactFormSettingForm(request.POST if request.method == "POST" else None)
    status = 200
    outcome_uncertain = False
    if request.method == "POST":
        if form.is_valid():
            try:
                set_contact_form_enabled(
                    owner=owner, profile_id=profile_id,
                    expected_revision=form.cleaned_data["revision"],
                    enabled=form.cleaned_data["state"] == "enabled",
                )
            except ContactConflict:
                profile = _owned_profile(owner, profile_id)
                form.add_error(None, "This setting changed. Review its current state and try again.")
                status = 409
            except DatabaseError:
                logger.error("Contact form setting update failed due to a database error.")
                form.add_error(
                    None, "The update could not be confirmed. Check its current state before trying again."
                )
                status = 503
                outcome_uncertain = True
            else:
                return redirect("contact-profile-settings", profile_id=profile_id)
        else:
            status = 400
    return private_response(
        render(
            request, "core/contact_profile_settings.html",
            {"profile": profile, "form": form, "outcome_uncertain": outcome_uncertain},
            status=status,
        )
    )
