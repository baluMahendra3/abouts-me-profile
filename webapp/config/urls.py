from django.urls import path

from core.views import address_format, index, template_catalog, template_preview

urlpatterns = [
    path("", index, name="index"),
    path("templates/", template_catalog, name="template-catalog"),
    path("templates/<slug:slug>/", template_preview, name="template-preview"),
    path("address/", address_format, name="address-format"),
]
