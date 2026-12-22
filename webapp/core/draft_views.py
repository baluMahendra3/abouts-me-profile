import logging
from uuid import uuid4

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.address import normalize_draft_address
from core.address_reservations import draft_address_reservation_status
from core.catalog import (
    DEFAULT_ECONOMY_APPEARANCE,
    ECONOMY_APPEARANCE_PRESETS,
    ECONOMY_SECTIONS,
    ECONOMY_TEXT_SECTION_SLUGS,
    LEGACY_ECONOMY_TEXT_SECTION_SLUGS,
    MAX_ECONOMY_SECTIONS,
    MAX_SECTION_TEXT_LENGTH,
    MAX_SECTION_TITLE_LENGTH,
    TEMPLATES,
    find_template,
)
from core.drafts import (
    CONTENT_FIELDS,
    DraftWriteConflict,
    draft_contact_actions,
    draft_search_metadata,
    draft_section_texts,
    draft_sections,
)
from core.draft_editing import (
    DraftAddress,
    DraftEdits,
    DraftPresentation,
    open_or_create_edited_draft,
    save_edited_draft,
)
from core.customer_access import customer_account, private_response
from core.contact_actions import ContactActionsForm, contact_action_links
from core.draft_review import inspect_saved_draft
from core.models import Draft
from core.profile_content import (
    MAX_SEARCH_DESCRIPTION_LENGTH,
    MAX_SEARCH_TITLE_LENGTH,
    EconomyProfileContentForm,
    validate_economy_sections,
)


logger = logging.getLogger(__name__)


