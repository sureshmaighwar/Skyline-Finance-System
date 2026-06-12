from django.contrib import admin

from core.models import (
    Currency,
    DetailedTransactionLog,
    IpBlock,
    PaymentClearance,
    ReceptionistTransactionMeta,
    ReservationInvoiceMeta,
    SecurityAuditLog,
    SubTransaction,
    TransactionRate,
)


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


@admin.register(IpBlock)
class IpBlockAdmin(admin.ModelAdmin):
    list_display = ("ip_address", "reason", "is_auto", "blocked_until", "created_at")
    list_filter = ("is_auto",)
    search_fields = ("ip_address", "reason")
    ordering = ("-created_at",)
    readonly_fields = ("created_at",)


@admin.register(ReceptionistTransactionMeta)
class ReceptionistTransactionMetaAdmin(admin.ModelAdmin):
    list_display = ("transaction_log_id", "is_hidden", "created_at", "updated_at")
    list_filter = ("is_hidden",)
    search_fields = ("transaction_log_id", "hidden_reason")
    readonly_fields = ("created_at", "updated_at")


@admin.register(ReservationInvoiceMeta)
class ReservationInvoiceMetaAdmin(admin.ModelAdmin):
    list_display = ("reservation_id", "currency_code", "invoice_amount", "rate_to_egp", "updated_at")
    search_fields = ("reservation_id", "currency_code")
    readonly_fields = ("created_at", "updated_at")


admin.site.register(Currency)
admin.site.register(DetailedTransactionLog)
admin.site.register(PaymentClearance)
admin.site.register(SubTransaction)
admin.site.register(TransactionRate)
