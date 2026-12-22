from django.core.checks import run_checks
from django.test import SimpleTestCase, override_settings


@override_settings(
    ABOUTS_CUSTOMER_SIGN_IN_ENABLED=False,
    ABOUTS_ADDRESS_AVAILABILITY_ENABLED=False,
    ABOUTS_GUEST_SUPPORT_TEST_ENABLED=False,
    ABOUTS_FEEDBACK_TEST_ENABLED=False,
    ABOUTS_PROFILE_REPORT_TEST_ENABLED=False,
)
class ReleaseDeploymentCheckTests(SimpleTestCase):
    def test_normal_development_checks_do_not_report_deployment_gate(self):
        self.assertNotIn("abouts.E001", {message.id for message in run_checks()})

    def test_deployment_check_blocks_incomplete_release(self):
        messages = run_checks(include_deployment_checks=True)
        blocker = next(message for message in messages if message.id == "abouts.E001")
        self.assertIn("signup", blocker.msg.lower())
        self.assertIn("payment", blocker.msg.lower())
        self.assertIn("publication", blocker.msg.lower())

    @override_settings(
        ABOUTS_CUSTOMER_SIGN_IN_ENABLED=True,
        ABOUTS_ADDRESS_AVAILABILITY_ENABLED=True,
        ABOUTS_GUEST_SUPPORT_TEST_ENABLED=True,
        ABOUTS_FEEDBACK_TEST_ENABLED=True,
        ABOUTS_PROFILE_REPORT_TEST_ENABLED=True,
    )
    def test_deployment_check_rejects_enabled_development_features(self):
        messages = run_checks(include_deployment_checks=True)
        self.assertTrue({"abouts.E002", "abouts.E003", "abouts.E004", "abouts.E005", "abouts.E006"} <= {
            message.id for message in messages
        })
