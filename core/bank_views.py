"""DRF views for bank accounts module."""

from __future__ import annotations

from django.http import HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet

from core import bank_services
from core.export_services import csv_response, pdf_response, xlsx_response
from core.bank_serializers import (
    BankAccountWriteSerializer,
    BankProductServiceWriteSerializer,
    BankRegisterEntryWriteSerializer,
    BankTransactionTypeWriteSerializer,
)
from core.expense_views import _MasterFilterMixin, _page_limit
from core.models import BankAccount, BankProductService, BankRegisterEntry, BankTransactionType
from core.permissions import IsAccountingTeamOrAbove
from core.throttles import ExportThrottle, FinancialWritesThrottle
from core.utils import fail, ok

REGISTER_EXPORT_ALL_LIMIT = 500_000


def _register_page_limit(request: Request) -> tuple[int, int, bool]:
    export_all = str(request.query_params.get("export_all") or "").lower() in {"1", "true", "yes"}
    if export_all:
        return 1, REGISTER_EXPORT_ALL_LIMIT, True
    page, limit = _page_limit(request)
    return page, limit, False


def _parse_bank_filters(request: Request) -> dict:
    params = request.query_params
    return {
        "search": params.get("search") or params.get("q") or "",
        "account_type": params.get("account_type") or "",
        "is_active": params.get("is_active"),
        "ordering": params.get("ordering") or "code",
        "date_from": params.get("date_from") or None,
        "date_to": params.get("date_to") or None,
        "include_balance": params.get("include_balance") or "true",
    }


def _parse_register_filters(request: Request) -> dict:
    filters = _parse_bank_filters(request)
    if not request.query_params.get("ordering"):
        filters["ordering"] = bank_services.REGISTER_DEFAULT_ORDERING
    return filters


class BankAccountListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get_throttles(self):
        if self.request.method == "GET":
            return []
        return super().get_throttles()

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        data = bank_services.list_bank_accounts(filters=_parse_bank_filters(request), page=page, limit=limit)
        return ok(data)

    def post(self, request: Request) -> Response:
        ser = BankAccountWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = BankAccount.objects.create(
            **ser.validated_data,
            created_by=request.user,
            updated_by=request.user,
        )
        return ok(bank_services.serialize_bank_account(row), status=201)


class BankAccountDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get_throttles(self):
        if self.request.method == "GET":
            return []
        return super().get_throttles()

    def get(self, request: Request, account_id: int) -> Response:
        try:
            row = BankAccount.objects.select_related("currency", "parent", "updated_by").get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        include_balance = request.query_params.get("include_balance", "true") != "false"
        return ok(bank_services.serialize_bank_account(row, include_balance=include_balance))

    def put(self, request: Request, account_id: int) -> Response:
        try:
            row = BankAccount.objects.select_related("currency", "parent", "updated_by").get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        ser = BankAccountWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        for key, value in ser.validated_data.items():
            setattr(row, key, value)
        row.updated_by = request.user
        row.save()
        return ok(bank_services.serialize_bank_account(row))

    def patch(self, request: Request, account_id: int) -> Response:
        return self.put(request, account_id)

    def delete(self, request: Request, account_id: int) -> Response:
        try:
            row = BankAccount.objects.get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        if BankRegisterEntry.objects.filter(bank_account=row).exists():
            return fail("validation_error", "Cannot delete account with register entries.", status=400)
        row.delete()
        return ok(None, message="Bank account deleted.")


class BankAccountRegisterView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, account_id: int) -> Response:
        try:
            account = BankAccount.objects.get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        page, limit, export_all = _register_page_limit(request)
        data = bank_services.build_account_register(
            account,
            filters=_parse_register_filters(request),
            page=page,
            limit=limit,
            paginate=not export_all,
        )
        return ok(data)

    def post(self, request: Request, account_id: int) -> Response:
        try:
            account = BankAccount.objects.get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        ser = BankRegisterEntryWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = bank_services.create_register_entry(account, ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Register entry created.", status=201)


class BankAccountRegisterEntryDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def put(self, request: Request, account_id: int, entry_id: int) -> Response:
        try:
            account = BankAccount.objects.get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        ser = BankRegisterEntryWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = bank_services.update_register_entry(account, entry_id, ser.validated_data, request.user)
        except ValueError as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Register entry updated.")

    def delete(self, request: Request, account_id: int, entry_id: int) -> Response:
        try:
            account = BankAccount.objects.get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        try:
            bank_services.delete_register_entry(account, entry_id, request.user)
        except ValueError as exc:
            msg = str(exc)
            status = 403 if "Cannot delete" in msg or "User required" in msg else 404
            return fail("delete_failed", msg, status=status)
        return ok(None, message="Register entry deleted.")


class BankAccountRegisterExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request, account_id: int) -> HttpResponse:
        try:
            account = BankAccount.objects.get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        try:
            csv_text = bank_services.export_register_csv(account, _parse_register_filters(request))
            return csv_response(csv_text, filename=f"register-{account.code}.csv")
        except Exception as exc:
            return fail("export_failed", str(exc), status=400)


