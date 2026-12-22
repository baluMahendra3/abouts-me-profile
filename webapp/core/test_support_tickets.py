from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier, Event
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, close_old_connections, connection, connections, transaction
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core.models import Account, Profile, SupportTicket, TicketNotification
from core.support_tickets import (
    TicketConflict,
    TicketListCursor,
    close_owned_ticket,
    create_ticket,
    create_verified_account_ticket,
    get_owned_ticket,
    get_owned_ticket_snapshot,
    get_owned_ticket_updates,
    list_owned_tickets,
    reopen_owned_ticket,
    set_owned_ticket_priority,
)
from identity.models import VerifiedEmail


class SupportTicketTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create()
        self.profile = Profile.objects.create(owner=self.owner)
        self.values = {
            "contact_email": "synthetic@example.com",
            "category": "Example issue",
            "description": "Synthetic support request",
        }

    def test_account_and_guest_tickets_can_be_created_without_delivery(self):
        account_ticket = create_ticket(
            owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.values
        )
        guest_ticket = create_ticket(owner=None, profile_id=None, operation_id=uuid4(), **self.values)
        self.assertNotEqual(account_ticket.pk, guest_ticket.pk)
        self.assertEqual(account_ticket.owner_id, self.owner.pk)
        self.assertEqual(account_ticket.profile_id, self.profile.pk)
        self.assertIsNone(guest_ticket.owner_id)
        self.assertIsNone(guest_ticket.profile_id)
        self.assertEqual(guest_ticket.status, SupportTicket.Status.OPEN)

    def test_account_ticket_rechecks_verified_contact_ownership(self):
        VerifiedEmail.objects.create(
            account=self.owner, address="synthetic@example.com",
            address_key="synthetic@example.com", verified_at=timezone.now(),
        )
        with self.assertRaises(TicketConflict):
            create_verified_account_ticket(
                owner=Account.objects.create(), profile_id=None, operation_id=uuid4(), **self.values
            )
        ticket = create_verified_account_ticket(
            owner=self.owner, profile_id=self.profile.pk, operation_id=uuid4(),
            **{**self.values, "contact_email": "SYNTHETIC@example.com"},
        )
        self.assertEqual(ticket.owner_id, self.owner.pk)
        self.assertEqual(ticket.contact_email, "synthetic@example.com")
        self.assertEqual(SupportTicket.objects.count(), 1)

    def test_only_the_owner_can_read_an_account_ticket(self):
        ticket = create_ticket(owner=self.owner, profile_id=None, operation_id=uuid4(), **self.values)
        self.assertEqual(get_owned_ticket(owner=self.owner, ticket_id=ticket.pk).pk, ticket.pk)
        other = Account.objects.create()
        guest = create_ticket(owner=None, profile_id=None, operation_id=uuid4(), **self.values)
        for owner, ticket_id in (
            (other, ticket.pk), (self.owner, guest.pk), (Account(pk=None), guest.pk),
            (self.owner, uuid4()),
        ):
            with self.subTest(ticket_id=ticket_id), self.assertRaises(TicketConflict):
                get_owned_ticket(owner=owner, ticket_id=ticket_id)

    def test_unverified_guest_or_other_owner_cannot_link_a_profile(self):
        other = Account.objects.create()
        for owner in (None, other):
            with self.subTest(owner=owner), self.assertRaises(TicketConflict):
                create_ticket(owner=owner, profile_id=self.profile.pk, operation_id=uuid4(), **self.values)
        self.assertFalse(SupportTicket.objects.exists())

    def test_invalid_ticket_inputs_are_rejected_without_writes(self):
        invalid = (
            {"contact_email": "bad-address"},
            {"category": " "},
            {"category": "a" * 101},
            {"description": ""},
            {"description": "a" * 10001},
            {"description": None},
            {"priority": "unknown"},
        )
        for change in invalid:
            with self.subTest(change=change), self.assertRaises(ValidationError):
                create_ticket(
                    owner=self.owner, profile_id=None, operation_id=uuid4(), **{**self.values, **change}
                )
        with self.assertRaises(ValueError):
            create_ticket(owner=self.owner, profile_id=None, operation_id=None, **self.values)
        self.assertFalse(SupportTicket.objects.exists())

    def test_database_rejects_guest_profile_links_and_unknown_statuses(self):
        for values in (
            {"profile": self.profile},
            {"owner": self.owner, "status": "unsupported"},
            {"owner": self.owner, "priority": "unsupported"},
            {"owner": self.owner, "initial_priority": "unsupported"},
        ):
            with self.subTest(values=values), self.assertRaises(IntegrityError), transaction.atomic():
                SupportTicket.objects.create(operation_id=uuid4(), **self.values, **values)

    def test_owner_close_and_resolved_reopen_are_revision_checked(self):
        ticket = create_ticket(owner=self.owner, profile_id=None, operation_id=uuid4(), **self.values)
        with self.assertRaises(TicketConflict):
            reopen_owned_ticket(owner=self.owner, ticket_id=ticket.pk, expected_revision=0)
        SupportTicket.objects.filter(pk=ticket.pk).update(status=SupportTicket.Status.RESOLVED)
        revision = reopen_owned_ticket(owner=self.owner, ticket_id=ticket.pk, expected_revision=0)
        self.assertEqual(revision, 1)
        revision = close_owned_ticket(owner=self.owner, ticket_id=ticket.pk, expected_revision=revision)
        self.assertEqual(revision, 2)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, SupportTicket.Status.CLOSED)
        self.assertEqual(
            close_owned_ticket(owner=self.owner, ticket_id=ticket.pk, expected_revision=2), 2
        )
        with self.assertRaises(TicketConflict):
            close_owned_ticket(owner=self.owner, ticket_id=ticket.pk, expected_revision=1)
        with self.assertRaises(TicketConflict):
            reopen_owned_ticket(owner=Account.objects.create(), ticket_id=ticket.pk, expected_revision=2)
        ticket.refresh_from_db()
        self.assertEqual((ticket.status, ticket.revision), (SupportTicket.Status.CLOSED, 2))

    def test_ticket_write_failure_is_not_reported_as_success(self):
        with patch.object(QuerySet, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                create_ticket(owner=self.owner, profile_id=None, operation_id=uuid4(), **self.values)
        self.assertFalse(SupportTicket.objects.exists())

    def test_creation_retry_is_idempotent_and_reuse_with_other_input_conflicts(self):
        operation_id = uuid4()
        original = create_ticket(
            owner=self.owner, profile_id=self.profile.pk, operation_id=operation_id, **self.values
        )
        retried = create_ticket(
            owner=self.owner, profile_id=self.profile.pk, operation_id=operation_id, **self.values
        )
        self.assertEqual(original.pk, retried.pk)
        close_owned_ticket(owner=self.owner, ticket_id=original.pk, expected_revision=0)
        retried = create_ticket(
            owner=self.owner, profile_id=self.profile.pk, operation_id=operation_id, **self.values
        )
        self.assertEqual((retried.pk, retried.status), (original.pk, SupportTicket.Status.CLOSED))
        with self.assertRaises(TicketConflict):
            create_ticket(
                owner=self.owner, profile_id=self.profile.pk, operation_id=operation_id,
                **{**self.values, "description": "Different request"},
            )
        with self.assertRaises(TicketConflict):
            create_ticket(owner=None, profile_id=None, operation_id=operation_id, **self.values)
        self.assertEqual(SupportTicket.objects.count(), 1)
        self.assertEqual(TicketNotification.objects.filter(ticket=original, revision=0).count(), 1)

    def test_notification_events_capture_each_status_and_priority_change(self):
        ticket = create_ticket(
            owner=self.owner, profile_id=None, operation_id=uuid4(), priority="high", **self.values
        )
        revision = set_owned_ticket_priority(
            owner=self.owner, ticket_id=ticket.pk, expected_revision=0, priority="low"
        )
        close_owned_ticket(owner=self.owner, ticket_id=ticket.pk, expected_revision=revision)
        events = list(
            TicketNotification.objects.filter(ticket=ticket).order_by("revision").values_list(
                "revision", "kind", "status", "priority"
            )
        )
        self.assertEqual(
            events,
            [(0, "created", "open", "high"), (1, "priority_changed", "open", "low"),
             (2, "status_changed", "closed", "low")],
        )
        page = get_owned_ticket_updates(owner=self.owner, ticket_id=ticket.pk)
        self.assertEqual(
            [(update.revision, update.kind, update.status, update.priority) for update in page.updates],
            events,
        )
        self.assertIsNone(page.next_after_revision)
        with self.assertRaises(TicketConflict):
            get_owned_ticket_updates(owner=Account.objects.create(), ticket_id=ticket.pk)

    def test_owner_update_history_is_paginated_without_losing_events(self):
        ticket = create_ticket(owner=self.owner, profile_id=None, operation_id=uuid4(), **self.values)
        TicketNotification.objects.bulk_create(
            [
                TicketNotification(
                    ticket=ticket, revision=revision, kind="status_changed",
                    status="open", priority="normal",
                )
                for revision in range(1, 52)
            ]
        )
        first = get_owned_ticket_updates(owner=self.owner, ticket_id=ticket.pk)
        self.assertEqual([update.revision for update in first.updates], list(range(50)))
        self.assertEqual(first.next_after_revision, 49)
        second = get_owned_ticket_updates(
            owner=self.owner, ticket_id=ticket.pk, after_revision=49
        )
        self.assertEqual([update.revision for update in second.updates], [50, 51])
        self.assertIsNone(second.next_after_revision)
        for cursor in (-2, True, 9223372036854775808):
            with self.subTest(cursor=cursor), self.assertRaises(ValueError):
                get_owned_ticket_updates(owner=self.owner, ticket_id=ticket.pk, after_revision=cursor)

    def test_guest_updates_are_not_available_through_account_tracking(self):
        guest = create_ticket(owner=None, profile_id=None, operation_id=uuid4(), **self.values)
        for owner in (self.owner, Account(pk=None)):
            with self.subTest(owner=owner.pk), self.assertRaises(TicketConflict):
                get_owned_ticket_updates(owner=owner, ticket_id=guest.pk)

    def test_owner_ticket_list_is_private_and_paginated_across_equal_timestamps(self):
        tickets = [
            SupportTicket(
                owner=self.owner, operation_id=uuid4(), contact_email=self.values["contact_email"],
                category=self.values["category"], description=self.values["description"],
            )
            for _ in range(52)
        ]
        SupportTicket.objects.bulk_create(tickets)
        instant = timezone.now()
        SupportTicket.objects.filter(owner=self.owner).update(created_at=instant)
        other = Account.objects.create()
        create_ticket(owner=other, profile_id=None, operation_id=uuid4(), **self.values)
        create_ticket(owner=None, profile_id=None, operation_id=uuid4(), **self.values)
        first = list_owned_tickets(owner=self.owner)
        self.assertEqual(len(first.tickets), 50)
        self.assertIsNotNone(first.next_cursor)
        second = list_owned_tickets(owner=self.owner, before=first.next_cursor)
        self.assertEqual(len(second.tickets), 2)
        self.assertIsNone(second.next_cursor)
        self.assertEqual(
            {item.ticket_id for item in first.tickets + second.tickets},
            {ticket.pk for ticket in tickets},
        )

    def test_ticket_list_rejects_invalid_owner_or_cursor(self):
        with self.assertRaises(TicketConflict):
            list_owned_tickets(owner=Account(pk=None))
        with self.assertRaises(ValueError):
            list_owned_tickets(owner=self.owner, before=TicketListCursor(datetime(2024, 1, 1), uuid4()))

    def test_notification_write_failure_rolls_back_ticket_creation_and_updates(self):
        with patch.object(TicketNotification.objects, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                create_ticket(owner=self.owner, profile_id=None, operation_id=uuid4(), **self.values)
        self.assertFalse(SupportTicket.objects.exists())
        ticket = create_ticket(owner=self.owner, profile_id=None, operation_id=uuid4(), **self.values)
        with patch.object(TicketNotification.objects, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                close_owned_ticket(owner=self.owner, ticket_id=ticket.pk, expected_revision=0)
            with self.assertRaisesMessage(DatabaseError, "synthetic"):
                set_owned_ticket_priority(
                    owner=self.owner, ticket_id=ticket.pk, expected_revision=0, priority="high"
                )
        ticket.refresh_from_db()
        self.assertEqual((ticket.status, ticket.priority, ticket.revision), ("open", "normal", 0))
        self.assertEqual(TicketNotification.objects.filter(ticket=ticket).count(), 1)

    def test_requester_can_choose_and_change_priority_without_breaking_creation_retry(self):
        operation_id = uuid4()
        ticket = create_ticket(
            owner=self.owner, profile_id=None, operation_id=operation_id,
            priority="high", **self.values,
        )
        self.assertEqual(ticket.priority, "high")
        revision = set_owned_ticket_priority(
            owner=self.owner, ticket_id=ticket.pk, expected_revision=0, priority="low"
        )
        self.assertEqual(revision, 1)
        self.assertEqual(
            set_owned_ticket_priority(
                owner=self.owner, ticket_id=ticket.pk, expected_revision=1, priority="low"
            ),
            1,
        )
        retried = create_ticket(
            owner=self.owner, profile_id=None, operation_id=operation_id,
            priority="high", **self.values,
        )
        self.assertEqual((retried.pk, retried.priority), (ticket.pk, "low"))
        with self.assertRaises(TicketConflict):
            create_ticket(
                owner=self.owner, profile_id=None, operation_id=operation_id,
                priority="normal", **self.values,
            )

    def test_no_op_priority_change_detects_a_concurrent_change(self):
        ticket = create_ticket(owner=self.owner, profile_id=None, operation_id=uuid4(), **self.values)
        self.assertEqual(
            set_owned_ticket_priority(
                owner=self.owner, ticket_id=ticket.pk, expected_revision=0, priority="normal"
            ),
            0,
        )
        with patch.object(QuerySet, "update", return_value=0):
            with self.assertRaises(TicketConflict):
                set_owned_ticket_priority(
                    owner=self.owner, ticket_id=ticket.pk, expected_revision=0, priority="normal"
                )
        ticket.refresh_from_db()
        self.assertEqual((ticket.priority, ticket.revision), ("normal", 0))

    def test_invalid_or_unauthorized_priority_changes_preserve_the_ticket(self):
        ticket = create_ticket(owner=self.owner, profile_id=None, operation_id=uuid4(), **self.values)
        for value in ("unknown", "", None):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                set_owned_ticket_priority(
                    owner=self.owner, ticket_id=ticket.pk, expected_revision=0, priority=value,
                )
        for owner, revision in ((self.owner, 1), (Account.objects.create(), 0)):
            with self.subTest(owner=owner.pk), self.assertRaises(TicketConflict):
                set_owned_ticket_priority(
                    owner=owner, ticket_id=ticket.pk, expected_revision=revision, priority="high",
                )
        ticket.refresh_from_db()
        self.assertEqual((ticket.priority, ticket.revision), ("normal", 0))


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class SupportTicketConcurrencyTests(TransactionTestCase):
    def test_reopen_and_priority_update_do_not_overwrite_each_other(self):
        owner = Account.objects.create()
        ticket = create_ticket(
            owner=owner, profile_id=None, operation_id=uuid4(),
            contact_email="synthetic@example.com", category="Example issue",
            description="Synthetic support request",
        )
        SupportTicket.objects.filter(pk=ticket.pk).update(status=SupportTicket.Status.RESOLVED)
        barrier = Barrier(2)

        def run(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    action()
                    return "success"
                except TicketConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = (
                pool.submit(
                    run, lambda: reopen_owned_ticket(owner=owner, ticket_id=ticket.pk, expected_revision=0)
                ),
                pool.submit(
                    run, lambda: set_owned_ticket_priority(
                        owner=owner, ticket_id=ticket.pk, expected_revision=0, priority="high"
                    )
                ),
            )
            self.assertCountEqual([future.result(timeout=30) for future in futures], ["success", "conflict"])
        ticket.refresh_from_db()
        self.assertEqual(ticket.revision, 1)
        self.assertIn(
            (ticket.status, ticket.priority), (("open", "normal"), ("resolved", "high"))
        )
        self.assertEqual(TicketNotification.objects.filter(ticket=ticket, revision=1).count(), 1)

    def test_ticket_snapshot_and_updates_remain_consistent_during_priority_change(self):
        owner = Account.objects.create()
        ticket = create_ticket(
            owner=owner, profile_id=None, operation_id=uuid4(),
            contact_email="synthetic@example.com", category="Example issue",
            description="Synthetic support request",
        )
        snapshot_locked = Event()
        writer_started = Event()
        release_snapshot = Event()
        original_filter = TicketNotification.objects.filter

        def delayed_filter(*args, **kwargs):
            snapshot_locked.set()
            if not release_snapshot.wait(timeout=10):
                raise TimeoutError("Snapshot was not released.")
            return original_filter(*args, **kwargs)

        def snapshot():
            close_old_connections()
            try:
                return get_owned_ticket_snapshot(owner=owner, ticket_id=ticket.pk)
            finally:
                connections["default"].close()

        def change():
            close_old_connections()
            try:
                if not snapshot_locked.wait(timeout=10):
                    raise TimeoutError("Ticket snapshot was not locked.")
                writer_started.set()
                return set_owned_ticket_priority(
                    owner=owner, ticket_id=ticket.pk, expected_revision=0, priority="high"
                )
            finally:
                connections["default"].close()

        with patch.object(TicketNotification.objects, "filter", side_effect=delayed_filter):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(snapshot)
                second = pool.submit(change)
                if not writer_started.wait(timeout=10):
                    release_snapshot.set()
                    raise TimeoutError("Priority writer did not start.")
                release_snapshot.set()
                snapshot_ticket, updates = first.result(timeout=30)
                self.assertEqual(second.result(timeout=30), 1)
        self.assertEqual((snapshot_ticket.priority, snapshot_ticket.revision), ("normal", 0))
        self.assertEqual([update.revision for update in updates.updates], [0])
        ticket.refresh_from_db()
        self.assertEqual((ticket.priority, ticket.revision), ("high", 1))

    def test_no_op_priority_conflicts_after_a_competing_change(self):
        owner = Account.objects.create()
        ticket = create_ticket(
            owner=owner, profile_id=None, operation_id=uuid4(),
            contact_email="synthetic@example.com", category="Example issue",
            description="Synthetic support request",
        )
        reached_update = Event()
        release_update = Event()
        original_update = QuerySet.update

        def delayed_update(queryset, **changes):
            if queryset.model is SupportTicket and changes == {"priority": "normal"}:
                reached_update.set()
                if not release_update.wait(timeout=10):
                    raise TimeoutError("Concurrent priority update did not finish.")
            return original_update(queryset, **changes)

        def no_op():
            close_old_connections()
            try:
                try:
                    set_owned_ticket_priority(
                        owner=owner, ticket_id=ticket.pk, expected_revision=0, priority="normal"
                    )
                    return "success"
                except TicketConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        def change():
            close_old_connections()
            try:
                if not reached_update.wait(timeout=10):
                    raise TimeoutError("No-op priority update was not reached.")
                return set_owned_ticket_priority(
                    owner=owner, ticket_id=ticket.pk, expected_revision=0, priority="high"
                )
            finally:
                release_update.set()
                connections["default"].close()

        with patch.object(QuerySet, "update", new=delayed_update):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(no_op)
                second = pool.submit(change)
                self.assertEqual((first.result(timeout=30), second.result(timeout=30)), ("conflict", 1))
        ticket.refresh_from_db()
        self.assertEqual((ticket.priority, ticket.revision), ("high", 1))
        self.assertEqual(
            TicketNotification.objects.filter(ticket=ticket, kind="priority_changed").count(), 1
        )

    def test_concurrent_guest_retries_create_one_ticket(self):
        operation_id = uuid4()
        barrier = Barrier(2)

        def create():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return create_ticket(
                    owner=None, profile_id=None, operation_id=operation_id,
                    contact_email="synthetic@example.com", category="Example issue",
                    description="Synthetic support request",
                ).pk
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create) for _ in range(2)]
            ids = [future.result(timeout=30) for future in futures]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(SupportTicket.objects.count(), 1)
        self.assertEqual(TicketNotification.objects.count(), 1)

    def test_concurrent_customer_closes_do_not_overwrite_each_other(self):
        owner = Account.objects.create()
        ticket = create_ticket(
            owner=owner, profile_id=None, contact_email="synthetic@example.com",
            category="Example issue", description="Synthetic support request", operation_id=uuid4(),
        )
        barrier = Barrier(2)

        def close():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    close_owned_ticket(owner=owner, ticket_id=ticket.pk, expected_revision=0)
                    return "closed"
                except TicketConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(close) for _ in range(2)]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(outcomes, ["closed", "conflict"])
        ticket.refresh_from_db()
        self.assertEqual((ticket.status, ticket.revision), (SupportTicket.Status.CLOSED, 1))

    def test_priority_and_close_do_not_overwrite_each_other(self):
        owner = Account.objects.create()
        ticket = create_ticket(
            owner=owner, profile_id=None, contact_email="synthetic@example.com",
            category="Example issue", description="Synthetic support request", operation_id=uuid4(),
        )
        barrier = Barrier(2)

        def change(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    if action == "priority":
                        set_owned_ticket_priority(
                            owner=owner, ticket_id=ticket.pk, expected_revision=0, priority="high"
                        )
                    else:
                        close_owned_ticket(owner=owner, ticket_id=ticket.pk, expected_revision=0)
                    return "changed"
                except TicketConflict:
                    return "conflict"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(change, action) for action in ("priority", "close")]
            outcomes = [future.result(timeout=30) for future in futures]
        self.assertCountEqual(outcomes, ["changed", "conflict"])
        ticket.refresh_from_db()
        self.assertEqual(ticket.revision, 1)
        self.assertEqual(TicketNotification.objects.filter(ticket=ticket).count(), 2)
        self.assertIn(
            (ticket.status, ticket.priority),
            ((SupportTicket.Status.OPEN, "high"), (SupportTicket.Status.CLOSED, "normal")),
        )
