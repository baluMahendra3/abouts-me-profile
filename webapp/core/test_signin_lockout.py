from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError, close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase

from core.models import Account
from identity.models import SignInFailure, SignInLockout, SignInLockoutNotice
from identity.signin_lockout import (
    SignInLocked,
    SignInLockoutError,
    assert_signin_allowed,
    record_signin_failure,
)


class SignInLockoutTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="synthetic", is_active=False)
        self.account = Account.objects.create(user=user)
        self.start = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

    def record(self, at, account=None):
        with patch("identity.signin_lockout.timezone.now", return_value=at):
            return record_signin_failure(account=account or self.account)

    def check(self, at, account=None):
        with patch("identity.signin_lockout.timezone.now", return_value=at):
            return assert_signin_allowed(account=account or self.account)

    def test_fifth_failure_restricts_signin_for_thirty_minutes(self):
        for minute in range(4):
            self.assertIsNone(self.record(self.start + timedelta(minutes=minute)))
        self.assertFalse(SignInLockoutNotice.objects.exists())
        self.check(self.start + timedelta(minutes=4))
        fifth = self.start + timedelta(minutes=4)
        until = fifth + timedelta(minutes=30)
        self.assertEqual(self.record(fifth), until)
        with self.assertRaises(SignInLocked) as error:
            self.check(fifth)
        self.assertEqual(error.exception.until, until)
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 5)
        self.assertEqual(SignInLockout.objects.filter(account=self.account).count(), 1)
        notice = SignInLockoutNotice.objects.get(lockout__account=self.account)
        self.assertEqual(notice.created_at, fifth)
        self.assertEqual(notice.lockout.locked_until, until)
        self.account.user.refresh_from_db()
        self.assertFalse(self.account.user.is_active)

    def test_failure_exactly_fifteen_minutes_old_counts(self):
        for minute in (0, 1, 5, 10):
            self.record(self.start + timedelta(minutes=minute))
        fifth = self.start + timedelta(minutes=15)
        self.assertEqual(self.record(fifth), fifth + timedelta(minutes=30))

    def test_failure_older_than_fifteen_minutes_does_not_count(self):
        for minute in (0, 1, 5, 10):
            self.record(self.start + timedelta(minutes=minute))
        fifth = self.start + timedelta(minutes=15, microseconds=1)
        self.assertIsNone(self.record(fifth))
        self.check(fifth)
        self.assertFalse(SignInLockout.objects.exists())

    def test_locked_attempts_do_not_extend_lock_and_exact_expiry_unlocks(self):
        for _ in range(5):
            until = self.record(self.start)
        if until is None:
            self.fail("The fifth failure must create a lockout.")
        for minute in (1, 20, 29):
            with self.subTest(minute=minute), self.assertRaises(SignInLocked) as error:
                self.record(self.start + timedelta(minutes=minute))
            self.assertEqual(error.exception.until, until)
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 5)
        self.assertEqual(SignInLockout.objects.filter(account=self.account).count(), 1)
        self.assertEqual(SignInLockoutNotice.objects.filter(lockout__account=self.account).count(), 1)
        self.check(until)
        self.assertIsNone(self.record(until))
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 6)

    def test_failures_are_isolated_by_account_and_unlinked_accounts_are_rejected(self):
        other_user = get_user_model().objects.create_user(username="other", is_active=False)
        other = Account.objects.create(user=other_user)
        for _ in range(4):
            self.record(self.start)
        self.assertIsNone(self.record(self.start, account=other))
        self.check(self.start, account=other)
        unlinked = Account.objects.create()
        with self.assertRaises(SignInLockoutError):
            self.record(self.start, account=unlinked)
        with self.assertRaises(SignInLockoutError):
            self.check(self.start, account=unlinked)
        self.assertEqual(SignInFailure.objects.filter(account=other).count(), 1)
        self.assertFalse(SignInLockout.objects.exists())

    def test_clock_rollback_does_not_shorten_an_active_lockout(self):
        for _ in range(5):
            until = self.record(self.start)
        with self.assertRaises(SignInLocked) as error:
            self.check(self.start - timedelta(minutes=1))
        self.assertEqual(error.exception.until, until)

    def test_clock_rollback_before_lockout_fails_closed(self):
        self.record(self.start)
        earlier = self.start - timedelta(microseconds=1)
        with self.assertRaises(ImproperlyConfigured):
            self.check(earlier)
        with self.assertRaises(ImproperlyConfigured):
            self.record(earlier)
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 1)
        self.assertFalse(SignInLockout.objects.exists())

    def test_naive_clock_fails_explicitly_without_recording(self):
        naive = datetime(2026, 1, 1, 12, 0)
        with self.assertRaises(ImproperlyConfigured):
            self.record(naive)
        with self.assertRaises(ImproperlyConfigured):
            self.check(naive)
        self.assertFalse(SignInFailure.objects.exists())

    def test_failed_lockout_write_rolls_back_the_fifth_failure(self):
        for _ in range(4):
            self.record(self.start)
        with patch.object(SignInLockout.objects, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaises(DatabaseError):
                self.record(self.start)
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 4)
        self.assertFalse(SignInLockout.objects.exists())

    def test_failed_notice_write_rolls_back_failure_and_lockout(self):
        for _ in range(4):
            self.record(self.start)
        with patch.object(SignInLockoutNotice.objects, "create", side_effect=DatabaseError("synthetic")):
            with self.assertRaises(DatabaseError):
                self.record(self.start)
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 4)
        self.assertFalse(SignInLockout.objects.exists())
        self.assertFalse(SignInLockoutNotice.objects.exists())


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class SignInLockoutConcurrencyTests(TransactionTestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="synthetic", is_active=False)
        self.account = Account.objects.create(user=user)
        self.start = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

    def test_concurrent_threshold_attempts_create_one_lockout(self):
        with patch("identity.signin_lockout.timezone.now", return_value=self.start):
            for _ in range(4):
                record_signin_failure(account=self.account)
            barrier = Barrier(2)

            def run():
                close_old_connections()
                try:
                    account = Account.objects.get(pk=self.account.pk)
                    barrier.wait(timeout=10)
                    try:
                        return "recorded", record_signin_failure(account=account)
                    except SignInLocked as error:
                        return "locked", error.until
                finally:
                    connections["default"].close()

            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(run) for _ in range(2)]
                results = [future.result(timeout=30) for future in futures]
        self.assertCountEqual([status for status, _ in results], ["recorded", "locked"])
        self.assertEqual({until for _, until in results}, {self.start + timedelta(minutes=30)})
        self.assertEqual(SignInFailure.objects.filter(account=self.account).count(), 5)
        self.assertEqual(SignInLockout.objects.filter(account=self.account).count(), 1)
        self.assertEqual(SignInLockoutNotice.objects.filter(lockout__account=self.account).count(), 1)
