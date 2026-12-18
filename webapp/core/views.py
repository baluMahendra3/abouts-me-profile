from django.http import Http404
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.address import ProfileAddressForm
from core.catalog import TEMPLATES


def index(request):
    return render(request, "core/index.html")


def template_catalog(request):
    return render(request, "core/catalog.html", {"templates": TEMPLATES})


def template_preview(request, slug):
    template = next((item for item in TEMPLATES if item["slug"] == slug), None)
    if template is None:
        raise Http404("Template not found")
    return render(request, "core/preview.html", {"profile_template": template})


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
