"""API URL routes."""

from django.urls import path
from rest_framework.routers import DefaultRouter

from core import views
from core import expense_views
from core import bank_views
from core import accounting_docs_views
from core import invoice_views
from core import admin_security_views
from core import import_views

router = DefaultRouter()
router.register(r"config/currencies", views.CurrencyViewSet, basename="currencies")
router.register(r"admin/users", views.AdminUserViewSet, basename="admin-users")
router.register(r"expenses/payment-accounts", expense_views.ExpensePaymentAccountViewSet, basename="expense-payment-accounts")
router.register(r"expenses/categories", expense_views.ExpenseCategoryViewSet, basename="expense-categories")
router.register(r"expenses/tax-rates", expense_views.ExpenseTaxRateViewSet, basename="expense-tax-rates")
router.register(r"expenses/payment-methods", expense_views.ExpensePaymentMethodViewSet, basename="expense-payment-methods")
router.register(r"bank-register/transaction-types", bank_views.BankTransactionTypeViewSet, basename="bank-transaction-types")
router.register(r"bank-register/product-services", bank_views.BankProductServiceViewSet, basename="bank-product-services")
router.register(
    r"bill-payment-terms",
    accounting_docs_views.BillPaymentTermViewSet,
    basename="bill-payment-terms",
)

