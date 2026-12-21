from enum import Enum, auto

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


class _PasswordCheck(Enum):
    ACCEPTED = auto()
    REJECTED = auto()
    DUMMY_REQUIRED = auto()


def _evaluate_password_and_authenticator(
    *, account: Account, password: str, code: str
) -> _PasswordCheck:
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
            return _PasswordCheck.DUMMY_REQUIRED

        user = User.objects.select_for_update().get(pk=locked.user_id)
        if not user.is_active:
            record_signin_failure(account=locked)
            return _PasswordCheck.DUMMY_REQUIRED
        if not isinstance(password, str) or len(password) > 1024:
            record_signin_failure(account=locked)
            return _PasswordCheck.DUMMY_REQUIRED
        if not user.check_password(password):
            record_signin_failure(account=locked)
            return _PasswordCheck.REJECTED
        try:
            verify_authenticator(account=locked, code=code)
        except AuthenticatorError:
            record_signin_failure(account=locked)
            return _PasswordCheck.REJECTED
        return _PasswordCheck.ACCEPTED


def _consume_dummy_password_work(password: str) -> None:
    candidate = password if isinstance(password, str) and len(password) <= 1024 else "invalid"
    User().set_password(candidate)


def _finish_password_check(result: _PasswordCheck, password: str) -> bool:
    if result is _PasswordCheck.DUMMY_REQUIRED:
        _consume_dummy_password_work(password)
    return result is _PasswordCheck.ACCEPTED


def check_password_and_authenticator(*, account: Account, password: str, code: str) -> bool:
    """Internal check only; it does not resolve identities, issue sessions or authorize publication."""
    result = _evaluate_password_and_authenticator(account=account, password=password, code=code)
    return _finish_password_check(result, password)


def _evaluate_verified_email(
    *, key: str, password: str, code: str
) -> tuple[_PasswordCheck, User | None]:
    with transaction.atomic():
        account_id = (
            VerifiedEmail.objects.filter(address_key=key)
            .values_list("account_id", flat=True)
            .first()
        )
        if account_id is None:
            return _PasswordCheck.DUMMY_REQUIRED, None
        account = (
            Account.objects.select_for_update()
            .filter(pk=account_id, user__isnull=False)
            .first()
        )
        if account is None:
            return _PasswordCheck.DUMMY_REQUIRED, None
        verified = (
            VerifiedEmail.objects.select_for_update()
            .filter(account=account, address_key=key)
            .only("pk")
            .first()
        )
        if verified is None:
            return _PasswordCheck.DUMMY_REQUIRED, None
        result = _evaluate_password_and_authenticator(
            account=account, password=password, code=code
        )
        user = User.objects.get(pk=account.user_id) if result is _PasswordCheck.ACCEPTED else None
        return result, user


def check_verified_email_password_and_authenticator(
    *, address: str, password: str, code: str
) -> bool:
    """Internal factor check only; it does not issue a session or authorize publication."""
    try:
        _, key = normalize_email(address)
    except ValidationError:
        return _finish_password_check(_PasswordCheck.DUMMY_REQUIRED, password)
    result, _ = _evaluate_verified_email(key=key, password=password, code=code)
    return _finish_password_check(result, password)


def authenticate_verified_email_password_and_authenticator(
    *, address: str, password: str, code: str
) -> User | None:
    """Return an active user only after verified email, password, and authenticator checks."""
    try:
        _, key = normalize_email(address)
    except ValidationError:
        _finish_password_check(_PasswordCheck.DUMMY_REQUIRED, password)
        return None
    result, user = _evaluate_verified_email(key=key, password=password, code=code)
    _finish_password_check(result, password)
    return user if result is _PasswordCheck.ACCEPTED else None