class DraftContentForm(EconomyProfileContentForm):
    desired_address = forms.CharField(
        max_length=100,
        strip=False,
        required=False,
        label="Desired profile address",
        help_text=(
            "This is an unreserved draft choice. Saving it does not change or release "
            "an existing profile address. Incomplete input is kept. Valid names use "
            "letters A-Z, numbers and hyphens."
        ),
    )
    appearance_preset = forms.ChoiceField(
        choices=ECONOMY_APPEARANCE_PRESETS, label="Appearance preset", required=False,
    )
    use_custom_search_title = forms.BooleanField(
        label="Use a custom search title", required=False,
        help_text="Turning this off and saving replaces the stored custom title with an automatic one.",
    )
    search_title = forms.CharField(
        label="Custom search title", max_length=MAX_SEARCH_TITLE_LENGTH,
        strip=False, required=False,
    )
    use_custom_search_description = forms.BooleanField(
        label="Use a custom search description", required=False,
        help_text="Turning this off and saving replaces the stored custom description with an automatic one.",
    )
    search_description = forms.CharField(
        label="Custom search description", max_length=MAX_SEARCH_DESCRIPTION_LENGTH,
        strip=False, required=False, widget=forms.Textarea(attrs={"rows": 3}),
    )
    sections = forms.MultipleChoiceField(
        choices=ECONOMY_SECTIONS,
        label="Sections",
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Choose up to five sections. Unselected section text is kept.",
    )
    template_slug = forms.ChoiceField(
        choices=(("", "Choose later"),)
        + tuple((template["slug"], template["name"]) for template in TEMPLATES),
        label="Template",
        required=False,
        help_text="Choose a template in the selected category, or choose one later.",
    )
    revision = forms.IntegerField(
        min_value=0, max_value=(1 << 63) - 1, required=False, widget=forms.HiddenInput
    )
    draft_reference = forms.UUIDField(required=False, widget=forms.HiddenInput)
    save_operation_id = forms.UUIDField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, draft=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.draft = draft
        if draft is not None:
            self.fields["revision"].required = True
            empty_choice = "Keep current template" if draft.template_slug else "Choose later"
            self.fields["template_slug"].choices = (("", empty_choice),) + tuple(
                (template["slug"], template["name"])
                for template in TEMPLATES
            )
            if draft.template_slug:
                self.fields["template_slug"].help_text = (
                    "Choose a template matching the category. Keeping the current template "
                    "is available only when its category matches."
                )
        self.fields["profile_type"].label = "Profile category"
        self.fields["profile_type"].help_text = (
            "Changing category keeps the draft content; choose a matching template."
        )
        self.fields["title"].label = "Name or title"
        self.fields["role_or_category"].label = "Role or business category"
        self.fields["description"].widget = forms.Textarea(attrs={"rows": 4})
        self.fields["custom_text"].widget = forms.Textarea(attrs={"rows": 4})
        self.fields["title"].help_text = "Up to 100 characters, including spaces."
        self.fields["role_or_category"].help_text = (
            "Up to 100 characters, including spaces. Shown only for professional and business "
            "profiles; retained when switching categories."
        )
        self.fields["description"].help_text = "Up to 500 characters, including spaces."
        self.fields["custom_text"].help_text = "Up to 2,000 characters, including spaces."
        self.initial["desired_address"] = draft.desired_address if draft is not None else ""
        actions = draft_contact_actions(draft) if draft is not None else {}
        for name, field in ContactActionsForm().fields.items():
            field.help_text = "Optional; shown only when the Contact section is selected."
            self.fields[f"contact_action_{name}"] = field
            self.initial[f"contact_action_{name}"] = actions.get(name, "")
        self.fields["appearance_preset"].required = (
            not self.is_bound or self.data.get("presentation_present") == "1"
        )
        self.initial["appearance_preset"] = (
            draft.appearance_preset if draft is not None else DEFAULT_ECONOMY_APPEARANCE
        )
        self.initial["use_custom_search_title"] = draft is not None and draft.search_title is not None
        self.initial["search_title"] = draft.search_title if draft is not None else ""
        self.initial["use_custom_search_description"] = (
            draft is not None and draft.search_description is not None
        )
        self.initial["search_description"] = (
            draft.search_description if draft is not None else ""
        )
        self.fields["search_title"].help_text = "Up to 60 characters, including spaces."
        self.fields["search_description"].help_text = "Up to 200 characters, including spaces."
        for position in range(1, MAX_ECONOMY_SECTIONS + 1):
            field = f"section_position_{position}"
            self.fields[field] = forms.ChoiceField(
                label=f"Section position {position}",
                choices=(("", "Automatic"),) + ECONOMY_SECTIONS,
                required=False,
                help_text=(
                    "Order selected sections; unselected sections are ignored. "
                    "Automatic positions keep the existing order."
                    if position == 1 else ""
                ),
            )
            order = draft.section_order if draft is not None else []
            self.initial[field] = order[position - 1] if len(order) >= position else ""
        details_required = not self.is_bound or self.data.get("section_details_present") == "1"
        for slug, label in ECONOMY_SECTIONS:
            title_field = f"section_title_{slug}"
            self.fields[title_field] = forms.CharField(
                label=f"{label} section name",
                max_length=MAX_SECTION_TITLE_LENGTH,
                strip=False,
                required=details_required,
            )
            self.initial[title_field] = (
                draft.section_titles.get(slug, label) if draft is not None else label
            )
            if slug in ECONOMY_TEXT_SECTION_SLUGS:
                text_field = f"section_text_{slug}"
                self.fields[text_field] = forms.CharField(
                    label=f"{label} section text",
                    max_length=MAX_SECTION_TEXT_LENGTH,
                    strip=False,
                    required=False,
                    widget=forms.Textarea(attrs={"rows": 4}),
                    help_text=f"Up to {MAX_SECTION_TEXT_LENGTH:,} characters, including spaces.",
                )
                self.initial[text_field] = (
                    draft.section_texts.get(slug, "") if draft is not None else ""
                )

    def clean(self):
        cleaned = super().clean()
        if (
            cleaned.get("save_operation_id") is not None
            and cleaned.get("draft_reference") is None
            and "draft_reference" not in self.errors
        ):
            self.add_error("draft_reference", "A draft reference is required for retry-safe saves.")
        slug = cleaned.get("template_slug") or (
            self.draft.template_slug if self.draft is not None else None
        )
        category = cleaned.get("profile_type")
        template = find_template(slug) if slug else None
        if template is not None and category and template["category"].lower() != category:
            self.add_error("template_slug", "Choose a template in the selected category.")
        if self.data.get("section_details_present") == "1":
            for slug, _ in ECONOMY_SECTIONS:
                field = f"section_title_{slug}"
                title = cleaned.get(field)
                if title is not None and not title.strip():
                    self.add_error(field, "Section name must not be blank.")
        if self.data.get("section_order_present") == "1":
            selected = cleaned.get("sections", [])
            ordered = [
                cleaned.get(f"section_position_{position}")
                for position in range(1, MAX_ECONOMY_SECTIONS + 1)
                if cleaned.get(f"section_position_{position}") in selected
            ]
            if len(ordered) != len(set(ordered)):
                self.add_error(None, "Choose each section at most once in the order.")
        return cleaned

    def clean_sections(self):
        return validate_economy_sections(self.cleaned_data["sections"])

    def clean_desired_address(self):
        return normalize_draft_address(self.cleaned_data["desired_address"])