urlpatterns = [
    path("health/", views.HealthView.as_view()),
    path("auth/csrf/", views.CsrfCookieView.as_view()),
    path("auth/login/", views.LoginView.as_view()),
    path("auth/refresh/", views.RefreshView.as_view()),
    path("auth/logout/", views.LogoutView.as_view()),
    path("auth/me/", views.MeView.as_view()),
    path("reservations/search/", views.ReservationSearchView.as_view()),
    path("reservations/current-stay/", views.CurrentStayReservationsView.as_view()),
    path("reservations/create/", views.CreateReservationView.as_view()),
    path("rooms/dropdown/", views.RoomDropdownView.as_view()),
    path("platforms/dropdown/", views.PlatformDropdownView.as_view()),
    path("users/dropdown/receptionists/", views.ReceptionistDropdownView.as_view()),
    path("users/dropdown/accounting-team/", views.AccountingTeamDropdownView.as_view()),
    path("transactions/receptionist/", views.ReceptionistTransactionCreateView.as_view()),
    path("transactions/", views.TransactionListView.as_view()),
    path("transactions/mine/", views.MyTransactionsView.as_view()),
    path("transactions/collection-stats/", views.PaymentCollectionStatsView.as_view()),
    path("transactions/clearance/", views.PaymentClearanceListView.as_view()),
    path("transactions/clearance/export.csv", views.PaymentClearanceExportCsvView.as_view()),
    path("transactions/clearance/bulk-toggle/", views.PaymentClearanceBulkToggleView.as_view()),
    path("transactions/clearance/<int:clearance_id>/toggle/", views.PaymentClearanceToggleView.as_view()),
    path("transactions/export.csv", views.TransactionExportCsvView.as_view()),
    path("transactions/<int:transaction_id>/hide/", views.HideTransactionView.as_view()),
    path("transactions/<int:transaction_id>/", views.PaymentTransactionDetailView.as_view()),
    path("transactions/<int:transaction_id>/splits/", views.TransactionSplitsView.as_view()),
    path("transactions/<int:transaction_id>/split/", views.TransactionSplitCreateView.as_view()),
    path("transactions/<int:transaction_id>/rate/", views.TransactionRateUpdateView.as_view()),
    path("transactions/<int:transaction_id>/sub-transactions/", views.SubTransactionsListView.as_view()),
    path("sub-transactions/<int:sub_id>/", views.SubTransactionDetailView.as_view()),
    path("reports/custom-room-total/", views.CustomRoomTotalReportView.as_view()),
    path("transactions/splits/<int:split_id>/settle/", views.SettleSplitView.as_view()),
    path("transactions/splits/unsettled/", views.UnsettledSplitsView.as_view()),
    path("reports/daily-transactions/", views.DailyPdfReportView.as_view()),
    path("reports/payment-totals/", views.PaymentTotalsReportView.as_view()),
    path("reports/column-config/", views.ColumnConfigView.as_view()),
    path("reports/ceo-review/", views.CEOReviewListView.as_view()),
    path("reports/ceo-review/export.csv", views.CEOReviewExportCsvView.as_view()),
    path("reports/ceo-history/", views.CEOHistoryListView.as_view()),
    path("reports/ceo-action/bulk/", views.CEOBulkActionView.as_view()),
    path("reports/ceo-action/<int:clearance_id>/", views.CEOActionView.as_view()),
    path("transactions/clearance/<int:clearance_id>/resubmit-ceo/", views.HeadResubmitToCEOView.as_view()),
    path("admin/users/<int:user_id>/reset-password/", views.AdminUserResetPasswordView.as_view()),
    path("admin/system/overview/", admin_security_views.AdminSystemOverviewView.as_view()),
    path("admin/security/audit-logs/", admin_security_views.AdminAuditLogListView.as_view()),
    path("admin/security/audit-logs/export.csv", admin_security_views.AdminAuditLogExportView.as_view()),
    path("admin/security/ip-blocks/", admin_security_views.AdminIpBlockListCreateView.as_view()),
    path("admin/security/ip-blocks/<int:block_id>/", admin_security_views.AdminIpBlockDetailView.as_view()),
    path("expenses/export.csv", expense_views.ExpenseExportCsvView.as_view()),
    path("expenses/bulk-delete/", expense_views.ExpenseBulkDeleteView.as_view()),
    path("expenses/", expense_views.ExpenseListCreateView.as_view()),
    path("expenses/<int:expense_id>/", expense_views.ExpenseDetailView.as_view()),
    path("expenses/<int:expense_id>/listing-category/", expense_views.ExpenseListingCategoryView.as_view()),
    path("expenses/<int:expense_id>/attachments/", expense_views.ExpenseAttachmentUploadView.as_view()),
    path("expenses/attachments/<int:attachment_id>/", expense_views.ExpenseAttachmentDeleteView.as_view()),
    path("bank-accounts/export.csv", bank_views.BankAccountExportCsvView.as_view()),
    path("bank-accounts/", bank_views.BankAccountListCreateView.as_view()),
    path("bank-accounts/<int:account_id>/", bank_views.BankAccountDetailView.as_view()),
    path("bank-accounts/<int:account_id>/register/", bank_views.BankAccountRegisterView.as_view()),
    path(
        "bank-accounts/<int:account_id>/register/<int:entry_id>/",
        bank_views.BankAccountRegisterEntryDetailView.as_view(),
    ),
    path("bank-accounts/<int:account_id>/register/export.csv", bank_views.BankAccountRegisterExportCsvView.as_view()),
    path("journal-entries/", accounting_docs_views.JournalEntryListCreateView.as_view()),
    path("journal-entries/next-number/", accounting_docs_views.JournalEntryNextNumberView.as_view()),
    path("journal-entries/import/", accounting_docs_views.JournalEntryImportView.as_view()),
    path("journal-entries/export.csv", accounting_docs_views.JournalEntryExportCsvView.as_view()),
    path("journal-entries/<int:entry_id>/", accounting_docs_views.JournalEntryDetailView.as_view()),
    path("transfers/", accounting_docs_views.BankTransferListCreateView.as_view()),
    path("transfers/<int:transfer_id>/", accounting_docs_views.BankTransferDetailView.as_view()),
    path("suppliers/", accounting_docs_views.SupplierListCreateView.as_view()),
    path("suppliers/summary/", accounting_docs_views.SupplierSummaryView.as_view()),
    path("suppliers/dropdown/", accounting_docs_views.SupplierDropdownView.as_view()),
    path("suppliers/export.csv", accounting_docs_views.SupplierExportCsvView.as_view()),
    path("suppliers/<int:supplier_id>/", accounting_docs_views.SupplierDetailView.as_view()),
    path("suppliers/<int:supplier_id>/attachments/", accounting_docs_views.SupplierAttachmentUploadView.as_view()),
    path("suppliers/attachments/<int:attachment_id>/", accounting_docs_views.SupplierAttachmentDeleteView.as_view()),
    path("customers/", accounting_docs_views.CustomerListCreateView.as_view()),
    path("customers/<int:customer_id>/", accounting_docs_views.CustomerDetailView.as_view()),
    path("bills/", accounting_docs_views.BillListCreateView.as_view()),
    path("bills/<int:bill_id>/", accounting_docs_views.BillDetailView.as_view()),
    path("pay-bills/", accounting_docs_views.PayBillsView.as_view()),
    path("pay-bills/summary/", accounting_docs_views.PayBillsSummaryView.as_view()),
    path("invoices/", invoice_views.InvoiceListCreateView.as_view()),
    path("invoices/next-number/", invoice_views.InvoiceNextNumberView.as_view()),
    path("invoices/export.csv", invoice_views.InvoiceExportCsvView.as_view()),
    path("invoices/<int:invoice_id>/", invoice_views.InvoiceDetailView.as_view()),
    path("invoices/<int:invoice_id>/pdf/", invoice_views.InvoicePdfView.as_view()),
    path("invoices/<int:invoice_id>/attachments/", invoice_views.InvoiceAttachmentView.as_view()),
    path(
        "invoices/<int:invoice_id>/attachments/<int:attachment_id>/",
        invoice_views.InvoiceAttachmentView.as_view(),
    ),
    path("receive-payments/", invoice_views.ReceivePaymentListCreateView.as_view()),
    path("receive-payments/open-invoices/", invoice_views.ReceivePaymentOpenInvoicesView.as_view()),
    path("receive-payments/customer-balance/", invoice_views.ReceivePaymentCustomerBalanceView.as_view()),
    path("receive-payments/find-invoice/", invoice_views.ReceivePaymentFindInvoiceView.as_view()),
    path("receive-payments/<int:payment_id>/", invoice_views.ReceivePaymentDetailView.as_view()),
    path("receive-payments/<int:payment_id>/attachments/", invoice_views.ReceivePaymentAttachmentView.as_view()),
    path(
        "receive-payments/<int:payment_id>/attachments/<int:attachment_id>/",
        invoice_views.ReceivePaymentAttachmentView.as_view(),
    ),
    path("imports/preview/", import_views.ImportPreviewView.as_view()),
    path("imports/commit/", import_views.ImportCommitView.as_view()),
    path("imports/entities/", import_views.ImportEntitiesView.as_view()),
    path("imports/templates/<str:entity>/", import_views.ImportTemplateView.as_view()),
] + router.urls
