import hashlib
import hmac
import re
import secrets
import unicodedata
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from email_validator import EmailNotValidError, validate_email

from core.models import Account
from identity.models import EmailVerificationChallenge, VerifiedEmail


class EmailVerificationError(Exception):
    pass


def _normalize_email(address: str) -> tuple[str, str]:
    if not isinstance(address, str) or len(address) > 254:
        raise ValidationError("Enter a valid email address.", code="invalid_email")
    try:
        normalized = validate_email(address, check_deliverability=False).normalized
    except EmailNotValidError:
        raise ValidationError("Enter a valid email address.", code="invalid_email") from None
    key = unicodedata.normalize("NFC", normalized.casefold())
    if len(key) > 768:
        raise ValidationError("Enter a valid email address.", code="invalid_email")
    return normalized, key


def _locked_account(account: Account) -> Account:
    locked = (
        Account.objects.select_for_update()
        .filter(pk=account.pk, user__isnull=False)
        .first()
    )
    if locked is None:
        raise EmailVerificationError("Email verification could not be completed.")
    return locked


def issue_email_verification(*, account: Account, address: str) -> str:
    """Return a secret for a future delivery mechanism; do not log or persist it."""
    normalized, key = _normalize_email(address)
    token = secrets.token_urlsafe(32)
    token_digest = hashlib.sha256(token.encode("ascii")).hexdigest()

    with transaction.atomic():
        locked = _locked_account(account)
        if VerifiedEmail.objects.filter(account=locked).exists():
            raise EmailVerificationError("Email verification could not be completed.")
        now = timezone.now()
        EmailVerificationChallenge.objects.update_or_create(
            account=locked,
            defaults={
                "address": normalized,
                "address_key": key,
                "token_digest": token_digest,
                "issued_at": now,
                "expires_at": now + timedelta(minutes=5),
                "consumed_at": None,
            },
        )
    return token


def verify_email(*, account: Account, token: str) -> VerifiedEmail:
    if not isinstance(token, str) or re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is None:
        raise EmailVerificationError("Email verification could not be completed.")
    token_digest = hashlib.sha256(token.encode("ascii")).hexdigest()

    with transaction.atomic():
        locked = _locked_account(account)
        challenge = (
            EmailVerificationChallenge.objects.select_for_update()
            .filter(account=locked)
            .first()
        )
        now = timezone.now()
        if (
            challenge is None
            or challenge.consumed_at is not None
            or now >= challenge.expires_at
            or not hmac.compare_digest(challenge.token_digest, token_digest)
            or VerifiedEmail.objects.filter(account=locked).exists()
        ):
            raise EmailVerificationError("Email verification could not be completed.")

        try:
            with transaction.atomic():
                verified = VerifiedEmail.objects.create(
                    account=locked,
                    address=challenge.address,
                    address_key=challenge.address_key,
                    verified_at=now,
                )
        except IntegrityError:
            if VerifiedEmail.objects.filter(address_key=challenge.address_key).exists():
                raise EmailVerificationError(
                    "Email verification could not be completed."
                ) from None
            raise

        challenge.consumed_at = now
        challenge.save(update_fields=["consumed_at"])
        return verified