class BankAccountRegisterExportXlsxView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request, account_id: int) -> HttpResponse:
        try:
            account = BankAccount.objects.get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        try:
            xlsx_bytes = bank_services.export_register_xlsx(account, _parse_register_filters(request))
            return xlsx_response(xlsx_bytes, filename=f"register-{account.code}.xlsx")
        except Exception as exc:
            return fail("export_failed", str(exc), status=400)


class BankAccountRegisterExportPdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request, account_id: int) -> HttpResponse:
        try:
            account = BankAccount.objects.get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        try:
            pdf_bytes = bank_services.export_register_pdf(account, _parse_register_filters(request))
            return pdf_response(pdf_bytes, filename=f"register-{account.code}.pdf")
        except Exception as exc:
            return fail("export_failed", str(exc), status=400)


class BankAccountRegisterExportView(APIView):
    """Ad-blocker-safe register export: ?format=csv|xlsx|pdf (avoids .pdf in URL path)."""

    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request, account_id: int) -> HttpResponse:
        export_format = (request.query_params.get("format") or "csv").lower()
        if export_format not in ("csv", "xlsx", "pdf"):
            return fail("validation_error", "format must be csv, xlsx, or pdf.", status=400)
        try:
            account = BankAccount.objects.get(pk=account_id)
        except BankAccount.DoesNotExist:
            return fail("not_found", "Bank account not found.", status=404)
        filters = _parse_register_filters(request)
        try:
            if export_format == "xlsx":
                xlsx_bytes = bank_services.export_register_xlsx(account, filters)
                return xlsx_response(xlsx_bytes, filename=f"register-{account.code}.xlsx")
            if export_format == "pdf":
                pdf_bytes = bank_services.export_register_pdf(account, filters)
                return pdf_response(pdf_bytes, filename=f"register-{account.code}.pdf")
            csv_text = bank_services.export_register_csv(account, filters)
            return csv_response(csv_text, filename=f"register-{account.code}.csv")
        except Exception as exc:
            return fail("export_failed", str(exc), status=400)


class BankAccountExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        csv_text = bank_services.export_bank_accounts_csv(_parse_bank_filters(request))
        return csv_response(csv_text, filename="bank-accounts.csv")


class BankTransactionTypeViewSet(ViewSet, _MasterFilterMixin):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def list(self, request: Request) -> Response:
        qs = BankTransactionType.objects.select_related("updated_by").order_by("name")
        qs = self._filter_qs(qs, request, ["name"])
        return ok([bank_services.serialize_transaction_type(row) for row in qs])

    def create(self, request: Request) -> Response:
        ser = BankTransactionTypeWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = BankTransactionType.objects.create(
            **ser.validated_data,
            created_by=request.user,
            updated_by=request.user,
        )
        return ok(bank_services.serialize_transaction_type(row), status=201)

    def update(self, request: Request, pk: int) -> Response:
        try:
            row = BankTransactionType.objects.select_related("updated_by").get(pk=pk)
        except BankTransactionType.DoesNotExist:
            return fail("not_found", "Transaction type not found.", status=404)
        ser = BankTransactionTypeWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        for key, value in ser.validated_data.items():
            setattr(row, key, value)
        row.updated_by = request.user
        row.save()
        return ok(bank_services.serialize_transaction_type(row))

    def destroy(self, request: Request, pk: int) -> Response:
        try:
            row = BankTransactionType.objects.get(pk=pk)
        except BankTransactionType.DoesNotExist:
            return fail("not_found", "Transaction type not found.", status=404)
        row.delete()
        return ok(None, message="Transaction type deleted.")


class BankProductServiceViewSet(ViewSet, _MasterFilterMixin):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def list(self, request: Request) -> Response:
        qs = BankProductService.objects.select_related("updated_by").order_by("name")
        qs = self._filter_qs(qs, request, ["name"])
        return ok([bank_services.serialize_product_service(row) for row in qs])

    def create(self, request: Request) -> Response:
        ser = BankProductServiceWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = BankProductService.objects.create(
            **ser.validated_data,
            created_by=request.user,
            updated_by=request.user,
        )
        return ok(bank_services.serialize_product_service(row), status=201)

    def update(self, request: Request, pk: int) -> Response:
        try:
            row = BankProductService.objects.select_related("updated_by").get(pk=pk)
        except BankProductService.DoesNotExist:
            return fail("not_found", "Product/service not found.", status=404)
        ser = BankProductServiceWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        for key, value in ser.validated_data.items():
            setattr(row, key, value)
        row.updated_by = request.user
        row.save()
        return ok(bank_services.serialize_product_service(row))

    def destroy(self, request: Request, pk: int) -> Response:
        try:
            row = BankProductService.objects.get(pk=pk)
        except BankProductService.DoesNotExist:
            return fail("not_found", "Product/service not found.", status=404)
        row.delete()
        return ok(None, message="Product/service deleted.")
