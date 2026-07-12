import api from "../api";
import { apiData } from "../envelope";
import { downloadListExport } from "./exports";
import type { ExportFormat } from "../components/export/ExportMenuButton";

export type Paginated<T> = {
  count: number;
  page: number;
  limit: number;
  total_pages: number;
  results: T[];
};

export type JournalEntryListRow = {
  id: number;
  journal_no: number;
  journal_date: string;
  currency_code: string;
  exchange_rate: string;
  memo: string;
  is_posted: boolean;
  is_voided?: boolean;
  voided_at?: string | null;
  total_debit: string;
  total_credit: string;
};

export type JournalEntryLine = {
  id?: number;
  line_no?: number;
  bank_account_id: number | null;
  bank_account_label?: string;
  debit: string;
  credit: string;
  description: string;
  customer_id: number | null;
  project_id?: number | null;
  customer_label?: string;
  tax_rate_id: number | null;
  tax_rate_label?: string;
};

export type JournalEntryDetail = {
  id: number;
  journal_no: number;
  journal_date: string;
  currency_id: number;
  currency_code: string;
  exchange_rate: string;
  memo: string;
  is_posted: boolean;
  is_voided?: boolean;
  voided_at?: string | null;
  lines: JournalEntryLine[];
};

export type TransferListRow = {
  id: number;
  transfer_date: string;
  from_account_label: string;
  to_account_label: string;
  amount: string;
  currency_code: string;
  memo: string;
};

export type TransferDetail = {
  id: number;
  from_account_id: number;
  to_account_id: number;
  from_account_label: string;
  to_account_label: string;
  from_balance?: string;
  to_balance?: string;
  amount: string;
  currency_id: number;
  currency_code: string;
  exchange_rate: string;
  transfer_date: string;
  memo: string;
};

export type SupplierListRow = {
  id: number;
  display_name: string;
  company_name: string;
  currency_code: string;
  email: string;
  phone: string;
  open_balance: string;
  open_balance_source?: "quickbooks_import" | "open_bills";
  is_active: boolean;
};

export type SuppliersSummaryBucket = {
  by_currency: Record<string, string>;
  count: number;
  egp_total: string;
  label?: string;
};

export type SuppliersSummary = {
  display_currency?: string;
  open_balance_total?: SuppliersSummaryBucket;
  vendor_credits?: SuppliersSummaryBucket;
  import_surplus_warning?: boolean;
  reconciliation?: {
    supplier_open_balances_egp: string;
    bills_owed_egp?: string;
    vendor_credits_egp?: string;
  };
  unbilled: SuppliersSummaryBucket;
  unpaid: {
    overdue: SuppliersSummaryBucket;
    open_bills: SuppliersSummaryBucket;
    combined_egp_total?: string;
    combined_count?: number;
  };
  paid_last_30: SuppliersSummaryBucket;
  vendors_with_open_balance?: number;
};

export type SupplierTransactionRow = {
  date: string;
  type: string;
  ref: string;
  category_label?: string;
  memo: string;
  amount: string;
  balance: string;
  running_balance?: string;
  running_balance_currency_code?: string;
  status: string;
  source_id: number;
  edit_path: string;
  currency_code: string;
  currency_mismatch?: boolean;
};

export type SupplierTransactionsResponse = {
  supplier: {
    id: number;
    display_name: string;
    company_name?: string;
    email?: string;
    phone?: string;
    currency_code: string;
    open_balance: string;
    overdue_balance?: string;
  };
  import_coverage?: {
    qb_bills: number;
    qb_payments: number;
    qb_expenses: number;
    qb_total: number;
  };
  import_hint?: string;
  currency_mismatch_count?: number;
  count: number;
  page: number;
  limit: number;
  total_pages: number;
  results: SupplierTransactionRow[];
};

export type SupplierDetail = {
  id: number;
  currency_id: number;
  currency_code: string;
  currency_locked: boolean;
  title: string;
  first_name: string;
  middle_name: string;
  last_name: string;
  suffix: string;
  display_name: string;
  company_name: string;
  email: string;
  phone: string;
  mobile: string;
  fax: string;
  other: string;
  website: string;
  email_cc: string;
  email_bcc: string;
  street_address_1: string;
  street_address_2: string;
  city: string;
  province: string;
  postal_code: string;
  country: string;
  mailing_address: string;
  notes: string;
  business_id_no: string;
  cost_rate_per_hr: string | null;
  billing_rate_per_hr: string | null;
  payment_term_id: number | null;
  account_no: string;
  default_expense_category_id: number | null;
  is_active: boolean;
  attachments: { id: number; original_name: string; size_bytes: number; url: string }[];
};

