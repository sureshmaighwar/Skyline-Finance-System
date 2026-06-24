import api from "../api";
import { downloadBlob } from "./utils";

type DocumentType =
  | "bill"
  | "journal"
  | "transfer"
  | "bill_payment"
  | "receive_payment"
  | "invoice";

// Posts to a neutral path (no "/pdf/" suffix) so ad blockers do not block the
// request with ERR_BLOCKED_BY_CLIENT. Returns the PDF as a downloaded blob.
async function downloadDocumentPdf(type: DocumentType, id: number, filename: string) {
  const res = await api.post(
    "/api/print/document/",
    { type, id },
    { responseType: "blob" },
  );
  downloadBlob(res.data as Blob, filename);
}

export function downloadBillPdf(id: number, billNo: string | number) {
  return downloadDocumentPdf("bill", id, `bill-${billNo}.pdf`);
}

export function downloadJournalPdf(id: number, journalNo: string | number) {
  return downloadDocumentPdf("journal", id, `journal-entry-${journalNo}.pdf`);
}

export function downloadTransferPdf(id: number) {
  return downloadDocumentPdf("transfer", id, `transfer-${id}.pdf`);
}

export function downloadBillPaymentPdf(id: number) {
  return downloadDocumentPdf("bill_payment", id, `bill-payment-${id}.pdf`);
}

export function downloadReceivePaymentPdf(id: number, refNo?: string | number) {
  return downloadDocumentPdf("receive_payment", id, `receive-payment-${refNo ?? id}.pdf`);
}

export function downloadInvoicePdf(id: number, invoiceNo?: string | number) {
  return downloadDocumentPdf("invoice", id, `invoice-${invoiceNo ?? id}.pdf`);
}
