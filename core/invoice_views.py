"""DRF views for customer invoices and receive payments."""

from __future__ import annotations

from datetime import date

from django.http import HttpResponse
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core import invoice_services as invoices
from core.accounting_docs_serializers import InvoicePaymentWriteSerializer, InvoiceWriteSerializer
from core.audit_helpers import audit_financial_export
from core.export_services import csv_response, pdf_response, xlsx_response
from core.expense_views import _page_limit
from core.permissions import IsAccountingTeamOrAbove
from core.throttles import ExportThrottle, FinancialWriteMixin, SearchReadMixin
from core.utils import fail, ok


def _parse_invoice_filters(request: Request) -> dict:
    params = request.query_params
    customer_room_id = params.get("customer_room_id")
    return {
        "search": params.get("search") or params.get("q") or "",
        "invoice_no": params.get("invoice_no") or "",
        "date_from": params.get("date_from") or None,
        "date_to": params.get("date_to") or None,
        "due_before": params.get("due_before") or None,
        "status": params.get("status") or None,
        "customer_room_id": int(customer_room_id) if customer_room_id else None,
        "customer_unit_label": params.get("customer_unit_label") or None,
        "currency_id": int(params["currency_id"]) if params.get("currency_id") else None,
        "ordering": params.get("ordering") or None,
        "overdue_only": params.get("overdue_only"),
    }


