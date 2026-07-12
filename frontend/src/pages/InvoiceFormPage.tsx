import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ChevronDown, ChevronUp } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { InvoiceDocumentFooter } from "../components/accounting/qb/InvoiceDocumentFooter";
import { InvoiceLineGrid } from "../components/accounting/qb/InvoiceLineGrid";
import { InvoiceSettingsDrawer, DEFAULT_INVOICE_FORM_SETTINGS, type InvoiceFormSettings } from "../components/accounting/qb/InvoiceSettingsDrawer";
import { InvoiceTotalsPanel } from "../components/accounting/qb/InvoiceTotalsPanel";
import { QbCurrencyRateBar } from "../components/accounting/qb/QbCurrencyRateBar";
import { QbDocumentTaxSummary } from "../components/accounting/qb/QbDocumentTaxSummary";
import { QbInvoiceCustomerSelect } from "../components/accounting/qb/QbInvoiceCustomerSelect";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbAttachmentZone, QbCard, QbDatePicker, QbPageShell, QbSearchableSelect } from "../components/expenses/qb/QbShell";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import {
  createInvoice,
  customerSelectionValue,
  deleteInvoice,
  deleteInvoiceAttachment,
  downloadInvoicePdf,
  emptyInvoiceLine,
  fetchInvoice,
  fetchNextInvoiceNo,
  parseCustomerSelection,
  updateInvoice,
  uploadInvoiceAttachment,
  type InvoiceLine,
} from "../lib/invoices";
import { fetchBillPaymentTerms } from "../lib/accountingDocs";
import { getApiErrorMessage } from "../lib/apiErrors";
import { deskTodayIso, formatExpenseMoney, type ExpenseTaxMode } from "../lib/expenses";
import { computeInvoiceLiveTotals } from "../lib/invoiceTotals";
import { fetchProject } from "../lib/projects";
import { buildTaxRatesById } from "../lib/taxTotals";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";
import "../styles/quickbooks-invoices.css";

