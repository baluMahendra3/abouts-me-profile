from django.db import transaction

from core.models import Account
from identity.credentials import IdentityLinkConflict, provision_inactive_password_identity
from identity.email_verification import issue_email_verification
from identity.models import EmailVerificationChallenge, VerifiedEmail


def begin_inactive_account_setup(*, account: Account, password: str, address: str) -> str:
    """Create inactive identity and a secret challenge; this does not send email or sign in."""
    with transaction.atomic():
        locked = (
            Account.objects.select_for_update()
            .filter(pk=account.pk, user__isnull=True)
            .first()
        )
        if (
            locked is None
            or EmailVerificationChallenge.objects.filter(account=locked).exists()
            or VerifiedEmail.objects.filter(account=locked).exists()
        ):
            raise IdentityLinkConflict("Account is unavailable or already linked.")
        provision_inactive_password_identity(account=locked, password=password)
        return issue_email_verification(account=locked, address=address)
