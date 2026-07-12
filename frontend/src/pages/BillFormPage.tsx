import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ChevronDown, ChevronUp } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { getApiErrorMessage } from "../lib/apiErrors";
import { downloadBillPdf } from "../lib/documentPdf";
import { BillCategoryLineGrid } from "../components/accounting/qb/BillCategoryLineGrid";
import { BillItemLineGrid } from "../components/accounting/qb/BillItemLineGrid";
import { QbCurrencyRateBar } from "../components/accounting/qb/QbCurrencyRateBar";
import { QbDocumentFooter } from "../components/accounting/qb/QbDocumentFooter";
import { QbDocumentTaxSummary } from "../components/accounting/qb/QbDocumentTaxSummary";
import { QbSupplierSelect } from "../components/accounting/qb/QbSupplierSelect";
import { QbTaxModeSelect } from "../components/accounting/qb/QbTaxModeSelect";
import { SupplierFormDrawer } from "../components/accounting/SupplierFormDrawer";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbAttachmentZone, QbCard, QbDatePicker, QbPageShell, QbSearchableSelect } from "../components/expenses/qb/QbShell";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import {
  createBill,
  deleteBill,
  emptyBillCategoryLine,
  emptyBillItemLine,
  fetchBill,
  fetchBillPaymentTerms,
  fetchSupplier,
  updateBill,
  type BillCategoryLine,
  type BillItemLine,
} from "../lib/accountingDocs";
import { deskTodayIso, type ExpenseTaxMode } from "../lib/expenses";
import { buildTaxRatesById, computeBillLiveTotals } from "../lib/taxTotals";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";
import "../styles/quickbooks-bills.css";

