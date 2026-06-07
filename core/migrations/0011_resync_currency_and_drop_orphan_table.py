"""Re-sync transaction currency columns from gateway_response JSON."""

from django.db import migrations


RESYNC_CURRENCY_SQL = """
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


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0010_transactions_log_currency"),
    ]

    operations = [
        migrations.RunSQL(RESYNC_CURRENCY_SQL, reverse_sql=migrations.RunSQL.noop),
    ]
