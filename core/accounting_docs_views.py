"""DRF views for QuickBooks-style accounting documents."""

from __future__ import annotations

from datetime import date

from django.http import HttpResponse
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet

from core import accounting_docs_services as docs
from core.accounting_docs_serializers import (
    BankTransferWriteSerializer,
    BillPaymentTermWriteSerializer,
    BillPaymentWriteSerializer,
    BillWriteSerializer,
    CustomerWriteSerializer,
    JournalEntryWriteSerializer,
    SupplierWriteSerializer,
)
from core.expense_views import _MasterFilterMixin, _page_limit
from core.permissions import IsAccountingTeamOrAbove
from core.throttles import ExportThrottle, FinancialWritesThrottle, SearchReadMixin
from core.utils import fail, ok


def _parse_doc_filters(request: Request) -> dict:
    params = request.query_params
    return {
        "search": params.get("search") or "",
        "date_from": params.get("date_from") or None,
        "date_to": params.get("date_to") or None,
        "is_posted": params.get("is_posted"),
        "is_active": params.get("is_active"),
        "supplier_id": int(params["supplier_id"]) if params.get("supplier_id") else None,
        "status": params.get("status") or None,
        "from_account_id": int(params["from_account_id"]) if params.get("from_account_id") else None,
        "to_account_id": int(params["to_account_id"]) if params.get("to_account_id") else None,
        "currency_id": int(params["currency_id"]) if params.get("currency_id") else None,
        "payment_account_id": int(params["payment_account_id"]) if params.get("payment_account_id") else None,
        "ordering": params.get("ordering") or None,
    }


class JournalEntryListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        return ok(docs.list_journal_entries(filters=_parse_doc_filters(request), page=page, limit=limit))

    def post(self, request: Request) -> Response:
        ser = JournalEntryWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.create_journal_entry(ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Journal entry created.", status=201)


class JournalEntryNextNumberView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        return ok({"next_journal_no": docs.next_journal_no(), "journal_no": docs.next_journal_no()})


class JournalEntryImportView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request: Request) -> Response:
        csv_text = request.data.get("csv") or request.data.get("content") or ""
        uploaded = request.FILES.get("file")
        if uploaded:
            csv_text = uploaded.read().decode("utf-8-sig")
        if not csv_text.strip():
            return fail("validation_error", "CSV content or file is required.", status=400)
        try:
            result = docs.import_journal_entries_from_csv(csv_text, request.user)
        except Exception as exc:
            return fail("import_failed", str(exc), status=400)
        return ok(result, message=f"Imported {result['imported']} journal entries.", status=201)


class JournalEntryExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        csv_text = docs.export_journal_entries_csv(filters=_parse_doc_filters(request))
        response = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="journal-entries.csv"'
        return response


class JournalEntryDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, entry_id: int) -> Response:
        try:
            return ok(docs.get_journal_entry(entry_id))
        except Exception:
            return fail("not_found", "Journal entry not found.", status=404)

    def put(self, request: Request, entry_id: int) -> Response:
        ser = JournalEntryWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.update_journal_entry(entry_id, ser.validated_data, request.user)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Journal entry updated.")

    def patch(self, request: Request, entry_id: int) -> Response:
        return self.put(request, entry_id)

    def delete(self, request: Request, entry_id: int) -> Response:
        try:
            docs.delete_journal_entry(entry_id)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(None, message="Journal entry deleted.")


class BankTransferListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        return ok(docs.list_transfers(filters=_parse_doc_filters(request), page=page, limit=limit))

    def post(self, request: Request) -> Response:
        ser = BankTransferWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.create_transfer(ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Transfer created.", status=201)


class BankTransferDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, transfer_id: int) -> Response:
        try:
            return ok(docs.get_transfer(transfer_id))
        except Exception:
            return fail("not_found", "Transfer not found.", status=404)

    def delete(self, request: Request, transfer_id: int) -> Response:
        try:
            docs.delete_transfer(transfer_id)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(None, message="Transfer deleted.")


class SupplierListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        return ok(docs.list_suppliers(filters=_parse_doc_filters(request), page=page, limit=limit))

    def post(self, request: Request) -> Response:
        ser = SupplierWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.create_supplier(ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Supplier created.", status=201)


class SupplierSummaryView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        return ok(docs.suppliers_dashboard_summary())


class SupplierDropdownView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        search = request.query_params.get("search") or request.query_params.get("q") or ""
        return ok(docs.list_suppliers_dropdown(search=search))


class SupplierExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        csv_text = docs.export_suppliers_csv(filters=_parse_doc_filters(request))
        response = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="suppliers-{date.today().isoformat()}.csv"'
        return response


class SupplierDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, supplier_id: int) -> Response:
        try:
            return ok(docs.get_supplier(supplier_id))
        except Exception:
            return fail("not_found", "Supplier not found.", status=404)

    def put(self, request: Request, supplier_id: int) -> Response:
        ser = SupplierWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.update_supplier(supplier_id, ser.validated_data, request.user)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Supplier updated.")

    def patch(self, request: Request, supplier_id: int) -> Response:
        return self.put(request, supplier_id)

    def delete(self, request: Request, supplier_id: int) -> Response:
        try:
            docs.delete_supplier(supplier_id)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(None, message="Supplier deleted.")


class SupplierAttachmentUploadView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request: Request, supplier_id: int) -> Response:
        uploaded = request.FILES.get("file")
        if not uploaded:
            return fail("validation_error", "No file uploaded.", status=400)
        try:
            row = docs.save_supplier_attachment(supplier_id, uploaded, request.user)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        except Exception:
            return fail("not_found", "Supplier not found.", status=404)
        return ok(row, status=201)


class SupplierAttachmentDeleteView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def delete(self, request: Request, attachment_id: int) -> Response:
        try:
            docs.delete_supplier_attachment(attachment_id)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=404)
        return ok(None, message="Attachment deleted.")


class CustomerListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request) -> Response:
        params = request.query_params
        return ok(
            docs.list_customers(
                search=params.get("search") or params.get("q") or "",
                is_active=params.get("is_active"),
            )
        )

    def post(self, request: Request) -> Response:
        ser = CustomerWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = docs.create_customer(ser.validated_data)
        return ok(row, message="Customer created.", status=201)


class CustomerDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, customer_id: int) -> Response:
        try:
            from core.models import Customer as CustomerModel

            row = CustomerModel.objects.select_related("currency").get(pk=customer_id)
            return ok(docs.serialize_customer(row))
        except Exception:
            return fail("not_found", "Customer not found.", status=404)

    def put(self, request: Request, customer_id: int) -> Response:
        ser = CustomerWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.update_customer(customer_id, ser.validated_data)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Customer updated.")

    def patch(self, request: Request, customer_id: int) -> Response:
        return self.put(request, customer_id)

    def delete(self, request: Request, customer_id: int) -> Response:
        try:
            docs.delete_customer(customer_id)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=404)
        return ok(None, message="Customer deleted.")


class BillPaymentTermViewSet(ViewSet, _MasterFilterMixin):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def list(self, request: Request) -> Response:
        params = request.query_params
        return ok(
            docs.list_payment_terms(
                search=params.get("search") or "",
                is_active=params.get("is_active"),
            )
        )

    def create(self, request: Request) -> Response:
        ser = BillPaymentTermWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = docs.create_payment_term(ser.validated_data)
        return ok(row, status=201)

    def update(self, request: Request, pk: int) -> Response:
        ser = BillPaymentTermWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.update_payment_term(pk, ser.validated_data)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row)

    def destroy(self, request: Request, pk: int) -> Response:
        try:
            docs.delete_payment_term(pk)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(None, message="Payment term deleted.")


class BillListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        return ok(docs.list_bills(filters=_parse_doc_filters(request), page=page, limit=limit))

    def post(self, request: Request) -> Response:
        ser = BillWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.create_bill(ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Bill created.", status=201)


class BillDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, bill_id: int) -> Response:
        try:
            return ok(docs.get_bill(bill_id))
        except Exception:
            return fail("not_found", "Bill not found.", status=404)

    def put(self, request: Request, bill_id: int) -> Response:
        ser = BillWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.update_bill(bill_id, ser.validated_data, request.user)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Bill updated.")

    def patch(self, request: Request, bill_id: int) -> Response:
        return self.put(request, bill_id)

    def delete(self, request: Request, bill_id: int) -> Response:
        try:
            docs.delete_bill(bill_id)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(None, message="Bill deleted.")


class PayBillsView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        return ok(docs.list_open_bills(filters=_parse_doc_filters(request), page=page, limit=limit))

    def post(self, request: Request) -> Response:
        ser = BillPaymentWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.create_bill_payment(ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Bill payment recorded.", status=201)


class PayBillsSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        supplier_id = request.query_params.get("supplier_id")
        sid = int(supplier_id) if supplier_id else None
        return ok(docs.pay_bills_summary(supplier_id=sid))
