import logging
from uuid import uuid4

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.customer_access import customer_account, private_response
from core.models import SupportTicket, TicketNotification
from core.support_tickets import (
    TicketConflict,
    TicketListCursor,
    create_ticket,
    create_verified_account_ticket,
    get_owned_ticket,
    get_owned_ticket_snapshot,
    list_owned_tickets,
    reopen_owned_ticket,
    set_owned_ticket_priority,
)
from core.web_pagination import next_page_url, read_page_cursor
from identity.email_verification import normalize_email
from identity.models import VerifiedEmail


logger = logging.getLogger(__name__)


class SupportTicketForm(forms.Form):
    operation_id = forms.UUIDField(
        widget=forms.HiddenInput,
        error_messages={
            "required": "Ticket reference is missing. Copy your details and open a new form.",
            "invalid": "Ticket reference is invalid. Copy your details and open a new form.",
        },
    )
    profile_id = forms.UUIDField(
        required=False,
        label="Profile reference (optional)",
        help_text="Use the reference of a profile owned by your account.",
    )
    contact_email = forms.CharField(
        max_length=254,
        label="Verified contact email",
        widget=forms.TextInput(attrs={"autocomplete": "email", "inputmode": "email"}),
        help_text="Use an email address verified on your account.",
    )
    category = forms.CharField(max_length=100, strip=False, label="Category")
    description = forms.CharField(
        max_length=10000, strip=False, widget=forms.Textarea(attrs={"rows": 6})
    )
    priority = forms.ChoiceField(
        choices=SupportTicket.Priority.choices,
        help_text="These priority choices are provisional for development testing.",
    )

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

    def clean_contact_email(self):
        normalized, key = normalize_email(self.cleaned_data["contact_email"])
        if not VerifiedEmail.objects.filter(account=self.owner, address_key=key).exists():
            raise ValidationError("Enter a verified email from your account.")
        return normalized

    def clean_category(self):
        category = self.cleaned_data["category"]
        if not category.strip():
            raise ValidationError("Enter a category.")
        return category

    def clean_description(self):
        description = self.cleaned_data["description"]
        if not description.strip():
            raise ValidationError("Enter a description.")
        return description


class SupportPriorityForm(forms.Form):
    revision = forms.IntegerField(min_value=0, max_value=(1 << 63) - 1)
    priority = forms.ChoiceField(choices=SupportTicket.Priority.choices)


class SupportReopenForm(forms.Form):
    revision = forms.IntegerField(min_value=0, max_value=(1 << 63) - 1)


