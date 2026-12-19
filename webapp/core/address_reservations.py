from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction

from core.address import ProfileAddressForm
from core.models import Account, Profile, ProfileAddress


class AddressConflict(Exception):
    pass


class AddressUnavailable(Exception):
    pass


def _validated_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValidationError({"name": "Address name must be text."})
    form = ProfileAddressForm({"name": name})
    if not form.is_valid():
        raise ValidationError(form.errors.as_data())
    return form.cleaned_data["name"]


def address_is_available(name: str) -> bool:
    """Return a point-in-time check, not a reservation or publication."""
    return not ProfileAddress.objects.filter(name=_validated_name(name)).exists()


def reserve_for_publication(*, owner: Account, profile_id: UUID, name: str) -> ProfileAddress:
    """Reserve inside a caller's publication transaction; not an authorization or publication."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Address reservation requires an outer transaction.")
    normalized = _validated_name(name)
    with transaction.atomic():
        profile = (
            Profile.objects.select_for_update()
            .filter(pk=profile_id, owner_id=owner.pk)
            .first()
        )
        if profile is None:
            raise AddressConflict("Profile is unavailable.")
        existing = ProfileAddress.objects.filter(profile=profile).first()
        if existing is not None:
            if existing.name == normalized:
                return existing
            raise AddressConflict("Changing an existing address is not supported.")
        address, created = ProfileAddress.objects.get_or_create(
            name=normalized, defaults={"profile": profile}
        )
        if not created and address.profile_id != profile.pk:
            raise AddressUnavailable("This address is unavailable.")
        return address
