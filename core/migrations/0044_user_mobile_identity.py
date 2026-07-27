from django.db import migrations, models


def apply_mobile_identity(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute('ALTER TABLE "public"."users" ALTER COLUMN "email" DROP NOT NULL;')
        cursor.execute(
            """
            DO $$
            DECLARE r record;
            BEGIN
                FOR r IN
                    SELECT conname
                    FROM pg_constraint
                    WHERE conrelid = 'public.users'::regclass
                      AND contype = 'u'
                      AND pg_get_constraintdef(oid) ILIKE '%(email)%'
                LOOP
                    EXECUTE format('ALTER TABLE public.users DROP CONSTRAINT IF EXISTS %I', r.conname);
                END LOOP;
            END $$;
            """
        )
        cursor.execute(
            """
            DO $$
            DECLARE r record;
            BEGIN
                FOR r IN
                    SELECT indexname
                    FROM pg_indexes
                    WHERE schemaname = 'public'
                      AND tablename = 'users'
                      AND indexdef ILIKE '%UNIQUE%'
                      AND indexdef ILIKE '%(email)%'
                LOOP
                    EXECUTE format('DROP INDEX IF EXISTS public.%I', r.indexname);
                END LOOP;
            END $$;
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS users_mobile_lookup_idx
            ON public.users (mobile)
            WHERE mobile IS NOT NULL AND btrim(mobile) <> '';
            """
        )


def reverse_mobile_identity(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("DROP INDEX IF EXISTS public.users_mobile_lookup_idx;")
        cursor.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS users_email_unique_not_blank
            ON public.users (email)
            WHERE email IS NOT NULL AND btrim(email) <> '';
            """
        )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0043_model_history"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(apply_mobile_identity, reverse_mobile_identity),
            ],
            state_operations=[
                migrations.AlterField(
                    model_name="user",
                    name="email",
                    field=models.EmailField(blank=True, max_length=255, null=True),
                ),
                migrations.AlterField(
                    model_name="user",
                    name="mobile",
                    field=models.CharField(blank=True, max_length=20, null=True),
                ),
            ],
        ),
    ]
