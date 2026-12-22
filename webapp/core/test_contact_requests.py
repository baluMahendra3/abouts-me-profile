from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier, Event
from time import monotonic, sleep
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import DatabaseError, close_old_connections, connection, connections, transaction
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core.contact_requests import (
    ContactConflict,
    ContactFormDisabled,
    ContactListCursor,
    create_contact_request,
    get_owned_contact_request,
    list_owned_contact_requests,
    set_contact_form_enabled,
    set_contact_read_state,
)
from core.models import Account, ContactRequest, ContactRequestEvent, Profile
from identity.models import User


class ContactRequestTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.profile = Profile.objects.create(owner=self.owner)
        set_contact_form_enabled(
            owner=self.owner, profile_id=self.profile.pk, expected_revision=0, enabled=True
        )
        self.operation = uuid4()
        self.values = {
            "visitor_name": "Synthetic visitor",
            "visitor_email": "synthetic@example.com",
            "message": "Synthetic contact request",
            "disclosure_accepted": True,
        }

    def create(self, **changes):
        return create_contact_request(
            owner=self.owner, profile_id=self.profile.pk, operation_id=self.operation,
            **{**self.values, **changes},
        )

    def test_creation_and_retry_queue_one_event_for_each_required_notice(self):
        request, created = self.create()
        retry, retried = self.create()
        self.assertTrue(created)
        self.assertFalse(retried)
        self.assertEqual(request.pk, retry.pk)
        self.assertFalse(request.is_read)
        self.assertEqual(
            set(ContactRequestEvent.objects.filter(request=request).values_list("kind", flat=True)),
            {"owner_notification", "visitor_confirmation"},
        )
        self.assertEqual(ContactRequestEvent.objects.filter(request=request).count(), 2)

    def test_invalid_input_and_conflicting_retries_do_not_overwrite(self):
        request, _ = self.create()
        for change in (
            {"visitor_name": " "},
            {"visitor_name": "a" * 101},
            {"visitor_email": "bad-address"},
            {"message": ""},
            {"message": "a" * 10001},
            {"disclosure_accepted": False},
            {"disclosure_accepted": 1},
        ):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                self.create(**change)
        with self.assertRaises(ContactConflict):
            self.create(message="Different request")
        request.refresh_from_db()
        self.assertEqual(request.message, "Synthetic contact request")
        self.assertEqual(ContactRequest.objects.count(), 1)

    def test_only_profile_owner_can_read_or_change_read_state(self):
        request, _ = self.create()
        self.assertEqual(get_owned_contact_request(owner=self.owner, request_id=request.pk).pk, request.pk)
        other = Account.objects.create()
        for owner in (other, Account(pk=None)):
            with self.subTest(owner=owner.pk), self.assertRaises(ContactConflict):
                get_owned_contact_request(owner=owner, request_id=request.pk)
            with self.subTest(owner=owner.pk), self.assertRaises(ContactConflict):
                set_contact_read_state(owner=owner, request_id=request.pk, expected_revision=0, is_read=True)
        revision = set_contact_read_state(
            owner=self.owner, request_id=request.pk, expected_revision=0, is_read=True
        )
        self.assertEqual(revision, 1)
        with self.assertRaises(ContactConflict):
            set_contact_read_state(owner=self.owner, request_id=request.pk, expected_revision=0, is_read=False)
        revision = set_contact_read_state(
            owner=self.owner, request_id=request.pk, expected_revision=1, is_read=False
        )
        request.refresh_from_db()
        self.assertEqual((request.is_read, request.revision), (False, 2))
        self.assertEqual(revision, 2)

    def test_staff_status_does_not_grant_contact_inbox_access(self):
        request, _ = self.create()
        staff_user = User.objects.create_user(username="synthetic-staff", is_staff=True)
        staff_account = Account.objects.create(user=staff_user)
        with self.assertRaises(ContactConflict):
            get_owned_contact_request(owner=staff_account, request_id=request.pk)
        self.assertEqual(list_owned_contact_requests(owner=staff_account).requests, ())

    def test_event_failure_rolls_back_contact_request(self):
        with patch.object(ContactRequestEvent.objects, "bulk_create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                self.create()
        self.assertFalse(ContactRequest.objects.exists())
        self.assertFalse(ContactRequestEvent.objects.exists())

    def test_other_owner_cannot_create_for_profile(self):
        with self.assertRaises(ContactConflict):
            create_contact_request(
                owner=Account.objects.create(), profile_id=self.profile.pk, operation_id=uuid4(),
                **self.values,
            )
        self.assertFalse(ContactRequest.objects.exists())

    def test_operation_id_cannot_be_reused_for_another_profile(self):
        request, _ = self.create()
        other_profile = Profile.objects.create(owner=self.owner)
        with self.assertRaises(ContactConflict):
            create_contact_request(
                owner=self.owner, profile_id=other_profile.pk, operation_id=self.operation,
                **self.values,
            )
        self.assertEqual(ContactRequest.objects.count(), 1)
        self.assertEqual(ContactRequest.objects.get().pk, request.pk)

    def test_invalid_read_state_and_revision_are_rejected(self):
        request, _ = self.create()
        for revision, is_read in ((-1, True), (True, True), (0, 1)):
            with self.subTest(revision=revision, is_read=is_read), self.assertRaises(ValueError):
                set_contact_read_state(
                    owner=self.owner, request_id=request.pk, expected_revision=revision, is_read=is_read
                )
        request.refresh_from_db()
        self.assertEqual((request.is_read, request.revision), (False, 0))

    def test_no_op_read_state_still_detects_a_concurrent_change(self):
        request, _ = self.create()
        self.assertEqual(
            set_contact_read_state(
                owner=self.owner, request_id=request.pk, expected_revision=0, is_read=False
            ),
            0,
        )
        with patch.object(QuerySet, "update", return_value=0):
            with self.assertRaises(ContactConflict):
                set_contact_read_state(
                    owner=self.owner, request_id=request.pk, expected_revision=0, is_read=False
                )
        request.refresh_from_db()
        self.assertEqual((request.is_read, request.revision), (False, 0))

    def test_no_op_contact_setting_still_detects_a_concurrent_change(self):
        self.assertEqual(
            set_contact_form_enabled(
                owner=self.owner, profile_id=self.profile.pk, expected_revision=1, enabled=True
            ),
            1,
        )
        with patch.object(QuerySet, "update", return_value=0):
            with self.assertRaises(ContactConflict):
                set_contact_form_enabled(
                    owner=self.owner, profile_id=self.profile.pk,
                    expected_revision=1, enabled=True,
                )
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.contact_form_enabled)
        self.assertEqual(self.profile.contact_form_revision, 1)

    def test_owner_inbox_pages_are_private_and_stable_with_equal_timestamps(self):
        requests = [
            ContactRequest(
                profile=self.profile, operation_id=uuid4(), visitor_name="Synthetic visitor",
                visitor_email="synthetic@example.com", message="Synthetic request",
            )
            for _ in range(52)
        ]
        ContactRequest.objects.bulk_create(requests)
        instant = timezone.now()
        ContactRequest.objects.filter(profile=self.profile).update(created_at=instant)
        other_owner = Account.objects.create()
        other_profile = Profile.objects.create(owner=other_owner)
        ContactRequest.objects.create(
            profile=other_profile, operation_id=uuid4(), visitor_name="Other visitor",
            visitor_email="other@example.com", message="Private",
        )
        first = list_owned_contact_requests(owner=self.owner)
        self.assertEqual(len(first.requests), 50)
        self.assertIsNotNone(first.next_cursor)
        second = list_owned_contact_requests(owner=self.owner, before=first.next_cursor)
        self.assertEqual(len(second.requests), 2)
        self.assertIsNone(second.next_cursor)
        self.assertEqual(
            {item.request_id for item in first.requests + second.requests},
            {request.pk for request in requests},
        )
        self.assertFalse(hasattr(first.requests[0], "visitor_email"))
        self.assertFalse(hasattr(first.requests[0], "message"))

    def test_owner_inbox_rejects_other_profiles_and_invalid_cursors(self):
        with self.assertRaises(ContactConflict):
            list_owned_contact_requests(owner=Account(pk=None))
        with self.assertRaises(ContactConflict):
            list_owned_contact_requests(owner=Account(pk=uuid4()))
        with self.assertRaises(ContactConflict):
            list_owned_contact_requests(owner=self.owner, profile_id=uuid4())
        with self.assertRaises(ValueError):
            list_owned_contact_requests(
                owner=self.owner, before=ContactListCursor(datetime(2024, 1, 1), uuid4())
            )

    def test_owner_can_filter_inbox_to_a_single_owned_profile(self):
        request, _ = self.create()
        second = Profile.objects.create(owner=self.owner)
        set_contact_form_enabled(
            owner=self.owner, profile_id=second.pk, expected_revision=0, enabled=True
        )
        create_contact_request(
            owner=self.owner, profile_id=second.pk, operation_id=uuid4(), **self.values
        )
        page = list_owned_contact_requests(owner=self.owner, profile_id=self.profile.pk)
        self.assertEqual([item.request_id for item in page.requests], [request.pk])
        other_profile = Profile.objects.create(owner=Account.objects.create())
        with self.assertRaises(ContactConflict):
            list_owned_contact_requests(owner=self.owner, profile_id=other_profile.pk)

    def test_owner_can_disable_new_requests_without_losing_existing_ones(self):
        request, _ = self.create()
        self.assertEqual(
            set_contact_form_enabled(
                owner=self.owner, profile_id=self.profile.pk, expected_revision=1, enabled=False
            ),
            2,
        )
        retry, created = self.create()
        self.assertFalse(created)
        self.assertEqual(retry.pk, request.pk)
        with self.assertRaises(ContactFormDisabled):
            create_contact_request(
                owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.values
            )
        self.assertEqual(get_owned_contact_request(owner=self.owner, request_id=request.pk).pk, request.pk)
        self.assertEqual(ContactRequest.objects.count(), 1)

    def test_form_control_defaults_off_and_rejects_stale_or_other_owner(self):
        new_profile = Profile.objects.create(owner=self.owner)
        with self.assertRaises(ContactFormDisabled):
            create_contact_request(
                owner=self.owner, profile_id=new_profile.pk, operation_id=uuid4(), **self.values
            )
        for owner, revision, enabled in (
            (self.owner, 2, False),
            (Account.objects.create(), 1, False),
        ):
            with self.subTest(owner=owner.pk), self.assertRaises(ContactConflict):
                set_contact_form_enabled(
                    owner=owner, profile_id=self.profile.pk,
                    expected_revision=revision, enabled=enabled,
                )
        with self.assertRaises(ValueError):
            set_contact_form_enabled(
                owner=self.owner, profile_id=self.profile.pk, expected_revision=1, enabled=1
            )
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.contact_form_enabled)
        self.assertEqual(self.profile.contact_form_revision, 1)


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class ContactRequestConcurrencyTests(TransactionTestCase):
    def run_noop_race(self, model, field, value, no_op, change):
        reached_update = Event()
        release_update = Event()
        original_update = QuerySet.update

        def delayed_update(queryset, **changes):
            if queryset.model is model and set(changes) == {field} and changes[field] is value:
                reached_update.set()
                if not release_update.wait(timeout=10):
                    raise TimeoutError("Concurrent state update did not finish.")
            return original_update(queryset, **changes)

        def run_no_op():
            close_old_connections()
            try:
                try:
                    no_op()
                    return "success"
                except ContactConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        def run_change():
            close_old_connections()
            try:
                if not reached_update.wait(timeout=10):
                    raise TimeoutError("No-op update was not reached.")
                return change()
            finally:
                release_update.set()
                connections["default"].close()

        with patch.object(QuerySet, "update", new=delayed_update):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(run_no_op)
                second = pool.submit(run_change)
                return first.result(timeout=30), second.result(timeout=30)

    def test_concurrent_retries_save_one_request_and_two_events(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        set_contact_form_enabled(owner=owner, profile_id=profile.pk, expected_revision=0, enabled=True)
        operation = uuid4()
        barrier = Barrier(2)

        def create():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                request, created = create_contact_request(
                    owner=owner, profile_id=profile.pk, operation_id=operation,
                    visitor_name="Synthetic visitor", visitor_email="synthetic@example.com",
                    message="Synthetic contact request", disclosure_accepted=True,
                )
                return request.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create) for _ in range(2)]
            first, second = [future.result(timeout=30) for future in futures]
        self.assertEqual(first[0], second[0])
        self.assertCountEqual([first[1], second[1]], [True, False])
        self.assertEqual(ContactRequest.objects.count(), 1)
        self.assertEqual(ContactRequestEvent.objects.count(), 2)

    def test_concurrent_read_updates_do_not_overwrite_each_other(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        set_contact_form_enabled(owner=owner, profile_id=profile.pk, expected_revision=0, enabled=True)
        request, _ = create_contact_request(
            owner=owner, profile_id=profile.pk, operation_id=uuid4(),
            visitor_name="Synthetic visitor", visitor_email="synthetic@example.com",
            message="Synthetic contact request", disclosure_accepted=True,
        )
        barrier = Barrier(2)

        def mark():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    set_contact_read_state(
                        owner=owner, request_id=request.pk, expected_revision=0, is_read=True
                    )
                    return "updated"
                except ContactConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(mark) for _ in range(2)]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(outcomes, ["updated", "conflict"])
        request.refresh_from_db()
        self.assertEqual((request.is_read, request.revision), (True, 1))

    def test_waiting_read_update_rechecks_revision_after_competing_commit(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        set_contact_form_enabled(owner=owner, profile_id=profile.pk, expected_revision=0, enabled=True)
        request, _ = create_contact_request(
            owner=owner, profile_id=profile.pk, operation_id=uuid4(),
            visitor_name="Synthetic visitor", visitor_email="synthetic@example.com",
            message="Synthetic contact request", disclosure_accepted=True,
        )
        first_updated = Event()
        release_first = Event()
        second_ready = Event()
        backend_pids = []

        def first_writer():
            close_old_connections()
            try:
                with transaction.atomic():
                    revision = set_contact_read_state(
                        owner=owner, request_id=request.pk, expected_revision=0, is_read=True
                    )
                    first_updated.set()
                    if not release_first.wait(timeout=20):
                        raise TimeoutError("Competing update did not reach the lock.")
                return revision
            finally:
                connections["default"].close()

        def second_writer():
            close_old_connections()
            try:
                if not first_updated.wait(timeout=10):
                    raise TimeoutError("First update did not complete.")
                with connections["default"].cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    backend_pids.append(cursor.fetchone()[0])
                second_ready.set()
                try:
                    set_contact_read_state(
                        owner=owner, request_id=request.pk, expected_revision=0, is_read=True
                    )
                    return "updated"
                except ContactConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(first_writer)
            second = pool.submit(second_writer)
            try:
                self.assertTrue(second_ready.wait(timeout=10), "Second connection did not start.")
                deadline = monotonic() + 10
                blocked = False
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_blocking_pids(%s)", [backend_pids[0]])
                        blocked = bool(cursor.fetchone()[0])
                    if blocked:
                        break
                    sleep(0.05)
                self.assertTrue(blocked, "Competing update did not wait for the first transaction.")
            finally:
                release_first.set()
            self.assertEqual(first.result(timeout=30), 1)
            self.assertEqual(second.result(timeout=30), "conflict")
        request.refresh_from_db()
        self.assertEqual((request.is_read, request.revision), (True, 1))

    def test_no_op_read_conflicts_after_a_competing_change(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        set_contact_form_enabled(owner=owner, profile_id=profile.pk, expected_revision=0, enabled=True)
        request, _ = create_contact_request(
            owner=owner, profile_id=profile.pk, operation_id=uuid4(),
            visitor_name="Synthetic visitor", visitor_email="synthetic@example.com",
            message="Synthetic contact request", disclosure_accepted=True,
        )
        no_op, changed = self.run_noop_race(
            ContactRequest, "is_read", False,
            lambda: set_contact_read_state(
                owner=owner, request_id=request.pk, expected_revision=0, is_read=False
            ),
            lambda: set_contact_read_state(
                owner=owner, request_id=request.pk, expected_revision=0, is_read=True
            ),
        )
        self.assertEqual((no_op, changed), ("conflict", 1))
        request.refresh_from_db()
        self.assertEqual((request.is_read, request.revision), (True, 1))

    def test_no_op_setting_conflicts_after_a_competing_change(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        set_contact_form_enabled(owner=owner, profile_id=profile.pk, expected_revision=0, enabled=True)
        no_op, changed = self.run_noop_race(
            Profile, "contact_form_enabled", True,
            lambda: set_contact_form_enabled(
                owner=owner, profile_id=profile.pk, expected_revision=1, enabled=True
            ),
            lambda: set_contact_form_enabled(
                owner=owner, profile_id=profile.pk, expected_revision=1, enabled=False
            ),
        )
        self.assertEqual((no_op, changed), ("conflict", 2))
        profile.refresh_from_db()
        self.assertEqual((profile.contact_form_enabled, profile.contact_form_revision), (False, 2))

    def test_disabling_and_submission_are_serialized(self):
        owner = Account.objects.create()
        profile = Profile.objects.create(owner=owner)
        set_contact_form_enabled(owner=owner, profile_id=profile.pk, expected_revision=0, enabled=True)
        operation = uuid4()
        barrier = Barrier(2)

        def run(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    if action == "disable":
                        set_contact_form_enabled(
                            owner=owner, profile_id=profile.pk, expected_revision=1, enabled=False
                        )
                        return "disabled", None
                    request, _ = create_contact_request(
                        owner=owner, profile_id=profile.pk, operation_id=operation,
                        visitor_name="Synthetic visitor", visitor_email="synthetic@example.com",
                        message="Synthetic contact request", disclosure_accepted=True,
                    )
                    return "created", request.pk
                except ContactFormDisabled:
                    return "unavailable", None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            submit = pool.submit(run, "submit")
            disable = pool.submit(run, "disable")
            submission = submit.result(timeout=30)
            disabled = disable.result(timeout=30)
        self.assertEqual(disabled[0], "disabled")
        self.assertIn(submission[0], ("created", "unavailable"))
        profile.refresh_from_db()
        self.assertFalse(profile.contact_form_enabled)
        self.assertEqual(ContactRequest.objects.count(), 1 if submission[0] == "created" else 0)
        if submission[0] == "created":
            retry, created = create_contact_request(
                owner=owner, profile_id=profile.pk, operation_id=operation,
                visitor_name="Synthetic visitor", visitor_email="synthetic@example.com",
                message="Synthetic contact request", disclosure_accepted=True,
            )
            self.assertFalse(created)
            self.assertEqual(retry.pk, submission[1])
