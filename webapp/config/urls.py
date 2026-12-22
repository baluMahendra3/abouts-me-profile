from django.urls import path

from core.address_views import address_availability, address_format
from core.contact_views import (
    contact_detail,
    contact_inbox,
    contact_profile_settings,
    contact_settings,
)
from core.draft_views import draft_editor, draft_preview, draft_review
from core.feedback_views import test_feedback_create, test_feedback_detail, test_feedback_list
from core.health import database_connectivity, liveness
from core.profile_report_views import test_profile_report_detail, test_profile_report_list
from core.support_views import (
    guest_support_ticket_create,
    support_ticket_create,
    support_ticket_detail,
    support_ticket_list,
    support_ticket_reopen,
)
from core.views import (
    account_home,
    index,
    sign_in,
    sign_out,
    template_catalog,
    template_preview,
    try_template,
)

urlpatterns = [
    path("", index, name="index"),
    path("_health/live/", liveness, name="health-live"),
    path("_health/database/", database_connectivity, name="health-database"),
    path("account/sign-in/", sign_in, name="sign-in"),
    path("account/", account_home, name="account"),
    path("account/draft/", draft_editor, name="draft-editor"),
    path("account/draft/preview/", draft_preview, name="draft-preview"),
    path("account/draft/review/", draft_review, name="draft-review"),
    path("account/contacts/", contact_inbox, name="contact-inbox"),
    path("account/contacts/settings/", contact_settings, name="contact-settings"),
    path(
        "account/contacts/settings/<uuid:profile_id>/",
        contact_profile_settings,
        name="contact-profile-settings",
    ),
    path("account/contacts/<uuid:request_id>/", contact_detail, name="contact-detail"),
    path("account/support/", support_ticket_list, name="support-ticket-list"),
    path("account/support/new/", support_ticket_create, name="support-ticket-create"),
    path("account/support/<uuid:ticket_id>/", support_ticket_detail, name="support-ticket-detail"),
    path("account/support/<uuid:ticket_id>/reopen/", support_ticket_reopen, name="support-ticket-reopen"),
    path("support/test-ticket/", guest_support_ticket_create, name="support-guest-create"),
    path("support/test-feedback/", test_feedback_create, name="test-feedback-create"),
    path("support/test-feedback/inbox/", test_feedback_list, name="test-feedback-list"),
    path("support/test-feedback/<uuid:feedback_id>/", test_feedback_detail, name="test-feedback-detail"),
    path("support/test-reports/", test_profile_report_list, name="test-profile-report-list"),
    path(
        "support/test-reports/<uuid:report_id>/",
        test_profile_report_detail,
        name="test-profile-report-detail",
    ),
    path("account/sign-out/", sign_out, name="sign-out"),
    path("templates/", template_catalog, name="template-catalog"),
    path("templates/<slug:slug>/", template_preview, name="template-preview"),
    path("templates/<slug:slug>/try/", try_template, name="try-template"),
    path("address/", address_format, name="address-format"),
    path("address/availability/", address_availability, name="address-availability"),
]
