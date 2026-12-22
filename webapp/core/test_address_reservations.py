from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, close_old_connections, connection, connections, transaction
from django.test import TestCase, TransactionTestCase

from core.address_reservations import (
    AddressConflict,
    AddressReleaseConfirmationRequired,
    AddressUnavailable,
    address_is_available,
    change_reserved_address,
    reserve_for_publication,
)
from core.models import Account, Profile, ProfileAddress


class AddressReservationTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.profile = Profile.objects.create(owner=self.owner)

    def test_availability_is_normalized_and_rechecked_during_reservation(self):
        self.assertTrue(address_is_available("My-Example"))
        with transaction.atomic():
            reservation = reserve_for_publication(
                owner=self.owner, profile_id=self.profile.pk, name="MY-EXAMPLE"
            )
        self.assertEqual(reservation.name, "my-example")
        self.assertFalse(address_is_available("My-Example"))
        other = Profile.objects.create(owner=self.owner)
        with self.assertRaises(AddressUnavailable), transaction.atomic():
            reserve_for_publication(owner=self.owner, profile_id=other.pk, name="my-example")

    def test_same_profile_retry_is_idempotent_and_change_is_rejected(self):
        with transaction.atomic():
            original = reserve_for_publication(
                owner=self.owner, profile_id=self.profile.pk, name="my-example"
            )
            retry = reserve_for_publication(
                owner=self.owner, profile_id=self.profile.pk, name="MY-EXAMPLE"
            )
        self.assertEqual(original.pk, retry.pk)
        with self.assertRaises(AddressConflict), transaction.atomic():
            reserve_for_publication(
                owner=self.owner, profile_id=self.profile.pk, name="different-name"
            )
        self.assertEqual(ProfileAddress.objects.get(profile=self.profile).name, "my-example")
        self.assertTrue(address_is_available("different-name"))

    def test_invalid_names_and_unowned_profiles_cannot_reserve(self):
        for name in ("ADMIN", "ACCOUNT", "bad_name", "abcd", "\u212aabcd", None):
            with self.subTest(name=name), self.assertRaises(ValidationError):
                address_is_available(name)
            with self.subTest(name=name), self.assertRaises(ValidationError), transaction.atomic():
                reserve_for_publication(owner=self.owner, profile_id=self.profile.pk, name=name)
        for owner, profile_id in ((Account.objects.create(), self.profile.pk), (self.owner, uuid4())):
            with self.subTest(owner=owner.pk), self.assertRaises(AddressConflict), transaction.atomic():
                reserve_for_publication(owner=owner, profile_id=profile_id, name="my-example")
        self.assertFalse(ProfileAddress.objects.exists())

    def test_reservation_rolls_back_with_outer_publication_transaction(self):
        with self.assertRaisesMessage(RuntimeError, "synthetic failure"):
            with transaction.atomic():
                reserve_for_publication(
                    owner=self.owner, profile_id=self.profile.pk, name="my-example"
                )
                raise RuntimeError("synthetic failure")
        self.assertTrue(address_is_available("my-example"))
        self.assertFalse(ProfileAddress.objects.exists())

    def test_database_failure_is_not_reported_as_unavailability(self):
        with patch.object(
            ProfileAddress.objects, "get_or_create", side_effect=IntegrityError("synthetic")
        ), self.assertRaisesMessage(IntegrityError, "synthetic"), transaction.atomic():
            reserve_for_publication(
                owner=self.owner, profile_id=self.profile.pk, name="my-example"
            )
        self.assertFalse(ProfileAddress.objects.exists())

    def test_database_enforces_profile_and_case_insensitive_address_uniqueness(self):
        other = Profile.objects.create(owner=self.owner)
        ProfileAddress.objects.create(profile=self.profile, name="my-example")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProfileAddress.objects.create(profile=other, name="my-example")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProfileAddress.objects.create(profile=other, name="MY-EXAMPLE")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProfileAddress.objects.create(profile=self.profile, name="another-name")

    def test_database_rejects_bad_address_format_even_without_the_service(self):
        for name in ("abcd", "-abcd", "ab_cd", "abéde", "abcde\n"):
            profile = Profile.objects.create(owner=self.owner)
            with self.subTest(name=name), self.assertRaises(IntegrityError), transaction.atomic():
                ProfileAddress.objects.create(profile=profile, name=name)

    def test_database_rejects_overlength_address_without_the_service(self):
        profile = Profile.objects.create(owner=self.owner)
        with self.assertRaises((DataError, IntegrityError)), transaction.atomic():
            ProfileAddress.objects.create(profile=profile, name="a" * 101)

    def test_change_requires_explicit_confirmation_and_matching_old_address(self):
        with transaction.atomic():
            reserve_for_publication(owner=self.owner, profile_id=self.profile.pk, name="old-name")
        for expected, confirmed, error in (
            ("old-name", False, AddressReleaseConfirmationRequired),
            ("old-name", 1, AddressReleaseConfirmationRequired),
            ("stale-name", True, AddressConflict),
        ):
            with self.subTest(expected=expected, confirmed=confirmed):
                with self.assertRaises(error), transaction.atomic():
                    change_reserved_address(
                        owner=self.owner, profile_id=self.profile.pk,
                        expected_name=expected, new_name="new-name", confirm_release=confirmed,
                    )
        self.assertFalse(address_is_available("old-name"))
        self.assertTrue(address_is_available("new-name"))
        with transaction.atomic():
            changed = change_reserved_address(
                owner=self.owner, profile_id=self.profile.pk,
                expected_name="OLD-NAME", new_name="NEW-NAME", confirm_release=True,
            )
        self.assertEqual(changed.name, "new-name")
        self.assertTrue(address_is_available("old-name"))
        self.assertFalse(address_is_available("new-name"))

    def test_unavailable_change_and_rollback_preserve_the_old_address(self):
        other = Profile.objects.create(owner=self.owner)
        with transaction.atomic():
            reserve_for_publication(owner=self.owner, profile_id=self.profile.pk, name="old-name")
            reserve_for_publication(owner=self.owner, profile_id=other.pk, name="taken-name")
        with self.assertRaises(AddressUnavailable), transaction.atomic():
            change_reserved_address(
                owner=self.owner, profile_id=self.profile.pk, expected_name="old-name",
                new_name="taken-name", confirm_release=True,
            )
        with self.assertRaisesMessage(RuntimeError, "synthetic failure"), transaction.atomic():
            change_reserved_address(
                owner=self.owner, profile_id=self.profile.pk, expected_name="old-name",
                new_name="new-name", confirm_release=True,
            )
            raise RuntimeError("synthetic failure")
        self.assertEqual(ProfileAddress.objects.get(profile=self.profile).name, "old-name")
        self.assertTrue(address_is_available("new-name"))

    def test_change_rejects_other_owner_and_same_name_is_a_noop(self):
        with transaction.atomic():
            original = reserve_for_publication(
                owner=self.owner, profile_id=self.profile.pk, name="old-name"
            )
            same = change_reserved_address(
                owner=self.owner, profile_id=self.profile.pk,
                expected_name="old-name", new_name="OLD-NAME", confirm_release=False,
            )
        self.assertEqual(original.pk, same.pk)
        other = Account.objects.create()
        with self.assertRaises(AddressConflict), transaction.atomic():
            change_reserved_address(
                owner=other, profile_id=self.profile.pk, expected_name="old-name",
                new_name="new-name", confirm_release=True,
            )
        self.assertFalse(address_is_available("old-name"))

    def test_change_does_not_hide_unrelated_database_failure(self):
        with transaction.atomic():
            reserve_for_publication(owner=self.owner, profile_id=self.profile.pk, name="old-name")
        with patch.object(
            ProfileAddress, "save", side_effect=IntegrityError("synthetic")
        ), self.assertRaisesMessage(IntegrityError, "synthetic"), transaction.atomic():
            change_reserved_address(
                owner=self.owner, profile_id=self.profile.pk, expected_name="old-name",
                new_name="new-name", confirm_release=True,
            )
        self.assertEqual(ProfileAddress.objects.get(profile=self.profile).name, "old-name")
        self.assertTrue(address_is_available("new-name"))


