import api from "../api";
import { apiData } from "../envelope";
import type { Paginated } from "./accountingDocs";
import { deskTodayIso } from "./expenses";
import { downloadBlob } from "./utils";

export type InvoiceColumnId =
  | "invoice_no"
  | "customer_label"
  | "invoice_date"
  | "due_date"
  | "status"
  | "total"
  | "balance_due"
  | "currency_code"
  | "actions";

export const INVOICE_COLUMNS: { id: InvoiceColumnId; label: string; default: boolean }[] = [
  { id: "invoice_no", label: "Invoice no.", default: true },
  { id: "customer_label", label: "Customer", default: true },
  { id: "invoice_date", label: "Invoice date", default: true },
  { id: "due_date", label: "Due date", default: true },
  { id: "status", label: "Status", default: true },
  { id: "total", label: "Total", default: true },
  { id: "balance_due", label: "Balance due", default: true },
  { id: "currency_code", label: "Currency", default: false },
  { id: "actions", label: "Actions", default: true },
];

export type ReceivePaymentColumnId =
  | "description"
  | "due_date"
  | "original_amount"
  | "open_balance"
  | "payment";

export const RECEIVE_PAYMENT_COLUMNS: { id: ReceivePaymentColumnId; label: string; default: boolean }[] = [
  { id: "description", label: "Description", default: true },
  { id: "due_date", label: "Due date", default: true },
  { id: "original_amount", label: "Original amount", default: true },
  { id: "open_balance", label: "Open balance", default: true },
  { id: "payment", label: "Payment", default: true },
];

export type InvoiceLine = {
  id?: number;
  service_date: string | null;
  product_service_id: number | null;
  product_service_name?: string;
  description: string;
  qty: string;
  rate: string;
  amount: string;
  tax_rate_id: number | null;
  sort_order?: number;
};

export type InvoiceListRow = {
  id: number;
  invoice_no: string;
  customer_room_id: number | null;
  customer_unit_label: string;
  customer_label: string;
  customer_email: string;
  invoice_date: string;
  due_date: string | null;
  status: string;
  total: string;
  balance_due: string;
  currency_code: string | null;
};

export type InvoiceDetail = {
  id: number;
  customer_room_id: number | null;
  customer_unit_label: string;
  customer_label: string;
  customer_email: string;
  bill_to: string;
  invoice_no: string;
  invoice_date: string;
  due_date: string | null;
  payment_term_id: number | null;
  currency_id: number;
  currency_code: string;
  exchange_rate: string | null;
  amounts_are: "exclusive" | "inclusive" | "out_of_scope";
  discount_type: "percent" | "amount";
  discount_value: string;
  discount_amount: string;
  deposit_amount: string;
  subtotal: string;
  tax_total: string;
  total: string;
  balance_due: string;
  note_to_customer: string;
  statement_memo: string;
  memo: string;
  status: string;
  form_settings: Record<string, boolean>;
  lines: InvoiceLine[];
  attachments: { id: number; original_name: string; size_bytes: number; url: string }[];
};

export type OpenInvoiceRow = {
  id: number;
  invoice_no: string;
  description: string;
  due_date: string | null;
  original_amount: string;
  open_balance: string;
  payment: string;
  credit_applied: string;
  total_amount: string;
  currency_code: string | null;
  currency_id: number | null;
  status: string;
};

function qs(params: Record<string, string | number | undefined | boolean>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") search.set(k, String(v));
  });
  const q = search.toString();
  return q ? `?${q}` : "";
}

export function emptyInvoiceLine(): InvoiceLine {
  return {
    service_date: null,
    product_service_id: null,
    description: "",
    qty: "1",
    rate: "0",
    amount: "0",
    tax_rate_id: null,
  };
}

export function parseCustomerSelection(value: string): { customer_room_id: number | null; customer_unit_label: string } {
  if (!value) return { customer_room_id: null, customer_unit_label: "" };
  if (value.startsWith("unit:")) return { customer_room_id: null, customer_unit_label: value.slice(5) };
  const id = Number(value);
  return Number.isFinite(id) ? { customer_room_id: id, customer_unit_label: "" } : { customer_room_id: null, customer_unit_label: "" };
}

export function customerSelectionValue(roomId: number | null, unitLabel: string): string {
  if (unitLabel) return `unit:${unitLabel}`;
  return roomId ? String(roomId) : "";
}

export async function fetchInvoices(params: Record<string, string | number | undefined>) {
  return apiData<Paginated<InvoiceListRow>>(await api.get(`/api/invoices/${qs(params)}`));
}

