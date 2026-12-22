from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.core.exceptions import ValidationError

from core.models import TestFeedback
from core.pagination import before_created_at
from core.synthetic_inputs import normalize_synthetic_email


FEEDBACK_PAGE_SIZE = 50


class FeedbackConflict(Exception):
    pass


@dataclass(frozen=True)
class FeedbackCursor:
    created_at: datetime
    feedback_id: UUID


@dataclass(frozen=True)
class FeedbackSummary:
    feedback_id: UUID
    created_at: datetime


@dataclass(frozen=True)
class FeedbackPage:
    records: tuple[FeedbackSummary, ...]
    next_cursor: FeedbackCursor | None


def validate_synthetic_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip() or len(name) > 100:
        raise ValidationError("Enter a synthetic name up to 100 characters.")
    if name.strip().split(maxsplit=1)[0].casefold() not in ("synthetic", "example"):
        raise ValidationError("Start the name with Synthetic or Example.")
    return name


def validate_synthetic_message(message: str) -> str:
    if not isinstance(message, str) or not message.strip() or len(message) > 10000:
        raise ValidationError("Enter synthetic feedback up to 10,000 characters.")
    return message


def create_test_feedback(
    *, operation_id: UUID, name: str, contact_email: str, message: str
) -> TestFeedback:
    if not isinstance(operation_id, UUID):
        raise ValueError("Operation ID must be a UUID.")
    name = validate_synthetic_name(name)
    email = normalize_synthetic_email(contact_email)
    message = validate_synthetic_message(message)
    feedback, created = TestFeedback.objects.get_or_create(
        operation_id=operation_id,
        defaults={"name": name, "contact_email": email, "message": message},
    )
    if not created and (
        feedback.name != name or feedback.contact_email != email or feedback.message != message
    ):
        raise FeedbackConflict("Feedback is unavailable or has changed.")
    return feedback


def list_test_feedback(before: FeedbackCursor | None) -> FeedbackPage:
    """List synthetic references only; callers must enforce staff authorization."""
    query = TestFeedback.objects.order_by("-created_at", "-pk")
    if before is not None:
        query = query.filter(before_created_at(before.created_at, before.feedback_id))
    rows = list(query.values_list("id", "created_at")[: FEEDBACK_PAGE_SIZE + 1])
    records = tuple(
        FeedbackSummary(feedback_id=pk, created_at=created)
        for pk, created in rows[:FEEDBACK_PAGE_SIZE]
    )
    next_cursor = (
        FeedbackCursor(created_at=records[-1].created_at, feedback_id=records[-1].feedback_id)
        if len(rows) > FEEDBACK_PAGE_SIZE else None
    )
    return FeedbackPage(records=records, next_cursor=next_cursor)


def get_test_feedback(feedback_id: UUID) -> TestFeedback:
    """Read synthetic content only after the caller has authorized staff access."""
    return TestFeedback.objects.get(pk=feedback_id)
