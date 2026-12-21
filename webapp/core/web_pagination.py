from dataclasses import dataclass
from datetime import datetime, timezone as datetime_timezone
from urllib.parse import urlencode
from uuid import UUID

from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone


@dataclass(frozen=True)
class PageCursor:
    created_at: datetime
    record_id: UUID


def read_page_cursor(query) -> PageCursor | None:
    timestamps = query.getlist("before")
    identifiers = query.getlist("id")
    if not timestamps and not identifiers:
        return None
    if len(timestamps) != 1 or len(identifiers) != 1:
        raise ValidationError("Invalid page cursor.")
    if len(timestamps[0]) > 40 or len(identifiers[0]) != 36:
        raise ValidationError("Invalid page cursor.")
    try:
        created_at = datetime.fromisoformat(timestamps[0])
        record_id = UUID(identifiers[0])
    except ValueError:
        raise ValidationError("Invalid page cursor.") from None
    if timezone.is_naive(created_at) or str(record_id) != identifiers[0].lower():
        raise ValidationError("Invalid page cursor.")
    try:
        created_at = created_at.astimezone(datetime_timezone.utc)
    except (OverflowError, ValueError):
        raise ValidationError("Invalid page cursor.") from None
    return PageCursor(created_at=created_at, record_id=record_id)


def next_page_url(name: str, created_at: datetime, record_id: UUID) -> str:
    query = urlencode({"before": created_at.isoformat(), "id": str(record_id)})
    return f"{reverse(name)}?{query}"