class AddressTransactionTests(TransactionTestCase):
    def test_reservation_requires_an_outer_transaction(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        with self.assertRaisesMessage(RuntimeError, "outer transaction"):
            reserve_for_publication(owner=owner, profile_id=profile.pk, name="my-example")
        self.assertFalse(ProfileAddress.objects.exists())

    def test_change_requires_an_outer_transaction(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        with self.assertRaisesMessage(RuntimeError, "outer transaction"):
            change_reserved_address(
                owner=owner, profile_id=profile.pk, expected_name="old-name",
                new_name="new-name", confirm_release=True,
            )


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class AddressReservationConcurrencyTests(TransactionTestCase):
    def test_two_profiles_cannot_reserve_the_same_name(self):
        owner = Account.objects.create()
        profiles = [Profile.objects.create(owner=owner) for _ in range(2)]
        barrier = Barrier(2)

        def reserve(profile_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    with transaction.atomic():
                        reserve_for_publication(
                            owner=owner, profile_id=profile_id, name="Race-Name"
                        )
                    return "reserved"
                except AddressUnavailable:
                    return "unavailable"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve, profile.pk) for profile in profiles]
            results = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(results, ["reserved", "unavailable"])
        self.assertEqual(ProfileAddress.objects.filter(name="race-name").count(), 1)

    def test_same_profile_concurrent_retries_share_the_address(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        barrier = Barrier(2)

        def reserve():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                with transaction.atomic():
                    address = reserve_for_publication(
                        owner=owner, profile_id=profile.pk, name="retry-name"
                    )
                return address.pk
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve) for _ in range(2)]
            ids = [future.result(timeout=30) for future in futures]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(ProfileAddress.objects.filter(profile=profile).count(), 1)

    def test_competing_changes_keep_loser_original_address(self):
        owner = Account.objects.create()
        profiles = [Profile.objects.create(owner=owner) for _ in range(2)]
        for index, profile in enumerate(profiles):
            with transaction.atomic():
                reserve_for_publication(
                    owner=owner, profile_id=profile.pk, name=f"old-name-{index}"
                )
        barrier = Barrier(2)

        def change(index, profile_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    with transaction.atomic():
                        change_reserved_address(
                            owner=owner, profile_id=profile_id,
                            expected_name=f"old-name-{index}", new_name="new-name",
                            confirm_release=True,
                        )
                    return "changed"
                except AddressUnavailable:
                    return "unavailable"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(change, index, profile.pk) for index, profile in enumerate(profiles)]
            results = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(results, ["changed", "unavailable"])
        winner = results.index("changed")
        loser = 1 - winner
        self.assertEqual(ProfileAddress.objects.get(profile=profiles[winner]).name, "new-name")
        self.assertEqual(ProfileAddress.objects.get(profile=profiles[loser]).name, f"old-name-{loser}")
