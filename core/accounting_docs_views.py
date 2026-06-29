"""DRF views for QuickBooks-style accounting documents."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from django.db.utils import ProgrammingError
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
from core.audit_helpers import audit_financial_export
from core.expense_views import _MasterFilterMixin, _page_limit
from core.models import CustomerProject, Supplier
from core.permissions import IsAccountingTeamOrAbove
from core.throttles import ExportThrottle, FinancialWritesThrottle, SearchReadMixin
from core.export_services import csv_response, pdf_response, xlsx_response
from core.utils import fail, ok

logger = logging.getLogger(__name__)


def _parse_doc_filters(request: Request) -> dict:
    params = request.query_params
    return {
        "search": params.get("search") or params.get("q") or "",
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
        "tx_type": params.get("type") or None,
    }


def _parse_supplier_tx_filters(request: Request) -> dict[str, Any]:
    params = request.query_params
    date_from = params.get("date_from") or None
    date_to = params.get("date_to") or None
    return {
        "search": params.get("search") or params.get("q") or "",
        "date_from": date.fromisoformat(date_from) if date_from else None,
        "date_to": date.fromisoformat(date_to) if date_to else None,
        "tx_type": params.get("type") or None,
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
        audit_financial_export(request, "journal-entries.csv")
        return csv_response(csv_text, filename="journal-entries.csv")


class JournalEntryExportXlsxView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        xlsx_bytes = docs.export_journal_entries_xlsx(filters=_parse_doc_filters(request))
        audit_financial_export(request, "journal-entries.xlsx")
        return xlsx_response(xlsx_bytes, filename=f"journal-entries-{date.today().isoformat()}.xlsx")


class JournalEntryExportPdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        pdf_bytes = docs.export_journal_entries_pdf(filters=_parse_doc_filters(request))
        audit_financial_export(request, "journal-entries.pdf")
        return pdf_response(pdf_bytes, filename=f"journal-entries-{date.today().isoformat()}.pdf")


class JournalEntryExportView(APIView):
    """Ad-blocker-safe journal list export: ?format=csv|xlsx|pdf."""

    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        export_format = (request.query_params.get("format") or "csv").lower()
        if export_format not in ("csv", "xlsx", "pdf"):
            return fail("validation_error", "format must be csv, xlsx, or pdf.", status=400)
        filters = _parse_doc_filters(request)
        if export_format == "xlsx":
            xlsx_bytes = docs.export_journal_entries_xlsx(filters=filters)
            audit_financial_export(request, "journal-entries.xlsx")
            return xlsx_response(xlsx_bytes, filename=f"journal-entries-{date.today().isoformat()}.xlsx")
        if export_format == "pdf":
            pdf_bytes = docs.export_journal_entries_pdf(filters=filters)
            audit_financial_export(request, "journal-entries.pdf")
            return pdf_response(pdf_bytes, filename=f"journal-entries-{date.today().isoformat()}.pdf")
        csv_text = docs.export_journal_entries_csv(filters=filters)
        audit_financial_export(request, "journal-entries.csv")
        return csv_response(csv_text, filename="journal-entries.csv")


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


class JournalEntryVoidView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def post(self, request: Request, entry_id: int) -> Response:
        try:
            row = docs.void_journal_entry(entry_id, request.user)
        except Exception as exc:
            return fail("void_failed", str(exc), status=400)
        return ok(row, message="Journal entry voided.")


class JournalEntryUnvoidView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def post(self, request: Request, entry_id: int) -> Response:
        try:
            row = docs.unvoid_journal_entry(entry_id, request.user)
        except Exception as exc:
            return fail("unvoid_failed", str(exc), status=400)
        return ok(row, message="Journal entry unvoided.")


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

    def put(self, request: Request, transfer_id: int) -> Response:
        try:
            row = docs.update_transfer(transfer_id, request.data, request.user)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Transfer updated.")

    def patch(self, request: Request, transfer_id: int) -> Response:
        return self.put(request, transfer_id)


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
        audit_financial_export(request, "suppliers.csv")
        return csv_response(csv_text, filename=f"suppliers-{date.today().isoformat()}.csv")


class SupplierExportXlsxView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        xlsx_bytes = docs.export_suppliers_xlsx(filters=_parse_doc_filters(request))
        audit_financial_export(request, "suppliers.xlsx")
        return xlsx_response(xlsx_bytes, filename=f"suppliers-{date.today().isoformat()}.xlsx")


class SupplierExportPdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        pdf_bytes = docs.export_suppliers_pdf(filters=_parse_doc_filters(request))
        audit_financial_export(request, "suppliers.pdf")
        return pdf_response(pdf_bytes, filename=f"suppliers-{date.today().isoformat()}.pdf")


class SupplierExportView(APIView):
    """Ad-blocker-safe supplier list export: ?format=csv|xlsx|pdf."""

    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        export_format = (request.query_params.get("format") or "csv").lower()
        if export_format not in ("csv", "xlsx", "pdf"):
            return fail("validation_error", "format must be csv, xlsx, or pdf.", status=400)
        filters = _parse_doc_filters(request)
        if export_format == "xlsx":
            xlsx_bytes = docs.export_suppliers_xlsx(filters=filters)
            audit_financial_export(request, "suppliers.xlsx")
            return xlsx_response(xlsx_bytes, filename=f"suppliers-{date.today().isoformat()}.xlsx")
        if export_format == "pdf":
            pdf_bytes = docs.export_suppliers_pdf(filters=filters)
            audit_financial_export(request, "suppliers.pdf")
            return pdf_response(pdf_bytes, filename=f"suppliers-{date.today().isoformat()}.pdf")
        csv_text = docs.export_suppliers_csv(filters=filters)
        audit_financial_export(request, "suppliers.csv")
        return csv_response(csv_text, filename=f"suppliers-{date.today().isoformat()}.csv")


class SupplierTransactionsView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request, supplier_id: int) -> Response:
        page, limit = _page_limit(request)
        filters = _parse_supplier_tx_filters(request)
        try:
            return ok(
                docs.list_supplier_transactions(
                    supplier_id,
                    page=page,
                    limit=limit,
                    search=filters["search"],
                    date_from=filters["date_from"],
                    date_to=filters["date_to"],
                    tx_type=filters["tx_type"],
                )
            )
        except Supplier.DoesNotExist:
            return fail("not_found", "Supplier not found.", status=404)
        except ProgrammingError as exc:
            logger.exception("Supplier transactions schema error for supplier %s", supplier_id)
            return fail(
                "schema_error",
                "Database schema out of date. Run migrations.",
                status=500,
                details={"detail": str(exc)},
            )
        except Exception:
            logger.exception("Supplier transactions failed for supplier %s", supplier_id)
            return fail("server_error", "Could not load supplier transactions.", status=500)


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
        page, limit = _page_limit(request)
        if params.get("all") == "true":
            return ok(
                docs.list_customers_legacy(
                    search=params.get("search") or params.get("q") or "",
                    is_active=params.get("is_active"),
                )
            )
        return ok(
            docs.list_customers(
                filters=_parse_doc_filters(request),
                page=page,
                limit=limit,
            )
        )

    def post(self, request: Request) -> Response:
        ser = CustomerWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.create_customer(ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Customer created.", status=201)


class CustomerDropdownView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        params = request.query_params
        try:
            limit = int(params.get("limit") or 25)
        except (TypeError, ValueError):
            limit = 25
        rows = docs.list_customers_dropdown(
            search=params.get("q") or params.get("search") or "",
            limit=limit,
        )
        return ok({"results": rows})


class CustomerDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, customer_id: int) -> Response:
        try:
            return ok(docs.get_customer(customer_id))
        except Exception:
            return fail("not_found", "Customer not found.", status=404)

    def put(self, request: Request, customer_id: int) -> Response:
        ser = CustomerWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = docs.update_customer(customer_id, ser.validated_data, request.user)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Customer updated.")

    def patch(self, request: Request, customer_id: int) -> Response:
        return self.put(request, customer_id)

    def delete(self, request: Request, customer_id: int) -> Response:
        try:
            docs.delete_customer(customer_id)
        except ValueError as exc:
            msg = str(exc)
            if "deactivated" in msg:
                return ok(None, message=msg)
            return fail("delete_failed", msg, status=400)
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


class BillExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        csv_text = docs.export_bills_csv(filters=_parse_doc_filters(request))
        audit_financial_export(request, "bills.csv")
        return csv_response(csv_text, filename=f"bills-{date.today().isoformat()}.csv")


class BillExportXlsxView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        xlsx_bytes = docs.export_bills_xlsx(filters=_parse_doc_filters(request))
        audit_financial_export(request, "bills.xlsx")
        return xlsx_response(xlsx_bytes, filename=f"bills-{date.today().isoformat()}.xlsx")


class BillExportPdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        pdf_bytes = docs.export_bills_pdf(filters=_parse_doc_filters(request))
        audit_financial_export(request, "bills.pdf")
        return pdf_response(pdf_bytes, filename=f"bills-{date.today().isoformat()}.pdf")


class BillExportView(APIView):
    """Ad-blocker-safe bill list export: ?format=csv|xlsx|pdf."""

    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        export_format = (request.query_params.get("format") or "csv").lower()
        if export_format not in ("csv", "xlsx", "pdf"):
            return fail("validation_error", "format must be csv, xlsx, or pdf.", status=400)
        filters = _parse_doc_filters(request)
        if export_format == "xlsx":
            xlsx_bytes = docs.export_bills_xlsx(filters=filters)
            audit_financial_export(request, "bills.xlsx")
            return xlsx_response(xlsx_bytes, filename=f"bills-{date.today().isoformat()}.xlsx")
        if export_format == "pdf":
            pdf_bytes = docs.export_bills_pdf(filters=filters)
            audit_financial_export(request, "bills.pdf")
            return pdf_response(pdf_bytes, filename=f"bills-{date.today().isoformat()}.pdf")
        csv_text = docs.export_bills_csv(filters=filters)
        audit_financial_export(request, "bills.csv")
        return csv_response(csv_text, filename=f"bills-{date.today().isoformat()}.csv")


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


class BillVoidPaymentsView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def post(self, request: Request, bill_id: int) -> Response:
        try:
            row = docs.void_register_bill_payments(bill_id, request.user)
        except Exception as exc:
            return fail("void_failed", str(exc), status=400)
        return ok(row, message="Bill payments voided.")


class PayBillPaymentVoidView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def post(self, request: Request, payment_id: int) -> Response:
        try:
            row = docs.void_bill_payment(payment_id, request.user)
        except Exception as exc:
            return fail("void_failed", str(exc), status=400)
        return ok(row, message="Bill payment voided.")

    def delete(self, request: Request, payment_id: int) -> Response:
        try:
            row = docs.void_bill_payment(payment_id, request.user)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(row, message="Bill payment deleted.")


class BillPaymentListView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        params = request.query_params
        supplier_id = params.get("supplier_id")
        filters = {
            "search": params.get("search") or "",
            "date_from": params.get("date_from") or None,
            "date_to": params.get("date_to") or None,
            "supplier_id": int(supplier_id) if supplier_id else None,
        }
        return ok(docs.list_bill_payments(filters=filters, page=page, limit=limit))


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


class ProjectListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request) -> Response:
        params = request.query_params
        return ok(
            __import__("core.project_services", fromlist=["list_projects"]).list_projects(
                search=params.get("search") or params.get("q") or "",
                status=params.get("status") or "",
                customer_id=int(params["customer_id"]) if params.get("customer_id") else None,
                is_active=params.get("is_active"),
                ordering=params.get("ordering") or "name",
                page=max(int(params.get("page") or 1), 1),
                limit=min(max(int(params.get("limit") or 50), 1), 100),
            )
        )

    def post(self, request: Request) -> Response:
        from core.accounting_docs_serializers import ProjectWriteSerializer
        from core import project_services

        ser = ProjectWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        row = project_services.create_project(ser.validated_data)
        return ok(row, message="Project created.", status=201)


class ProjectDropdownView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        from core import project_services

        q = (request.query_params.get("q") or request.query_params.get("search") or "").strip()
        return ok(project_services.list_projects_dropdown(q=q))


class ProjectDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, project_id: int) -> Response:
        from core import project_services

        try:
            return ok(project_services.get_project(project_id))
        except Exception:
            return fail("not_found", "Project not found.", status=404)

    def put(self, request: Request, project_id: int) -> Response:
        from core.accounting_docs_serializers import ProjectWriteSerializer
        from core import project_services

        ser = ProjectWriteSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = project_services.update_project(project_id, ser.validated_data)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Project updated.")

    def patch(self, request: Request, project_id: int) -> Response:
        return self.put(request, project_id)

    def delete(self, request: Request, project_id: int) -> Response:
        from core import project_services

        try:
            project_services.delete_project(project_id)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=404)
        return ok(None, message="Project deleted.")


class ProjectSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request, project_id: int) -> Response:
        from core import project_services

        try:
            return ok(project_services.project_summary(project_id))
        except Exception:
            return fail("not_found", "Project not found.", status=404)


class ProjectTransactionsView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request, project_id: int) -> Response:
        from core import project_services

        params = request.query_params
        try:
            return ok(
                project_services.list_project_transactions(
                    project_id,
                    search=params.get("search") or "",
                    tx_type=params.get("type") or "",
                    date_from=params.get("date_from") or "",
                    date_to=params.get("date_to") or "",
                    ordering=params.get("ordering") or "-date",
                    page=max(int(params.get("page") or 1), 1),
                    limit=min(max(int(params.get("limit") or 100), 1), 500),
                )
            )
        except CustomerProject.DoesNotExist:
            return fail("not_found", "Project not found.", status=404)
        except Exception:
            return fail("not_found", "Project not found.", status=404)


def _document_pdf_generator(doc_type: str):
    """Return (generator, filename_prefix) for a printable document type."""
    from core.document_voucher_pdf import (
        generate_bill_payment_pdf,
        generate_bill_pdf,
        generate_journal_pdf,
        generate_receive_payment_pdf,
        generate_transfer_pdf,
    )
    from core.invoice_services import generate_invoice_pdf

    registry = {
        "bill": (generate_bill_pdf, "bill"),
        "journal": (generate_journal_pdf, "journal-entry"),
        "transfer": (generate_transfer_pdf, "transfer"),
        "bill_payment": (generate_bill_payment_pdf, "bill-payment"),
        "receive_payment": (generate_receive_payment_pdf, "receive-payment"),
        "invoice": (generate_invoice_pdf, "invoice"),
    }
    return registry.get(doc_type, (None, "document"))


class _DocumentVoucherPdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    # Single-document prints are interactive and one-off; the bulk ExportThrottle
    # would 429 normal usage, so it is intentionally not applied here.
    throttle_classes: list = []
    doc_type: str = ""
    id_kwarg: str = "pk"
    filename_prefix: str = "document"

    def get(self, request: Request, **kwargs):
        pk = kwargs[self.id_kwarg]
        generator, _prefix = _document_pdf_generator(self.doc_type)
        if not generator:
            return fail("pdf_failed", "Unsupported document type.", status=400)
        try:
            pdf_bytes = generator(int(pk))
        except Exception as exc:
            return fail("pdf_failed", str(exc), status=400)
        audit_financial_export(request, f"{self.filename_prefix}-{pk}.pdf")
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{self.filename_prefix}-{pk}.pdf"'
        return response


class DocumentPrintView(APIView):
    """Ad-blocker-safe POST endpoint for one-off document PDFs.

    Ad blockers frequently block GET URLs ending in ``/pdf/`` (and paths like
    ``/bills/.../pdf/``) with ERR_BLOCKED_BY_CLIENT. Posting ``{type, id}`` to this
    neutral path avoids those filter rules while reusing the same generators.
    """

    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes: list = []

    def post(self, request: Request) -> HttpResponse:
        data = request.data if isinstance(request.data, dict) else {}
        doc_type = str(data.get("type") or "").strip()
        raw_id = data.get("id")
        try:
            doc_id = int(raw_id)
        except (TypeError, ValueError):
            return fail("validation_error", "A numeric document id is required.", status=400)

        generator, prefix = _document_pdf_generator(doc_type)
        if not generator:
            return fail("validation_error", f"Unsupported document type: {doc_type!r}.", status=400)
        try:
            pdf_bytes = generator(doc_id)
        except Exception as exc:
            return fail("pdf_failed", str(exc), status=400)
        audit_financial_export(request, f"{prefix}-{doc_id}.pdf")
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{prefix}-{doc_id}.pdf"'
        return response


class BillVoucherPdfView(_DocumentVoucherPdfView):
    doc_type = "bill"
    id_kwarg = "bill_id"
    filename_prefix = "bill"


class JournalEntryVoucherPdfView(_DocumentVoucherPdfView):
    doc_type = "journal"
    id_kwarg = "entry_id"
    filename_prefix = "journal-entry"


class TransferVoucherPdfView(_DocumentVoucherPdfView):
    doc_type = "transfer"
    id_kwarg = "transfer_id"
    filename_prefix = "transfer"


class BillPaymentVoucherPdfView(_DocumentVoucherPdfView):
    doc_type = "bill_payment"
    id_kwarg = "payment_id"
    filename_prefix = "bill-payment"
