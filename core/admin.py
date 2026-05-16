from django.contrib import admin

from core.models import Currency, DetailedTransactionLog, PaymentClearance, SecurityAuditLog


@admin.register(SecurityAuditLog)
class SecurityAuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "user", "success", "ip_address", "resource_type", "resource_id")
    list_filter = ("action", "success")
    search_fields = ("action", "detail", "resource_id")
    ordering = ("-created_at",)
    readonly_fields = [f.name for f in SecurityAuditLog._meta.fields]

    def has_add_permission(self, request):  # type: ignore[no-untyped-def]
        return False

    def has_change_permission(self, request, obj=None):  # type: ignore[no-untyped-def]
        return False

    def has_delete_permission(self, request, obj=None):  # type: ignore[no-untyped-def]
        return False


admin.site.register(Currency)
admin.site.register(DetailedTransactionLog)
admin.site.register(PaymentClearance)