export type BillCategoryLine = {
  id?: number;
  category_id: number | null;
  chart_account_id?: number | null;
  description: string;
  amount: string;
  tax_rate_id: number | null;
  billable: boolean;
  customer_id: number | null;
  project_id?: number | null;
  line_memo?: string;
};

export type BillItemLine = {
  id?: number;
  product_service_id: number | null;
  description: string;
  qty: string;
  rate: string;
  amount: string;
  tax_rate_id: number | null;
  billable: boolean;
  customer_id: number | null;
  project_id?: number | null;
  line_memo?: string;
};

export type BillDetail = {
  id: number;
  supplier_id: number;
  supplier_label: string;
  mailing_address: string;
  bill_no: string;
  bill_date: string;
  due_date: string;
  payment_term_id: number | null;
  currency_id: number;
  currency_code: string;
  exchange_rate: string;
  amounts_are: "exclusive" | "inclusive" | "out_of_scope";
  memo: string;
  status: string;
  balance_due: string;
  subtotal: string;
  tax_total: string;
  total: string;
  category_lines: BillCategoryLine[];
  item_lines: BillItemLine[];
  attachments: { id: number; original_name: string; size_bytes: number; url: string }[];
};

export type PayBillRow = {
  id: number;
  supplier_label: string;
  ref_no: string;
  due_date: string;
  status: string;
  open_balance: string;
  credit_applied: string;
  payment: string;
  total_amount: string;
};

function qs(params: Record<string, string | number | undefined | boolean>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") search.set(k, String(v));
  });
  const q = search.toString();
  return q ? `?${q}` : "";
}

export async function fetchJournalEntries(params: Record<string, string | number | undefined>) {
  return apiData<Paginated<JournalEntryListRow>>(await api.get(`/api/journal-entries/${qs(params)}`));
}

export async function fetchJournalEntry(id: number) {
  return apiData<JournalEntryDetail>(await api.get(`/api/journal-entries/${id}/`));
}

export async function fetchNextJournalNo() {
  const data = await apiData<{ next_journal_no: number; journal_no?: number }>(
    await api.get("/api/journal-entries/next-number/"),
  );
  return { journal_no: data.journal_no ?? data.next_journal_no };
}

export async function createJournalEntry(payload: Record<string, unknown>) {
  return apiData<JournalEntryDetail>(await api.post("/api/journal-entries/", payload));
}

export async function updateJournalEntry(id: number, payload: Record<string, unknown>) {
  return apiData<JournalEntryDetail>(await api.put(`/api/journal-entries/${id}/`, payload));
}

export async function deleteJournalEntry(id: number) {
  return apiData(await api.delete(`/api/journal-entries/${id}/`));
}

export async function voidJournalEntry(id: number) {
  return apiData<JournalEntryDetail>(await api.post(`/api/journal-entries/${id}/void/`, {}));
}

export async function unvoidJournalEntry(id: number) {
  return apiData<JournalEntryDetail>(await api.post(`/api/journal-entries/${id}/unvoid/`, {}));
}

export async function exportJournalEntriesCsv(params: Record<string, string | undefined>) {
  await exportJournalEntries("csv", params);
}

export async function fetchTransfers(params: Record<string, string | number | undefined>) {
  return apiData<Paginated<TransferListRow>>(await api.get(`/api/transfers/${qs(params)}`));
}

export async function fetchTransfer(id: number) {
  return apiData<TransferDetail>(await api.get(`/api/transfers/${id}/`));
}

export async function createTransfer(payload: Record<string, unknown>) {
  return apiData<TransferDetail>(await api.post("/api/transfers/", payload));
}

export async function updateTransfer(id: number, payload: Record<string, unknown>) {
  return apiData<TransferDetail>(await api.put(`/api/transfers/${id}/`, payload));
}

export async function deleteTransfer(id: number) {
  return apiData(await api.delete(`/api/transfers/${id}/`));
}

export async function fetchSuppliers(params: Record<string, string | number | undefined>) {
  return apiData<Paginated<SupplierListRow>>(await api.get(`/api/suppliers/${qs(params)}`));
}

