"""DRF views for expenses module."""

from __future__ import annotations

from datetime import date

from django.http import HttpResponse
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet

from core import expense_services
from core.audit_helpers import audit_financial_export
from core.export_services import csv_response, pdf_response, xlsx_response
from core.expense_serializers import (
    ExpenseBulkDeleteSerializer,
    ExpenseCategoryWriteSerializer,
    ExpenseCreateUpdateSerializer,
    ExpenseListingCategorySerializer,
    ExpensePaymentAccountWriteSerializer,
    ExpensePaymentMethodWriteSerializer,
    ExpenseTaxRateWriteSerializer,
)
from core.models import ExpenseCategory, ExpensePaymentAccount, ExpensePaymentMethod, ExpenseTaxRate
from core.permissions import IsAccountingTeamOrAbove
from core.throttles import ExportThrottle, FinancialWritesThrottle
from core.utils import fail, ok


def _parse_filters(request: Request) -> dict:
    params = request.query_params
    filters: dict = {
        "search": params.get("search") or params.get("q") or "",
        "date_from": params.get("date_from") or None,
        "date_to": params.get("date_to") or None,
        "payee_room_id": params.get("payee_room_id") or None,
        "category_id": params.get("category_id") or None,
        "payment_account_id": params.get("payment_account_id") or None,
        "payment_method_id": params.get("payment_method_id") or None,
        "currency": params.get("currency") or None,
        "billable": params.get("billable"),
        "ordering": params.get("ordering") or "-payment_date",
    }
    if filters["payee_room_id"]:
        filters["payee_room_id"] = int(filters["payee_room_id"])
    if filters["category_id"]:
        filters["category_id"] = int(filters["category_id"])
    if filters["payment_account_id"]:
        filters["payment_account_id"] = int(filters["payment_account_id"])
    if filters["payment_method_id"]:
        filters["payment_method_id"] = int(filters["payment_method_id"])
    for key in ("amount_min", "amount_max"):
        raw = params.get(key)
        if raw not in (None, ""):
            try:
                filters[key] = float(raw)
            except ValueError:
                pass
    return filters


def _page_limit(request: Request) -> tuple[int, int]:
    try:
        page = max(int(request.query_params.get("page") or 1), 1)
    except ValueError:
        page = 1
    try:
        limit = min(max(int(request.query_params.get("limit") or 20), 1), 100)
    except ValueError:
        limit = 20
    return page, limit


class ExpenseListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        data = expense_services.list_expenses(filters=_parse_filters(request), page=page, limit=limit)
        return ok(data)

    def post(self, request: Request) -> Response:
        ser = ExpenseCreateUpdateSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = expense_services.create_expense(ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Expense created.", status=201)


class ExpenseDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, expense_id: int) -> Response:
        try:
            return ok(expense_services.get_expense_detail(expense_id))
        except Exception:
            return fail("not_found", "Expense not found.", status=404)

    def put(self, request: Request, expense_id: int) -> Response:
        ser = ExpenseCreateUpdateSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = expense_services.update_expense(expense_id, ser.validated_data, request.user)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Expense updated.")

    def patch(self, request: Request, expense_id: int) -> Response:
        return self.put(request, expense_id)

    def delete(self, request: Request, expense_id: int) -> Response:
        try:
            expense_services.delete_expense(expense_id, request.user)
        except Exception:
            return fail("not_found", "Expense not found.", status=404)
        return ok(None, message="Expense deleted.")


class ExpenseBulkDeleteView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def post(self, request: Request) -> Response:
        ser = ExpenseBulkDeleteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        count = expense_services.bulk_delete_expenses(ser.validated_data["ids"], request.user)
        return ok({"deleted": count}, message=f"Deleted {count} expense(s).")


class ExpenseListingCategoryView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def patch(self, request: Request, expense_id: int) -> Response:
        ser = ExpenseListingCategorySerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = expense_services.update_listing_category(
                expense_id, ser.validated_data.get("category_id"), request.user
            )
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row)


class ExpenseExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> Response:
        csv_text = expense_services.export_expenses_csv(_parse_filters(request))
        audit_financial_export(request, "expenses.csv")
        return csv_response(csv_text, filename=f"expenses-{date.today().isoformat()}.csv")