def _draft_edits(
    form, *, sections_present, order_present, details_present, presentation_present, address_present,
    contact_actions_present
):
    cleaned = form.cleaned_data
    sections = tuple(cleaned["sections"]) if sections_present else None
    order = (
        tuple(
            cleaned[f"section_position_{position}"]
            for position in range(1, MAX_ECONOMY_SECTIONS + 1)
            if cleaned[f"section_position_{position}"] in sections
        )
        if order_present and sections is not None else None
    )
    titles = (
        {slug: cleaned[f"section_title_{slug}"] for slug, _ in ECONOMY_SECTIONS}
        if details_present else None
    )
    texts = (
        {
            slug: cleaned[f"section_text_{slug}"]
            for slug in ECONOMY_TEXT_SECTION_SLUGS
            if slug in LEGACY_ECONOMY_TEXT_SECTION_SLUGS or f"section_text_{slug}" in form.data
        }
        if details_present else None
    )
    presentation = (
        DraftPresentation(
            preset=cleaned["appearance_preset"],
            search_title=cleaned["search_title"] if cleaned["use_custom_search_title"] else None,
            search_description=(
                cleaned["search_description"]
                if cleaned["use_custom_search_description"] else None
            ),
        )
        if presentation_present else None
    )
    return DraftEdits(
        content={field: cleaned[field] for field in CONTENT_FIELDS},
        template_slug=cleaned["template_slug"] or None,
        sections=sections,
        section_order=order,
        section_titles=titles,
        section_texts=texts,
        presentation=presentation,
        address=DraftAddress(cleaned["desired_address"]) if address_present else None,
        contact_actions=(
            {
                name: cleaned[f"contact_action_{name}"]
                for name in ContactActionsForm.base_fields
            }
            if contact_actions_present else None
        ),
    )


