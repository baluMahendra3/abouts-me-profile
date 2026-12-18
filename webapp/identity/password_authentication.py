from django.db import transaction

from core.models import Account
from identity.authenticator import AuthenticatorError, verify_authenticator
from identity.models import User
from identity.signin_lockout import (
    SignInLocked,
    SignInLockoutError,
    assert_signin_allowed,
    record_signin_failure,
)


def check_password_and_authenticator(*, account: Account, password: str, code: str) -> bool:
    """Internal check only; it does not resolve identities, issue sessions or authorize publication."""
    with transaction.atomic():
        locked = (
            Account.objects.select_for_update()
            .filter(pk=account.pk, user__isnull=False)
            .first()
        )
        if locked is None:
            raise SignInLockoutError("Sign-in operation could not be completed.")
        try:
            assert_signin_allowed(account=locked)
        except SignInLocked:
            return False

        user = User.objects.select_for_update().get(pk=locked.user_id)
        if not user.is_active:
            record_signin_failure(account=locked)
            return False
        password_valid = (
            isinstance(password, str)
            and len(password) <= 1024
            and user.check_password(password)
        )
        if not password_valid:
            record_signin_failure(account=locked)
            return False
        try:
            verify_authenticator(account=locked, code=code)
        except AuthenticatorError:
            record_signin_failure(account=locked)
            return False
        return True
