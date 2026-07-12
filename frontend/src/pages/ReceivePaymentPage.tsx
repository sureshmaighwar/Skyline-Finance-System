import { useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Filter, History } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { FindInvoicePopover } from "../components/accounting/qb/FindInvoicePopover";
import { OutstandingTransactionsTable, readReceivePaymentColumns } from "../components/accounting/qb/OutstandingTransactionsTable";
import { QbAccountSelect } from "../components/accounting/qb/QbAccountSelect";
import { QbInvoiceCustomerSelect } from "../components/accounting/qb/QbInvoiceCustomerSelect";
import {
  ReceivePaymentColumnPicker,
  ReceivePaymentColumnPickerButton,
} from "../components/accounting/qb/ReceivePaymentColumnPicker";
import { ReceivePaymentFilterDrawer, type ReceivePaymentFilters } from "../components/accounting/qb/ReceivePaymentFilterDrawer";
import { ReceivePaymentFooter } from "../components/accounting/qb/ReceivePaymentFooter";
import { ReceivePaymentHeader } from "../components/accounting/qb/ReceivePaymentHeader";
import { ReceivePaymentTotalsPanel } from "../components/accounting/qb/ReceivePaymentTotalsPanel";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbAttachmentZone, QbCard, QbDatePicker, QbPageShell, QbSearchableSelect } from "../components/expenses/qb/QbShell";
import { QbCurrencyRateBar } from "../components/accounting/qb/QbCurrencyRateBar";
import { Pagination } from "../components/ui";
import {
  createReceivePayment,
  customerSelectionValue,
  fetchCustomerBalance,
  fetchOpenInvoices,
  findInvoiceByNo,
  parseCustomerSelection,
  uploadReceivePaymentAttachment,
  type ReceivePaymentColumnId,
} from "../lib/invoices";
import { deskTodayIso, last12MonthsRange } from "../lib/expenses";
import { downloadReceivePaymentPdf } from "../lib/documentPdf";
import { computeReceivePaymentTotals } from "../lib/receivePaymentTotals";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";
import "../styles/quickbooks-invoices.css";

const defaultRange = last12MonthsRange();

function emptyFilters(): ReceivePaymentFilters {
  return {
    dateFrom: defaultRange.from,
    dateTo: defaultRange.to,
    dueBefore: "",
    invoiceNo: "",
    overdueOnly: false,
  };
}

function resetReceivePaymentForm(
  setters: {
    setCustomerValue: (v: string) => void;
    setCustomerEmail: (v: string) => void;
    setCustomerCc: (v: string) => void;
    setCustomerBcc: (v: string) => void;
    setSendLater: (v: boolean) => void;
    setPaymentDate: (v: string) => void;
    setPaymentMethodId: (v: string) => void;
    setReferenceNo: (v: string) => void;
    setDepositAccountId: (v: string) => void;
    setMemo: (v: string) => void;
    setInvoiceSearch: (v: string) => void;
    setSelected: (v: Set<number>) => void;
    setPayments: (v: Record<number, string>) => void;
    setPendingFiles: (v: { tempId: number; file: File }[]) => void;
    setSavedAttachments: (v: { id: number; original_name: string; size_bytes: number; url?: string }[]) => void;
    setSavedPaymentId: (v: number | null) => void;
    setDrawerFilters: (v: ReceivePaymentFilters) => void;
    setPage: (v: number) => void;
  },
) {
  setters.setCustomerValue("");
  setters.setCustomerEmail("");
  setters.setCustomerCc("");
  setters.setCustomerBcc("");
  setters.setSendLater(false);
  setters.setPaymentDate(deskTodayIso());
  setters.setPaymentMethodId("");
  setters.setReferenceNo("");
  setters.setDepositAccountId("");
  setters.setMemo("");
  setters.setInvoiceSearch("");
  setters.setSelected(new Set());
  setters.setPayments({});
  setters.setPendingFiles([]);
  setters.setSavedAttachments([]);
  setters.setSavedPaymentId(null);
  setters.setDrawerFilters(emptyFilters());
  setters.setPage(1);
}