@never_cache
@require_http_methods(["GET", "POST"])
def draft_editor(request):
    autosave = request.method == "POST" and request.POST.get("autosave") == "1"
    owner = customer_account(request)
    if owner is None:
        if autosave:
            return JsonResponse(
                {"status": "authentication_required"},
                status=401,
            )
        return redirect("sign-in")

    draft = Draft.objects.filter(owner=owner).first()
    draft_exists = draft is not None
    action = request.POST.get("action") if request.method == "POST" else None
    if request.method == "POST" and action not in ("create", "save"):
        return HttpResponseBadRequest("Choose a valid draft action.")
    if autosave and action != "save":
        return JsonResponse({"status": "invalid"}, status=400)
    sections_present = request.POST.get("sections_present")
    if request.method == "POST" and sections_present not in (None, "1"):
        return HttpResponseBadRequest("Choose valid draft sections.")
    order_present = request.POST.get("section_order_present")
    if request.method == "POST" and (
        order_present not in (None, "1")
        or (order_present == "1" and sections_present != "1")
    ):
        return HttpResponseBadRequest("Choose a valid section order.")
    details_present = request.POST.get("section_details_present")
    if request.method == "POST" and details_present not in (None, "1"):
        return HttpResponseBadRequest("Choose valid section details.")
    presentation_present = request.POST.get("presentation_present")
    if request.method == "POST" and presentation_present not in (None, "1"):
        return HttpResponseBadRequest("Choose valid presentation settings.")
    address_present = request.POST.get("address_present")
    if request.method == "POST" and address_present not in (None, "1"):
        return HttpResponseBadRequest("Choose a valid draft address action.")
    contact_actions_present = request.POST.get("contact_actions_present")
    if request.method == "POST" and contact_actions_present not in (None, "1"):
        return HttpResponseBadRequest("Choose valid contact actions.")
    if contact_actions_present == "1" and any(
        f"contact_action_{name}" not in request.POST for name in ContactActionsForm.base_fields
    ):
        return HttpResponseBadRequest("Contact action fields are incomplete.")

    editing = draft is not None and (request.method == "GET" or action == "save")
    initial = (
        {
            **draft.content, "revision": draft.revision, "template_slug": draft.template_slug,
            "sections": draft.section_order, "draft_reference": draft.pk,
            "save_operation_id": uuid4(),
        }
        if editing else None
    )
    try:
        form = DraftContentForm(
            request.POST if request.method == "POST" else None,
            initial=initial,
            draft=draft if editing else None,
        )
    except ValidationError:
        logger.error("Stored draft contact actions are invalid.")
        if autosave:
            return private_response(
                JsonResponse(
                    {
                        "status": "invalid",
                        "errors": {
                            "__all__": [{
                                "message": "Saved contact actions are invalid. Keep a copy of your edits.",
                                "code": "invalid",
                            }]
                        },
                    },
                    status=409,
                )
            )
        return private_response(
            HttpResponse("The saved draft cannot be opened safely.", status=409)
        )
    saved = False
    status = 200
    save_outcome_uncertain = False
    if request.method == "GET":
        saved = draft is not None and request.session.pop("saved_draft_id", None) == str(draft.pk)
    elif form.is_valid():
        edits = _draft_edits(
            form,
            sections_present=sections_present == "1",
            order_present=order_present == "1",
            details_present=details_present == "1",
            presentation_present=presentation_present == "1",
            address_present=address_present == "1",
            contact_actions_present=contact_actions_present == "1",
        )
        try:
            if action == "create":
                if draft is not None:
                    created = False
                else:
                    draft, created = open_or_create_edited_draft(owner=owner, edits=edits)
                if not created:
                    draft_exists = True
                    form.add_error(
                        None,
                        "You already have a draft. The information below was not saved; "
                        "copy it before opening your existing draft.",
                    )
                    status = 409
                else:
                    request.session["saved_draft_id"] = str(draft.pk)
                    return redirect("draft-editor")
            elif draft is None:
                form.add_error(
                    None,
                    "This draft is unavailable. The information below was not saved.",
                )
                status = 409
            else:
                revision = save_edited_draft(
                    owner=owner, draft_id=form.cleaned_data["draft_reference"] or draft.pk,
                    expected_revision=form.cleaned_data["revision"], edits=edits,
                    operation_id=form.cleaned_data["save_operation_id"],
                )
                if autosave:
                    return JsonResponse({
                        "status": "saved", "revision": str(revision),
                        "next_save_operation_id": str(uuid4()),
                    })
                request.session["saved_draft_id"] = str(draft.pk)
                return redirect("draft-editor")
        except DraftWriteConflict:
            form.add_error(
                None,
                "This draft changed since you opened it. This save was not applied; "
                "copy your edits before checking the saved draft.",
            )
            status = 409
        except ValidationError:
            form.add_error(None, "The draft could not be saved with these values.")
            status = 400
        except DatabaseError:
            logger.error("Draft write failed due to a database error.")
            form.add_error(
                None,
                "The save could not be confirmed. Keep a copy of your edits and check "
                "the saved draft before retrying.",
            )
            status = 503
            save_outcome_uncertain = True

    if autosave:
        if status == 409:
            result = "conflict"
        elif status == 503:
            result = "error"
        else:
            result = "invalid"
            status = 400
        response = JsonResponse({"status": result, "errors": form.errors.get_json_data()}, status=status)
        response["X-Robots-Tag"] = "noindex, nofollow"
        return private_response(response)

    response = render(
        request,
        "core/draft_editor.html",
        {
            "form": form,
            "editing": editing,
            "draft_exists": draft_exists,
            "saved": saved,
            "save_outcome_uncertain": save_outcome_uncertain,
            "address_availability_enabled": settings.ABOUTS_ADDRESS_AVAILABILITY_ENABLED,
            "live_preview_sections": ECONOMY_SECTIONS,
            "live_preview_templates": tuple(
                {key: template[key] for key in ("slug", "name", "category", "style")}
                for template in TEMPLATES
            ),
            "live_preview_template": draft.template_slug if editing else None,
            "live_preview_order": draft.section_order if editing else [],
            "live_preview_limits": {
                "title": MAX_SEARCH_TITLE_LENGTH,
                "description": MAX_SEARCH_DESCRIPTION_LENGTH,
            },
        },
        status=status,
    )
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@never_cache
@require_http_methods(["GET"])
def draft_preview(request):
    owner = customer_account(request)
    if owner is None:
        return redirect("sign-in")
    draft = Draft.objects.filter(owner=owner).first()
    if draft is None:
        return redirect("draft-editor")

    content_form = EconomyProfileContentForm(draft.content)
    template = find_template(draft.template_slug) if draft.template_slug else None
    try:
        if (
            not content_form.is_valid()
            or (draft.template_slug and template is None)
            or (
                template is not None
                and template["category"].lower() != content_form.cleaned_data["profile_type"]
            )
        ):
            raise ValidationError("Stored draft content is invalid.")
        content = content_form.cleaned_data
        texts = draft_section_texts(draft)
        search_preview = draft_search_metadata(draft)
        sections = [
            (slug, title, content["custom_text"] if slug == "custom" else texts.get(slug, ""))
            for slug, title in draft_sections(draft)
        ]
        actions = draft_contact_actions(draft)
        contact_links = (
            contact_action_links(actions) if any(slug == "contact" for slug, _, _ in sections) else []
        )
    except ValidationError:
        logger.error("Stored draft content is invalid for preview.")
        response = render(request, "core/draft_preview.html", {"preview_error": True}, status=409)
    else:
        response = render(
            request,
            "core/draft_preview.html",
            {
                "content": content,
                "profile_template": template,
                "appearance_preset": draft.appearance_preset,
                "search_preview": search_preview,
                "sections": sections,
                "contact_links": contact_links,
            },
        )
    response["X-Robots-Tag"] = "noindex, nofollow"
    return private_response(response)


@never_cache
@require_http_methods(["GET"])
def draft_review(request):
    owner = customer_account(request)
    if owner is None:
        return redirect("sign-in")
    draft = Draft.objects.filter(owner=owner).first()
    if draft is None:
        return redirect("draft-editor")
    review = inspect_saved_draft(draft)
    availability = None
    availability_error = False
    status = 200
    if (
        settings.ABOUTS_ADDRESS_AVAILABILITY_ENABLED
        and draft.desired_address
        and not review.address_errors
    ):
        try:
            availability = draft_address_reservation_status(
                name=draft.desired_address, owner=owner, profile_id=draft.target_profile_id
            )
        except DatabaseError:
            logger.error("Draft address availability check failed due to a database error.")
            availability_error = True
            status = 503
    return private_response(
        render(
            request,
            "core/draft_review.html",
            {
                "review": review,
                "availability": availability,
                "availability_error": availability_error,
            },
            status=status,
        )
    )
