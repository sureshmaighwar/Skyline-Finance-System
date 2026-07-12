from django.test import TestCase

from core.models import ExpenseTaxRate, ModelHistory, SecurityAuditLog


class ModelHistoryTests(TestCase):
    def test_create_and_update_write_compact_history_and_audit_link(self):
        with self.captureOnCommitCallbacks(execute=True):
            rate = ExpenseTaxRate.objects.create(name="History VAT", rate_percent="14.00")

        create_history = ModelHistory.objects.filter(model_name="ExpenseTaxRate", object_pk=str(rate.pk), action="create").first()
        self.assertIsNotNone(create_history)
        self.assertEqual(create_history.changes["name"]["to"], "History VAT")
        self.assertTrue(SecurityAuditLog.objects.filter(history_entry=create_history).exists())

        with self.captureOnCommitCallbacks(execute=True):
            rate.name = "History VAT Updated"
            rate.save(update_fields=["name"])

        update_history = ModelHistory.objects.filter(model_name="ExpenseTaxRate", object_pk=str(rate.pk), action="update").first()
        self.assertIsNotNone(update_history)
        self.assertEqual(update_history.changes["name"]["from"], "History VAT")
        self.assertEqual(update_history.changes["name"]["to"], "History VAT Updated")
        self.assertTrue(SecurityAuditLog.objects.filter(history_entry=update_history).exists())
