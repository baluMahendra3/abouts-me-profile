from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from core.models import Account
from identity.authenticator import assert_authenticator_secret_readable
from identity.models import AuthenticatorDevice, CustomerActivation, User, VerifiedEmail


class AccountActivationError(Exception):
    pass


def activate_verified_account(*, account: Account) -> tuple[User, bool]:
    """Activate a newly provisioned customer identity after both setup checks."""
    with transaction.atomic():
        locked = (
            Account.objects.select_for_update()
            .filter(pk=account.pk, user__isnull=False)
            .first()
        )
        if locked is None:
            raise AccountActivationError("Account activation could not be completed.")
        verified = (
            VerifiedEmail.objects.select_for_update().filter(account=locked).first()
        )
        user = User.objects.select_for_update().filter(pk=locked.user_id).first()
        marker = (
            CustomerActivation.objects.select_for_update()
            .filter(account=locked, user_id=locked.user_id)
            .first()
        )
        device = (
            AuthenticatorDevice.objects.select_for_update()
            .filter(account=locked, confirmed_at__isnull=False)
            .first()
        )
        if (
            verified is None
            or user is None
            or user.is_staff
            or user.is_superuser
            or not user.has_usable_password()
            or marker is None
            or device is None
        ):
            raise AccountActivationError("Account activation could not be completed.")
        assert_authenticator_secret_readable(device)
        if marker.completed_at is not None:
            if user.is_active:
                return user, False
            raise AccountActivationError("Account activation could not be completed.")
        if user.is_active:
            raise AccountActivationError("Account activation could not be completed.")
        now = timezone.now()
        if timezone.is_naive(now):
            raise ImproperlyConfigured("Account activation requires timezone-aware time.")
        user.is_active = True
        user.save(update_fields=["is_active"])
        marker.completed_at = now
        marker.save(update_fields=["completed_at"])
        return user, True
