"""
ORM models: reflected legacy PostgreSQL tables (managed=False) plus two new tables.

Schema is aligned with `real_schema.txt` (inspectdb). Do not alter legacy DDL via Django.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth.base_user import AbstractBaseUser
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Building(models.Model):
    id = models.BigAutoField(primary_key=True)
    building_name = models.CharField(max_length=255)
    building_number = models.CharField(max_length=20)
    area = models.BigIntegerField()
    address = models.CharField(max_length=500)

    class Meta:
        managed = False
        db_table = "buildings"


class RoomType(models.Model):
    id = models.BigAutoField(primary_key=True)
    type = models.CharField(max_length=100, unique=True)

    class Meta:
        managed = False
        db_table = "room_type"


class RoomStatus(models.Model):
    id = models.BigAutoField(primary_key=True)
    status = models.CharField(max_length=50, unique=True)

    class Meta:
        managed = False
        db_table = "room_status"


class UserType(models.Model):
    id = models.BigAutoField(primary_key=True)
    type = models.CharField(max_length=50, unique=True)

    class Meta:
        managed = False
        db_table = "user_types"


class TransactionSource(models.Model):
    id = models.BigAutoField(primary_key=True)
    source = models.CharField(max_length=100, unique=True)

    class Meta:
        managed = False
        db_table = "transaction_sources"


class TransactionType(models.Model):
    id = models.BigAutoField(primary_key=True)
    type = models.CharField(max_length=100, unique=True)

    class Meta:
        managed = False
        db_table = "transaction_types"


class Platform(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, null=True)
    joining_date = models.DateField(blank=True, null=True)
    deactivation_date = models.DateField(blank=True, null=True)
    commission_rate = models.DecimalField(max_digits=5, decimal_places=4)
    usd_exchange_rate = models.DecimalField(max_digits=10, decimal_places=4)
    is_active = models.BooleanField()
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "platforms"


class CancelationReason(models.Model):
    id = models.BigAutoField(primary_key=True)
    reason = models.CharField(max_length=255)
    category = models.CharField(max_length=50, blank=True, null=True)
    is_refundable = models.BooleanField()
    default_refund_rate = models.DecimalField(max_digits=3, decimal_places=2, blank=True, null=True)

    class Meta:
        managed = False
        db_table = "cancelation_reasons"


class Room(models.Model):
    id = models.BigAutoField(primary_key=True)
    room_name = models.CharField(max_length=255, blank=True, null=True)
    room_number = models.CharField(max_length=20, unique=True)
    building = models.ForeignKey(Building, models.DO_NOTHING, blank=True, null=True, db_column="building_id")
    floor_number = models.IntegerField()
    capacity = models.IntegerField()
    max_beds = models.IntegerField(blank=True, null=True)
    area_m2 = models.DecimalField(max_digits=5, decimal_places=1)
    bathrooms = models.IntegerField(blank=True, null=True)
    room_type = models.ForeignKey(RoomType, models.DO_NOTHING, blank=True, null=True, db_column="room_type_id")
    room_status = models.ForeignKey(RoomStatus, models.DO_NOTHING, blank=True, null=True, db_column="room_status_id")
    websites_price_per_night = models.DecimalField(max_digits=10, decimal_places=2)
    is_available = models.BooleanField()
    activation_date = models.DateTimeField(blank=True, null=True)
    deactivation_date = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "rooms"


class User(AbstractBaseUser):
    """
    Legacy `public.users` row. `last_login` maps to DB column `creationdate` (account creation time).
    Do not rely on Django updating this field as a session last-login timestamp.
    """

    last_login = models.DateTimeField(_("last login"), blank=True, null=True, db_column="creationdate")
    password = models.CharField(_("password"), max_length=128, db_column="password_hash")

    firstname = models.CharField(max_length=100)
    middlename = models.CharField(max_length=100, blank=True, null=True)
    lastname = models.CharField(max_length=100)
    email = models.EmailField(max_length=255, blank=True, null=True)
    nationality = models.CharField(max_length=100, blank=True, null=True)
    preferred_language = models.CharField(max_length=10, blank=True, null=True)
    mobile = models.CharField(max_length=20, blank=True, null=True)
    user_type = models.ForeignKey(
        UserType,
        models.DO_NOTHING,
        blank=True,
        null=True,
        db_column="user_type_id",
        related_name="users",
    )
    username = models.CharField(max_length=150, unique=True, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    is_verified = models.BooleanField(default=True)
    auth_provider = models.CharField(max_length=20, default="email")
    product_announcement_opt_in = models.BooleanField(default=False)

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["firstname", "lastname"]

    class Meta:
        managed = False
        db_table = "users"

    def __str__(self) -> str:
        return self.email or self.mobile or str(self.pk)

    def get_full_name(self) -> str:
        parts = [self.firstname or "", self.middlename or "", self.lastname or ""]
        return " ".join(p for p in parts if p).strip()

    @property
    def is_staff(self) -> bool:
        return self.effective_role == "admin"

    @property
    def is_superuser(self) -> bool:
        return self.effective_role == "admin"

    @property
    def effective_role(self) -> str:
        profile = getattr(self, "profile", None)
        if profile is not None and profile.role:
            return str(profile.role).lower()
        return ""

    def has_perm(self, perm: str, obj: object | None = None) -> bool:
        return self.is_staff

    def has_module_perms(self, app_label: str) -> bool:
        return self.is_staff


class UsersProfile(models.Model):
    id = models.BigAutoField(primary_key=True)
    phone = models.CharField(max_length=20)
    avatar = models.CharField(max_length=100, blank=True, null=True)
    currency_preference = models.CharField(max_length=3)
    language = models.CharField(max_length=5)
    bio = models.TextField()
    timezone = models.CharField(max_length=64)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    user = models.OneToOneField(User, models.DO_NOTHING, db_column="user_id", related_name="profile")
    role = models.CharField(max_length=30)

    class Meta:
        managed = False
        db_table = "users_profile"


class Reservation(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(User, models.DO_NOTHING, blank=True, null=True, db_column="user_id", related_name="reservations")
    room = models.ForeignKey(Room, models.DO_NOTHING, db_column="room_id", related_name="reservations")
    platform = models.ForeignKey(
        Platform,
        models.DO_NOTHING,
        blank=True,
        null=True,
        db_column="platform_id",
        related_name="reservations",
    )
    creation_date = models.DateTimeField()
    check_in = models.DateField()
    check_out = models.DateField()
    notes = models.TextField(blank=True, null=True)
    total_payment = models.DecimalField(max_digits=10, decimal_places=2)
    actually_paid = models.DecimalField(max_digits=10, decimal_places=2)
    confirmed = models.BooleanField()
    confirmation_date = models.DateTimeField(blank=True, null=True)
    confirmed_by = models.CharField(max_length=100, blank=True, null=True)
    cancelation_reason = models.ForeignKey(
        CancelationReason,
        models.DO_NOTHING,
        blank=True,
        null=True,
        db_column="cancelation_reason_id",
    )
    canceled = models.BooleanField()
    cancelation_date = models.DateTimeField(blank=True, null=True)
    canceled_by = models.CharField(max_length=100, blank=True, null=True)
    cancelation_note = models.TextField(blank=True, null=True)
    cancelation_policy_rate = models.DecimalField(max_digits=3, decimal_places=2, blank=True, null=True)
    hold = models.BooleanField()
    holding_date = models.DateTimeField(blank=True, null=True)
    held_by = models.CharField(max_length=100, blank=True, null=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    ota_source = models.CharField(max_length=32, blank=True, null=True)
    ota_reservation_id = models.CharField(max_length=64, blank=True, null=True)

    class Meta:
        managed = False
        db_table = "reservations"
        unique_together = (("ota_source", "ota_reservation_id"),)


class TransactionsLog(models.Model):
    id = models.BigAutoField(primary_key=True)
    reservation = models.ForeignKey(
        Reservation,
        models.DO_NOTHING,
        db_column="reservation_id",
        related_name="transactions",
    )
    transaction_type = models.ForeignKey(
        TransactionType,
        models.DO_NOTHING,
        db_column="transaction_type_id",
    )
    transaction_source = models.ForeignKey(
        TransactionSource,
        models.DO_NOTHING,
        blank=True,
        null=True,
        db_column="transaction_source_id",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency_code = models.CharField(max_length=10, blank=True, null=True)
    currency_rate = models.DecimalField(max_digits=14, decimal_places=4, blank=True, null=True)
    payment_method = models.CharField(max_length=50, blank=True, null=True)
    payment_reference = models.CharField(max_length=100, blank=True, null=True)
    transaction_status = models.CharField(max_length=20)
    gateway_response = models.JSONField(blank=True, null=True)
    processed_by = models.BigIntegerField(blank=True, null=True)
    processed_at = models.DateTimeField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    creation_date = models.DateTimeField()
    created_by = models.CharField(max_length=100, blank=True, null=True)
    updated_at = models.DateTimeField()
    updated_by = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        managed = False
        db_table = "transactions_log"


class PaymentClearance(models.Model):
    PENDING_TEAM = "pending_team"
    APPROVED_TEAM = "approved_team"
    PENDING_HEAD = "pending_head"
    APPROVED_HEAD = "approved_head"
    REJECTED = "rejected"
    CEO_APPROVED = "ceo_approved"
    CEO_REJECTED = "ceo_rejected"
    RETURNED_TO_HEAD = "returned_to_head"

    CLEARANCE_STATUS_CHOICES = (
        (PENDING_TEAM, "Pending Team"),
        (APPROVED_TEAM, "Approved Team"),
        (PENDING_HEAD, "Pending Head"),
        (APPROVED_HEAD, "Approved Head"),
        (REJECTED, "Rejected"),
        (CEO_APPROVED, "CEO Approved"),
        (CEO_REJECTED, "CEO Rejected"),
        (RETURNED_TO_HEAD, "Returned to Head"),
    )

    transaction_log = models.ForeignKey(
        TransactionsLog,
        models.CASCADE,
        db_column="transaction_log_id",
        related_name="clearance_records",
        db_constraint=False,
    )
    is_cleared = models.BooleanField(default=False)
    clearance_status = models.CharField(
        max_length=30,
        choices=CLEARANCE_STATUS_CHOICES,
        default=PENDING_TEAM,
    )
    payer_name = models.CharField(max_length=150, blank=True)
    payee_name = models.CharField(max_length=150, blank=True)
    cleared_at = models.DateTimeField(blank=True, null=True)
    uncheck_reason = models.TextField(blank=True, null=True)
    cleared_by_team_id = models.BigIntegerField(blank=True, null=True)
    cleared_by_head_id = models.BigIntegerField(blank=True, null=True)
    head_received_from_name = models.CharField(max_length=150, blank=True)
    head_received_at = models.DateTimeField(blank=True, null=True)
    ceo_comment = models.TextField(blank=True, null=True)
    ceo_rejection_reason = models.TextField(blank=True, null=True)
    ceo_approved_at = models.DateTimeField(blank=True, null=True)
    ceo_approved_by_id = models.BigIntegerField(blank=True, null=True)
    head_resubmission_count = models.IntegerField(default=0)
    history = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = "core_paymentclearance"
        unique_together = (("transaction_log",),)
        indexes = [
            models.Index(fields=["clearance_status"], name="paymentclearance_status_idx"),
            models.Index(fields=["is_cleared"], name="paymentclearance_cleared_idx"),
            models.Index(fields=["updated_at"], name="paymentclearance_updated_idx"),
        ]


class Currency(models.Model):
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)
    arabic_name = models.CharField(max_length=100, blank=True)
    conversion_rate_to_egp = models.DecimalField(max_digits=10, decimal_places=4)
    is_fixed = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="currencies_created",
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="currencies_updated",
    )

    class Meta:
        managed = True
        db_table = "core_currency"


class DetailedTransactionLog(models.Model):
    parent_transaction_log = models.ForeignKey(
        TransactionsLog,
        models.CASCADE,
        db_column="parent_transaction_log_id",
        related_name="splits",
        db_constraint=False,
    )
    split_amount = models.DecimalField(max_digits=10, decimal_places=2)
    split_currency_code = models.CharField(max_length=10)
    split_currency_rate = models.DecimalField(max_digits=10, decimal_places=4)
    split_type = models.CharField(max_length=50)
    description = models.TextField(blank=True)
    is_settled = models.BooleanField(default=False)
    settled_at = models.DateTimeField(null=True, blank=True)
    settled_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        db_column="settled_by_id",
        related_name="splits_settled",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "core_detailedtransactionlog"


class SecurityAuditLog(models.Model):
    """Append-only security and financial audit events (managed table only)."""

    ACTION_AUTH_LOGIN = "auth.login"
    ACTION_AUTH_LOGIN_FAIL = "auth.login_fail"
    ACTION_AUTH_LOGOUT = "auth.logout"
    ACTION_AUTH_REFRESH = "auth.refresh"
    ACTION_AUTH_LOCKOUT = "auth.lockout"
    ACTION_PERMISSION_DENIED = "auth.permission_denied"
    ACTION_FINANCIAL = "financial.mutation"

    user = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        db_column="user_id",
        related_name="security_audit_logs",
    )
    actor_label = models.CharField(max_length=254, blank=True, help_text="Masked identifier if user FK cannot be set")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True)
    action = models.CharField(max_length=80, db_index=True)
    resource_type = models.CharField(max_length=80, blank=True)
    resource_id = models.CharField(max_length=64, blank=True)
    success = models.BooleanField(default=True)
    detail = models.TextField(blank=True)
    before_snapshot = models.TextField(blank=True)
    after_snapshot = models.TextField(blank=True)
    history_entry = models.ForeignKey(
        "ModelHistory",
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="audit_logs",
        db_constraint=False,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        managed = True
        db_table = "core_securityauditlog"
        ordering = ("-created_at",)

    def delete(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        """Prevent deletion (append-only)."""
        raise NotImplementedError("SecurityAuditLog rows are append-only.")


class ModelHistory(models.Model):
    """Compact append-only history for core model changes."""

    ACTION_CREATE = "create"
    ACTION_UPDATE = "update"
    ACTION_DELETE = "delete"
    ACTION_CHOICES = [
        (ACTION_CREATE, "Create"),
        (ACTION_UPDATE, "Update"),
        (ACTION_DELETE, "Delete"),
    ]

    app_label = models.CharField(max_length=64, db_index=True)
    model_name = models.CharField(max_length=80, db_index=True)
    object_pk = models.CharField(max_length=128, db_index=True)
    object_repr = models.CharField(max_length=255, blank=True)
    action = models.CharField(max_length=16, choices=ACTION_CHOICES, db_index=True)
    actor = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="model_history_entries",
        db_constraint=False,
    )
    actor_label = models.CharField(max_length=254, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    request_path = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        managed = True
        db_table = "core_modelhistory"
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["app_label", "model_name", "object_pk", "created_at"], name="core_modelhist_obj_idx"),
            models.Index(fields=["action", "created_at"], name="core_modelhist_action_idx"),
        ]

    def delete(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        """Prevent deletion (append-only)."""
        raise NotImplementedError("ModelHistory rows are append-only.")


class IpBlock(models.Model):
    """Blocked client IPs (managed table)."""

    ip_address = models.GenericIPAddressField(unique=True, db_index=True)
    reason = models.CharField(max_length=255, blank=True)
    is_auto = models.BooleanField(default=False)
    blocked_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        db_column="created_by_id",
        related_name="ip_blocks_created",
    )

    class Meta:
        managed = True
        db_table = "core_ipblock"
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.ip_address} ({self.reason or 'blocked'})"


class ReceptionistTransactionMeta(models.Model):
    """Soft-hide receptionist payments without altering legacy transactions_log."""

    transaction_log_id = models.BigIntegerField(unique=True, db_index=True)
    is_hidden = models.BooleanField(default=False)
    hidden_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = "core_receptionisttransactionmeta"


class ReservationInvoiceMeta(models.Model):
    """Guest invoice currency for walk-in reservations (ledger stays EGP in reservations.total_payment)."""

    reservation_id = models.BigIntegerField(unique=True, db_index=True)
    currency_code = models.CharField(max_length=10)
    invoice_amount = models.DecimalField(max_digits=12, decimal_places=2)
    rate_to_egp = models.DecimalField(max_digits=14, decimal_places=4)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = "core_reservationinvoicemeta"


class TransactionRate(models.Model):
    """Persist accounting conversion rate per legacy transaction (managed table only)."""

    transaction_log = models.OneToOneField(
        TransactionsLog,
        models.CASCADE,
        db_column="transaction_log_id",
        related_name="accounting_rate",
        db_constraint=False,
    )
    rate = models.DecimalField(max_digits=18, decimal_places=10)
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        db_column="updated_by_id",
        related_name="transaction_rates_updated",
        db_constraint=False,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = "core_transaction_rate"


class SubTransaction(models.Model):
    """Per-night (or manual) EGP splits for accounting clearance (managed table only)."""

    STATUS_PENDING = "pending"
    STATUS_CLEARED = "cleared"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Pending"),
        (STATUS_CLEARED, "Cleared"),
    )

    parent_transaction_log = models.ForeignKey(
        TransactionsLog,
        models.CASCADE,
        db_column="parent_transaction_log_id",
        related_name="sub_transactions",
        db_constraint=False,
    )
    amount_egp = models.DecimalField(max_digits=12, decimal_places=2)
    split_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        db_column="created_by_id",
        related_name="sub_transactions_created",
        db_constraint=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "core_subtransaction"
        indexes = [
            models.Index(fields=["parent_transaction_log"], name="subtxn_parent_idx"),
            models.Index(fields=["split_date"], name="subtxn_split_date_idx"),
        ]


class ExpensePaymentAccount(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=255)
    currency = models.ForeignKey(
        Currency,
        models.PROTECT,
        related_name="expense_payment_accounts",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="expense_payment_accounts_created",
        db_constraint=False,
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="expense_payment_accounts_updated",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_expense_payment_account"
        ordering = ["code"]


class ExpenseCategory(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=255)
    parent = models.ForeignKey(
        "self",
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="expense_categories_created",
        db_constraint=False,
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="expense_categories_updated",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_expense_category"
        ordering = ["code"]


class ExpenseTaxRate(models.Model):
    name = models.CharField(max_length=100, unique=True)
    rate_percent = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0"))
    kind = models.CharField(max_length=20, default="both")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = "core_expense_tax_rate"
        ordering = ["name"]


class ExpensePaymentMethod(models.Model):
    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "core_expense_payment_method"
        ordering = ["name"]


class Expense(models.Model):
    TAX_EXCLUSIVE = "exclusive"
    TAX_INCLUSIVE = "inclusive"
    TAX_OUT_OF_SCOPE = "out_of_scope"
    TAX_MODE_CHOICES = (
        (TAX_EXCLUSIVE, "Exclusive of Tax"),
        (TAX_INCLUSIVE, "Inclusive of Tax"),
        (TAX_OUT_OF_SCOPE, "Out of Scope of Tax"),
    )

    ref_no = models.PositiveIntegerField(unique=True)
    payee_room = models.ForeignKey(
        Room,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="expenses_as_payee",
        db_constraint=False,
    )
    supplier = models.ForeignKey(
        "Supplier",
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="expenses",
    )
    payment_account = models.ForeignKey(
        "BankAccount",
        models.PROTECT,
        related_name="expenses",
    )
    payment_date = models.DateField()
    payment_method = models.ForeignKey(
        ExpensePaymentMethod,
        models.PROTECT,
        null=True,
        blank=True,
        related_name="expenses",
    )
    currency = models.ForeignKey(Currency, models.PROTECT, related_name="expenses")
    tax_mode = models.CharField(max_length=20, choices=TAX_MODE_CHOICES, default=TAX_EXCLUSIVE)
    memo = models.TextField(blank=True)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    tax_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    total_egp = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="expenses_created",
        db_constraint=False,
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="expenses_updated",
        db_constraint=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = "core_expense"
        indexes = [
            models.Index(fields=["payment_date"], name="expense_payment_date_idx"),
            models.Index(fields=["ref_no"], name="expense_ref_no_idx"),
        ]


class ExpenseLine(models.Model):
    expense = models.ForeignKey(Expense, models.CASCADE, related_name="lines")
    category = models.ForeignKey(
        ExpenseCategory,
        models.PROTECT,
        null=True,
        blank=True,
        related_name="expense_lines",
    )
    chart_account = models.ForeignKey(
        "BankAccount",
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="expense_lines",
    )
    description = models.CharField(max_length=500, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    tax_rate = models.ForeignKey(
        ExpenseTaxRate,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="expense_lines",
    )
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    billable = models.BooleanField(default=False)
    customer = models.ForeignKey(
        "Customer",
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="expense_lines",
    )
    project = models.ForeignKey(
        "CustomerProject",
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="expense_lines",
    )
    project_room = models.ForeignKey(
        Room,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="expense_lines_as_project",
        db_constraint=False,
    )
    line_memo = models.CharField(max_length=500, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        managed = True
        db_table = "core_expense_line"
        ordering = ["sort_order", "id"]


def expense_attachment_upload_to(instance: "ExpenseAttachment", filename: str) -> str:
    return f"expense_attachments/{instance.expense_id}/{filename}"


class ExpenseAttachment(models.Model):
    expense = models.ForeignKey(Expense, models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=expense_attachment_upload_to)
    original_name = models.CharField(max_length=255)
    size_bytes = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="expense_attachments_uploaded",
        db_constraint=False,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "core_expense_attachment"


class BankAccount(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    account_type = models.CharField(max_length=64)
    detail_type = models.CharField(max_length=64, blank=True, default="")
    parent = models.ForeignKey(
        "self",
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
    )
    is_subaccount = models.BooleanField(default=False)
    currency = models.ForeignKey(
        Currency,
        models.PROTECT,
        related_name="bank_accounts",
    )
    starting_balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    reference_balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    reference_balance_egp = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    balance_as_of_date = models.DateField(null=True, blank=True)
    receptionist_register = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bank_accounts_created",
        db_constraint=False,
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bank_accounts_updated",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_bank_account"
        ordering = ["code"]


class BankTransactionType(models.Model):
    name = models.CharField(max_length=100, unique=True)
    kind = models.CharField(max_length=20, default="other")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bank_transaction_types_created",
        db_constraint=False,
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bank_transaction_types_updated",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_bank_transaction_type"
        ordering = ["name"]


class BankProductService(models.Model):
    name = models.CharField(max_length=255, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bank_product_services_created",
        db_constraint=False,
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bank_product_services_updated",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_bank_product_service"
        ordering = ["name"]


class ImportRunQuerySet(models.QuerySet):
    """Helpers for org-scoped import run queries."""

    def for_organization(self, organization_id: int) -> "ImportRunQuerySet":
        return self.filter(organization_id=organization_id)


class ImportRun(models.Model):
    MODE_INITIAL_MIGRATION = "initial_migration"
    MODE_INCREMENTAL = "incremental"
    MODE_FOREIGN_ENRICHMENT = "foreign_currency_enrichment"
    MODE_CHOICES = [
        (MODE_INITIAL_MIGRATION, "Initial migration"),
        (MODE_INCREMENTAL, "Incremental"),
        (MODE_FOREIGN_ENRICHMENT, "Foreign currency enrichment"),
    ]
    STATUS_PENDING = "pending"
    STATUS_RUNNING = "running"
    STATUS_COMPLETED = "completed"
    STATUS_COMPLETED_WITH_QUARANTINE = "completed_with_quarantine"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_RUNNING, "Running"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_COMPLETED_WITH_QUARANTINE, "Completed with quarantine"),
        (STATUS_FAILED, "Failed"),
    ]

    organization_id = models.PositiveIntegerField(
        db_index=True,
        default=getattr(settings, "DEFAULT_ORGANIZATION_ID", 1),
    )
    mode = models.CharField(max_length=32, choices=MODE_CHOICES, default=MODE_INCREMENTAL)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_PENDING)
    source_file_path = models.CharField(max_length=1024, blank=True, default="")
    source_file_name = models.CharField(max_length=255, blank=True, default="")
    source_file_size_bytes = models.BigIntegerField(default=0)
    source_file_hash = models.CharField(max_length=64, db_index=True)
    checkpoint = models.JSONField(default=dict, blank=True)
    stop_go_config = models.JSONField(default=dict, blank=True)
    summary = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="import_runs_created",
        db_constraint=False,
    )

    objects = ImportRunQuerySet.as_manager()

    class Meta:
        managed = True
        db_table = "core_import_run"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization_id", "source_file_hash", "mode"],
                name="core_import_run_org_hash_mode_uniq",
            )
        ]
        indexes = [
            models.Index(fields=["organization_id", "status"], name="core_imp_run_org_status_idx"),
        ]


class RawLedgerRowQuerySet(models.QuerySet):
    """Helpers for org-scoped raw row queries."""

    def for_organization(self, organization_id: int) -> "RawLedgerRowQuerySet":
        return self.filter(organization_id=organization_id)


class RawLedgerRow(models.Model):
    STATUS_STAGED = "staged"
    STATUS_REGISTERED = "registered"
    STATUS_ROUTED = "routed"
    STATUS_QUARANTINED = "quarantined"
    STATUS_CHOICES = [
        (STATUS_STAGED, "Staged"),
        (STATUS_REGISTERED, "Registered"),
        (STATUS_ROUTED, "Routed"),
        (STATUS_QUARANTINED, "Quarantined"),
    ]

    import_run = models.ForeignKey(ImportRun, models.CASCADE, related_name="raw_rows")
    organization_id = models.PositiveIntegerField(
        db_index=True,
        default=getattr(settings, "DEFAULT_ORGANIZATION_ID", 1),
    )
    source_sheet_name = models.CharField(max_length=255)
    source_row_number = models.PositiveIntegerField()
    entry_date = models.DateField(null=True, blank=True)
    transaction_type = models.CharField(max_length=100, blank=True, default="")
    amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    parse_status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_STAGED)
    quarantine_reason = models.CharField(max_length=64, blank=True, default="")
    route_status = models.CharField(max_length=64, blank=True, default="")
    route_message = models.TextField(blank=True, default="")
    raw_payload = models.JSONField(default=dict, blank=True)
    raw_row_fingerprint = models.CharField(max_length=64)
    business_event_fingerprint = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = RawLedgerRowQuerySet.as_manager()

    class Meta:
        managed = True
        db_table = "core_raw_ledger_row"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization_id", "raw_row_fingerprint"],
                name="core_raw_ledger_row_org_raw_fp_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["import_run", "source_sheet_name", "source_row_number"], name="core_raw_row_run_sheet_row_idx"),
            models.Index(fields=["organization_id", "business_event_fingerprint"], name="core_raw_row_org_biz_fp_idx"),
        ]


class ImportRunAuditEvent(models.Model):
    import_run = models.ForeignKey(ImportRun, models.CASCADE, related_name="audit_events")
    organization_id = models.PositiveIntegerField(
        db_index=True,
        default=getattr(settings, "DEFAULT_ORGANIZATION_ID", 1),
    )
    event_type = models.CharField(max_length=64)
    severity = models.CharField(max_length=16, default="info")
    message = models.TextField(blank=True, default="")
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="import_run_audit_events_created",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_import_run_audit_event"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["organization_id", "event_type"], name="core_imp_audit_org_event_idx"),
            models.Index(fields=["import_run", "created_at"], name="core_imp_audit_run_created_idx"),
        ]


class BankRegisterEntry(models.Model):
    SOURCE_MANUAL = "manual"
    SOURCE_RECEPTIONIST = "receptionist"
    SOURCE_JOURNAL = "journal"
    SOURCE_TRANSFER = "transfer"
    SOURCE_BILL_PAYMENT = "bill_payment"
    SOURCE_INVOICE_PAYMENT = "invoice_payment"
    SOURCE_EXPENSE = "expense"
    SOURCE_BILL = "bill"
    SOURCE_INVOICE = "invoice"
    SOURCE_CHOICES = [
        (SOURCE_MANUAL, "Manual"),
        (SOURCE_RECEPTIONIST, "Receptionist"),
        (SOURCE_JOURNAL, "Journal"),
        (SOURCE_TRANSFER, "Transfer"),
        (SOURCE_BILL_PAYMENT, "Bill Payment"),
        (SOURCE_INVOICE_PAYMENT, "Invoice Payment"),
        (SOURCE_EXPENSE, "Expense"),
        (SOURCE_BILL, "Bill"),
        (SOURCE_INVOICE, "Invoice"),
    ]

    bank_account = models.ForeignKey(BankAccount, models.CASCADE, related_name="register_entries")
    entry_date = models.DateField()
    transaction_type = models.ForeignKey(
        BankTransactionType,
        models.PROTECT,
        related_name="register_entries",
    )
    unit_room = models.ForeignKey(
        Room,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bank_register_entries",
        db_constraint=False,
    )
    unit_label = models.CharField(max_length=255, blank=True, default="")
    entry_name = models.CharField(max_length=500, blank=True, default="")
    memo = models.TextField(blank=True, default="")
    category = models.ForeignKey(
        ExpenseCategory,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="bank_register_entries",
    )
    chart_account = models.ForeignKey(
        BankAccount,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="register_entries_as_category",
    )
    side = models.CharField(max_length=10)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    product_service = models.ForeignKey(
        BankProductService,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="register_entries",
    )
    ref_number = models.CharField(max_length=50, blank=True, default="")
    entry_currency = models.ForeignKey(
        Currency,
        models.PROTECT,
        null=True,
        blank=True,
        related_name="register_entries_as_entry_currency",
    )
    exchange_rate = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    foreign_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    foreign_debit = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    foreign_credit = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    line_currency = models.ForeignKey(
        Currency,
        models.PROTECT,
        null=True,
        blank=True,
        related_name="register_entries_as_line_currency",
    )
    qb_extra = models.JSONField(default=dict, blank=True)
    source_type = models.CharField(max_length=20, default=SOURCE_MANUAL, choices=SOURCE_CHOICES)
    source_id = models.PositiveIntegerField(null=True, blank=True)
    import_run = models.ForeignKey(
        ImportRun,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="register_entries",
    )
    source_sheet_name = models.CharField(max_length=255, blank=True, default="")
    source_row_number = models.PositiveIntegerField(null=True, blank=True)
    raw_row_fingerprint = models.CharField(max_length=64, null=True, blank=True)
    affects_balance = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bank_register_entries_created",
        db_constraint=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "core_bank_register_entry"
        ordering = ["-entry_date", "-created_at", "-id"]
        indexes = [
            models.Index(fields=["bank_account", "entry_date"], name="bank_reg_acct_date_idx"),
            models.Index(fields=["import_run", "source_sheet_name"], name="bank_reg_run_sheet_idx"),
            models.Index(fields=["raw_row_fingerprint"], name="bank_reg_raw_fp_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["import_run", "raw_row_fingerprint"],
                name="core_bank_reg_run_raw_fp_uniq",
            ),
        ]


class BillPaymentTerm(models.Model):
    name = models.CharField(max_length=100, unique=True)
    days = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = "core_bill_payment_term"
        ordering = ["days", "name"]


class Supplier(models.Model):
    currency = models.ForeignKey(Currency, models.PROTECT, related_name="suppliers")
    currency_locked = models.BooleanField(default=False)
    title = models.CharField(max_length=50, blank=True, default="")
    first_name = models.CharField(max_length=100, blank=True, default="")
    middle_name = models.CharField(max_length=100, blank=True, default="")
    last_name = models.CharField(max_length=100, blank=True, default="")
    suffix = models.CharField(max_length=50, blank=True, default="")
    display_name = models.CharField(max_length=255)
    company_name = models.CharField(max_length=255, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=50, blank=True, default="")
    mobile = models.CharField(max_length=50, blank=True, default="")
    fax = models.CharField(max_length=50, blank=True, default="")
    other = models.CharField(max_length=100, blank=True, default="")
    website = models.URLField(blank=True, default="")
    email_cc = models.EmailField(blank=True, default="")
    email_bcc = models.EmailField(blank=True, default="")
    street_address_1 = models.CharField(max_length=255, blank=True, default="")
    street_address_2 = models.CharField(max_length=255, blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    province = models.CharField(max_length=100, blank=True, default="")
    postal_code = models.CharField(max_length=20, blank=True, default="")
    country = models.CharField(max_length=100, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    business_id_no = models.CharField(max_length=100, blank=True, default="")
    cost_rate_per_hr = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    billing_rate_per_hr = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    payment_term = models.ForeignKey(
        BillPaymentTerm,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="suppliers",
    )
    account_no = models.CharField(max_length=100, blank=True, default="")
    default_expense_category = models.ForeignKey(
        ExpenseCategory,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="suppliers_default",
    )
    reported_open_balance = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="suppliers_created",
        db_constraint=False,
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="suppliers_updated",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_supplier"
        ordering = ["display_name"]


def supplier_attachment_upload_to(instance: "SupplierAttachment", filename: str) -> str:
    return f"supplier_attachments/{instance.supplier_id}/{filename}"


class SupplierAttachment(models.Model):
    supplier = models.ForeignKey(Supplier, models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=supplier_attachment_upload_to)
    original_name = models.CharField(max_length=255)
    size_bytes = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="supplier_attachments_uploaded",
        db_constraint=False,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "core_supplier_attachment"


class Customer(models.Model):
    SALES_FORM_PRINT = "print"
    SALES_FORM_EMAIL = "email"
    SALES_FORM_BOTH = "both"
    SALES_FORM_DELIVERY_CHOICES = [
        (SALES_FORM_PRINT, "Print"),
        (SALES_FORM_EMAIL, "Email"),
        (SALES_FORM_BOTH, "Print and email"),
    ]

    name = models.CharField(max_length=255)
    display_name = models.CharField(max_length=255, default="")
    currency = models.ForeignKey(Currency, models.SET_NULL, null=True, blank=True, related_name="customers")
    title = models.CharField(max_length=50, blank=True, default="")
    first_name = models.CharField(max_length=100, blank=True, default="")
    middle_name = models.CharField(max_length=100, blank=True, default="")
    last_name = models.CharField(max_length=100, blank=True, default="")
    suffix = models.CharField(max_length=50, blank=True, default="")
    company_name = models.CharField(max_length=255, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=50, blank=True, default="")
    mobile = models.CharField(max_length=50, blank=True, default="")
    fax = models.CharField(max_length=50, blank=True, default="")
    email_cc = models.EmailField(blank=True, default="")
    email_bcc = models.EmailField(blank=True, default="")
    other = models.CharField(max_length=100, blank=True, default="")
    website = models.URLField(blank=True, default="")
    is_sub_customer = models.BooleanField(default=False)
    parent_customer = models.ForeignKey(
        "self",
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="sub_customers",
    )
    billing_address_line_1 = models.CharField(max_length=255, blank=True, default="")
    billing_address_line_2 = models.CharField(max_length=255, blank=True, default="")
    billing_city = models.CharField(max_length=100, blank=True, default="")
    billing_province = models.CharField(max_length=100, blank=True, default="")
    billing_postal_code = models.CharField(max_length=20, blank=True, default="")
    billing_country = models.CharField(max_length=100, blank=True, default="")
    shipping_same_as_billing = models.BooleanField(default=True)
    shipping_address_line_1 = models.CharField(max_length=255, blank=True, default="")
    shipping_address_line_2 = models.CharField(max_length=255, blank=True, default="")
    shipping_city = models.CharField(max_length=100, blank=True, default="")
    shipping_province = models.CharField(max_length=100, blank=True, default="")
    shipping_postal_code = models.CharField(max_length=20, blank=True, default="")
    shipping_country = models.CharField(max_length=100, blank=True, default="")
    payment_term = models.ForeignKey(
        BillPaymentTerm,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="customers",
    )
    primary_payment_method = models.ForeignKey(
        ExpensePaymentMethod,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="customers",
    )
    sales_form_delivery = models.CharField(
        max_length=20,
        choices=SALES_FORM_DELIVERY_CHOICES,
        blank=True,
        default="",
    )
    invoice_language = models.CharField(max_length=20, blank=True, default="en")
    sales_tax_registration = models.CharField(max_length=100, blank=True, default="")
    opening_balance = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    opening_balance_as_of = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="customers_created",
        db_constraint=False,
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="customers_updated",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_customer"
        ordering = ["display_name", "name"]
        indexes = [
            models.Index(fields=["display_name"]),
            models.Index(fields=["company_name"]),
            models.Index(fields=["email"]),
        ]


class CustomerProject(models.Model):
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_IN_PROGRESS, "In progress"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    customer = models.ForeignKey(Customer, models.CASCADE, related_name="projects")
    name = models.CharField(max_length=255)
    room = models.ForeignKey(
        Room,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="customer_projects",
        db_constraint=False,
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_IN_PROGRESS)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    external_ref = models.CharField(max_length=100, blank=True, default="")
    budget_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    reported_income = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    reported_costs = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    reported_profit = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = "core_customer_project"
        ordering = ["name"]


class JournalEntry(models.Model):
    journal_no = models.PositiveIntegerField(unique=True)
    journal_date = models.DateField()
    currency = models.ForeignKey(Currency, models.PROTECT, related_name="journal_entries")
    exchange_rate = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    memo = models.TextField(blank=True, default="")
    is_posted = models.BooleanField(default=False)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="journal_entries_voided",
        db_constraint=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="journal_entries_created",
        db_constraint=False,
    )
    updated_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="journal_entries_updated",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_journal_entry"
        ordering = ["-journal_date", "-journal_no"]


class JournalEntryLine(models.Model):
    journal_entry = models.ForeignKey(JournalEntry, models.CASCADE, related_name="lines")
    line_no = models.PositiveIntegerField(default=1)
    bank_account = models.ForeignKey(BankAccount, models.PROTECT, related_name="journal_lines")
    debit = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    credit = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    description = models.CharField(max_length=500, blank=True, default="")
    customer = models.ForeignKey(Customer, models.SET_NULL, null=True, blank=True, related_name="journal_lines")
    project = models.ForeignKey(
        CustomerProject,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="journal_lines",
    )
    tax_rate = models.ForeignKey(
        ExpenseTaxRate,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="journal_lines",
    )

    class Meta:
        managed = True
        db_table = "core_journal_entry_line"
        ordering = ["line_no", "id"]


class BankTransfer(models.Model):
    from_account = models.ForeignKey(BankAccount, models.PROTECT, related_name="transfers_out")
    to_account = models.ForeignKey(BankAccount, models.PROTECT, related_name="transfers_in")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.ForeignKey(Currency, models.PROTECT, related_name="transfers")
    exchange_rate = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    transfer_date = models.DateField()
    memo = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="transfers_created",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_bank_transfer"
        ordering = ["-transfer_date", "-id"]


class Bill(models.Model):
    STATUS_OPEN = "open"
    STATUS_PARTIAL = "partial"
    STATUS_PAID = "paid"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_PARTIAL, "Partial"),
        (STATUS_PAID, "Paid"),
    ]
    AMOUNTS_EXCLUSIVE = "exclusive"
    AMOUNTS_INCLUSIVE = "inclusive"
    AMOUNTS_OUT_OF_SCOPE = "out_of_scope"
    AMOUNTS_CHOICES = [
        (AMOUNTS_EXCLUSIVE, "Exclusive"),
        (AMOUNTS_INCLUSIVE, "Inclusive"),
        (AMOUNTS_OUT_OF_SCOPE, "Out of Scope"),
    ]

    supplier = models.ForeignKey(Supplier, models.PROTECT, related_name="bills")
    customer = models.ForeignKey(Customer, models.SET_NULL, null=True, blank=True, related_name="bills")
    bill_no = models.CharField(max_length=50, blank=True, default="")
    bill_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    term = models.ForeignKey(
        BillPaymentTerm,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="bills",
    )
    mailing_address = models.TextField(blank=True, default="")
    currency = models.ForeignKey(Currency, models.PROTECT, related_name="bills")
    exchange_rate = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    amounts_are = models.CharField(max_length=20, default=AMOUNTS_EXCLUSIVE, choices=AMOUNTS_CHOICES)
    memo = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, default=STATUS_OPEN, choices=STATUS_CHOICES)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    tax_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    balance_due = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bills_created",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_bill"
        ordering = ["-bill_date", "-id"]


class BillCategoryLine(models.Model):
    bill = models.ForeignKey(Bill, models.CASCADE, related_name="category_lines")
    category = models.ForeignKey(ExpenseCategory, models.SET_NULL, null=True, blank=True, related_name="bill_lines")
    chart_account = models.ForeignKey(
        BankAccount,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="bill_category_lines",
    )
    description = models.CharField(max_length=500, blank=True, default="")
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    tax_rate = models.ForeignKey(ExpenseTaxRate, models.SET_NULL, null=True, blank=True, related_name="bill_category_lines")
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    billable = models.BooleanField(default=False)
    customer = models.ForeignKey(Customer, models.SET_NULL, null=True, blank=True, related_name="bill_category_lines")
    project = models.ForeignKey(
        CustomerProject,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="bill_category_lines",
    )
    sort_order = models.PositiveIntegerField(default=0)
    line_memo = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        managed = True
        db_table = "core_bill_category_line"
        ordering = ["sort_order", "id"]


class BillItemLine(models.Model):
    bill = models.ForeignKey(Bill, models.CASCADE, related_name="item_lines")
    product_service = models.ForeignKey(
        BankProductService,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="bill_item_lines",
    )
    description = models.CharField(max_length=500, blank=True, default="")
    qty = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal("1"))
    rate = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    tax_rate = models.ForeignKey(ExpenseTaxRate, models.SET_NULL, null=True, blank=True, related_name="bill_item_lines")
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    billable = models.BooleanField(default=False)
    customer = models.ForeignKey(Customer, models.SET_NULL, null=True, blank=True, related_name="bill_item_lines")
    project = models.ForeignKey(
        CustomerProject,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="bill_item_lines",
    )
    sort_order = models.PositiveIntegerField(default=0)
    line_memo = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        managed = True
        db_table = "core_bill_item_line"
        ordering = ["sort_order", "id"]


def bill_attachment_upload_to(instance: "BillAttachment", filename: str) -> str:
    return f"bill_attachments/{instance.bill_id}/{filename}"


class BillAttachment(models.Model):
    bill = models.ForeignKey(Bill, models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=bill_attachment_upload_to)
    original_name = models.CharField(max_length=255)
    size_bytes = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bill_attachments_uploaded",
        db_constraint=False,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "core_bill_attachment"


class BillPayment(models.Model):
    payment_account = models.ForeignKey(BankAccount, models.PROTECT, related_name="bill_payments")
    payment_date = models.DateField()
    currency = models.ForeignKey(Currency, models.PROTECT, related_name="bill_payments")
    exchange_rate = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    memo = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="bill_payments_created",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_bill_payment"
        ordering = ["-payment_date", "-id"]


class BillPaymentLine(models.Model):
    bill_payment = models.ForeignKey(BillPayment, models.CASCADE, related_name="lines")
    bill = models.ForeignKey(Bill, models.PROTECT, related_name="payment_lines")
    credit_applied = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    payment_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))

    class Meta:
        managed = True
        db_table = "core_bill_payment_line"
        ordering = ["id"]


class Invoice(models.Model):
    STATUS_OPEN = "open"
    STATUS_PARTIAL = "partial"
    STATUS_PAID = "paid"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_PARTIAL, "Partial"),
        (STATUS_PAID, "Paid"),
    ]
    AMOUNTS_EXCLUSIVE = "exclusive"
    AMOUNTS_INCLUSIVE = "inclusive"
    AMOUNTS_OUT_OF_SCOPE = "out_of_scope"
    AMOUNTS_CHOICES = [
        (AMOUNTS_EXCLUSIVE, "Exclusive"),
        (AMOUNTS_INCLUSIVE, "Inclusive"),
        (AMOUNTS_OUT_OF_SCOPE, "Out of Scope"),
    ]
    DISCOUNT_PERCENT = "percent"
    DISCOUNT_AMOUNT = "amount"
    DISCOUNT_TYPE_CHOICES = [
        (DISCOUNT_PERCENT, "Percent"),
        (DISCOUNT_AMOUNT, "Amount"),
    ]

    customer_room = models.ForeignKey(
        Room,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="invoices",
        db_constraint=False,
    )
    customer_unit_label = models.CharField(max_length=255, blank=True, default="")
    customer_email = models.EmailField(blank=True, default="")
    bill_to = models.TextField(blank=True, default="")
    invoice_no = models.CharField(max_length=50, blank=True, default="")
    invoice_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    term = models.ForeignKey(
        BillPaymentTerm,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices",
    )
    currency = models.ForeignKey(Currency, models.PROTECT, related_name="invoices")
    exchange_rate = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    amounts_are = models.CharField(max_length=20, default=AMOUNTS_EXCLUSIVE, choices=AMOUNTS_CHOICES)
    discount_type = models.CharField(max_length=20, default=DISCOUNT_PERCENT, choices=DISCOUNT_TYPE_CHOICES)
    discount_value = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    deposit_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    tax_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    balance_due = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    note_to_customer = models.TextField(blank=True, default="")
    statement_memo = models.TextField(blank=True, default="")
    memo = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, default=STATUS_OPEN, choices=STATUS_CHOICES)
    form_settings = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="invoices_created",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_invoice"
        ordering = ["-invoice_date", "-id"]
        indexes = [
            models.Index(fields=["status", "customer_room", "due_date"]),
            models.Index(fields=["invoice_no"]),
        ]


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, models.CASCADE, related_name="lines")
    service_date = models.DateField(null=True, blank=True)
    product_service = models.ForeignKey(
        BankProductService,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoice_lines",
    )
    description = models.CharField(max_length=500, blank=True, default="")
    qty = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal("1"))
    rate = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    tax_rate = models.ForeignKey(ExpenseTaxRate, models.SET_NULL, null=True, blank=True, related_name="invoice_lines")
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        managed = True
        db_table = "core_invoice_line"
        ordering = ["sort_order", "id"]


def invoice_attachment_upload_to(instance: "InvoiceAttachment", filename: str) -> str:
    return f"invoice_attachments/{instance.invoice_id}/{filename}"


class InvoiceAttachment(models.Model):
    invoice = models.ForeignKey(Invoice, models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=invoice_attachment_upload_to)
    original_name = models.CharField(max_length=255)
    size_bytes = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="invoice_attachments_uploaded",
        db_constraint=False,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "core_invoice_attachment"


class InvoicePayment(models.Model):
    customer_room = models.ForeignKey(
        Room,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="invoice_payments",
        db_constraint=False,
    )
    customer_unit_label = models.CharField(max_length=255, blank=True, default="")
    customer_email = models.EmailField(blank=True, default="")
    send_later = models.BooleanField(default=False)
    payment_date = models.DateField()
    payment_method = models.ForeignKey(
        ExpensePaymentMethod,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoice_payments",
    )
    reference_no = models.CharField(max_length=100, blank=True, default="")
    deposit_account = models.ForeignKey(BankAccount, models.PROTECT, related_name="invoice_payments")
    amount_received = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    amount_applied = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    amount_credit = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    currency = models.ForeignKey(Currency, models.PROTECT, related_name="invoice_payments")
    exchange_rate = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    memo = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="invoice_payments_created",
        db_constraint=False,
    )

    class Meta:
        managed = True
        db_table = "core_invoice_payment"
        ordering = ["-payment_date", "-id"]


class InvoicePaymentLine(models.Model):
    invoice_payment = models.ForeignKey(InvoicePayment, models.CASCADE, related_name="lines")
    invoice = models.ForeignKey(Invoice, models.PROTECT, related_name="payment_lines")
    credit_applied = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    payment_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))

    class Meta:
        managed = True
        db_table = "core_invoice_payment_line"
        ordering = ["id"]


def invoice_payment_attachment_upload_to(instance: "InvoicePaymentAttachment", filename: str) -> str:
    return f"invoice_payment_attachments/{instance.invoice_payment_id}/{filename}"


class InvoicePaymentAttachment(models.Model):
    invoice_payment = models.ForeignKey(InvoicePayment, models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=invoice_payment_attachment_upload_to)
    original_name = models.CharField(max_length=255)
    size_bytes = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(
        User,
        models.DO_NOTHING,
        null=True,
        blank=True,
        related_name="invoice_payment_attachments_uploaded",
        db_constraint=False,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "core_invoice_payment_attachment"