class InvoiceListCreateView(FinancialWriteMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        return ok(invoices.list_invoices(filters=_parse_invoice_filters(request), page=page, limit=limit))

    def post(self, request: Request) -> Response:
        ser = InvoiceWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = invoices.create_invoice(ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Invoice created.", status=201)


class InvoiceNextNumberView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        num = invoices.next_invoice_no()
        return ok({"next_invoice_no": num, "invoice_no": str(num)})


class InvoiceExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        csv_text = invoices.export_invoices_csv(filters=_parse_invoice_filters(request))
        audit_financial_export(request, "invoices.csv")
        return csv_response(csv_text, filename="invoices.csv")


class InvoiceExportXlsxView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        xlsx_bytes = invoices.export_invoices_xlsx(filters=_parse_invoice_filters(request))
        audit_financial_export(request, "invoices.xlsx")
        return xlsx_response(xlsx_bytes, filename=f"invoices-{date.today().isoformat()}.xlsx")


class InvoiceExportPdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        pdf_bytes = invoices.export_invoices_pdf(filters=_parse_invoice_filters(request))
        audit_financial_export(request, "invoices.pdf")
        return pdf_response(pdf_bytes, filename=f"invoices-{date.today().isoformat()}.pdf")


class InvoiceExportView(APIView):
    """Ad-blocker-safe invoice list export: ?format=csv|xlsx|pdf (avoids .pdf in URL path)."""

    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        export_format = (request.query_params.get("format") or "csv").lower()
        if export_format not in ("csv", "xlsx", "pdf"):
            return fail("validation_error", "format must be csv, xlsx, or pdf.", status=400)
        filters = _parse_invoice_filters(request)
        if export_format == "xlsx":
            xlsx_bytes = invoices.export_invoices_xlsx(filters=filters)
            audit_financial_export(request, "invoices.xlsx")
            return xlsx_response(xlsx_bytes, filename=f"invoices-{date.today().isoformat()}.xlsx")
        if export_format == "pdf":
            pdf_bytes = invoices.export_invoices_pdf(filters=filters)
            audit_financial_export(request, "invoices.pdf")
            return pdf_response(pdf_bytes, filename=f"invoices-{date.today().isoformat()}.pdf")
        csv_text = invoices.export_invoices_csv(filters=filters)
        audit_financial_export(request, "invoices.csv")
        return csv_response(csv_text, filename="invoices.csv")


class InvoiceDetailView(FinancialWriteMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request: Request, invoice_id: int) -> Response:
        try:
            return ok(invoices.get_invoice(invoice_id))
        except Exception:
            return fail("not_found", "Invoice not found.", status=404)

    def put(self, request: Request, invoice_id: int) -> Response:
        ser = InvoiceWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = invoices.update_invoice(invoice_id, ser.validated_data, request.user)
        except Exception as exc:
            return fail("update_failed", str(exc), status=400)
        return ok(row, message="Invoice updated.")

    def patch(self, request: Request, invoice_id: int) -> Response:
        return self.put(request, invoice_id)

    def delete(self, request: Request, invoice_id: int) -> Response:
        try:
            invoices.delete_invoice(invoice_id, user=request.user)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(None, message="Invoice deleted.")


class InvoicePdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    # One-off interactive print; bulk ExportThrottle would 429 normal usage.
    throttle_classes: list = []

    def get(self, request: Request, invoice_id: int):
        try:
            pdf_bytes = invoices.generate_invoice_pdf(invoice_id)
        except Exception as exc:
            return fail("pdf_failed", str(exc), status=400)
        audit_financial_export(request, f"invoice-{invoice_id}.pdf")
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="invoice-{invoice_id}.pdf"'
        return response


class ReceivePaymentVoucherPdfView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes: list = []

    def get(self, request: Request, payment_id: int) -> HttpResponse:
        from core.document_voucher_pdf import generate_receive_payment_pdf

        try:
            pdf_bytes = generate_receive_payment_pdf(payment_id)
        except Exception as exc:
            return fail("pdf_failed", str(exc), status=400)
        audit_financial_export(request, f"receive-payment-{payment_id}.pdf")
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="receive-payment-{payment_id}.pdf"'
        return response


class InvoiceAttachmentView(FinancialWriteMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request: Request, invoice_id: int, attachment_id: int | None = None) -> Response:
        upload = request.FILES.get("file")
        if not upload:
            return fail("validation_error", "File is required.", status=400)
        try:
            row = invoices.add_invoice_attachment(invoice_id, upload, request.user)
        except Exception as exc:
            return fail("upload_failed", str(exc), status=400)
        return ok(row, message="Attachment uploaded.", status=201)

    def delete(self, request: Request, invoice_id: int, attachment_id: int) -> Response:
        try:
            invoices.delete_invoice_attachment(invoice_id, attachment_id)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(None, message="Attachment deleted.")


class ReceivePaymentOpenInvoicesView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        filters = _parse_invoice_filters(request)
        if not filters.get("customer_room_id") and not filters.get("customer_unit_label"):
            return fail("validation_error", "customer_room_id or customer_unit_label is required.", status=400)
        return ok(invoices.list_open_invoices(filters=filters, page=page, limit=limit))


class ReceivePaymentCustomerBalanceView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        params = request.query_params
        room_id = params.get("customer_room_id")
        unit_label = params.get("customer_unit_label")
        if not room_id and not unit_label:
            return ok({"customer_balance": "0.00"})
        balance = invoices.calc_customer_open_balance(
            int(room_id) if room_id else None,
            unit_label,
        )
        return ok({"customer_balance": str(balance)})


class ReceivePaymentFindInvoiceView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        invoice_no = (request.query_params.get("invoice_no") or "").strip()
        if not invoice_no:
            return fail("validation_error", "invoice_no is required.", status=400)
        params = request.query_params
        row = invoices.find_invoice_by_no(
            invoice_no=invoice_no,
            customer_room_id=int(params["customer_room_id"]) if params.get("customer_room_id") else None,
            customer_unit_label=params.get("customer_unit_label"),
        )
        if not row:
            return fail("not_found", "Invoice not found.", status=404)
        return ok(row)


class ReceivePaymentListCreateView(FinancialWriteMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        params = request.query_params
        customer_room_id = params.get("customer_room_id")
        return ok(
            invoices.list_invoice_payments(
                filters={
                    "search": params.get("search") or "",
                    "date_from": params.get("date_from") or None,
                    "date_to": params.get("date_to") or None,
                    "customer_room_id": int(customer_room_id) if customer_room_id else None,
                    "customer_unit_label": params.get("customer_unit_label") or None,
                },
                page=page,
                limit=limit,
            )
        )

    def post(self, request: Request) -> Response:
        ser = InvoicePaymentWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            row = invoices.create_invoice_payment(ser.validated_data, request.user)
        except Exception as exc:
            return fail("create_failed", str(exc), status=400)
        return ok(row, message="Payment received.", status=201)


class ReceivePaymentDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request, payment_id: int) -> Response:
        try:
            return ok(invoices.get_invoice_payment(payment_id))
        except Exception:
            return fail("not_found", "Payment not found.", status=404)

    def delete(self, request: Request, payment_id: int) -> Response:
        try:
            invoices.delete_invoice_payment(payment_id, user=request.user)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(None, message="Payment deleted.")


class ReceivePaymentAttachmentView(FinancialWriteMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request: Request, payment_id: int, attachment_id: int | None = None) -> Response:
        upload = request.FILES.get("file")
        if not upload:
            return fail("validation_error", "File is required.", status=400)
        try:
            row = invoices.add_invoice_payment_attachment(payment_id, upload, request.user)
        except Exception as exc:
            return fail("upload_failed", str(exc), status=400)
        return ok(row, message="Attachment uploaded.", status=201)

    def delete(self, request: Request, payment_id: int, attachment_id: int) -> Response:
        try:
            invoices.delete_invoice_payment_attachment(payment_id, attachment_id)
        except Exception as exc:
            return fail("delete_failed", str(exc), status=400)
        return ok(None, message="Attachment deleted.")
