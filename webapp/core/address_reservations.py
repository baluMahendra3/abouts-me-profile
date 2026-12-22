from typing import Literal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from core.address import ProfileAddressForm
from core.models import Account, Profile, ProfileAddress


class AddressConflict(Exception):
    pass


class AddressUnavailable(Exception):
    pass


class AddressReleaseConfirmationRequired(AddressConflict):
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


def draft_address_reservation_status(
    *, name: str, owner: Account, profile_id: UUID | None
) -> Literal["unreserved", "target_profile", "reserved"]:
    """Classify a reservation without revealing another profile's ownership."""
    reservation = (
        ProfileAddress.objects.filter(name=_validated_name(name))
        .values_list("profile_id", "profile__owner_id")
        .first()
    )
    if reservation is None:
        return "unreserved"
    if profile_id is not None and reservation == (profile_id, owner.pk):
        return "target_profile"
    return "reserved"


def _locked_profile(*, owner: Account, profile_id: UUID) -> Profile:
    profile = (
        Profile.objects.select_for_update()
        .filter(pk=profile_id, owner_id=owner.pk)
        .first()
    )
    if profile is None:
        raise AddressConflict("Profile is unavailable.")
    return profile


def reserve_for_publication(*, owner: Account, profile_id: UUID, name: str) -> ProfileAddress:
    """Reserve inside a caller's publication transaction; not an authorization or publication."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Address reservation requires an outer transaction.")
    normalized = _validated_name(name)
    with transaction.atomic():
        profile = _locked_profile(owner=owner, profile_id=profile_id)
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


def change_reserved_address(
    *, owner: Account, profile_id: UUID, expected_name: str, new_name: str,
    confirm_release: bool,
) -> ProfileAddress:
    """Change an address in a caller-owned transaction, not authorization or publication."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Address changes require an outer transaction.")
    expected = _validated_name(expected_name)
    normalized = _validated_name(new_name)
    with transaction.atomic():
        profile = _locked_profile(owner=owner, profile_id=profile_id)
        address = ProfileAddress.objects.select_for_update().filter(profile=profile).first()
        if address is None or address.name != expected:
            raise AddressConflict("Profile address is unavailable or has changed.")
        if address.name == normalized:
            return address
        if confirm_release is not True:
            raise AddressReleaseConfirmationRequired("Confirm release of the current address.")
        if ProfileAddress.objects.filter(name=normalized).exists():
            raise AddressUnavailable("This address is unavailable.")
        try:
            with transaction.atomic():
                address.name = normalized
                address.save(update_fields=["name"])
        except IntegrityError as error:
            if ProfileAddress.objects.filter(name=normalized).exclude(pk=address.pk).exists():
                raise AddressUnavailable("This address is unavailable.") from error
            raise
        return address