export async function fetchSuppliersSummary() {
  return apiData<SuppliersSummary>(await api.get("/api/suppliers/summary/"));
}

export async function fetchSupplier(id: number) {
  return apiData<SupplierDetail>(await api.get(`/api/suppliers/${id}/`));
}

export async function fetchSupplierDropdown() {
  return apiData<{ id: number; display_name: string; currency_code: string; open_balance?: string }[]>(
    await api.get("/api/suppliers/dropdown/"),
  );
}

export async function createSupplier(payload: Record<string, unknown>) {
  return apiData<SupplierDetail>(await api.post("/api/suppliers/", payload));
}

export async function updateSupplier(id: number, payload: Record<string, unknown>) {
  return apiData<SupplierDetail>(await api.put(`/api/suppliers/${id}/`, payload));
}

export async function deleteSupplier(id: number) {
  return apiData(await api.delete(`/api/suppliers/${id}/`));
}

export async function fetchSupplierTransactions(supplierId: number, params: Record<string, string | number | undefined> = {}) {
  return apiData<SupplierTransactionsResponse>(
    await api.get(`/api/suppliers/${supplierId}/transactions/${qs(params)}`),
  );
}

export async function exportSuppliers(format: ExportFormat, params: Record<string, string | undefined>) {
  await downloadListExport("suppliers", format, params);
}

export async function exportSuppliersCsv(params: Record<string, string | undefined>) {
  await exportSuppliers("csv", params);
}

export async function exportBills(format: ExportFormat, params: Record<string, string | undefined>) {
  await downloadListExport("bills", format, params);
}

export async function exportJournalEntries(format: ExportFormat, params: Record<string, string | undefined>) {
  await downloadListExport("journal-entries", format, params);
}

export async function fetchCustomers() {
  return apiData<
    { id: number; name: string; display_name?: string; currency_code?: string | null; projects: { id: number; name: string }[] }[]
  >(await api.get("/api/customers/", { params: { all: "true" } }));
}

export type CustomerListRow = {
  id: number;
  name: string;
  display_name: string;
  company_name: string;
  email: string;
  phone: string;
  currency_code: string | null;
  is_active: boolean;
};

export type CustomerDetail = CustomerListRow & {
  title: string;
  first_name: string;
  middle_name: string;
  last_name: string;
  suffix: string;
  mobile: string;
  fax: string;
  email_cc: string;
  email_bcc: string;
  other: string;
  website: string;
  is_sub_customer: boolean;
  parent_customer_id: number | null;
  billing_address_line_1: string;
  billing_address_line_2: string;
  billing_city: string;
  billing_province: string;
  billing_postal_code: string;
  billing_country: string;
  shipping_same_as_billing: boolean;
  shipping_address_line_1: string;
  shipping_address_line_2: string;
  shipping_city: string;
  shipping_province: string;
  shipping_postal_code: string;
  shipping_country: string;
  payment_term_id: number | null;
  primary_payment_method_id: number | null;
  sales_form_delivery: string;
  invoice_language: string;
  sales_tax_registration: string;
  opening_balance: string | null;
  opening_balance_as_of: string | null;
  notes: string;
  currency_id: number | null;
  projects?: { id: number; name: string }[];
};

export async function fetchCustomersPaginated(params: Record<string, string | number | undefined>) {
  return apiData<{
    count: number;
    page: number;
    limit: number;
    total_pages: number;
    results: CustomerListRow[];
  }>(await api.get("/api/customers/", { params }));
}

export async function fetchCustomerDropdown(q: string, limit = 25) {
  return apiData<{
    results: { id: number; display_name: string; name: string; company_name: string; currency_code: string | null }[];
  }>(await api.get("/api/customers/dropdown/", { params: { q, limit } }));
}

export async function fetchCustomer(id: number) {
  return apiData<CustomerDetail>(await api.get(`/api/customers/${id}/`));
}

export async function createCustomer(payload: Record<string, unknown>) {
  return apiData<CustomerDetail>(await api.post("/api/customers/", payload));
}

export async function updateCustomer(id: number, payload: Record<string, unknown>) {
  return apiData<CustomerDetail>(await api.put(`/api/customers/${id}/`, payload));
}

export async function deleteCustomer(id: number) {
  return apiData<null>(await api.delete(`/api/customers/${id}/`));
}

