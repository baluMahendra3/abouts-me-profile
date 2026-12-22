import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower, Upper

from core.catalog import DEFAULT_ECONOMY_APPEARANCE
from core.profile_content import MAX_SEARCH_DESCRIPTION_LENGTH, MAX_SEARCH_TITLE_LENGTH


class Account(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="profile_account",
    )


class TestFeedback(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    operation_id = models.UUIDField(unique=True)
    name = models.CharField(max_length=100)
    contact_email = models.CharField(max_length=254)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class Draft(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.OneToOneField(Account, on_delete=models.PROTECT, related_name="draft")
    target_profile = models.ForeignKey(
        "Profile", on_delete=models.PROTECT, null=True, blank=True, related_name="drafts"
    )
    content = models.JSONField()
    template_slug = models.CharField(max_length=100, null=True, blank=True)
    desired_address = models.CharField(max_length=100, null=True, blank=True)
    section_order = models.JSONField(default=list)
    section_titles = models.JSONField(default=dict)
    section_texts = models.JSONField(default=dict)
    contact_actions = models.JSONField(default=dict)
    search_title = models.CharField(max_length=MAX_SEARCH_TITLE_LENGTH, null=True, blank=True)
    search_description = models.CharField(
        max_length=MAX_SEARCH_DESCRIPTION_LENGTH, null=True, blank=True
    )
    appearance_preset = models.CharField(max_length=32, default=DEFAULT_ECONOMY_APPEARANCE)
    revision = models.PositiveBigIntegerField(default=0)
    last_save_operation_id = models.UUIDField(null=True, blank=True)
    last_save_revision = models.PositiveBigIntegerField(null=True, blank=True)
    last_save_fingerprint = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    review_due_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        last_save_operation_id__isnull=True,
                        last_save_revision__isnull=True,
                        last_save_fingerprint__isnull=True,
                    )
                    | models.Q(
                        last_save_operation_id__isnull=False,
                        last_save_revision__isnull=False,
                        last_save_fingerprint__isnull=False,
                        last_save_revision__lte=models.F("revision"),
                    )
                ),
                name="draft_save_receipt_shape",
            ),
        ]


class DraftReviewReminder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    draft = models.ForeignKey(Draft, on_delete=models.PROTECT, related_name="review_reminders")
    review_at = models.DateTimeField()
    scheduled_for = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["draft", "review_at"], name="draft_reminder_review_uq")
        ]


class Profile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="profiles")
    contact_form_enabled = models.BooleanField(default=False)
    contact_form_revision = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)


class TestProfileReport(models.Model):
    class Reason(models.TextChoices):
        ILLEGAL_CONTENT = "illegal_content", "Illegal content"
        IMPERSONATION = "impersonation", "Impersonation"
        RIGHTS_INFRINGEMENT = "rights_infringement", "Rights infringement"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(Profile, on_delete=models.PROTECT, related_name="+")
    operation_id = models.UUIDField(unique=True)
    reason = models.CharField(max_length=32, choices=Reason.choices)
    details = models.TextField()
    contact_email = models.CharField(max_length=254)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    reason__in=(
                        "illegal_content", "impersonation", "rights_infringement", "other",
                    )
                ),
                name="test_profile_report_reason_valid",
            ),
        ]


class ContactRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(Profile, on_delete=models.PROTECT, related_name="contact_requests")
    operation_id = models.UUIDField(unique=True)
    visitor_name = models.CharField(max_length=100)
    visitor_email = models.CharField(max_length=254)
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    revision = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class ContactRequestEvent(models.Model):
    class Kind(models.TextChoices):
        OWNER_NOTIFICATION = "owner_notification", "Owner notification"
        VISITOR_CONFIRMATION = "visitor_confirmation", "Visitor confirmation"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.ForeignKey(ContactRequest, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=24, choices=Kind.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["request", "kind"], name="contact_request_event_kind_uq"),
            models.CheckConstraint(
                condition=models.Q(kind__in=("owner_notification", "visitor_confirmation")),
                name="contact_request_event_kind_valid",
            ),
        ]


