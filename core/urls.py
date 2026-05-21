"""API URL routes."""

from django.urls import path
from rest_framework.routers import DefaultRouter

from core import views

router = DefaultRouter()
router.register(r"config/currencies", views.CurrencyViewSet, basename="currencies")
router.register(r"admin/users", views.AdminUserViewSet, basename="admin-users")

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
] + router.urls
