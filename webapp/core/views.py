from django.http import Http404
from django.shortcuts import render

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