class ProfileAddress(models.Model):
    profile = models.OneToOneField(Profile, on_delete=models.PROTECT, related_name="address")
    name = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(name=Lower("name")), name="profile_address_lowercase"
            ),
            models.CheckConstraint(
                condition=models.Q(name__regex=r"^[a-z0-9][a-z0-9-]{3,98}[a-z0-9]\Z"),
                name="profile_address_format",
            ),
            models.UniqueConstraint(Lower("name"), name="profile_address_name_ci_uq"),
        ]


class EconomyPrice(models.Model):
    amount_paise = models.PositiveBigIntegerField()
    effective_at = models.DateTimeField(unique=True)
    recorded_at = models.DateTimeField(auto_now_add=True)


class InternalPriceQuote(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="internal_quotes")
    profile = models.ForeignKey(Profile, on_delete=models.PROTECT, related_name="internal_quotes")
    operation_id = models.UUIDField(unique=True)
    price_source = models.ForeignKey(EconomyPrice, on_delete=models.PROTECT, related_name="quotes")
    coupon = models.ForeignKey(
        "Coupon", on_delete=models.PROTECT, null=True, blank=True, related_name="internal_quotes"
    )
    coupon_code_snapshot = models.CharField(max_length=64, null=True, blank=True)
    fixed_discount_paise_snapshot = models.PositiveBigIntegerField(null=True, blank=True)
    percentage_discount_snapshot = models.DecimalField(
        max_digits=7, decimal_places=4, null=True, blank=True
    )
    profile_price_paise = models.PositiveBigIntegerField()
    discount_paise = models.PositiveBigIntegerField(default=0)
    tax_paise = models.PositiveBigIntegerField()
    domain_fee_paise = models.PositiveBigIntegerField()
    processing_fee_paise = models.PositiveBigIntegerField()
    agent_fee_paise = models.PositiveBigIntegerField()
    total_paise = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, default="INR")
    displayed_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(currency="INR"), name="internal_quote_currency_inr"),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        coupon__isnull=True, coupon_code_snapshot__isnull=True,
                        fixed_discount_paise_snapshot__isnull=True,
                        percentage_discount_snapshot__isnull=True, discount_paise=0,
                    )
                    | (
                        models.Q(coupon__isnull=False, coupon_code_snapshot__isnull=False)
                        & ~models.Q(coupon_code_snapshot="")
                        & models.Q(coupon_code_snapshot=Upper("coupon_code_snapshot"))
                        & (
                            models.Q(
                                fixed_discount_paise_snapshot__isnull=False,
                                percentage_discount_snapshot__isnull=True,
                            )
                            | models.Q(
                                fixed_discount_paise_snapshot__isnull=True,
                                percentage_discount_snapshot__isnull=False,
                            )
                        )
                    )
                ),
                name="internal_quote_coupon_shape",
            ),
            models.CheckConstraint(
                condition=models.Q(discount_paise__lte=models.F("profile_price_paise")),
                name="internal_quote_discount_lte_price",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(percentage_discount_snapshot__isnull=True)
                    | models.Q(
                        percentage_discount_snapshot__gte=0,
                        percentage_discount_snapshot__lte=100,
                    )
                ),
                name="internal_quote_percentage_range",
            ),
        ]


class Coupon(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=64, null=True, blank=True)
    creation_operation_id = models.UUIDField(unique=True, null=True, blank=True)
    fixed_discount_paise = models.PositiveBigIntegerField(null=True, blank=True)
    percentage_discount = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveBigIntegerField(null=True, blank=True)
    all_customers = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(code__isnull=True)
                    | (~models.Q(code="") & models.Q(code=Upper("code")))
                ),
                name="coupon_code_canonical",
            ),
            models.UniqueConstraint(
                Lower("code"), condition=models.Q(code__isnull=False), name="coupon_code_ci_uq"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(fixed_discount_paise__isnull=True)
                    | models.Q(percentage_discount__isnull=True)
                ),
                name="coupon_one_discount",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(percentage_discount__isnull=True)
                    | models.Q(percentage_discount__gte=0, percentage_discount__lte=100)
                ),
                name="coupon_percentage_range",
            ),
        ]


