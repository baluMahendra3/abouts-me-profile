from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase

from core.models import Account
from identity.email_verification import (
    EmailVerificationError,
    issue_email_verification,
    verify_email,
)
from identity.models import VerifiedEmail


@skipUnless(connection.vendor == "postgresql", "requires isolated PostgreSQL")
class EmailVerificationConcurrencyTests(TransactionTestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="synthetic", is_active=False)
        self.account = Account.objects.create(user=user)

    def _run_in_parallel(self, first, second, other_account=None):
        barrier = Barrier(2)

        def run(action, account_id):
            close_old_connections()
            try:
                account = Account.objects.get(pk=account_id)
                barrier.wait(timeout=10)
                try:
                    return "success", action(account)
                except EmailVerificationError:
                    return "rejected", None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            second_id = other_account.pk if other_account is not None else self.account.pk
            futures = [
                pool.submit(run, first, self.account.pk),
                pool.submit(run, second, second_id),
            ]
            return [future.result(timeout=30) for future in futures]

    def test_only_one_concurrent_consumption_succeeds(self):
        token = issue_email_verification(account=self.account, address="person@example.com")
        results = self._run_in_parallel(
            lambda account: verify_email(account=account, token=token).pk,
            lambda account: verify_email(account=account, token=token).pk,
        )
        self.assertCountEqual([status for status, _ in results], ["success", "rejected"])
        self.assertEqual(VerifiedEmail.objects.filter(account=self.account).count(), 1)

    def test_resend_and_consumption_cannot_both_succeed(self):
        token = issue_email_verification(account=self.account, address="person@example.com")
        consume, resend = self._run_in_parallel(
            lambda account: verify_email(account=account, token=token).pk,
            lambda account: issue_email_verification(account=account, address="person@example.com"),
        )
        self.assertCountEqual([consume[0], resend[0]], ["success", "rejected"])
        if resend[0] == "success":
            self.assertFalse(VerifiedEmail.objects.filter(account=self.account).exists())
            if not isinstance(resend[1], str):
                self.fail("Successful resend did not return a token.")
            verify_email(account=self.account, token=resend[1])
        self.assertEqual(VerifiedEmail.objects.filter(account=self.account).count(), 1)

    def test_different_accounts_cannot_verify_the_same_address_concurrently(self):
        other_user = get_user_model().objects.create_user(username="other", is_active=False)
        other = Account.objects.create(user=other_user)
        first = issue_email_verification(account=self.account, address="person@example.com")
        second = issue_email_verification(account=other, address="PERSON@example.com")
        results = self._run_in_parallel(
            lambda account: verify_email(account=account, token=first).pk,
            lambda account: verify_email(account=account, token=second).pk,
            other_account=other,
        )
        self.assertCountEqual([status for status, _ in results], ["success", "rejected"])
        self.assertEqual(VerifiedEmail.objects.filter(address_key="person@example.com").count(), 1)
