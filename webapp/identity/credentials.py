from uuid import uuid4

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import Account
from identity.models import User


class IdentityLinkConflict(Exception):
    pass


def provision_inactive_password_identity(*, account: Account, password: str) -> User:
    """Provision only; this does not verify identity, MFA, or authorize sign-in."""
    if not isinstance(password, str):
        raise ValidationError("Password must be text.", code="invalid_password")
    if len(password) > 1024:
        raise ValidationError("Password must not exceed 1024 characters.", code="password_too_long")

    user = User(username=uuid4().hex, is_active=False)
    validate_password(password, user=user)
    user.set_password(password)

    with transaction.atomic():
        user.save(force_insert=True)
        linked = Account.objects.filter(pk=account.pk, user__isnull=True).update(user=user)
        if linked != 1:
            raise IdentityLinkConflict("Account is unavailable or already linked.")

    account.user = user
    return user
