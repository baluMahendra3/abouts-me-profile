import logging

from django import forms
from django.conf import settings
from django.contrib.auth import login, logout
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from core.catalog import (
    DEFAULT_ECONOMY_APPEARANCE,
    ECONOMY_APPEARANCE_PRESETS,
    ECONOMY_SECTIONS,
    ECONOMY_TEXT_SECTION_SLUGS,
    MAX_ECONOMY_SECTIONS,
    MAX_SECTION_TEXT_LENGTH,
    MAX_SECTION_TITLE_LENGTH,
    TEMPLATES,
    find_template,
)
from core.contact_actions import ContactActionsForm, contact_action_links
from core.profile_content import (
    MAX_SEARCH_DESCRIPTION_LENGTH,
    MAX_SEARCH_TITLE_LENGTH,
    EconomyProfileContentForm,
    resolve_search_metadata,
    validate_economy_sections,
)
from identity.email_verification import normalize_email
from identity.password_authentication import (
    authenticate_verified_email_password_and_authenticator,
)


logger = logging.getLogger(__name__)


class OneTimeCodeInput(forms.PasswordInput):
    # Keep codes visible while typing but do not re-render submitted values.
    input_type = "text"


class SignInForm(forms.Form):
    email = forms.CharField(
        max_length=254,
        label="Verified email",
        widget=forms.TextInput(attrs={"autocomplete": "username", "inputmode": "email"}),
    )
    password = forms.CharField(
        max_length=1024,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    authenticator_code = forms.RegexField(
        regex=r"^[0-9]{6}$",
        label="Authenticator code",
        widget=OneTimeCodeInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}
        ),
    )

    def clean_email(self):
        normalized, _ = normalize_email(self.cleaned_data["email"])
        return normalized


def _require_customer_sign_in():
    if not settings.ABOUTS_CUSTOMER_SIGN_IN_ENABLED:
        raise Http404("Customer sign-in is not available.")


@never_cache
@require_http_methods(["GET", "POST"])
def sign_in(request):
    _require_customer_sign_in()
    if request.user.is_authenticated:
        return redirect("account")

    form = SignInForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            user = authenticate_verified_email_password_and_authenticator(
                address=form.cleaned_data["email"],
                password=form.cleaned_data["password"],
                code=form.cleaned_data["authenticator_code"],
            )
        except DatabaseError:
            logger.error("Sign-in failed due to a database error.")
            return render(request, "core/sign_in.html", {"temporarily_unavailable": True}, status=503)
        if user is not None:
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            return redirect("account")
        form.add_error(None, "Email, password, or authenticator code was not accepted.")
    return render(request, "core/sign_in.html", {"form": form})


@never_cache
@require_http_methods(["GET"])
def account_home(request):
    _require_customer_sign_in()
    if not request.user.is_authenticated:
        return redirect("sign-in")
    return render(request, "core/account.html")


@never_cache
@require_POST
def sign_out(request):
    logout(request)
    return redirect("sign-in")


def index(request):
    return render(request, "core/index.html")


def template_catalog(request):
    return render(request, "core/catalog.html", {"templates": TEMPLATES})


def get_example_template(slug):
    template = find_template(slug)
    if template is None:
        raise Http404("Template not found")
    return template


def template_preview(request, slug):
    template = get_example_template(slug)
    return render(
        request,
        "core/preview.html",
        {
            "profile_template": template,
            "sections": ECONOMY_SECTIONS,
            "max_sections": MAX_ECONOMY_SECTIONS,
        },
    )


def _ordered_section_choices(selected):
    labels = dict(ECONOMY_SECTIONS)
    order = []
    for slug in selected:
        if slug in labels and slug not in order:
            order.append(slug)
    order.extend(slug for slug, _ in ECONOMY_SECTIONS if slug not in order)
    return tuple((slug, labels[slug]) for slug in order)


