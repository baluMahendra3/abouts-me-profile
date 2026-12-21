import base64
import hashlib
import hmac
import re
from datetime import datetime, timezone as datetime_timezone

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from core.models import Account
from identity.models import AuthenticatorDevice


class AuthenticatorError(Exception):
    pass


def _encryption_material() -> tuple[Fernet, bytes]:
    key = settings.ABOUTS_MFA_ENCRYPTION_KEY
    if not isinstance(key, str) or not key:
        raise ImproperlyConfigured("ABOUTS_MFA_ENCRYPTION_KEY must be configured.")
    try:
        encoded = key.encode("ascii")
        raw_key = base64.urlsafe_b64decode(encoded)
        if base64.urlsafe_b64encode(raw_key) != encoded:
            raise ValueError("Noncanonical key.")
        cipher = Fernet(encoded)
    except (ValueError, UnicodeEncodeError):
        raise ImproperlyConfigured("ABOUTS_MFA_ENCRYPTION_KEY is invalid.") from None
    replay_key = hmac.new(raw_key, b"abouts.me/mfa-replay/v1", hashlib.sha256).digest()
    return cipher, replay_key


def _locked_account(account: Account) -> Account:
    locked = (
        Account.objects.select_for_update()
        .filter(pk=account.pk, user__isnull=False)
        .first()
    )
    if locked is None:
        raise AuthenticatorError("Authenticator operation could not be completed.")
    return locked


def _decrypt_secret(cipher: Fernet, device: AuthenticatorDevice) -> str:
    try:
        return cipher.decrypt(device.encrypted_secret.encode("ascii")).decode("ascii")
    except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError):
        raise ImproperlyConfigured(
            "Authenticator secret cannot be decrypted; check the key and stored data."
        ) from None


def assert_authenticator_secret_readable(device: AuthenticatorDevice) -> None:
    """Check storage only; callers must separately verify ownership and confirmation."""
    cipher, _ = _encryption_material()
    _decrypt_secret(cipher, device)


def begin_authenticator_enrollment(*, account: Account) -> str:
    """Return a secret provisioning URI to a trusted caller; never log it."""
    cipher, _ = _encryption_material()
    with transaction.atomic():
        locked = _locked_account(account)
        if AuthenticatorDevice.objects.filter(account=locked).exists():
            raise AuthenticatorError("Authenticator operation could not be completed.")
        secret = pyotp.random_base32()
        AuthenticatorDevice.objects.create(
            account=locked,
            encrypted_secret=cipher.encrypt(secret.encode("ascii")).decode("ascii"),
        )
        return pyotp.TOTP(secret).provisioning_uri(
            name=str(locked.pk), issuer_name="abouts.me"
        )


def _use_code(*, account: Account, code: str, confirming: bool) -> None:
    if not isinstance(code, str) or re.fullmatch(r"[0-9]{6}", code) is None:
        raise AuthenticatorError("Authenticator operation could not be completed.")
    cipher, replay_key = _encryption_material()
    with transaction.atomic():
        locked = _locked_account(account)
        device = AuthenticatorDevice.objects.select_for_update().filter(account=locked).first()
        if (
            device is None
            or (confirming and device.confirmed_at is not None)
            or (not confirming and device.confirmed_at is None)
        ):
            raise AuthenticatorError("Authenticator operation could not be completed.")
        secret = _decrypt_secret(cipher, device)
        now = timezone.now()
        if timezone.is_naive(now):
            raise ImproperlyConfigured("Authenticator verification requires timezone-aware time.")
        current_counter = int(now.timestamp()) // 30
        totp = pyotp.TOTP(secret)
        matches = [
            counter
            for counter in range(max(0, current_counter - 1), current_counter + 2)
            if hmac.compare_digest(
                totp.at(datetime.fromtimestamp(counter * 30, tz=datetime_timezone.utc)), code
            )
        ]
        digest = hmac.new(
            replay_key, locked.pk.bytes + code.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if (
            not matches
            or (device.last_used_counter is not None and max(matches) <= device.last_used_counter)
            or (
                device.last_code_digest is not None
                and hmac.compare_digest(device.last_code_digest, digest)
            )
        ):
            raise AuthenticatorError("Authenticator operation could not be completed.")
        device.last_used_counter = max(matches)
        device.last_code_digest = digest
        fields = ["last_used_counter", "last_code_digest"]
        if confirming:
            device.confirmed_at = now
            fields.append("confirmed_at")
        device.save(update_fields=fields)


def confirm_authenticator(*, account: Account, code: str) -> None:
    _use_code(account=account, code=code, confirming=True)


def verify_authenticator(*, account: Account, code: str) -> None:
    _use_code(account=account, code=code, confirming=False)
