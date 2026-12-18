from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import Account
from identity.authenticator import AuthenticatorError, verify_authenticator
from identity.email_verification import normalize_email
from identity.models import User, VerifiedEmail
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


def _consume_dummy_password_work(password: str) -> None:
    candidate = password if isinstance(password, str) and len(password) <= 1024 else "invalid"
    User().set_password(candidate)


def check_verified_email_password_and_authenticator(
    *, address: str, password: str, code: str
) -> bool:
    """Internal factor check only; it does not issue a session or authorize publication."""
    try:
        _, key = normalize_email(address)
    except ValidationError:
        _consume_dummy_password_work(password)
        return False
    with transaction.atomic():
        account_id = (
            VerifiedEmail.objects.filter(address_key=key)
            .values_list("account_id", flat=True)
            .first()
        )
        if account_id is None:
            _consume_dummy_password_work(password)
            return False
        account = (
            Account.objects.select_for_update()
            .filter(pk=account_id, user__isnull=False)
            .first()
        )
        if account is None:
            _consume_dummy_password_work(password)
            return False
        verified = (
            VerifiedEmail.objects.select_for_update()
            .filter(account=account, address_key=key)
            .only("pk")
            .first()
        )
        if verified is None:
            _consume_dummy_password_work(password)
            return False
        return check_password_and_authenticator(account=account, password=password, code=code)
