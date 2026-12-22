from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import Profile, TestProfileReport
from core.pagination import before_created_at
from core.synthetic_inputs import normalize_synthetic_email


REPORT_PAGE_SIZE = 50


class ReportConflict(Exception):
    pass


@dataclass(frozen=True)
class ReportCursor:
    created_at: datetime
    report_id: UUID


@dataclass(frozen=True)
class ReportSummary:
    report_id: UUID
    created_at: datetime


@dataclass(frozen=True)
class ReportPage:
    records: tuple[ReportSummary, ...]
    next_cursor: ReportCursor | None


def create_test_profile_report(
    *, profile_id: UUID, operation_id: UUID, reason: str, details: str, contact_email: str
) -> TestProfileReport:
    """Store a synthetic report internally; this does not authorize or notify anyone."""
    if not isinstance(profile_id, UUID) or not isinstance(operation_id, UUID):
        raise ValueError("Profile and operation IDs must be UUIDs.")
    if reason not in TestProfileReport.Reason.values:
        raise ValidationError("Select a valid report reason.")
    if not isinstance(details, str) or not details.strip() or len(details) > 10000:
        raise ValidationError("Enter synthetic report details up to 10,000 characters.")
    email = normalize_synthetic_email(contact_email)
    with transaction.atomic():
        profile = Profile.objects.select_for_update().filter(pk=profile_id).first()
        if profile is None:
            raise ReportConflict("The report could not be saved with these details.")
        report, created = TestProfileReport.objects.get_or_create(
            operation_id=operation_id,
            defaults={
                "profile": profile, "reason": reason, "details": details, "contact_email": email,
            },
        )
        if not created and (
            report.profile_id != profile_id
            or report.reason != reason
            or report.details != details
            or report.contact_email != email
        ):
            raise ReportConflict("The report could not be saved with these details.")
    return report


def _reports_for_reviewer(reviewer_id: int):
    if type(reviewer_id) is not int or reviewer_id <= 0:
        raise ValueError("Reviewer ID must identify a saved user.")
    return TestProfileReport.objects.exclude(profile__owner__user_id=reviewer_id)


def list_test_profile_reports(*, reviewer_id: int, before: ReportCursor | None) -> ReportPage:
    """List test references only after the caller has authorized the reviewer."""
    query = _reports_for_reviewer(reviewer_id).order_by("-created_at", "-pk")
    if before is not None:
        query = query.filter(before_created_at(before.created_at, before.report_id))
    rows = list(query.values_list("id", "created_at")[: REPORT_PAGE_SIZE + 1])
    records = tuple(
        ReportSummary(report_id=pk, created_at=created)
        for pk, created in rows[:REPORT_PAGE_SIZE]
    )
    next_cursor = (
        ReportCursor(created_at=records[-1].created_at, report_id=records[-1].report_id)
        if len(rows) > REPORT_PAGE_SIZE else None
    )
    return ReportPage(records=records, next_cursor=next_cursor)


def get_test_profile_report(*, reviewer_id: int, report_id: UUID) -> TestProfileReport:
    """Read a test report only after the caller has authorized the reviewer."""
    return _reports_for_reviewer(reviewer_id).get(pk=report_id)