export async function fetchBillPaymentTerms() {
  return apiData<{ id: number; name: string; days: number }[]>(await api.get("/api/bill-payment-terms/"));
}

export type BillListRow = {
  id: number;
  bill_no: string;
  supplier_name: string;
  bill_date: string;
  due_date: string | null;
  status: string;
  total: string;
  balance_due: string;
  currency_code: string | null;
};

export async function fetchBills(params: Record<string, string | number | undefined>) {
  return apiData<Paginated<BillListRow>>(await api.get(`/api/bills/${qs(params)}`));
}

export async function fetchBill(id: number) {
  return apiData<BillDetail>(await api.get(`/api/bills/${id}/`));
}

export async function createBill(payload: Record<string, unknown>) {
  return apiData<BillDetail>(await api.post("/api/bills/", payload));
}

export async function updateBill(id: number, payload: Record<string, unknown>) {
  return apiData<BillDetail>(await api.put(`/api/bills/${id}/`, payload));
}

export async function deleteBill(id: number) {
  return apiData(await api.delete(`/api/bills/${id}/`));
}

export async function voidRegisterBillPayments(id: number) {
  return apiData(await api.post(`/api/bills/${id}/void-payments/`));
}

export async function voidBillPayment(paymentId: number) {
  return apiData(await api.post(`/api/pay-bills/${paymentId}/void/`));
}

export async function deleteBillPayment(paymentId: number) {
  return apiData(await api.delete(`/api/pay-bills/${paymentId}/void/`));
}

export type BillPaymentListRow = {
  id: number;
  payment_date: string;
  payment_account_label: string;
  supplier_label: string;
  total_amount: string;
  currency_code: string | null;
  memo: string;
};

export async function fetchBillPayments(params: Record<string, string | number | undefined>) {
  return apiData<Paginated<BillPaymentListRow>>(await api.get(`/api/bill-payments/${qs(params)}`));
}

export async function fetchPayBills(params: Record<string, string | number | undefined>) {
  return apiData<Paginated<PayBillRow>>(await api.get(`/api/pay-bills/${qs(params)}`));
}

export async function fetchPayBillsSummary(params: Record<string, string | number | undefined>) {
  return apiData<{ total_payment: string }>(await api.get(`/api/pay-bills/summary/${qs(params)}`));
}

export async function createBillPayment(payload: Record<string, unknown>) {
  return apiData(await api.post("/api/pay-bills/", payload));
}

export function emptyJournalLine(): JournalEntryLine {
  return {
    bank_account_id: null,
    debit: "0",
    credit: "0",
    description: "",
    customer_id: null,
    tax_rate_id: null,
  };
}

export function emptyBillCategoryLine(): BillCategoryLine {
  return {
    category_id: null,
    chart_account_id: null,
    description: "",
    amount: "0",
    tax_rate_id: null,
    billable: false,
    customer_id: null,
    project_id: null,
    line_memo: "",
  };
}

export function emptyBillItemLine(): BillItemLine {
  return {
    product_service_id: null,
    description: "",
    qty: "1",
    rate: "0",
    amount: "0",
    tax_rate_id: null,
    billable: false,
    customer_id: null,
    project_id: null,
    line_memo: "",
  };
}

export function sumJournalLines(lines: JournalEntryLine[]): { debit: number; credit: number } {
  let debit = 0;
  let credit = 0;
  for (const ln of lines) {
    debit += Number.parseFloat(ln.debit) || 0;
    credit += Number.parseFloat(ln.credit) || 0;
  }
  return { debit: Math.round(debit * 100) / 100, credit: Math.round(credit * 100) / 100 };
}

export type JeCsvLine = { account: string; debit: string; credit: string; description: string };

/** Parse journal import CSV (account, debit, credit, description). */
export function parseJournalCsv(text: string): JeCsvLine[] {
  const lines = text.trim().split(/\r?\n/);
  if (lines.length < 2) return [];
  const rows: JeCsvLine[] = [];
  for (let i = 1; i < lines.length; i += 1) {
    const parts = lines[i].split(",").map((p) => p.trim().replace(/^"|"$/g, ""));
    if (parts.length < 4) continue;
    rows.push({ account: parts[0], debit: parts[1] || "0", credit: parts[2] || "0", description: parts[3] || "" });
  }
  return rows;
}