function addDaysIso(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

export default function BillFormPage() {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const isNew = !id || id === "new";
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [supplierId, setSupplierId] = useState("");
  const [mailingAddress, setMailingAddress] = useState("");
  const [showFullAddress, setShowFullAddress] = useState(false);
  const [billNo, setBillNo] = useState("");
  const [billDate, setBillDate] = useState(deskTodayIso());
  const [dueDate, setDueDate] = useState("");
  const [termId, setTermId] = useState("");
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");
  const [amountsAre, setAmountsAre] = useState<ExpenseTaxMode>("exclusive");
  const [memo, setMemo] = useState("");
  const [categoryLines, setCategoryLines] = useState<BillCategoryLine[]>([emptyBillCategoryLine()]);
  const [itemLines, setItemLines] = useState<BillItemLine[]>([emptyBillItemLine()]);
  const [supplierDrawerOpen, setSupplierDrawerOpen] = useState(false);
  const [headerCollapsed, setHeaderCollapsed] = useState(false);
  const [categoryDetailsCollapsed, setCategoryDetailsCollapsed] = useState(false);
  const [itemDetailsCollapsed, setItemDetailsCollapsed] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const detailQuery = useQuery({
    queryKey: ["bill", id],
    enabled: !isNew && Boolean(id),
    queryFn: () => fetchBill(Number(id)),
  });

  const termsQuery = useQuery({ queryKey: ["bill-payment-terms"], queryFn: fetchBillPaymentTerms });
  const termOptions = (termsQuery.data ?? []).map((t) => ({ value: String(t.id), label: t.name }));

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

  const taxRatesById = useMemo(() => buildTaxRatesById(taxRatesQuery.data ?? []), [taxRatesQuery.data]);

  const currencyCode =
    currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.code ?? detailQuery.data?.currency_code ?? "EGP";

  const conversionRateToEgp = Number.parseFloat(
    exchangeRate ||
      currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.conversion_rate_to_egp ||
      "1",
  );

  const liveTotals = useMemo(
    () =>
      computeBillLiveTotals(
        categoryLines,
        itemLines,
        amountsAre,
        taxRatesById,
        conversionRateToEgp,
        currencyCode,
      ),
    [categoryLines, itemLines, amountsAre, taxRatesById, conversionRateToEgp, currencyCode],
  );

  useEffect(() => {
    const d = detailQuery.data;
    if (!d || isNew) return;
    setSupplierId(String(d.supplier_id));
    setMailingAddress(d.mailing_address);
    setShowFullAddress(d.mailing_address.includes("\n"));
    setBillNo(d.bill_no);
    setBillDate(d.bill_date);
    setDueDate(d.due_date);
    setTermId(d.payment_term_id ? String(d.payment_term_id) : "");
    setCurrencyId(String(d.currency_id));
    setExchangeRate(d.exchange_rate ?? "");
    setAmountsAre(d.amounts_are);
    setMemo(d.memo);
    setCategoryLines(d.category_lines.length ? d.category_lines : [emptyBillCategoryLine()]);
    setItemLines(d.item_lines.length ? d.item_lines : [emptyBillItemLine()]);
  }, [detailQuery.data, isNew]);

  useEffect(() => {
    if (!isNew) return;
    const prefillSupplier = searchParams.get("supplier") || searchParams.get("supplier_id");
    if (prefillSupplier && !supplierId) setSupplierId(prefillSupplier);
  }, [isNew, searchParams, supplierId]);

  useEffect(() => {
    if (!isNew || !searchParams.get("currency")) return;
    setCurrencyId(searchParams.get("currency") ?? "");
  }, [isNew, searchParams]);

  useEffect(() => {
    if (!supplierId) return;
    void fetchSupplier(Number(supplierId)).then((s) => {
      if (!mailingAddress && s.mailing_address) setMailingAddress(s.mailing_address);
      if (!termId && s.payment_term_id) setTermId(String(s.payment_term_id));
      if (!currencyId && s.currency_id) setCurrencyId(String(s.currency_id));
    });
  }, [supplierId, mailingAddress, termId, currencyId]);

  useEffect(() => {
    if (!termId || !billDate) return;
    const term = termsQuery.data?.find((t) => String(t.id) === termId);
    if (term) setDueDate(addDaysIso(billDate, term.days));
  }, [termId, billDate, termsQuery.data]);

  const parseLineAmount = (line: BillCategoryLine | BillItemLine): number => {
    if ("qty" in line && "rate" in line) {
      const qty = Number.parseFloat(String(line.qty || "1"));
      const rate = Number.parseFloat(String(line.rate || "0"));
      const direct = Number.parseFloat(String(line.amount || "0").replace(/,/g, ""));
      if (Number.isFinite(direct) && direct > 0) return direct;
      return qty * rate;
    }
    return Number.parseFloat(String(line.amount || "0").replace(/,/g, ""));
  };

  const activeCategoryLines = () =>
    categoryLines.filter((line) => Number.isFinite(parseLineAmount(line)) && parseLineAmount(line) > 0);

  const activeItemLines = () =>
    itemLines.filter((line) => Number.isFinite(parseLineAmount(line)) && parseLineAmount(line) > 0);

  const activeCategoryLineCount = activeCategoryLines().length;
  const activeItemLineCount = activeItemLines().length;
  const taxDisabled = amountsAre === "out_of_scope";

  const validate = (): boolean => {
    if (!supplierId) {
      toast.error("Supplier is required.");
      return false;
    }
    if (!billDate) {
      toast.error("Bill date is required.");
      return false;
    }
    if (!currencyId) {
      toast.error("Currency is required.");
      return false;
    }
    const categories = activeCategoryLines();
    const items = activeItemLines();
    if (categories.length === 0 && items.length === 0) {
      toast.error("Add at least one line with amount greater than zero.");
      return false;
    }
    for (const [index, line] of categories.entries()) {
      if (!line.chart_account_id && !line.category_id) {
        toast.error(`Category line ${index + 1} requires an account.`);
        return false;
      }
    }
    return true;
  };

  const buildPayload = () => ({
    supplier_id: Number(supplierId),
    mailing_address: mailingAddress,
    bill_no: billNo,
    bill_date: billDate,
    due_date: dueDate || billDate,
    payment_term_id: termId ? Number(termId) : null,
    currency_id: Number(currencyId),
    exchange_rate: exchangeRate || "1",
    amounts_are: amountsAre,
    memo,
    category_lines: activeCategoryLines(),
    item_lines: activeItemLines(),
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      if (isNew) return createBill(payload);
      return updateBill(Number(id), payload);
    },
    onSuccess: (data) => {
      toast.success("Bill saved.");
      void queryClient.invalidateQueries({ queryKey: ["pay-bills"] });
      void queryClient.invalidateQueries({ queryKey: ["bills"] });
      void queryClient.invalidateQueries({ queryKey: ["suppliers-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["suppliers"] });
      if (supplierId) {
        void queryClient.invalidateQueries({ queryKey: ["supplier-transactions", Number(supplierId)] });
      }
      navigate(`/dashboard/accounting-team/bills/${data.id}`);
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Save failed.")),
  });

  const deleteMutation = useMutation({
    mutationFn: () => deleteBill(Number(id)),
    onSuccess: () => {
      toast.success("Bill deleted.");
      void queryClient.invalidateQueries({ queryKey: ["bills"] });
      navigate("/dashboard/accounting-team/bills");
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  return (
    <DashboardLayout role="accounting_team" contentWidth="full" title={isNew ? "New Bill" : `Bill ${billNo || id}`} subtitle="Accounts payable bill entry.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/bills" />
      <QbPageShell title={isNew ? "New Bill" : `Bill ${billNo || id}`} className="qb-page-compact qb-bill-form">
        <div className="qb-bill-layout">
          <QbCard className="qb-bill-main-card space-y-6 p-4 sm:p-6">
            <div className="qb-bill-hero">
              <h2 className="qb-bill-hero-title">Bill</h2>
            </div>

            {!headerCollapsed ? (
            <div className="qb-bill-fields gap-4">
              <QbSupplierSelect value={supplierId} onChange={setSupplierId} onAddNew={() => setSupplierDrawerOpen(true)} />
              <div className="md:col-span-2 min-w-0">
                <label className="mb-1 block text-xs font-medium text-slate-600">Mailing address</label>
                {showFullAddress ? (
                  <>
                    <textarea
                      value={mailingAddress}
                      onChange={(e) => setMailingAddress(e.target.value)}
                      dir="auto"
                      rows={3}
                      className="w-full rounded border px-3 py-2 text-sm"
                    />
                    <button type="button" className="mt-1 text-xs text-sky-600 hover:underline" onClick={() => setShowFullAddress(false)}>
                      Use single line
                    </button>
                  </>
                ) : (
                  <>
                    <input
                      value={mailingAddress.replace(/\n/g, ", ")}
                      onChange={(e) => setMailingAddress(e.target.value)}
                      dir="auto"
                      className="qb-bill-mailing-input qb-input w-full rounded border px-3 py-2 text-sm"
                    />
                    <button type="button" className="mt-1 text-xs text-sky-600 hover:underline" onClick={() => setShowFullAddress(true)}>
                      Show full address
                    </button>
                  </>
                )}
              </div>
              <QbSearchableSelect label="Terms" value={termId} options={termOptions} onChange={setTermId} />
              <QbDatePicker label="Bill date" value={billDate} onChange={setBillDate} />
              <QbDatePicker label="Due date" value={dueDate} onChange={setDueDate} />
              <div className="min-w-0">
                <label className="mb-1 block text-xs font-medium text-slate-600">Bill no.</label>
                <input value={billNo} onChange={(e) => setBillNo(e.target.value)} className="qb-input w-full min-w-0 rounded border px-3 py-2 text-sm" />
              </div>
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

            <button type="button" className="qb-bill-collapse-toggle" onClick={() => setHeaderCollapsed((v) => !v)}>
              {headerCollapsed ? (
                <>
                  <ChevronDown className="h-4 w-4" />
                  Show bill details
                </>
              ) : (
                <>
                  <ChevronUp className="h-4 w-4" />
                  Hide bill details
                </>
              )}
            </button>

            <div className="qb-bill-collapsible-section">
              <div className="qb-bill-section-toggle-row">
                <button
                  type="button"
                  className="qb-bill-section-toggle"
                  onClick={() => setCategoryDetailsCollapsed((value) => !value)}
                  aria-expanded={!categoryDetailsCollapsed}
                >
                  <span className="flex items-center gap-2">
                    {categoryDetailsCollapsed ? <ChevronDown className="h-4 w-4" /> : <ChevronUp className="h-4 w-4" />}
                    Category details
                  </span>
                  <span className="text-xs font-normal text-slate-500">
                    {activeCategoryLineCount > 0
                      ? `${activeCategoryLineCount} active category line${activeCategoryLineCount === 1 ? "" : "s"}`
                      : "No category lines"}
                  </span>
                </button>
                <QbTaxModeSelect
                  value={amountsAre}
                  onChange={setAmountsAre}
                  className="qb-bill-tax-mode"
                />
              </div>
              {!categoryDetailsCollapsed ? (
                <div className="qb-bill-line-scroll pt-2">
                  <BillCategoryLineGrid
                    lines={categoryLines}
                    currencyCode={currencyCode}
                    amountsAre={amountsAre}
                    onAmountsAreChange={setAmountsAre}
                    showHeader={false}
                    taxDisabled={taxDisabled}
                    onUpdateLine={(i, patch) => setCategoryLines((prev) => prev.map((ln, idx) => (idx === i ? { ...ln, ...patch } : ln)))}
                    onAddLine={() => setCategoryLines((prev) => [...prev, emptyBillCategoryLine()])}
                    onCopyLine={(i) => setCategoryLines((prev) => [...prev.slice(0, i + 1), { ...prev[i] }, ...prev.slice(i + 1)])}
                    onRemoveLine={(i) => setCategoryLines((prev) => (prev.length <= 1 ? prev : prev.filter((_, idx) => idx !== i)))}
                  />
                </div>
              ) : null}
            </div>
            <div className="qb-bill-collapsible-section">
              <button
                type="button"
                className="qb-bill-section-toggle"
                onClick={() => setItemDetailsCollapsed((value) => !value)}
                aria-expanded={!itemDetailsCollapsed}
              >
                <span className="flex items-center gap-2">
                  {itemDetailsCollapsed ? <ChevronDown className="h-4 w-4" /> : <ChevronUp className="h-4 w-4" />}
                  Item details
                </span>
                <span className="text-xs font-normal text-slate-500">
                  {activeItemLineCount > 0
                    ? `${activeItemLineCount} active item line${activeItemLineCount === 1 ? "" : "s"}`
                    : "No item lines"}
                </span>
              </button>
              {!itemDetailsCollapsed ? (
                <div className="qb-bill-line-scroll pt-3">
                  <BillItemLineGrid
                    lines={itemLines}
                    currencyCode={currencyCode}
                    taxDisabled={taxDisabled}
                    onUpdateLine={(i, patch) => setItemLines((prev) => prev.map((ln, idx) => (idx === i ? { ...ln, ...patch } : ln)))}
                    onAddLine={() => setItemLines((prev) => [...prev, emptyBillItemLine()])}
                    onCopyLine={(i) => setItemLines((prev) => [...prev.slice(0, i + 1), { ...prev[i] }, ...prev.slice(i + 1)])}
                    onRemoveLine={(i) => setItemLines((prev) => (prev.length <= 1 ? prev : prev.filter((_, idx) => idx !== i)))}
                  />
                </div>
              ) : null}
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Memo</label>
              <textarea value={memo} onChange={(e) => setMemo(e.target.value)} dir="auto" rows={2} className="w-full rounded border px-3 py-2 text-sm" />
            </div>
            {!isNew ? (
              <QbAttachmentZone attachments={detailQuery.data?.attachments ?? []} onUpload={() => toast.message("Upload when bill is saved.")} onDelete={() => undefined} />
            ) : null}
            <QbDocumentTaxSummary {...liveTotals} currencyCode={currencyCode} />
            {!isNew ? (
              <div className="mt-2">
                <button type="button" className="text-sm text-red-600 hover:underline" onClick={() => setDeleteOpen(true)}>
                  Delete bill
                </button>
              </div>
            ) : null}
            <QbDocumentFooter
              onCancel={() => navigate("/dashboard/accounting-team/bills")}
              onPrint={() => {
                if (isNew || !id) {
                  toast.error("Save the bill before printing.");
                  return;
                }
                void downloadBillPdf(Number(id), billNo || id).catch(() => {
                  toast.error("Could not generate bill PDF.");
                });
              }}
              onSave={() => validate() && saveMutation.mutate()}
              onSaveAndNew={() => validate() && saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/bills/new") })}
              onSaveAndClose={() => validate() && saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/bills") })}
              saving={saveMutation.isPending}
            />
          </QbCard>
        </div>
      </QbPageShell>
      <SupplierFormDrawer open={supplierDrawerOpen} onClose={() => setSupplierDrawerOpen(false)} onSaved={(sid) => setSupplierId(String(sid))} />
      <ConfirmDialog
        open={deleteOpen}
        title={`Delete bill ${billNo || id}?`}
        description={
          detailQuery.data?.status === "paid" || detailQuery.data?.status === "partial"
            ? "Deletes linked bill payments and register rows first."
            : undefined
        }
        loading={deleteMutation.isPending}
        onClose={() => setDeleteOpen(false)}
        onConfirm={() => deleteMutation.mutate()}
      />
    </DashboardLayout>
  );
}
