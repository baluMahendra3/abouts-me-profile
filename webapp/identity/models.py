from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    pass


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
