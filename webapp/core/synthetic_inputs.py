from django.core.exceptions import ValidationError

from identity.email_verification import normalize_email


def normalize_synthetic_email(value: str) -> str:
    normalized, _ = normalize_email(value)
    if normalized.rsplit("@", 1)[1] not in ("example.com", "example.org", "example.net"):
        raise ValidationError("Use a synthetic address at example.com, example.org or example.net.")
    return normalized
