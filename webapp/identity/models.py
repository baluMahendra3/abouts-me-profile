from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    pass


class CustomerActivation(models.Model):
    account = models.OneToOneField(
        "core.Account", on_delete=models.PROTECT, related_name="customer_activation"
    )
    user = models.OneToOneField(
        User, on_delete=models.PROTECT, related_name="customer_activation"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class EmailVerificationChallenge(models.Model):
    account = models.OneToOneField(
        "core.Account", on_delete=models.PROTECT, related_name="email_challenge"
    )
    address = models.CharField(max_length=254)
    address_key = models.CharField(max_length=768)
    token_digest = models.CharField(max_length=64)
    issued_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)


class VerifiedEmail(models.Model):
    account = models.ForeignKey(
        "core.Account", on_delete=models.PROTECT, related_name="verified_emails"
    )
    address = models.CharField(max_length=254)
    address_key = models.CharField(max_length=768, unique=True)
    verified_at = models.DateTimeField()


class AuthenticatorDevice(models.Model):
    account = models.OneToOneField(
        "core.Account", on_delete=models.PROTECT, related_name="authenticator"
    )
    encrypted_secret = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_used_counter = models.BigIntegerField(null=True, blank=True)
    last_code_digest = models.CharField(max_length=64, null=True, blank=True)


class SignInFailure(models.Model):
    account = models.ForeignKey(
        "core.Account", on_delete=models.PROTECT, related_name="signin_failures"
    )
    occurred_at = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["account", "occurred_at"])]


class SignInLockout(models.Model):
    account = models.ForeignKey(
        "core.Account", on_delete=models.PROTECT, related_name="signin_lockouts"
    )
    started_at = models.DateTimeField()
    locked_until = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["account", "locked_until"])]


class SignInLockoutNotice(models.Model):
    lockout = models.OneToOneField(
        SignInLockout, on_delete=models.PROTECT, related_name="notice"
    )
    created_at = models.DateTimeField()