class CouponEligibleAccount(models.Model):
    coupon = models.ForeignKey(Coupon, on_delete=models.PROTECT, related_name="eligible_accounts")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="eligible_coupons")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["coupon", "account"], name="coupon_eligible_account_uq")
        ]


class CouponReservation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    coupon = models.ForeignKey(Coupon, on_delete=models.PROTECT, related_name="reservations")
    owner = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="coupon_reservations")
    profile = models.ForeignKey(Profile, on_delete=models.PROTECT, related_name="coupon_reservations")
    operation_id = models.UUIDField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class CouponChargeBinding(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reservation = models.OneToOneField(
        CouponReservation, on_delete=models.PROTECT, related_name="charge_binding"
    )
    charge_reference = models.UUIDField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class JourneyCheck(models.Model):
    journey = models.CharField(max_length=64)
    scheduled_at = models.DateTimeField()
    succeeded = models.BooleanField()
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["journey", "scheduled_at"], name="journey_check_slot_uq")
        ]


class JourneyMonitor(models.Model):
    journey = models.CharField(max_length=64, unique=True)
    start_at = models.DateTimeField()
    next_slot = models.DateTimeField()
    consecutive_failures = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(consecutive_failures__lte=2),
                name="journey_monitor_failures_lte_2",
            )
        ]


class JourneyFailureAlert(models.Model):
    monitor = models.ForeignKey(JourneyMonitor, on_delete=models.PROTECT, related_name="alerts")
    triggered_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["monitor", "triggered_at"], name="journey_alert_slot_uq")
        ]


class SupportTicket(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        WAITING_CUSTOMER = "waiting_customer", "Waiting for customer"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    operation_id = models.UUIDField(unique=True)
    owner = models.ForeignKey(
        Account, on_delete=models.PROTECT, null=True, blank=True, related_name="support_tickets"
    )
    profile = models.ForeignKey(
        Profile, on_delete=models.PROTECT, null=True, blank=True, related_name="support_tickets"
    )
    contact_email = models.CharField(max_length=254)
    category = models.CharField(max_length=100)
    description = models.TextField()
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN)
    initial_priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.NORMAL)
    priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.NORMAL)
    revision = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(profile__isnull=True) | models.Q(owner__isnull=False),
                name="ticket_profile_requires_owner",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=("open", "in_progress", "waiting_customer", "resolved", "closed")
                ),
                name="ticket_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(initial_priority__in=("low", "normal", "high", "urgent")),
                name="ticket_initial_priority_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(priority__in=("low", "normal", "high", "urgent")),
                name="ticket_priority_valid",
            ),
        ]


class TicketNotification(models.Model):
    class Kind(models.TextChoices):
        CREATED = "created", "Created"
        STATUS_CHANGED = "status_changed", "Status changed"
        PRIORITY_CHANGED = "priority_changed", "Priority changed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(SupportTicket, on_delete=models.PROTECT, related_name="notifications")
    revision = models.PositiveBigIntegerField()
    kind = models.CharField(max_length=24, choices=Kind.choices)
    status = models.CharField(max_length=24, choices=SupportTicket.Status.choices)
    priority = models.CharField(max_length=16, choices=SupportTicket.Priority.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["ticket", "revision"], name="ticket_notification_revision_uq"),
            models.CheckConstraint(
                condition=models.Q(kind__in=("created", "status_changed", "priority_changed")),
                name="ticket_notification_kind_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=("open", "in_progress", "waiting_customer", "resolved", "closed")
                ),
                name="ticket_notification_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(priority__in=("low", "normal", "high", "urgent")),
                name="ticket_notification_priority_valid",
            ),
        ]


class ProfileSnapshot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(Profile, on_delete=models.PROTECT, related_name="snapshots")
    sequence = models.PositiveBigIntegerField()
    source_draft_id = models.UUIDField()
    source_revision = models.PositiveBigIntegerField()
    operation_id = models.UUIDField(unique=True, null=True, blank=True)
    data = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "sequence"], name="profile_snapshot_sequence_uq")
        ]