@never_cache
@require_http_methods(["GET", "POST"])
def try_template(request, slug):
    template = get_example_template(slug)
    profile_type = template["category"].lower()
    compatible_templates = tuple(
        item for item in TEMPLATES if item["category"] == template["category"]
    )
    initial = {
        "profile_type": profile_type,
        "title": template["example_title"],
        "role_or_category": template["example_subtitle"],
        "description": template["example_description"],
        "custom_text": "",
        "about_text": "",
        "services_text": "",
        "achievements_text": "",
        "appearance_preset": DEFAULT_ECONOMY_APPEARANCE,
        "use_custom_search_title": False,
        "search_title": "",
        "use_custom_search_description": False,
        "search_description": "",
        "sections": ["custom"],
    }
    if request.method == "GET" and (
        "sections_present" in request.GET or "sections" in request.GET
    ):
        try:
            if request.GET.get("sections_present") != "1":
                raise ValidationError("Invalid section selection.")
            initial["sections"] = validate_economy_sections(request.GET.getlist("sections"))
        except ValidationError:
            response = HttpResponseBadRequest("Invalid section selection.")
            response["X-Robots-Tag"] = "noindex, nofollow"
            return response
    data = None
    if request.method == "POST":
        data = request.POST.copy()
        data["profile_type"] = profile_type
        if "appearance_preset" not in data:
            data["appearance_preset"] = DEFAULT_ECONOMY_APPEARANCE
        if "sections_present" not in data and "sections" not in data:
            data.setlist("sections", ["custom"])
        if profile_type == "general":
            data["role_or_category"] = ""

    section_title_names = [f"section_title_{slug}" for slug, _ in ECONOMY_SECTIONS]
    for slug, label in ECONOMY_SECTIONS:
        initial[f"section_title_{slug}"] = label
    if data is not None and "section_titles_present" not in data and not any(
        name in data for name in section_title_names
    ):
        for slug, label in ECONOMY_SECTIONS:
            data[f"section_title_{slug}"] = label

    section_order = data.getlist("sections") if data is not None else initial["sections"]
    section_choices = _ordered_section_choices(section_order)
    form = EconomyProfileContentForm(data, initial=initial)
    form.fields["appearance_preset"] = forms.ChoiceField(
        choices=ECONOMY_APPEARANCE_PRESETS,
        label="Appearance preset",
        help_text="Choose a font and color combination for this example.",
    )
    form.fields["use_custom_search_title"] = forms.BooleanField(
        required=False, label="Use a custom search title"
    )
    form.fields["search_title"] = forms.CharField(
        max_length=MAX_SEARCH_TITLE_LENGTH, required=False, strip=False,
        label="Custom search title",
        help_text="Up to 60 characters. Used only when custom title is selected.",
    )
    form.fields["use_custom_search_description"] = forms.BooleanField(
        required=False, label="Use a custom search description"
    )
    form.fields["search_description"] = forms.CharField(
        max_length=MAX_SEARCH_DESCRIPTION_LENGTH, required=False, strip=False,
        label="Custom search description", widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Up to 200 characters. Used only when custom description is selected.",
    )
    for slug, label in ECONOMY_SECTIONS:
        if slug in ECONOMY_TEXT_SECTION_SLUGS:
            form.fields[f"{slug}_text"] = forms.CharField(
                max_length=MAX_SECTION_TEXT_LENGTH, required=False, strip=False,
                label=f"{label} section text",
                widget=forms.Textarea(attrs={"rows": 4}),
                help_text=(
                    f"Up to {MAX_SECTION_TEXT_LENGTH:,} characters in this temporary example. "
                    f"Spaces count. Shown when {label} is selected."
                ),
            )
    for name, field in ContactActionsForm().fields.items():
        field.help_text = "Temporary example only; do not enter personal information."
        form.fields[f"contact_action_{name}"] = field
    form.fields["sections"] = forms.MultipleChoiceField(
        choices=section_choices, required=False, widget=forms.CheckboxSelectMultiple,
        label="Example sections",
        help_text=f"Choose up to {MAX_ECONOMY_SECTIONS} sections. This example is not saved.",
    )
    for slug, label in ECONOMY_SECTIONS:
        form.fields[f"section_title_{slug}"] = forms.CharField(
            max_length=MAX_SECTION_TITLE_LENGTH,
            strip=False,
            label=f"Name for {label}",
            help_text=f"Up to {MAX_SECTION_TITLE_LENGTH} characters. Spaces count.",
            widget=forms.TextInput(attrs={"data-section-title": slug}),
        )
    form.fields["profile_type"].widget = forms.HiddenInput()
    form.fields["title"].label = {
        "professional": "Name",
        "business": "Business name",
        "general": "Title",
    }[profile_type]
    form.fields["role_or_category"].label = (
        "Role" if profile_type == "professional" else "Business category"
    )
    form.fields["description"].widget = forms.Textarea(attrs={"rows": 4})
    form.fields["custom_text"].widget = forms.Textarea(attrs={"rows": 4})
    for name in ("title", "role_or_category"):
        form.fields[name].help_text = "Up to 100 characters. Spaces count."
    form.fields["description"].help_text = "Up to 500 characters. Spaces count."
    form.fields["custom_text"].help_text = (
        "Up to 2,000 characters. Spaces count. Shown when Custom text is selected."
    )
    for field in form.visible_fields():
        if not isinstance(field.field.widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
            field.field.widget.attrs["style"] = "width: 100%; max-width: 42rem;"
    selected_template = template["slug"]
    selected_width = "fit"
    if request.method == "POST":
        form.is_valid()
        if "sections" in form.cleaned_data:
            try:
                form.cleaned_data["sections"] = validate_economy_sections(
                    form.cleaned_data["sections"]
                )
            except ValidationError as error:
                form.add_error("sections", error)
        for name in section_title_names:
            if name in form.cleaned_data and not form.cleaned_data[name].strip():
                form.add_error(name, "Section name must not be blank.")
        valid = not form.errors
        selected_width = request.POST.get("preview_width", "fit")
        if selected_width not in ("fit", "mobile", "desktop"):
            form.add_error(None, "Choose a valid preview width.")
            selected_width = "fit"
            valid = False
        action = request.POST.get("action", "preview")
        if action == "switch":
            target = next(
                (item for item in compatible_templates if item["slug"] == request.POST.get("target_template")),
                None,
            )
            if target is not None:
                selected_template = target["slug"]
            if valid:
                if target is None:
                    form.add_error(None, "Choose an example in the same category.")
                    valid = False
                else:
                    template = target
        elif action not in ("preview", "switch"):
            form.add_error(None, "Choose a valid preview action.")
            valid = False
        preview = form.cleaned_data if valid else None
    else:
        preview = initial
    search_preview = None
    preview_section_choices = section_choices
    preview_section_rows = ()
    contact_links = []
    if preview is not None:
        search_preview = resolve_search_metadata(
            preview["title"],
            preview["description"],
            preview["search_title"] if preview["use_custom_search_title"] else None,
            preview["search_description"] if preview["use_custom_search_description"] else None,
        )
        preview_section_choices = tuple(
            (slug, preview[f"section_title_{slug}"]) for slug, _ in section_choices
        )
        preview_section_rows = tuple(
            (slug, label, preview.get(f"{slug}_text", ""))
            for slug, label in preview_section_choices
        )
        if "contact" in preview["sections"]:
            contact_links = contact_action_links(
                {
                    name: preview.get(f"contact_action_{name}", "")
                    for name in ContactActionsForm.base_fields
                }
            )
    section_controls = [
        (option, form[f"section_title_{option.data['value']}"]) for option in form["sections"]
    ]
    response = render(
        request,
        "core/try_template.html",
        {
            "profile_template": template,
            "compatible_templates": compatible_templates,
            "selected_template": selected_template,
            "selected_width": selected_width,
            "form": form,
            "preview": preview,
            "search_preview": search_preview,
            "search_title_limit": MAX_SEARCH_TITLE_LENGTH,
            "search_description_limit": MAX_SEARCH_DESCRIPTION_LENGTH,
            "section_choices": section_choices,
            "preview_section_choices": preview_section_choices,
            "preview_section_rows": preview_section_rows,
            "contact_links": contact_links,
            "section_controls": section_controls,
            "max_sections": MAX_ECONOMY_SECTIONS,
        },
    )
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "same-origin"
    return response