function addDaysIso(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

function invoiceDeleteWarning(status?: string): string | undefined {
  if (status === "paid" || status === "partial") return "Deletes linked receive payments and register rows first.";
  return undefined;
}

export default function InvoiceFormPage() {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const isNew = !id || id === "new";
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [customerValue, setCustomerValue] = useState("");
  const [customerEmail, setCustomerEmail] = useState("");
  const [billTo, setBillTo] = useState("");
  const [invoiceNo, setInvoiceNo] = useState("");
  const [invoiceDate, setInvoiceDate] = useState(deskTodayIso());
  const [dueDate, setDueDate] = useState("");
  const [termId, setTermId] = useState("");
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");
  const [amountsAre, setAmountsAre] = useState<ExpenseTaxMode>("exclusive");
  const [discountType, setDiscountType] = useState<"percent" | "amount">("percent");
  const [discountValue, setDiscountValue] = useState("0");
  const [depositAmount, setDepositAmount] = useState("0");
  const [noteToCustomer, setNoteToCustomer] = useState("Thank you for your business.");
  const [statementMemo, setStatementMemo] = useState("");
  const [memo, setMemo] = useState("");
  const [lines, setLines] = useState<InvoiceLine[]>([emptyInvoiceLine()]);
  const [headerCollapsed, setHeaderCollapsed] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [formSettings, setFormSettings] = useState<InvoiceFormSettings>(DEFAULT_INVOICE_FORM_SETTINGS);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const detailQuery = useQuery({
    queryKey: ["invoice", id],
    enabled: !isNew && Boolean(id),
    queryFn: () => fetchInvoice(Number(id)),
  });

  const termsQuery = useQuery({ queryKey: ["bill-payment-terms"], queryFn: fetchBillPaymentTerms });
  const termOptions = (termsQuery.data ?? []).map((t) => ({ value: String(t.id), label: t.name }));
  const projectIdParam = searchParams.get("projectId");
  const projectId = projectIdParam && /^\d+$/.test(projectIdParam) ? Number(projectIdParam) : null;
  const projectReturnPath = projectId ? `/dashboard/accounting-team/projects/${projectId}?tab=transactions` : null;

  const projectPrefillQuery = useQuery({
    queryKey: ["project", projectId],
    enabled: isNew && projectId !== null,
    queryFn: () => fetchProject(projectId as number),
  });

  const taxRatesQuery = useQuery({
    queryKey: ["expense-tax-rates", "active"],
    queryFn: async () =>
      apiData<{ id: number; name: string; rate_percent: string }[]>(
        await api.get("/api/expenses/tax-rates/?is_active=true"),
      ),
  });

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () =>
      apiData<{ id: number; code: string; name: string; conversion_rate_to_egp?: string }[]>(
        await api.get("/api/config/currencies/"),
      ),
  });

  useEffect(() => {
    if (!isNew) return;
    void fetchNextInvoiceNo().then((d) => setInvoiceNo(d.invoice_no));
    if (searchParams.get("projectId")) return;
    const room = searchParams.get("room");
    const unit = searchParams.get("unit");
    if (room || unit) setCustomerValue(customerSelectionValue(room ? Number(room) : null, unit ?? ""));
  }, [isNew, searchParams]);

  useEffect(() => {
    const project = projectPrefillQuery.data;
    if (!isNew || !project) return;
    setCustomerValue(customerSelectionValue(null, project.name));
    if (!currencyId && currenciesQuery.data?.length && project.customer_currency_code) {
      const currency = currenciesQuery.data.find((c) => c.code === project.customer_currency_code);
      if (currency) setCurrencyId(String(currency.id));
    }
  }, [currenciesQuery.data, currencyId, isNew, projectPrefillQuery.data]);

  useEffect(() => {
    const d = detailQuery.data;
    if (!d || isNew) return;
    setCustomerValue(customerSelectionValue(d.customer_room_id, d.customer_unit_label));
    setCustomerEmail(d.customer_email);
    setBillTo(d.bill_to);
    setInvoiceNo(d.invoice_no);
    setInvoiceDate(d.invoice_date);
    setDueDate(d.due_date ?? "");
    setTermId(d.payment_term_id ? String(d.payment_term_id) : "");
    setCurrencyId(String(d.currency_id));
    setExchangeRate(d.exchange_rate ?? "");
    setAmountsAre(d.amounts_are);
    setDiscountType(d.discount_type);
    setDiscountValue(d.discount_value);
    setDepositAmount(d.deposit_amount);
    setNoteToCustomer(d.note_to_customer);
    setStatementMemo(d.statement_memo);
    setMemo(d.memo);
    setLines(d.lines.length ? d.lines : [emptyInvoiceLine()]);
    setFormSettings({ ...DEFAULT_INVOICE_FORM_SETTINGS, ...(d.form_settings as Partial<InvoiceFormSettings>) });
  }, [detailQuery.data, isNew]);

  useEffect(() => {
    if (!termId || !invoiceDate) return;
    const term = termsQuery.data?.find((t) => String(t.id) === termId);
    if (term) setDueDate(addDaysIso(invoiceDate, term.days));
  }, [termId, invoiceDate, termsQuery.data]);

  useEffect(() => {
    if (currencyId || !currenciesQuery.data?.length) return;
    const egp = currenciesQuery.data.find((c) => c.code === "EGP");
    if (egp) setCurrencyId(String(egp.id));
  }, [currencyId, currenciesQuery.data]);

  const taxRatesById = useMemo(() => buildTaxRatesById(taxRatesQuery.data ?? []), [taxRatesQuery.data]);
  const currencyCode =
    currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.code ?? detailQuery.data?.currency_code ?? "EGP";
  const conversionRateToEgp = Number.parseFloat(
    exchangeRate || currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.conversion_rate_to_egp || "1",
  );

  const liveTotals = useMemo(
    () =>
      computeInvoiceLiveTotals(lines, amountsAre, taxRatesById, discountType, discountValue, conversionRateToEgp, currencyCode),
    [lines, amountsAre, taxRatesById, discountType, discountValue, conversionRateToEgp, currencyCode],
  );

  const validate = (): boolean => {
    const { customer_room_id, customer_unit_label } = parseCustomerSelection(customerValue);
    if (!customer_room_id && !customer_unit_label) {
      toast.error("Customer is required.");
      return false;
    }
    if (!invoiceDate) {
      toast.error("Invoice date is required.");
      return false;
    }
    if (!currencyId) {
      toast.error("Currency is required.");
      return false;
    }
    return true;
  };

  const buildPayload = () => {
    const { customer_room_id, customer_unit_label } = parseCustomerSelection(customerValue);
    return {
      customer_room_id,
      customer_unit_label,
      customer_email: customerEmail,
      bill_to: billTo,
      invoice_no: invoiceNo,
      invoice_date: invoiceDate,
      due_date: dueDate || invoiceDate,
      payment_term_id: termId ? Number(termId) : null,
      currency_id: Number(currencyId),
      exchange_rate: exchangeRate || "1",
      amounts_are: amountsAre,
      discount_type: discountType,
      discount_value: discountValue,
      deposit_amount: depositAmount,
      note_to_customer: noteToCustomer,
      statement_memo: statementMemo,
      memo,
      form_settings: formSettings,
      lines,
    };
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      if (isNew) return createInvoice(payload);
      return updateInvoice(Number(id), payload);
    },
    onSuccess: (data) => {
      toast.success("Invoice saved.");
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
      if (projectId) {
        void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
        void queryClient.invalidateQueries({ queryKey: ["project-summary", projectId] });
        void queryClient.invalidateQueries({ queryKey: ["project-transactions", projectId] });
      }
      navigate(projectReturnPath ?? `/dashboard/accounting-team/invoices/${data.id}`);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const deleteMutation = useMutation({
    mutationFn: () => deleteInvoice(Number(id)),
    onSuccess: () => {
      toast.success("Invoice deleted.");
      setDeleteOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
      navigate("/dashboard/accounting-team/invoices");
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  const receivePaymentHref = () => {
    const { customer_room_id, customer_unit_label } = parseCustomerSelection(customerValue);
    const params = new URLSearchParams();
    if (customer_room_id) params.set("room", String(customer_room_id));
    if (customer_unit_label) params.set("unit", customer_unit_label);
    if (detailQuery.data?.id) params.set("invoice", String(detailQuery.data.id));
    navigate(`/dashboard/accounting-team/receive-payments?${params.toString()}`);
  };

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title={isNew ? "New Invoice" : `Invoice ${invoiceNo || id}`} subtitle="Customer invoice entry.">
      <QbBackButton fallbackPath={projectReturnPath ?? "/dashboard/accounting-team/invoices"} />
      <QbPageShell title={isNew ? "New Invoice" : `Invoice ${invoiceNo || id}`} className="qb-page-compact qb-invoice-form">
        <div className="qb-invoice-layout">
          <QbCard className="qb-invoice-main-card space-y-6 p-4 sm:p-6">
            <div className="qb-invoice-hero">
              <h2 className="qb-invoice-hero-title">Invoice</h2>
              <div className="qb-invoice-balance xl:hidden">
                <p className="qb-invoice-balance-label">Balance due</p>
                <p className="qb-invoice-balance-value">{formatExpenseMoney(liveTotals.balanceDue, currencyCode)}</p>
              </div>
            </div>

            {!headerCollapsed ? (
              <div className="qb-invoice-fields">
                <QbInvoiceCustomerSelect value={customerValue} onChange={setCustomerValue} />
                <div className="min-w-0">
                  <label className="mb-1 block text-xs font-medium text-slate-600">Email</label>
                  <input
                    value={customerEmail}
                    onChange={(e) => setCustomerEmail(e.target.value)}
                    className="qb-input w-full min-w-0 rounded border px-3 py-2 text-sm"
                    placeholder="Enter customer email"
                  />
                </div>
                {formSettings.show_ship_to ? (
                  <div className="md:col-span-2 min-w-0">
                    <label className="mb-1 block text-xs font-medium text-slate-600">Bill to</label>
                    <textarea value={billTo} onChange={(e) => setBillTo(e.target.value)} rows={3} className="w-full min-w-0 rounded border px-3 py-2 text-sm" dir="auto" />
                  </div>
                ) : null}
                <div className="min-w-0">
                  <label className="mb-1 block text-xs font-medium text-slate-600">Invoice no.</label>
                  <input value={invoiceNo} onChange={(e) => setInvoiceNo(e.target.value)} className="qb-input w-full min-w-0 rounded border px-3 py-2 text-sm" />
                </div>
                <QbSearchableSelect label="Terms" value={termId} options={termOptions} onChange={setTermId} />
                <QbDatePicker label="Invoice date" value={invoiceDate} onChange={setInvoiceDate} />
                <QbDatePicker label="Due date" value={dueDate} onChange={setDueDate} />
                <div className="md:col-span-2 min-w-0">
                  <QbCurrencyRateBar
                    className="qb-currency-rate-bar"
                    currencyId={currencyId}
                    onCurrencyChange={(nextId) => {
                      setCurrencyId(nextId);
                      setExchangeRate("");
                    }}
                    exchangeRate={exchangeRate}
                    onExchangeRateChange={setExchangeRate}
                  />
                </div>
              </div>
            ) : null}

            <button type="button" className="qb-invoice-collapse-toggle" onClick={() => setHeaderCollapsed((v) => !v)}>
              {headerCollapsed ? (
                <>
                  <ChevronDown className="h-4 w-4" />
                  Show invoice details
                </>
              ) : (
                <>
                  <ChevronUp className="h-4 w-4" />
                  Hide invoice details
                </>
              )}
            </button>

            <div className="qb-invoice-line-scroll">
              <InvoiceLineGrid
                lines={lines}
                currencyCode={currencyCode}
                amountsAre={amountsAre}
                onAmountsAreChange={setAmountsAre}
                showServiceDate={formSettings.show_service_date}
                showProductService={formSettings.show_product_service}
                onUpdateLine={(i, patch) => setLines((prev) => prev.map((ln, idx) => (idx === i ? { ...ln, ...patch } : ln)))}
                onAddLine={() => setLines((prev) => [...prev, emptyInvoiceLine()])}
                onCopyLine={(i) => setLines((prev) => [...prev.slice(0, i + 1), { ...prev[i] }, ...prev.slice(i + 1)])}
                onRemoveLine={(i) => setLines((prev) => (prev.length <= 1 ? prev : prev.filter((_, idx) => idx !== i)))}
              />
            </div>

            <div className="qb-invoice-notes">
              <div className="min-w-0">
                <label className="mb-1 block text-xs font-medium text-slate-600">Note to customer</label>
                <textarea value={noteToCustomer} onChange={(e) => setNoteToCustomer(e.target.value)} rows={3} className="w-full min-w-0 rounded border px-3 py-2 text-sm" dir="auto" />
              </div>
              <div className="min-w-0">
                <label className="mb-1 block text-xs font-medium text-slate-600">Memo on statement (hidden)</label>
                <textarea value={statementMemo} onChange={(e) => setStatementMemo(e.target.value)} rows={3} className="w-full min-w-0 rounded border px-3 py-2 text-sm" dir="auto" />
              </div>
            </div>

            {!isNew ? (
              <QbAttachmentZone
                attachments={detailQuery.data?.attachments ?? []}
                onUpload={async (file) => {
                  await uploadInvoiceAttachment(Number(id), file);
                  void detailQuery.refetch();
                }}
                onDelete={async (attachmentId) => {
                  await deleteInvoiceAttachment(Number(id), attachmentId);
                  void detailQuery.refetch();
                }}
              />
            ) : null}

            <div className="flex flex-col gap-6 lg:flex-row lg:justify-end">
              <InvoiceTotalsPanel
                subtotal={liveTotals.subtotal}
                taxTotal={liveTotals.taxTotal}
                discountType={discountType}
                discountValue={discountValue}
                discountAmount={liveTotals.discountAmount}
                total={liveTotals.total}
                depositAmount={depositAmount}
                currencyCode={currencyCode}
                onDiscountTypeChange={setDiscountType}
                onDiscountValueChange={setDiscountValue}
                onDepositChange={setDepositAmount}
                onEditTotals={() => setSettingsOpen(true)}
              />
            </div>

            <QbDocumentTaxSummary
              subtotal={liveTotals.subtotal}
              taxTotal={liveTotals.taxTotal}
              total={liveTotals.total}
              totalEgp={liveTotals.totalEgp}
              currencyCode={currencyCode}
            />

            <InvoiceDocumentFooter
              onCancel={() => navigate(projectReturnPath ?? "/dashboard/accounting-team/invoices")}
              onPrint={() => {
                if (!isNew && id) void downloadInvoicePdf(Number(id), invoiceNo);
                else window.print();
              }}
              onSave={() => validate() && saveMutation.mutate()}
              onSaveAndNew={() => validate() && saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/invoices/new") })}
              onSaveAndClose={() =>
                validate() &&
                saveMutation.mutate(undefined, {
                  onSuccess: () => navigate(projectReturnPath ?? "/dashboard/accounting-team/invoices"),
                })
              }
              onReceivePayment={!isNew && detailQuery.data?.status !== "paid" ? receivePaymentHref : undefined}
              onDelete={!isNew ? () => setDeleteOpen(true) : undefined}
              saving={saveMutation.isPending}
            />
          </QbCard>

          <QbCard className="qb-invoice-totals-card hidden h-fit min-w-0 p-4 xl:block">
            <QbDocumentTaxSummary
              subtotal={liveTotals.subtotal}
              taxTotal={liveTotals.taxTotal}
              total={liveTotals.total}
              totalEgp={liveTotals.totalEgp}
              currencyCode={currencyCode}
              variant="sidebar"
              balanceLabel="Balance due"
            />
          </QbCard>
        </div>
      </QbPageShell>

      <InvoiceSettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        settings={formSettings}
        onChange={(patch) => setFormSettings((prev) => ({ ...prev, ...patch }))}
        invoiceNo={invoiceNo}
      />

      <ConfirmDialog
        open={deleteOpen}
        title={`Delete invoice ${invoiceNo || id}?`}
        description={invoiceDeleteWarning(detailQuery.data?.status)}
        loading={deleteMutation.isPending}
        onClose={() => setDeleteOpen(false)}
        onConfirm={() => deleteMutation.mutate()}
      />
    </DashboardLayout>
  );
}