class ExpenseExportXlsxView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> Response:
        xlsx_bytes = expense_services.export_expenses_xlsx(_parse_filters(request))
        audit_financial_export(request, "expenses.xlsx")
        return xlsx_response(xlsx_bytes, filename=f"expenses-{date.today().isoformat()}.xlsx")


class ExpenseExportPdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> Response:
        pdf_bytes = expense_services.export_expenses_pdf(_parse_filters(request))
        audit_financial_export(request, "expenses.pdf")
        return pdf_response(pdf_bytes, filename=f"expenses-{date.today().isoformat()}.pdf")


class ExpenseExportView(APIView):
    """Ad-blocker-safe expense list export: ?format=csv|xlsx|pdf."""

    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        export_format = (request.query_params.get("format") or "csv").lower()
        if export_format not in ("csv", "xlsx", "pdf"):
            return fail("validation_error", "format must be csv, xlsx, or pdf.", status=400)
        filters = _parse_filters(request)
        if export_format == "xlsx":
            xlsx_bytes = expense_services.export_expenses_xlsx(filters=filters)
            audit_financial_export(request, "expenses.xlsx")
            return xlsx_response(xlsx_bytes, filename=f"expenses-{date.today().isoformat()}.xlsx")
        if export_format == "pdf":
            pdf_bytes = expense_services.export_expenses_pdf(filters=filters)
            audit_financial_export(request, "expenses.pdf")
            return pdf_response(pdf_bytes, filename=f"expenses-{date.today().isoformat()}.pdf")
        csv_text = expense_services.export_expenses_csv(filters=filters)
        audit_financial_export(request, "expenses.csv")
        return csv_response(csv_text, filename=f"expenses-{date.today().isoformat()}.csv")


class ExpenseVoucherPdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request, expense_id: int) -> Response:
        from core.expense_voucher_pdf import generate_expense_pdf

        try:
            pdf_bytes = generate_expense_pdf(expense_id)
        except Exception as exc:
            return fail("pdf_failed", str(exc), status=400)
        audit_financial_export(request, f"expense-{expense_id}-voucher.pdf")
        ref = expense_services.get_expense_detail(expense_id).get("ref_no") or str(expense_id)
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="expense-voucher-{ref}.pdf"'
        return response


class ExpenseAttachmentUploadView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request: Request, expense_id: int) -> Response:
        uploaded = request.FILES.get("file")
        if not uploaded:
            return fail("validation_error", "No file uploaded.", status=400)
        try:
            row = expense_services.save_attachment(expense_id, uploaded, request.user)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        except Exception:
            return fail("not_found", "Expense not found.", status=404)
        return ok(row, status=201)


class ExpenseAttachmentDeleteView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def delete(self, request: Request, attachment_id: int) -> Response:
        try:
            expense_services.delete_attachment(attachment_id, request.user)
        except Exception:
            return fail("not_found", "Attachment not found.", status=404)
        return ok(None, message="Attachment deleted.")


class _MasterFilterMixin:
    @staticmethod
    def _filter_qs(qs, request: Request, search_fields: list[str]):
        search = (request.query_params.get("search") or "").strip()
        if search:
            q = None
            from django.db.models import Q

            for field in search_fields:
                clause = Q(**{f"{field}__icontains": search})
                q = clause if q is None else q | clause
            if q is not None:
                qs = qs.filter(q)
        status = request.query_params.get("is_active")
        if status in ("true", "false"):
            qs = qs.filter(is_active=(status == "true"))
        return qs


class ExpensePaymentAccountViewSet(ViewSet, _MasterFilterMixin):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def list(self, request: Request) -> Response:
        qs = ExpensePaymentAccount.objects.select_related("currency", "updated_by").order_by("code")
        qs = self._filter_qs(qs, request, ["code", "name"])
        return ok([expense_services.serialize_payment_account(row) for row in qs])

    def create(self, request: Request) -> Response:
        ser = ExpensePaymentAccountWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = ExpensePaymentAccount.objects.create(
            **ser.validated_data,
            created_by=request.user,
            updated_by=request.user,
        )
        return ok(expense_services.serialize_payment_account(row), status=201)

    def update(self, request: Request, pk: int) -> Response:
        try:
            row = ExpensePaymentAccount.objects.select_related("currency", "updated_by").get(pk=pk)
        except ExpensePaymentAccount.DoesNotExist:
            return fail("not_found", "Payment account not found.", status=404)
        ser = ExpensePaymentAccountWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        for key, value in ser.validated_data.items():
            setattr(row, key, value)
        row.updated_by = request.user
        row.save()
        return ok(expense_services.serialize_payment_account(row))

    def destroy(self, request: Request, pk: int) -> Response:
        try:
            row = ExpensePaymentAccount.objects.get(pk=pk)
        except ExpensePaymentAccount.DoesNotExist:
            return fail("not_found", "Payment account not found.", status=404)
        row.delete()
        return ok(None, message="Payment account deleted.")


