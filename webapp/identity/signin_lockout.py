from datetime import datetime, timedelta

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from core.models import Account
from identity.models import SignInFailure, SignInLockout, SignInLockoutNotice


class SignInLockoutError(Exception):
    pass


class SignInLocked(SignInLockoutError):
    def __init__(self, until: datetime):
        super().__init__("Sign-in is temporarily unavailable.")
        self.until = until


def _locked_account(account: Account) -> Account:
    locked = (
        Account.objects.select_for_update()
        .filter(pk=account.pk, user__isnull=False)
        .first()
    )
    if locked is None:
        raise SignInLockoutError("Sign-in operation could not be completed.")
    return locked


def _now() -> datetime:
    now = timezone.now()
    if timezone.is_naive(now):
        raise ImproperlyConfigured("Sign-in lockout requires timezone-aware time.")
    return now


def _assert_unlocked(account: Account, now: datetime) -> None:
    lockout = (
        SignInLockout.objects.filter(
            account=account, locked_until__gt=now
        )
        .order_by("-locked_until")
        .first()
    )
    if lockout is not None:
        raise SignInLocked(lockout.locked_until)
    if SignInFailure.objects.filter(account=account, occurred_at__gt=now).exists():
        raise ImproperlyConfigured("Sign-in lockout time moved backwards.")


def assert_signin_allowed(*, account: Account) -> None:
    """Check state only; later sign-in must synchronize the entire attempt."""
    with transaction.atomic():
        locked = _locked_account(account)
        _assert_unlocked(locked, _now())


def record_signin_failure(*, account: Account) -> datetime | None:
    """Record a failure and return the new lockout deadline, if one is created."""
    with transaction.atomic():
        locked = _locked_account(account)
        now = _now()
        _assert_unlocked(locked, now)
        SignInFailure.objects.create(account=locked, occurred_at=now)
        failures = SignInFailure.objects.filter(
            account=locked, occurred_at__gte=now - timedelta(minutes=15), occurred_at__lte=now
        ).count()
        if failures < 5:
            return None
        until = now + timedelta(minutes=30)
        lockout = SignInLockout.objects.create(account=locked, started_at=now, locked_until=until)
        SignInLockoutNotice.objects.create(lockout=lockout, created_at=now)
        return until
