from django.urls import path

from core.views import index, template_catalog, template_preview

urlpatterns = [
    path("", index, name="index"),
    path("templates/", template_catalog, name="template-catalog"),
    path("templates/<slug:slug>/", template_preview, name="template-preview"),
]