export async function fetchInvoice(id: number) {
  return apiData<InvoiceDetail>(await api.get(`/api/invoices/${id}/`));
}

export async function fetchNextInvoiceNo() {
  return apiData<{ next_invoice_no: number; invoice_no: string }>(await api.get("/api/invoices/next-number/"));
}

export async function createInvoice(payload: Record<string, unknown>) {
  return apiData<InvoiceDetail>(await api.post("/api/invoices/", payload));
}

export async function updateInvoice(id: number, payload: Record<string, unknown>) {
  return apiData<InvoiceDetail>(await api.put(`/api/invoices/${id}/`, payload));
}

export async function deleteInvoice(id: number) {
  return apiData(await api.delete(`/api/invoices/${id}/`));
}

export async function deleteInvoicePayment(paymentId: number) {
  return apiData(await api.delete(`/api/receive-payments/${paymentId}/`));
}

export type ReceivePaymentListRow = {
  id: number;
  payment_date: string;
  reference_no: string;
  customer_label: string;
  deposit_account_label: string;
  amount_received: string;
  currency_code: string | null;
  memo: string;
};

export async function fetchReceivePayments(params: Record<string, string | number | undefined>) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") search.set(k, String(v));
  });
  const q = search.toString();
  return apiData<Paginated<ReceivePaymentListRow>>(await api.get(`/api/receive-payments/${q ? `?${q}` : ""}`));
}

export async function exportInvoices(format: "csv" | "xlsx" | "pdf", params: Record<string, string | undefined>) {
  const search = new URLSearchParams();
  search.set("format", format);
  Object.entries(params).forEach(([k, v]) => {
    if (v) search.set(k, v);
  });
  const today = deskTodayIso();
  const res = await api.get(`/api/invoices/export?${search.toString()}`, { responseType: "blob" });
  downloadBlob(res.data as Blob, `invoices-${today}.${format}`);
}

export async function exportInvoicesCsv(params: Record<string, string | undefined>) {
  await exportInvoices("csv", params);
}

export async function downloadInvoicePdf(id: number, invoiceNo: string) {
  // Neutral POST path avoids ad-blocker ERR_BLOCKED_BY_CLIENT and the bulk export 429.
  const res = await api.post(
    "/api/print/document/",
    { type: "invoice", id },
    { responseType: "blob" },
  );
  downloadBlob(res.data as Blob, `invoice-${invoiceNo || id}.pdf`);
}

export async function uploadInvoiceAttachment(invoiceId: number, file: File) {
  const form = new FormData();
  form.append("file", file);
  return apiData<{ id: number; original_name: string; url: string }>(
    await api.post(`/api/invoices/${invoiceId}/attachments/`, form),
  );
}

export async function deleteInvoiceAttachment(invoiceId: number, attachmentId: number) {
  return apiData(await api.delete(`/api/invoices/${invoiceId}/attachments/${attachmentId}/`));
}

export async function fetchOpenInvoices(params: Record<string, string | number | undefined>) {
  return apiData<Paginated<OpenInvoiceRow>>(await api.get(`/api/receive-payments/open-invoices/${qs(params)}`));
}

export async function fetchCustomerBalance(customerRoomId: number | null, customerUnitLabel: string) {
  return apiData<{ customer_balance: string }>(
    await api.get(
      `/api/receive-payments/customer-balance/${qs({
        customer_room_id: customerRoomId ?? undefined,
        customer_unit_label: customerUnitLabel || undefined,
      })}`,
    ),
  );
}

export async function findInvoiceByNo(params: Record<string, string | number | undefined>) {
  return apiData<{
    id: number;
    invoice_no: string;
    open_balance: string;
    customer_room_id: number | null;
    customer_unit_label: string;
    currency_id: number | null;
  }>(await api.get(`/api/receive-payments/find-invoice/${qs(params)}`));
}

export async function createReceivePayment(payload: Record<string, unknown>) {
  return apiData<{ id: number }>(await api.post("/api/receive-payments/", payload));
}

export async function deleteReceivePaymentAttachment(paymentId: number, attachmentId: number) {
  return apiData(await api.delete(`/api/receive-payments/${paymentId}/attachments/${attachmentId}/`));
}

export async function uploadReceivePaymentAttachment(paymentId: number, file: File) {
  const form = new FormData();
  form.append("file", file);
  return apiData(await api.post(`/api/receive-payments/${paymentId}/attachments/`, form));
}
