# Generated manually. Includes legacy unmanaged models in migration state so
# references to AUTH_USER_MODEL and related unmanaged tables resolve cleanly.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Building",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("building_name", models.CharField(max_length=255)),
                ("building_number", models.CharField(max_length=20)),
                ("area", models.BigIntegerField()),
                ("address", models.CharField(max_length=500)),
            ],
            options={"managed": False, "db_table": "buildings"},
        ),
        migrations.CreateModel(
            name="CancelationReason",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("reason", models.CharField(max_length=255)),
                ("category", models.CharField(blank=True, max_length=50, null=True)),
                ("is_refundable", models.BooleanField()),
                ("default_refund_rate", models.DecimalField(blank=True, decimal_places=2, max_digits=3, null=True)),
            ],
            options={"managed": False, "db_table": "cancelation_reasons"},
        ),
        migrations.CreateModel(
            name="Platform",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=100, unique=True)),
                ("description", models.TextField(blank=True, null=True)),
                ("joining_date", models.DateField(blank=True, null=True)),
                ("deactivation_date", models.DateField(blank=True, null=True)),
                ("commission_rate", models.DecimalField(decimal_places=4, max_digits=5)),
                ("usd_exchange_rate", models.DecimalField(decimal_places=4, max_digits=10)),
                ("is_active", models.BooleanField()),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
            ],
            options={"managed": False, "db_table": "platforms"},
        ),
        migrations.CreateModel(
            name="RoomStatus",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("status", models.CharField(max_length=50, unique=True)),
            ],
            options={"managed": False, "db_table": "room_status"},
        ),
        migrations.CreateModel(
            name="RoomType",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("type", models.CharField(max_length=100, unique=True)),
            ],
            options={"managed": False, "db_table": "room_type"},
        ),
        migrations.CreateModel(
            name="TransactionSource",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("source", models.CharField(max_length=100, unique=True)),
            ],
            options={"managed": False, "db_table": "transaction_sources"},
        ),
        migrations.CreateModel(
            name="TransactionType",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("type", models.CharField(max_length=100, unique=True)),
            ],
            options={"managed": False, "db_table": "transaction_types"},
        ),
        migrations.CreateModel(
            name="UserType",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("type", models.CharField(max_length=50, unique=True)),
            ],
            options={"managed": False, "db_table": "user_types"},
        ),
        migrations.CreateModel(
            name="User",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("last_login", models.DateTimeField(blank=True, db_column="creationdate", null=True, verbose_name="last login")),
                ("password", models.CharField(db_column="password_hash", max_length=128, verbose_name="password")),
                ("firstname", models.CharField(max_length=100)),
                ("middlename", models.CharField(blank=True, max_length=100, null=True)),
                ("lastname", models.CharField(max_length=100)),
                ("email", models.EmailField(max_length=255, unique=True)),
                ("nationality", models.CharField(blank=True, max_length=100, null=True)),
                ("preferred_language", models.CharField(blank=True, max_length=10, null=True)),
                ("mobile", models.CharField(blank=True, max_length=20, null=True)),
                ("username", models.CharField(blank=True, max_length=150, null=True, unique=True)),
                ("is_active", models.BooleanField()),
                ("is_verified", models.BooleanField()),
                ("auth_provider", models.CharField(max_length=20)),
                ("product_announcement_opt_in", models.BooleanField()),
                (
                    "user_type",
                    models.ForeignKey(
                        blank=True,
                        db_column="user_type_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="users",
                        to="core.usertype",
                    ),
                ),
            ],
            options={"managed": False, "db_table": "users"},
        ),
        migrations.CreateModel(
            name="Room",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("room_name", models.CharField(blank=True, max_length=255, null=True)),
                ("room_number", models.CharField(max_length=20, unique=True)),
                ("floor_number", models.IntegerField()),
                ("capacity", models.IntegerField()),
                ("max_beds", models.IntegerField(blank=True, null=True)),
                ("area_m2", models.DecimalField(decimal_places=1, max_digits=5)),
                ("bathrooms", models.IntegerField(blank=True, null=True)),
                ("websites_price_per_night", models.DecimalField(decimal_places=2, max_digits=10)),
                ("is_available", models.BooleanField()),
                ("activation_date", models.DateTimeField(blank=True, null=True)),
                ("deactivation_date", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "building",
                    models.ForeignKey(
                        blank=True,
                        db_column="building_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        to="core.building",
                    ),
                ),
                (
                    "room_status",
                    models.ForeignKey(
                        blank=True,
                        db_column="room_status_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        to="core.roomstatus",
                    ),
                ),
                (
                    "room_type",
                    models.ForeignKey(
                        blank=True,
                        db_column="room_type_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        to="core.roomtype",
                    ),
                ),
            ],
            options={"managed": False, "db_table": "rooms"},
        ),
        migrations.CreateModel(
            name="Reservation",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("creation_date", models.DateTimeField()),
                ("check_in", models.DateField()),
                ("check_out", models.DateField()),
                ("notes", models.TextField(blank=True, null=True)),
                ("total_payment", models.DecimalField(decimal_places=2, max_digits=10)),
                ("actually_paid", models.DecimalField(decimal_places=2, max_digits=10)),
                ("confirmed", models.BooleanField()),
                ("confirmation_date", models.DateTimeField(blank=True, null=True)),
                ("confirmed_by", models.CharField(blank=True, max_length=100, null=True)),
                ("canceled", models.BooleanField()),
                ("cancelation_date", models.DateTimeField(blank=True, null=True)),
                ("canceled_by", models.CharField(blank=True, max_length=100, null=True)),
                ("cancelation_note", models.TextField(blank=True, null=True)),
                ("cancelation_policy_rate", models.DecimalField(blank=True, decimal_places=2, max_digits=3, null=True)),
                ("hold", models.BooleanField()),
                ("holding_date", models.DateTimeField(blank=True, null=True)),
                ("held_by", models.CharField(blank=True, max_length=100, null=True)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                ("ota_source", models.CharField(blank=True, max_length=32, null=True)),
                ("ota_reservation_id", models.CharField(blank=True, max_length=64, null=True)),
                (
                    "cancelation_reason",
                    models.ForeignKey(
                        blank=True,
                        db_column="cancelation_reason_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        to="core.cancelationreason",
                    ),
                ),
                (
                    "platform",
                    models.ForeignKey(
                        blank=True,
                        db_column="platform_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="reservations",
                        to="core.platform",
                    ),
                ),
                (
                    "room",
                    models.ForeignKey(
                        db_column="room_id",
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="reservations",
                        to="core.room",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        blank=True,
                        db_column="user_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="reservations",
                        to="core.user",
                    ),
                ),
            ],
            options={
                "managed": False,
                "db_table": "reservations",
                "unique_together": {("ota_source", "ota_reservation_id")},
            },
        ),
        migrations.CreateModel(
            name="UsersProfile",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("phone", models.CharField(max_length=20)),
                ("avatar", models.CharField(blank=True, max_length=100, null=True)),
                ("currency_preference", models.CharField(max_length=3)),
                ("language", models.CharField(max_length=5)),
                ("bio", models.TextField()),
                ("timezone", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "user",
                    models.OneToOneField(
                        db_column="user_id",
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="profile",
                        to="core.user",
                    ),
                ),
                ("role", models.CharField(max_length=30)),
            ],
            options={"managed": False, "db_table": "users_profile"},
        ),
        migrations.CreateModel(
            name="TransactionsLog",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=10)),
                ("payment_method", models.CharField(blank=True, max_length=50, null=True)),
                ("payment_reference", models.CharField(blank=True, max_length=100, null=True)),
                ("transaction_status", models.CharField(max_length=20)),
                ("gateway_response", models.JSONField(blank=True, null=True)),
                ("processed_by", models.BigIntegerField(blank=True, null=True)),
                ("processed_at", models.DateTimeField(blank=True, null=True)),
                ("notes", models.TextField(blank=True, null=True)),
                ("creation_date", models.DateTimeField()),
                ("created_by", models.CharField(blank=True, max_length=100, null=True)),
                ("updated_at", models.DateTimeField()),
                ("updated_by", models.CharField(blank=True, max_length=100, null=True)),
                (
                    "reservation",
                    models.ForeignKey(
                        db_column="reservation_id",
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="transactions",
                        to="core.reservation",
                    ),
                ),
                (
                    "transaction_source",
                    models.ForeignKey(
                        blank=True,
                        db_column="transaction_source_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        to="core.transactionsource",
                    ),
                ),
                (
                    "transaction_type",
                    models.ForeignKey(
                        db_column="transaction_type_id",
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        to="core.transactiontype",
                    ),
                ),
            ],
            options={"managed": False, "db_table": "transactions_log"},
        ),
        migrations.CreateModel(
            name="Currency",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=10, unique=True)),
                ("name", models.CharField(max_length=100)),
                ("conversion_rate_to_egp", models.DecimalField(decimal_places=4, max_digits=10)),
                ("is_fixed", models.BooleanField(default=False)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="currencies_created",
                        to="core.user",
                    ),
                ),
            ],
            options={"managed": True, "db_table": "core_currency"},
        ),
        migrations.CreateModel(
            name="DetailedTransactionLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("split_amount", models.DecimalField(decimal_places=2, max_digits=10)),
                ("split_currency_code", models.CharField(max_length=10)),
                ("split_currency_rate", models.DecimalField(decimal_places=4, max_digits=10)),
                ("split_type", models.CharField(max_length=50)),
                ("description", models.TextField(blank=True)),
                ("is_settled", models.BooleanField(default=False)),
                ("settled_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "parent_transaction_log",
                    models.ForeignKey(
                        db_constraint=False,
                        db_column="parent_transaction_log_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="splits",
                        to="core.transactionslog",
                    ),
                ),
                (
                    "settled_by",
                    models.ForeignKey(
                        blank=True,
                        db_column="settled_by_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="splits_settled",
                        to="core.user",
                    ),
                ),
            ],
            options={"managed": True, "db_table": "core_detailedtransactionlog"},
        ),
    ]