class GuestSupportTicketForm(SupportTicketForm):
    profile_id = None
    contact_email = forms.CharField(
        max_length=254,
        label="Synthetic contact email",
        widget=forms.TextInput(attrs={"autocomplete": "off", "inputmode": "email"}),
        help_text="Use an address at example.com, example.org or example.net. No email is sent.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, owner=None, **kwargs)

    def clean_contact_email(self):
        normalized, _ = normalize_email(self.cleaned_data["contact_email"])
        if normalized.rsplit("@", 1)[1] not in ("example.com", "example.org", "example.net"):
            raise ValidationError("Use a synthetic address at example.com, example.org or example.net.")
        return normalized


def _owned_ticket(owner, ticket_id):
    try:
        return get_owned_ticket(owner=owner, ticket_id=ticket_id)
    except TicketConflict:
        raise Http404("Support ticket not found.") from None


def _updates_after(query):
    values = query.getlist("after")
    if not values:
        return -1
    if len(values) != 1:
        raise ValidationError("Invalid ticket history cursor.")
    value = values[0]
    if value == "-1":
        return -1
    if len(value) > 19 or not value.isascii() or not value.isdigit():
        raise ValidationError("Invalid ticket history cursor.")
    revision = int(value)
    if revision > (1 << 63) - 1:
        raise ValidationError("Invalid ticket history cursor.")
    return revision


@never_cache
@require_http_methods(["GET", "POST"])
def guest_support_ticket_create(request):
    if not settings.ABOUTS_GUEST_SUPPORT_TEST_ENABLED:
        raise Http404("Guest support testing is not available.")
    if request.method == "POST" and "profile_id" in request.POST:
        return private_response(
            HttpResponseBadRequest("Guest test tickets do not support profile references.")
        )
    form = GuestSupportTicketForm(
        request.POST if request.method == "POST" else None,
        initial={"operation_id": uuid4(), "priority": SupportTicket.Priority.NORMAL},
    )
    ticket_id = None
    status = 200
    if request.method == "POST" and form.is_valid():
        try:
            ticket = create_ticket(
                owner=None, profile_id=None, operation_id=form.cleaned_data["operation_id"],
                contact_email=form.cleaned_data["contact_email"],
                category=form.cleaned_data["category"], description=form.cleaned_data["description"],
                priority=form.cleaned_data["priority"],
            )
        except TicketConflict:
            form.add_error(None, "The ticket could not be saved with these details.")
            status = 409
        except ValidationError:
            form.add_error(None, "The ticket could not be validated. Check the details and try again.")
            status = 400
        except DatabaseError:
            logger.error("Guest test ticket save failed due to a database error.")
            form.add_error(
                None,
                "The save could not be confirmed. Retry with the same details to avoid duplicates.",
            )
            status = 503
        else:
            ticket_id = ticket.pk
    return private_response(
        render(
            request, "core/guest_support_ticket_create.html",
            {"form": form, "ticket_id": ticket_id}, status=status,
        )
    )


@never_cache
@require_http_methods(["GET"])
def support_ticket_list(request):
    owner = customer_account(request)
    if owner is None:
        return redirect("sign-in")
    try:
        cursor = read_page_cursor(request.GET)
    except ValidationError:
        return private_response(HttpResponseBadRequest("Invalid ticket cursor."))
    before = (
        TicketListCursor(created_at=cursor.created_at, ticket_id=cursor.record_id)
        if cursor is not None else None
    )
    page = list_owned_tickets(owner=owner, before=before)
    next_url = (
        next_page_url(
            "support-ticket-list", page.next_cursor.created_at, page.next_cursor.ticket_id
        )
        if page.next_cursor is not None else None
    )
    return private_response(
        render(request, "core/support_ticket_list.html", {"page": page, "next_url": next_url})
    )


@never_cache
@require_http_methods(["GET", "POST"])
def support_ticket_create(request):
    owner = customer_account(request)
    if owner is None:
        return redirect("sign-in")
    verified = (
        VerifiedEmail.objects.filter(account=owner).order_by("verified_at", "pk").first()
    )
    if verified is None:
        return private_response(
            render(request, "core/support_ticket_create.html", {"verified_required": True}, status=403)
        )
    form = SupportTicketForm(
        request.POST if request.method == "POST" else None,
        owner=owner,
        initial={
            "operation_id": uuid4(), "priority": SupportTicket.Priority.NORMAL,
            "contact_email": verified.address,
        },
    )
    status = 200
    if request.method == "POST" and form.is_valid():
        try:
            ticket = create_verified_account_ticket(
                owner=owner, profile_id=form.cleaned_data["profile_id"],
                operation_id=form.cleaned_data["operation_id"],
                contact_email=form.cleaned_data["contact_email"],
                category=form.cleaned_data["category"], description=form.cleaned_data["description"],
                priority=form.cleaned_data["priority"],
            )
        except TicketConflict:
            form.add_error(None, "The ticket could not be saved with these details or profile reference.")
            status = 409
        except ValidationError:
            form.add_error(None, "The ticket could not be validated. Check the details and try again.")
            status = 400
        except DatabaseError:
            logger.error("Support ticket save failed due to a database error.")
            form.add_error(
                None,
                "The save could not be confirmed. Retry with the same details to avoid duplicates.",
            )
            status = 503
        else:
            return redirect("support-ticket-detail", ticket_id=ticket.pk)
    return private_response(
        render(
            request, "core/support_ticket_create.html",
            {"form": form}, status=status,
        )
    )


@never_cache
@require_http_methods(["GET", "POST"])
def support_ticket_detail(request, ticket_id):
    owner = customer_account(request)
    if owner is None:
        return redirect("sign-in")
    ticket = _owned_ticket(owner, ticket_id)
    try:
        after = _updates_after(request.GET) if request.method == "GET" else -1
    except ValidationError:
        return private_response(HttpResponseBadRequest("Invalid ticket history cursor."))
    form = SupportPriorityForm(
        request.POST if request.method == "POST" else None,
        initial={"revision": ticket.revision, "priority": ticket.priority},
    )
    status = 200
    outcome_uncertain = False
    if request.method == "POST":
        if form.is_valid():
            try:
                set_owned_ticket_priority(
                    owner=owner, ticket_id=ticket_id,
                    expected_revision=form.cleaned_data["revision"],
                    priority=form.cleaned_data["priority"],
                )
            except TicketConflict:
                ticket = _owned_ticket(owner, ticket_id)
                form.add_error(None, "This ticket changed. Review its current state and try again.")
                status = 409
            except DatabaseError:
                logger.error("Support ticket priority update failed due to a database error.")
                form.add_error(None, "The update could not be confirmed. Refresh to check its state.")
                status = 503
                outcome_uncertain = True
            else:
                return redirect("support-ticket-detail", ticket_id=ticket_id)
        else:
            status = 400
    updates = None
    update_rows = []
    updates_next_url = None
    if not outcome_uncertain:
        try:
            ticket, updates = get_owned_ticket_snapshot(
                owner=owner, ticket_id=ticket_id, after_revision=after
            )
        except TicketConflict:
            raise Http404("Support ticket not found.") from None
        if request.method == "GET":
            form.initial["revision"] = ticket.revision
            form.initial["priority"] = ticket.priority
        kinds = dict(TicketNotification.Kind.choices)
        statuses = dict(SupportTicket.Status.choices)
        priorities = dict(SupportTicket.Priority.choices)
        update_rows = [
            {
                "revision": update.revision,
                "kind": kinds[update.kind],
                "status": statuses[update.status],
                "priority": priorities[update.priority],
                "created_at": update.created_at,
            }
            for update in updates.updates
        ]
        if updates.next_after_revision is not None:
            updates_next_url = (
                f"{reverse('support-ticket-detail', args=[ticket_id])}"
                f"?after={updates.next_after_revision}"
            )
    return private_response(
        render(
            request, "core/support_ticket_detail.html",
            {
                "ticket": ticket,
                "form": form,
                "outcome_uncertain": outcome_uncertain,
                "updates": updates,
                "update_rows": update_rows,
                "updates_after": after,
                "updates_next_url": updates_next_url,
                "can_reopen": not outcome_uncertain and ticket.status == SupportTicket.Status.RESOLVED,
            },
            status=status,
        )
    )


@never_cache
@require_http_methods(["POST"])
def support_ticket_reopen(request, ticket_id):
    try:
        owner = customer_account(request)
        if owner is None:
            return redirect("sign-in")
        _owned_ticket(owner, ticket_id)
    except DatabaseError:
        logger.error("Support ticket reopen lookup failed due to a database error.")
        return private_response(
            render(
                request, "core/support_service_unavailable.html", {},
                status=503,
            )
        )
    form = SupportReopenForm(request.POST)
    if not form.is_valid():
        message = "The ticket revision is invalid. Open its latest state before trying again."
        status = 400
    else:
        try:
            reopen_owned_ticket(
                owner=owner, ticket_id=ticket_id, expected_revision=form.cleaned_data["revision"]
            )
        except TicketConflict:
            message = "This ticket changed or is not resolved. Open its latest state before trying again."
            status = 409
        except DatabaseError:
            logger.error("Support ticket reopen failed due to a database error.")
            message = "The update could not be confirmed. Open the latest ticket to check its state."
            status = 503
        else:
            return private_response(redirect("support-ticket-detail", ticket_id=ticket_id))
    return private_response(
        render(
            request, "core/support_ticket_reopen_error.html",
            {"ticket_id": ticket_id, "message": message}, status=status,
        )
    )
