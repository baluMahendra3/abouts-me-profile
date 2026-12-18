from django import forms
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.address import ProfileAddressForm
from core.catalog import ECONOMY_SECTIONS, MAX_ECONOMY_SECTIONS, TEMPLATES, find_template
from core.profile_content import EconomyProfileContentForm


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
    }
    data = None
    if request.method == "POST":
        data = request.POST.copy()
        data["profile_type"] = profile_type
        if profile_type == "general":
            data["role_or_category"] = ""

    form = EconomyProfileContentForm(data, initial=initial)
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
    form.fields["custom_text"].help_text = "Up to 2,000 characters. Spaces count."
    for field in form.visible_fields():
        field.field.widget.attrs["style"] = "width: 100%; max-width: 42rem;"
    selected_template = template["slug"]
    selected_width = "fit"
    if request.method == "POST":
        valid = form.is_valid()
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
    return render(
        request,
        "core/try_template.html",
        {
            "profile_template": template,
            "compatible_templates": compatible_templates,
            "selected_template": selected_template,
            "selected_width": selected_width,
            "form": form,
            "preview": preview,
        },
    )


@never_cache
@require_http_methods(["GET", "POST"])
def address_format(request):
    form = ProfileAddressForm(request.POST if request.method == "POST" else None)
    checked_name = None
    if request.method == "POST" and form.is_valid():
        checked_name = form.cleaned_data["name"]
    return render(
        request,
        "core/address.html",
        {"form": form, "checked_name": checked_name},
    )
