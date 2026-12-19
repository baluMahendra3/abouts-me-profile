from datetime import datetime
from uuid import UUID

from django.db.models import Q
from django.utils import timezone


def before_created_at(created_at: datetime, record_id: UUID) -> Q:
    if (
        not isinstance(created_at, datetime)
        or timezone.is_naive(created_at)
        or not isinstance(record_id, UUID)
    ):
        raise ValueError("Cursor must have a timezone-aware date and UUID.")
    return Q(created_at__lt=created_at) | Q(created_at=created_at, pk__lt=record_id)