export default function ReceivePaymentPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const projectIdParam = searchParams.get("projectId");
  const projectId = projectIdParam && /^\d+$/.test(projectIdParam) ? Number(projectIdParam) : null;
  const projectReturnPath = projectId ? `/dashboard/accounting-team/projects/${projectId}?tab=transactions` : null;

  const [customerValue, setCustomerValue] = useState("");
  const [customerEmail, setCustomerEmail] = useState("");
  const [customerCc, setCustomerCc] = useState("");
  const [customerBcc, setCustomerBcc] = useState("");
  const [sendLater, setSendLater] = useState(false);
  const [paymentDate, setPaymentDate] = useState(deskTodayIso());
  const [paymentMethodId, setPaymentMethodId] = useState("");
  const [referenceNo, setReferenceNo] = useState("");
  const [depositAccountId, setDepositAccountId] = useState("");
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");
  const [memo, setMemo] = useState("");
  const [invoiceSearch, setInvoiceSearch] = useState("");
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("due_date");
  const [commsOpen, setCommsOpen] = useState(false);
  const [filterOpen, setFilterOpen] = useState(false);
  const [drawerFilters, setDrawerFilters] = useState<ReceivePaymentFilters>(emptyFilters);
  const [appliedFilters, setAppliedFilters] = useState<ReceivePaymentFilters>(emptyFilters);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [payments, setPayments] = useState<Record<number, string>>({});
  const [pendingInvoiceId, setPendingInvoiceId] = useState<number | null>(null);
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [visibleColumns, setVisibleColumns] = useState<ReceivePaymentColumnId[]>(readReceivePaymentColumns);
  const [pendingFiles, setPendingFiles] = useState<{ tempId: number; file: File }[]>([]);
  const [savedPaymentId, setSavedPaymentId] = useState<number | null>(null);
  const [savedAttachments, setSavedAttachments] = useState<
    { id: number; original_name: string; size_bytes: number; url?: string }[]
  >([]);
  const [uploadingAttachment, setUploadingAttachment] = useState(false);
  const nextPendingId = useRef(-1);

  const debouncedInvoiceSearch = useDebouncedValue(invoiceSearch, 350);
  const debouncedDrawerInvoiceNo = useDebouncedValue(appliedFilters.invoiceNo, 350);
  const { customer_room_id, customer_unit_label } = parseCustomerSelection(customerValue);
  const hasCustomer = Boolean(customer_room_id || customer_unit_label);

  useEffect(() => {
    const room = searchParams.get("room");
    const unit = searchParams.get("unit");
    const invoice = searchParams.get("invoice");
    if (unit) setCustomerValue(`unit:${unit}`);
    else if (room) setCustomerValue(room);
    if (invoice) {
      const invoiceId = Number(invoice);
      if (Number.isFinite(invoiceId)) setPendingInvoiceId(invoiceId);
    }
  }, [searchParams]);

  useEffect(() => {
    sessionStorage.setItem("skyline_receive_payment_columns", JSON.stringify(visibleColumns));
  }, [visibleColumns]);

  useEffect(() => {
    setSelected(new Set());
    setPayments({});
    setPage(1);
  }, [customerValue]);

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () =>
      apiData<{ id: number; code: string; conversion_rate_to_egp?: string }[]>(await api.get("/api/config/currencies/")),
    staleTime: 30_000,
  });

  const methodsQuery = useQuery({
    queryKey: ["expense-payment-methods", "active"],
    queryFn: async () =>
      apiData<{ id: number; name: string }[]>(await api.get("/api/expenses/payment-methods/?is_active=true")),
    staleTime: 30_000,
  });

  useEffect(() => {
    if (currencyId || !currenciesQuery.data?.length) return;
    const egp = currenciesQuery.data.find((c) => c.code === "EGP");
    if (egp) setCurrencyId(String(egp.id));
  }, [currencyId, currenciesQuery.data]);

  const currencyCode = currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.code ?? "EGP";

  const balanceQuery = useQuery({
    queryKey: ["customer-balance", customer_room_id, customer_unit_label],
    enabled: hasCustomer,
    queryFn: () => fetchCustomerBalance(customer_room_id, customer_unit_label),
    staleTime: 10_000,
  });

  const openQuery = useQuery({
    queryKey: [
      "receive-payment-open",
      customer_room_id,
      customer_unit_label,
      debouncedInvoiceSearch,
      debouncedDrawerInvoiceNo,
      appliedFilters.dateFrom,
      appliedFilters.dateTo,
      appliedFilters.dueBefore,
      appliedFilters.overdueOnly,
      page,
      ordering,
      currencyId,
    ],
    enabled: hasCustomer,
    queryFn: () =>
      fetchOpenInvoices({
        customer_room_id: customer_room_id ?? undefined,
        customer_unit_label: customer_unit_label || undefined,
        search: debouncedInvoiceSearch,
        invoice_no: debouncedDrawerInvoiceNo || undefined,
        date_from: appliedFilters.dateFrom || undefined,
        date_to: appliedFilters.dateTo || undefined,
        due_before: appliedFilters.dueBefore || undefined,
        currency_id: currencyId || undefined,
        overdue_only: appliedFilters.overdueOnly ? "true" : undefined,
        page,
        limit: 20,
        ordering,
      }),
    placeholderData: keepPreviousData,
  });

  const rows = openQuery.data?.results ?? [];

  const totals = useMemo(
    () => computeReceivePaymentTotals(payments, selected),
    [payments, selected],
  );

  useEffect(() => {
    if (pendingInvoiceId == null || !openQuery.data) return;
    const row = rows.find((r) => r.id === pendingInvoiceId);
    if (row) {
      setSelected((prev) => new Set(prev).add(row.id));
      setPayments((p) => ({ ...p, [row.id]: p[row.id] ?? row.open_balance }));
      if (row.currency_id != null) setCurrencyId(String(row.currency_id));
      window.setTimeout(() => {
        document.getElementById(`open-invoice-${row.id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 0);
    }
    setPendingInvoiceId(null);
  }, [pendingInvoiceId, openQuery.data, rows]);

  const uploadPendingFiles = async (paymentId: number) => {
    if (!pendingFiles.length) return;
    setUploadingAttachment(true);
    try {
      for (const { file } of pendingFiles) {
        await uploadReceivePaymentAttachment(paymentId, file);
      }
      setPendingFiles([]);
      toast.success("Attachments uploaded.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Attachment upload failed.");
    } finally {
      setUploadingAttachment(false);
    }
  };

  const saveMutation = useMutation({
    mutationFn: () =>
      createReceivePayment({
        customer_room_id,
        customer_unit_label,
        customer_email: customerEmail,
        send_later: sendLater,
        payment_date: paymentDate,
        payment_method_id: paymentMethodId ? Number(paymentMethodId) : null,
        reference_no: referenceNo,
        deposit_account_id: Number(depositAccountId),
        amount_received: totals.amountApplied.toFixed(2),
        currency_id: Number(currencyId),
        exchange_rate: exchangeRate || "1",
        memo,
        lines: [...selected].map((invoiceId) => ({
          invoice_id: invoiceId,
          payment_amount: payments[invoiceId] ?? rows.find((r) => r.id === invoiceId)?.open_balance ?? "0",
        })),
      }),
    onSuccess: async (data) => {
      setSavedPaymentId(data.id);
      await uploadPendingFiles(data.id);
      toast.success("Payment received.");
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
      void queryClient.invalidateQueries({ queryKey: ["receive-payment-open"] });
      void queryClient.invalidateQueries({ queryKey: ["customer-balance"] });
      if (projectId) {
        void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
        void queryClient.invalidateQueries({ queryKey: ["project-summary", projectId] });
        void queryClient.invalidateQueries({ queryKey: ["project-transactions", projectId] });
      }
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Payment failed."),
  });

  const handleSaveAndNew = () => {
    if (!validate()) return;
    saveMutation.mutate(undefined, {
      onSuccess: () => {
        resetReceivePaymentForm({
          setCustomerValue,
          setCustomerEmail,
          setCustomerCc,
          setCustomerBcc,
          setSendLater,
          setPaymentDate,
          setPaymentMethodId,
          setReferenceNo,
          setDepositAccountId,
          setMemo,
          setInvoiceSearch,
          setSelected,
          setPayments,
          setPendingFiles,
          setSavedAttachments,
          setSavedPaymentId,
          setDrawerFilters,
          setPage,
        });
      },
    });
  };

  const validate = (): boolean => {
    if (!hasCustomer) {
      toast.error("Customer is required.");
      return false;
    }
    if (!depositAccountId) {
      toast.error("Deposit To account is required.");
      return false;
    }
    if (!currencyId) {
      toast.error("Currency is required.");
      return false;
    }
    if (totals.amountApplied <= 0) {
      toast.error("Select at least one invoice to apply payment.");
      return false;
    }
    return true;
  };

  const toggleRow = (id: number) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else {
        next.add(id);
        const row = rows.find((r) => r.id === id);
        if (row) setPayments((p) => ({ ...p, [id]: p[id] ?? row.open_balance }));
      }
      return next;
    });
  };

  const toggleAll = (checked: boolean) => {
    if (!checked) {
      setSelected(new Set());
      return;
    }
    const next = new Set(rows.map((r) => r.id));
    setSelected(next);
    setPayments((prev) => {
      const copy = { ...prev };
      for (const row of rows) copy[row.id] = copy[row.id] ?? row.open_balance;
      return copy;
    });
  };

  const handleFindInvoice = async (invoiceNo: string) => {
    try {
      const hit = await findInvoiceByNo({
        invoice_no: invoiceNo,
        customer_room_id: customer_room_id ?? undefined,
        customer_unit_label: customer_unit_label || undefined,
      });
      const nextCustomer = customerSelectionValue(hit.customer_room_id, hit.customer_unit_label);
      if (nextCustomer && nextCustomer !== customerValue) setCustomerValue(nextCustomer);
      if (hit.currency_id != null) setCurrencyId(String(hit.currency_id));
      setPendingInvoiceId(hit.id);
    } catch {
      toast.error("Invoice not found.");
    }
  };

  const showNoOpenInvoices = hasCustomer && !openQuery.isLoading && rows.length === 0;

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Receive Payment" subtitle="Apply customer payments to open invoices.">
      <QbBackButton fallbackPath={projectReturnPath ?? "/dashboard/accounting-team/invoices"} />
      <QbPageShell
        title="Receive Payment"
        className="qb-page-compact qb-receive-payment"
        actions={
          <button
            type="button"
            className="rounded border border-slate-200 px-3 py-2 text-sm hover:bg-slate-50"
            onClick={() => navigate("/dashboard/accounting-team/receive-payments/history")}
          >
            Payment history
          </button>
        }
      >
        <QbCard className="space-y-6 p-4 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-center gap-2">
              <History className="h-5 w-5 text-slate-500" />
              <h2 className="text-lg font-semibold">Receive Payment</h2>
            </div>
            <ReceivePaymentHeader
              amountReceived={totals.amountReceived}
              customerBalance={Number.parseFloat(balanceQuery.data?.customer_balance ?? "0")}
              currencyCode={currencyCode}
            />
          </div>

          <div className="qb-receive-payment-grid space-y-4">
            <div className="grid gap-4 md:grid-cols-2">
              <QbInvoiceCustomerSelect value={customerValue} onChange={setCustomerValue} placeholder="Choose a customer" />
              <FindInvoicePopover onFind={handleFindInvoice} />
            </div>

            <div className="qb-receive-comms space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">Email</label>
                <input value={customerEmail} onChange={(e) => setCustomerEmail(e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" placeholder="Email (Separate emails with a comma)" />
              </div>
              <button
                type="button"
                className="qb-receive-comms-toggle text-sm font-medium text-emerald-700 md:hidden"
                onClick={() => setCommsOpen((v) => !v)}
              >
                {commsOpen ? "Hide email options" : "Email options (Cc / Bcc / Send later)"}
              </button>
              <div className={`qb-receive-comms-extra grid gap-4 md:grid-cols-3 ${commsOpen ? "grid" : "hidden md:grid"}`}>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-600">Cc</label>
                  <input value={customerCc} onChange={(e) => setCustomerCc(e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" placeholder="Cc (stub)" />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-600">Bcc</label>
                  <input value={customerBcc} onChange={(e) => setCustomerBcc(e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" placeholder="Bcc (stub)" />
                </div>
                <div className="flex items-end">
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={sendLater} onChange={(e) => setSendLater(e.target.checked)} />
                    Send later
                  </label>
                </div>
              </div>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <QbDatePicker label="Payment date" value={paymentDate} onChange={setPaymentDate} />
            <div>
              <QbSearchableSelect
                label="Payment method"
                value={paymentMethodId}
                options={(methodsQuery.data ?? []).map((m) => ({ value: String(m.id), label: m.name }))}
                onChange={setPaymentMethodId}
                placeholder="Choose payment method"
                onAddNew={() => navigate("/dashboard/accounting-team/dropdown-setup")}
              />
              <Link to="/dashboard/accounting-team/dropdown-setup" className="qb-link mt-1 inline-block text-xs">
                + Add new payment method
              </Link>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Reference no.</label>
              <input value={referenceNo} onChange={(e) => setReferenceNo(e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" />
            </div>
            <QbAccountSelect label="Deposit To" value={depositAccountId} onChange={setDepositAccountId} pickerContext="expense_payment" />
            <div className="md:col-span-2 lg:col-span-4">
              <QbCurrencyRateBar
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

          {showNoOpenInvoices ? (
            <div className="rounded border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
              This customer does not have any open invoices. You can{" "}
              <button type="button" className="qb-link" onClick={() => navigate("/dashboard/accounting-team/invoices/new")}>
                create an invoice
              </button>
              .
            </div>
          ) : null}

          <div>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold text-slate-800">Outstanding Transactions</h3>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  value={invoiceSearch}
                  onChange={(e) => { setInvoiceSearch(e.target.value); setPage(1); }}
                  placeholder="Find Invoice No."
                  className="qb-input rounded border px-3 py-1.5 text-sm"
                />
                <button type="button" className="rounded border px-3 py-1.5 text-sm" onClick={() => setFilterOpen(true)}>
                  <Filter className="mr-1 inline h-4 w-4" />
                  Filter
                </button>
                <ReceivePaymentColumnPickerButton onClick={() => setColumnsOpen(true)} />
              </div>
            </div>

            {!hasCustomer ? (
              <p className="py-8 text-center text-sm text-slate-500">Choose a customer to load outstanding invoices.</p>
            ) : (
              <>
                <OutstandingTransactionsTable
                  rows={rows}
                  selected={selected}
                  payments={payments}
                  currencyCode={currencyCode}
                  visibleColumns={visibleColumns}
                  ordering={ordering}
                  onToggleRow={toggleRow}
                  onToggleAll={toggleAll}
                  onPaymentChange={(id, value) => setPayments((p) => ({ ...p, [id]: value }))}
                  onSort={(key) => setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : key))}
                  isLoading={openQuery.isLoading && !openQuery.data}
                />
                <div className="mt-3 flex justify-end">
                  <Pagination page={page} totalPages={openQuery.data?.total_pages ?? 1} onPageChange={setPage} />
                </div>
              </>
            )}
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="space-y-4">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">Memo</label>
                <textarea value={memo} onChange={(e) => setMemo(e.target.value)} rows={4} className="w-full rounded border px-3 py-2 text-sm" placeholder="Note" dir="auto" />
              </div>
              <QbAttachmentZone
                attachments={[
                  ...savedAttachments,
                  ...pendingFiles.map(({ tempId, file }) => ({
                    id: tempId,
                    original_name: file.name,
                    size_bytes: file.size,
                  })),
                ]}
                uploading={uploadingAttachment}
                onUpload={async (file) => {
                  if (savedPaymentId) {
                    setUploadingAttachment(true);
                    try {
                      await uploadReceivePaymentAttachment(savedPaymentId, file);
                      toast.success("Attachment uploaded.");
                    } catch (err) {
                      toast.error(err instanceof Error ? err.message : "Upload failed.");
                    } finally {
                      setUploadingAttachment(false);
                    }
                    return;
                  }
                  const tempId = nextPendingId.current;
                  nextPendingId.current -= 1;
                  setPendingFiles((prev) => [...prev, { tempId, file }]);
                }}
                onDelete={(id) => {
                  if (id < 0) {
                    setPendingFiles((prev) => prev.filter((item) => item.tempId !== id));
                    return;
                  }
                  setSavedAttachments((prev) => prev.filter((att) => att.id !== id));
                }}
              />
              {pendingFiles.length > 0 && !savedPaymentId ? (
                <p className="text-xs text-slate-500">Attachments will upload when you save this payment.</p>
              ) : null}
            </div>
            <ReceivePaymentTotalsPanel
              amountApplied={totals.amountApplied}
              amountCredit={totals.amountCredit}
              currencyCode={currencyCode}
              onClearPayment={() => {
                setPayments({});
                setSelected(new Set());
              }}
            />
          </div>

          <ReceivePaymentFooter
            onCancel={() => navigate(projectReturnPath ?? "/dashboard/accounting-team/invoices")}
            onClear={() => {
              resetReceivePaymentForm({
                setCustomerValue,
                setCustomerEmail,
                setCustomerCc,
                setCustomerBcc,
                setSendLater,
                setPaymentDate,
                setPaymentMethodId,
                setReferenceNo,
                setDepositAccountId,
                setMemo,
                setInvoiceSearch,
                setSelected,
                setPayments,
                setPendingFiles,
                setSavedAttachments,
                setSavedPaymentId,
                setDrawerFilters,
                setPage,
              });
            }}
            onPrint={() => {
              if (!savedPaymentId) {
                toast.error("Save the payment before printing.");
                return;
              }
              void downloadReceivePaymentPdf(savedPaymentId, referenceNo || savedPaymentId).catch(() => {
                toast.error("Could not generate receive payment PDF.");
              });
            }}
            onSave={() => validate() && saveMutation.mutate()}
            onSaveAndClose={() =>
              validate() &&
              saveMutation.mutate(undefined, {
                onSuccess: () => navigate(projectReturnPath ?? "/dashboard/accounting-team/invoices"),
              })
            }
            onSaveAndNew={handleSaveAndNew}
            saving={saveMutation.isPending}
          />
        </QbCard>
      </QbPageShell>

      <ReceivePaymentFilterDrawer
        open={filterOpen}
        onClose={() => setFilterOpen(false)}
        filters={drawerFilters}
        onChange={(patch) => setDrawerFilters((prev) => ({ ...prev, ...patch }))}
        onApply={() => {
          setAppliedFilters(drawerFilters);
          setPage(1);
          setFilterOpen(false);
        }}
        onClear={() => {
          const cleared = emptyFilters();
          setDrawerFilters(cleared);
          setAppliedFilters(cleared);
          setPage(1);
        }}
      />

      <ReceivePaymentColumnPicker
        open={columnsOpen}
        onClose={() => setColumnsOpen(false)}
        visibleColumns={visibleColumns}
        onChange={setVisibleColumns}
      />
    </DashboardLayout>
  );
}