class ExpenseCategoryViewSet(ViewSet, _MasterFilterMixin):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def list(self, request: Request) -> Response:
        qs = ExpenseCategory.objects.select_related("parent", "updated_by").order_by("code")
        qs = self._filter_qs(qs, request, ["code", "name"])
        return ok([expense_services.serialize_category(row) for row in qs])

    def create(self, request: Request) -> Response:
        ser = ExpenseCategoryWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = ExpenseCategory.objects.create(
            **ser.validated_data,
            created_by=request.user,
            updated_by=request.user,
        )
        return ok(expense_services.serialize_category(row), status=201)

    def update(self, request: Request, pk: int) -> Response:
        try:
            row = ExpenseCategory.objects.select_related("parent", "updated_by").get(pk=pk)
        except ExpenseCategory.DoesNotExist:
            return fail("not_found", "Category not found.", status=404)
        ser = ExpenseCategoryWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        for key, value in ser.validated_data.items():
            setattr(row, key, value)
        row.updated_by = request.user
        row.save()
        return ok(expense_services.serialize_category(row))

    def destroy(self, request: Request, pk: int) -> Response:
        try:
            row = ExpenseCategory.objects.get(pk=pk)
        except ExpenseCategory.DoesNotExist:
            return fail("not_found", "Category not found.", status=404)
        row.delete()
        return ok(None, message="Category deleted.")


class ExpenseTaxRateViewSet(ViewSet, _MasterFilterMixin):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def list(self, request: Request) -> Response:
        qs = ExpenseTaxRate.objects.order_by("name")
        qs = self._filter_qs(qs, request, ["name"])
        return ok([expense_services.serialize_tax_rate(row) for row in qs])

    def create(self, request: Request) -> Response:
        ser = ExpenseTaxRateWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = ExpenseTaxRate.objects.create(**ser.validated_data)
        return ok(expense_services.serialize_tax_rate(row), status=201)

    def update(self, request: Request, pk: int) -> Response:
        try:
            row = ExpenseTaxRate.objects.get(pk=pk)
        except ExpenseTaxRate.DoesNotExist:
            return fail("not_found", "Tax rate not found.", status=404)
        ser = ExpenseTaxRateWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        for key, value in ser.validated_data.items():
            setattr(row, key, value)
        row.save()
        return ok(expense_services.serialize_tax_rate(row))

    def destroy(self, request: Request, pk: int) -> Response:
        try:
            row = ExpenseTaxRate.objects.get(pk=pk)
        except ExpenseTaxRate.DoesNotExist:
            return fail("not_found", "Tax rate not found.", status=404)
        row.delete()
        return ok(None, message="Tax rate deleted.")


class ExpensePaymentMethodViewSet(ViewSet, _MasterFilterMixin):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def list(self, request: Request) -> Response:
        qs = ExpensePaymentMethod.objects.order_by("name")
        qs = self._filter_qs(qs, request, ["name"])
        return ok([expense_services.serialize_payment_method(row) for row in qs])

    def create(self, request: Request) -> Response:
        ser = ExpensePaymentMethodWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = ExpensePaymentMethod.objects.create(**ser.validated_data)
        return ok(expense_services.serialize_payment_method(row), status=201)

    def update(self, request: Request, pk: int) -> Response:
        try:
            row = ExpensePaymentMethod.objects.get(pk=pk)
        except ExpensePaymentMethod.DoesNotExist:
            return fail("not_found", "Payment method not found.", status=404)
        ser = ExpensePaymentMethodWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        for key, value in ser.validated_data.items():
            setattr(row, key, value)
        row.save()
        return ok(expense_services.serialize_payment_method(row))

    def destroy(self, request: Request, pk: int) -> Response:
        try:
            row = ExpensePaymentMethod.objects.get(pk=pk)
        except ExpensePaymentMethod.DoesNotExist:
            return fail("not_found", "Payment method not found.", status=404)
        row.delete()
        return ok(None, message="Payment method deleted.")
