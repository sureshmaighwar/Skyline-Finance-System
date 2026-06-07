"""Add currency_code and currency_rate columns to unmanaged transactions_log."""

from django.db import migrations, models


ADD_COLUMNS_SQL = """
ALTER TABLE "public"."transactions_log"
    ADD COLUMN IF NOT EXISTS "currency_code" varchar(10) NULL,
    ADD COLUMN IF NOT EXISTS "currency_rate" numeric(14,4) NULL;
"""

BACKFILL_FROM_JSON_SQL = """
UPDATE "public"."transactions_log"
SET
    "currency_code" = UPPER(
        LEFT(
            TRIM(BOTH FROM COALESCE(
                "gateway_response"#>>'{receptionist_currency,code}',
                'EGP'
            )),
            10
        )
    ),
    "currency_rate" = COALESCE(
        NULLIF("gateway_response"#>>'{receptionist_currency,rate}', '')::numeric,
        1
    )
WHERE "gateway_response" IS NOT NULL
  AND "gateway_response"#>>'{receptionist_currency,code}' IS NOT NULL;
"""

DEFAULT_REMAINING_SQL = """
UPDATE "public"."transactions_log"
SET
    "currency_code" = COALESCE("currency_code", 'EGP'),
    "currency_rate" = COALESCE("currency_rate", 1)
WHERE "currency_code" IS NULL OR "currency_rate" IS NULL;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0009_reservation_invoice_meta"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(ADD_COLUMNS_SQL, reverse_sql=migrations.RunSQL.noop),
                migrations.RunSQL(BACKFILL_FROM_JSON_SQL, reverse_sql=migrations.RunSQL.noop),
                migrations.RunSQL(DEFAULT_REMAINING_SQL, reverse_sql=migrations.RunSQL.noop),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="transactionslog",
                    name="currency_code",
                    field=models.CharField(blank=True, max_length=10, null=True),
                ),
                migrations.AddField(
                    model_name="transactionslog",
                    name="currency_rate",
                    field=models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True),
                ),
            ],
        ),
    ]
