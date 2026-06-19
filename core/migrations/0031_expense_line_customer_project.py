"""Add customer/project links to expense lines for QbNameSelect."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0030_customer_project_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="expenseline",
            name="customer",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.deletion.SET_NULL,
                related_name="expense_lines",
                to="core.customer",
            ),
        ),
        migrations.AddField(
            model_name="expenseline",
            name="project",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.deletion.SET_NULL,
                related_name="expense_lines",
                to="core.customerproject",
            ),
        ),
    ]
