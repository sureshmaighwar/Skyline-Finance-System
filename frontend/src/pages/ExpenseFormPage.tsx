import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import {
  type ExpenseDetail,
  type ExpenseLine,
  computeExpenseLiveTotals,
  deskTodayIso,
  downloadExpenseVoucherPdf,
  emptyLine,
  formatExpenseMoney,
  stripAmountCommas,
} from "../lib/expenses";
import { buildTaxRatesById } from "../lib/taxTotals";
import { fetchSupplier } from "../lib/accountingDocs";
import { QbDocumentTaxSummary } from "../components/accounting/qb/QbDocumentTaxSummary";
import { QbSupplierSelect } from "../components/accounting/qb/QbSupplierSelect";
import { QbChartAccountSelect } from "../components/bank/QbChartAccountSelect";
import { DashboardLayout } from "../components/dashboard-layout";
import { ExpenseLineGrid } from "../components/expenses/ExpenseLineGrid";
import { useChartAccountOptions } from "../lib/useChartAccountOptions";
import {
  QbAttachmentZone,
  QbCard,
  QbDatePicker,
  QbPageShell,
  QbSearchableSelect,
  QbStickyFooter,
} from "../components/expenses/qb/QbShell";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { getApiErrorMessage } from "../lib/apiErrors";
import "../styles/quickbooks-expenses.css";

type RoomOption = { id: number; label: string };

const ACTIVE_QUERY = "?is_active=true";

export default function ExpenseFormPage() {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const duplicateFromId = searchParams.get("duplicate");
  const isNew = !id || id === "new";
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [payeeRoomId, setPayeeRoomId] = useState("");
  const [supplierId, setSupplierId] = useState("");
  const [paymentAccountId, setPaymentAccountId] = useState("");
  const [paymentDate, setPaymentDate] = useState(deskTodayIso());
  const [paymentMethodId, setPaymentMethodId] = useState("");
  const [currencyId, setCurrencyId] = useState("");
  const [refNo, setRefNo] = useState("");
  const [taxMode, setTaxMode] = useState<ExpenseDetail["tax_mode"]>("exclusive");
  const [memo, setMemo] = useState("");
  const [lines, setLines] = useState<ExpenseLine[]>([emptyLine()]);
  const [attachments, setAttachments] = useState<ExpenseDetail["attachments"]>([]);
  const [roomSearch, setRoomSearch] = useState("");
  const [fieldErrors, setFieldErrors] = useState<{ paymentAccount?: boolean; categoryLines?: number[] }>({});
  const [hydratedFrom, setHydratedFrom] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const detailQuery = useQuery({
    queryKey: ["expense", id],
    enabled: !isNew && Boolean(id),
    queryFn: async () => apiData<ExpenseDetail>(await api.get(`/api/expenses/${id}/`)),
  });

  const duplicateQuery = useQuery({
    queryKey: ["expense-duplicate", duplicateFromId],
    enabled: isNew && Boolean(duplicateFromId),
    queryFn: async () => apiData<ExpenseDetail>(await api.get(`/api/expenses/${duplicateFromId}/`)),
  });

  const roomsQuery = useQuery({
    queryKey: ["rooms-dropdown", roomSearch],
    queryFn: async () => {
      const q = roomSearch ? `?search=${encodeURIComponent(roomSearch)}` : "";
      return apiData<RoomOption[]>(await api.get(`/api/rooms/dropdown/${q}`));
    },
  });

  const categoryAccounts = useChartAccountOptions(undefined, "expense_line");
  const paymentAccounts = useChartAccountOptions(undefined, "expense_payment");

  const taxRatesQuery = useQuery({
    queryKey: ["expense-tax-rates", "active"],
    queryFn: async () =>
      apiData<{ id: number; name: string; rate_percent: string }[]>(await api.get(`/api/expenses/tax-rates/${ACTIVE_QUERY}`)),
  });

  const methodsQuery = useQuery({
    queryKey: ["expense-payment-methods", "active"],
    queryFn: async () =>
      apiData<{ id: number; name: string }[]>(await api.get(`/api/expenses/payment-methods/${ACTIVE_QUERY}`)),
  });

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<{ id: number; code: string; name: string; conversion_rate_to_egp?: string }[]>(await api.get("/api/config/currencies/")),
  });

  const applyExpenseData = (d: ExpenseDetail, asDuplicate = false) => {
    setPayeeRoomId(d.payee_room_id ? String(d.payee_room_id) : "");
    setSupplierId(d.supplier_id ? String(d.supplier_id) : "");
    setPaymentAccountId(String(d.payment_account_id));
    setPaymentDate(asDuplicate ? deskTodayIso() : d.payment_date);
    setPaymentMethodId(d.payment_method_id ? String(d.payment_method_id) : "");
    setCurrencyId(String(d.currency_id));
    setRefNo(asDuplicate ? "" : String(d.ref_no));
    setTaxMode(d.tax_mode);
    setMemo(d.memo);
    setLines(
      (d.lines.length ? d.lines : [emptyLine()]).map((ln) => ({
        ...ln,
        id: asDuplicate ? undefined : ln.id,
        chart_account_id: ln.chart_account_id ?? ln.category_id ?? null,
        line_memo: ln.line_memo ?? "",
      })),
    );
    setAttachments(asDuplicate ? [] : d.attachments);
  };

  useEffect(() => {
    if (!detailQuery.data || isNew) return;
    if (hydratedFrom === `edit-${id}`) return;
    applyExpenseData(detailQuery.data);
    setHydratedFrom(`edit-${id}`);
  }, [detailQuery.data, isNew, id, hydratedFrom]);

  useEffect(() => {
    if (!duplicateQuery.data || !isNew || !duplicateFromId) return;
    if (hydratedFrom === `dup-${duplicateFromId}`) return;
    applyExpenseData(duplicateQuery.data, true);
    setHydratedFrom(`dup-${duplicateFromId}`);
    toast.message("Expense duplicated — review and save.");
  }, [duplicateQuery.data, isNew, duplicateFromId, hydratedFrom]);

  useEffect(() => {
    if (!isNew) return;
    const prefillSupplier = searchParams.get("supplier") || searchParams.get("supplier_id");
    if (prefillSupplier && !supplierId) setSupplierId(prefillSupplier);
  }, [isNew, searchParams, supplierId]);

  useEffect(() => {
    if (isNew && paymentAccounts.rows.length && !paymentAccountId && !duplicateFromId) {
      const preferred = paymentAccounts.rows.find((a) => a.code === "11107") ?? paymentAccounts.rows[0];
      setPaymentAccountId(String(preferred.id));
      setCurrencyId(String(preferred.currency_id));
    }
  }, [isNew, paymentAccounts.rows, paymentAccountId, duplicateFromId]);

  useEffect(() => {
    if (!supplierId) return;
    void fetchSupplier(Number(supplierId)).then((s) => {
      if (s.currency_id) setCurrencyId(String(s.currency_id));
    });
  }, [supplierId]);

  const roomOptions = useMemo(
    () => (roomsQuery.data ?? []).map((r) => ({ value: String(r.id), label: r.label, subLabel: "Room" })),
    [roomsQuery.data],
  );

  const taxOptions = useMemo(
    () => (taxRatesQuery.data ?? []).map((t) => ({ value: String(t.id), label: `${t.name} (${t.rate_percent}%)` })),
    [taxRatesQuery.data],
  );

  const methodOptions = useMemo(
    () => (methodsQuery.data ?? []).map((m) => ({ value: String(m.id), label: m.name })),
    [methodsQuery.data],
  );

  const currencyCode = currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.code ?? "EGP";
  const conversionRateToEgp = Number.parseFloat(
    currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.conversion_rate_to_egp ?? "1",
  );

  const taxRatesById = useMemo(() => buildTaxRatesById(taxRatesQuery.data ?? []), [taxRatesQuery.data]);

  const liveTotals = useMemo(
    () => computeExpenseLiveTotals(lines, taxMode, taxRatesById, conversionRateToEgp, currencyCode),
    [lines, taxMode, taxRatesById, conversionRateToEgp, currencyCode],
  );

  const validateExpenseForm = (): boolean => {
    const errors: { paymentAccount?: boolean; categoryLines?: number[] } = {};
    let message = "";

    if (!paymentAccountId) {
      errors.paymentAccount = true;
      message = "Payment account is required.";
    } else if (!lines.some((ln) => ln.chart_account_id || ln.category_id)) {
      errors.categoryLines = lines.map((ln, i) => i).filter((i) => !lines[i].chart_account_id && !lines[i].category_id);
      message = "At least one category is required.";
    } else if (!lines.some((ln) => Number.parseFloat(stripAmountCommas(ln.amount)) > 0)) {
      message = "At least one line must have an amount greater than zero.";
    }

    setFieldErrors(errors);
    if (message) {
      toast.error(message);
      return false;
    }
    return true;
  };

  const buildPayload = () => ({
    ref_no: refNo ? Number(refNo) : undefined,
    payee_room_id: payeeRoomId ? Number(payeeRoomId) : null,
    supplier_id: supplierId ? Number(supplierId) : null,
    payment_account_id: Number(paymentAccountId),
    payment_date: paymentDate,
    payment_method_id: paymentMethodId ? Number(paymentMethodId) : null,
    currency_id: Number(currencyId),
    tax_mode: taxMode,
    memo,
    lines: lines.map((ln, index) => ({
      chart_account_id: ln.chart_account_id ?? ln.category_id ?? null,
      category_id: null,
      description: ln.description,
      amount: stripAmountCommas(ln.amount) || "0",
      tax_rate_id: taxMode === "out_of_scope" ? null : ln.tax_rate_id,
      billable: ln.billable,
      line_memo: ln.line_memo ?? "",
      customer_id: ln.customer_id ?? null,
      project_id: ln.project_id ?? null,
      project_room_id: ln.project_room_id ?? null,
      sort_order: index,
      ...(ln.id && !isNew ? { id: ln.id } : {}),
    })),
  });

  const resetFormForNew = () => {
    setPayeeRoomId("");
    setSupplierId("");
    setPaymentMethodId("");
    setRefNo("");
    setMemo("");
    setLines([emptyLine()]);
    setAttachments([]);
    setFieldErrors({});
    setPaymentDate(deskTodayIso());
    setHydratedFrom(null);
    const preferred = paymentAccounts.rows.find((a) => a.code === "11107") ?? paymentAccounts.rows[0];
    if (preferred) {
      setPaymentAccountId(String(preferred.id));
      setCurrencyId(String(preferred.currency_id));
    } else {
      setPaymentAccountId("");
      setCurrencyId("");
    }
    setTaxMode("exclusive");
  };

  const saveMutation = useMutation({
    mutationFn: async (): Promise<ExpenseDetail> => {
      const payload = buildPayload();
      if (isNew) return apiData<ExpenseDetail>(await api.post("/api/expenses/", payload));
      return apiData<ExpenseDetail>(await api.put(`/api/expenses/${id}/`, payload));
    },
    onSuccess: (data: ExpenseDetail) => {
      toast.success(isNew ? "Expense created." : "Expense saved.");
      void queryClient.invalidateQueries({ queryKey: ["expenses"] });
      navigate(`/dashboard/accounting-team/expenses/${data.id}`);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const saveAndNewMutation = useMutation({
    mutationFn: async (): Promise<ExpenseDetail | null> => {
      const payload = buildPayload();
      if (isNew) {
        return apiData<ExpenseDetail>(await api.post("/api/expenses/", payload));
      }
      await apiData<ExpenseDetail>(await api.put(`/api/expenses/${id}/`, payload));
      return null;
    },
    onSuccess: () => {
      toast.success("Expense saved.");
      void queryClient.invalidateQueries({ queryKey: ["expenses"] });
      resetFormForNew();
      navigate("/dashboard/accounting-team/expenses/new");
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const deleteMutation = useMutation({
    mutationFn: async () => apiData(await api.delete(`/api/expenses/${id}/`)),
    onSuccess: () => {
      toast.success("Expense deleted.");
      void queryClient.invalidateQueries({ queryKey: ["expenses"] });
      navigate("/dashboard/accounting-team/expenses");
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      if (isNew) throw new Error("Save expense first before uploading attachments.");
      const form = new FormData();
      form.append("file", file);
      return apiData(await api.post(`/api/expenses/${id}/attachments/`, form, { headers: { "Content-Type": "multipart/form-data" } }));
    },
    onSuccess: () => {
      toast.success("Attachment uploaded.");
      void detailQuery.refetch();
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Upload failed."),
  });

  const deleteAttachmentMutation = useMutation({
    mutationFn: async (attachmentId: number) => apiData(await api.delete(`/api/expenses/attachments/${attachmentId}/`)),
    onSuccess: () => {
      toast.success("Attachment removed.");
      void detailQuery.refetch();
    },
  });

  const updateLine = (index: number, patch: Partial<ExpenseLine>) => {
    setLines((prev) => prev.map((ln, i) => (i === index ? { ...ln, ...patch } : ln)));
    if (patch.category_id) {
      setFieldErrors((prev) => ({
        ...prev,
        categoryLines: prev.categoryLines?.filter((i) => i !== index),
      }));
    }
  };

  const addLine = () => setLines((prev) => [...prev, emptyLine()]);
  const copyLine = (index: number) => setLines((prev) => [...prev.slice(0, index + 1), { ...prev[index], id: undefined }, ...prev.slice(index + 1)]);
  const removeLine = (index: number) => setLines((prev) => (prev.length <= 1 ? [emptyLine()] : prev.filter((_, i) => i !== index)));

  const clearForm = () => resetFormForNew();

  const handleSave = () => {
    if (!validateExpenseForm()) return;
    saveMutation.mutate();
  };

  const handleSaveAndNew = () => {
    if (!validateExpenseForm()) return;
    saveAndNewMutation.mutate();
  };

  return (
    <DashboardLayout
      role="accounting_team"
      contentWidth="wide"
      title="Expenses"
      subtitle={isNew ? (duplicateFromId ? "Duplicate expense" : "New expense") : `Edit #${id}`}
    >
      <QbPageShell
        title="Expense"
        actions={
          <div className="text-right">
            <p className="text-xs uppercase tracking-wide text-slate-500">Amount</p>
            <p className="text-3xl font-semibold tabular-nums text-slate-900">{formatExpenseMoney(liveTotals.total, currencyCode)}</p>
          </div>
        }
      >
        <QbCard className="mb-8 pb-32 p-4 sm:p-6">
          <div className="qb-section-divider !mt-0 !border-t-0 !pt-0">
            <h3 className="mb-4 text-sm font-semibold text-slate-800">Payment details</h3>
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            <div className="min-w-0">
              <QbSearchableSelect
                label="Payee"
                placeholder="Who did you pay?"
                value={payeeRoomId}
                options={roomOptions}
                onSearchChange={setRoomSearch}
                onChange={setPayeeRoomId}
              />
              <p className="mt-1 text-xs text-slate-400">Optional</p>
            </div>
            <div className="min-w-0">
              <QbSupplierSelect
                label="Supplier"
                placeholder="Select supplier…"
                value={supplierId}
                onChange={setSupplierId}
              />
              <p className="mt-1 text-xs text-slate-400">Optional</p>
            </div>
            <QbChartAccountSelect
              label="Payment account *"
              value={paymentAccountId}
              pickerContext="expense_payment"
              options={paymentAccounts.treeOptions}
              isLoading={paymentAccounts.isLoading}
              isError={paymentAccounts.isError}
              onChange={(v) => {
                setPaymentAccountId(v);
                if (v) setFieldErrors((prev) => ({ ...prev, paymentAccount: false }));
                const acct = paymentAccounts.byId.get(v);
                if (acct) setCurrencyId(String(acct.currency_id));
              }}
              error={fieldErrors.paymentAccount}
            />
            <QbDatePicker label="Payment date" value={paymentDate} onChange={setPaymentDate} />
            <QbSearchableSelect label="Payment method" value={paymentMethodId} options={methodOptions} onChange={setPaymentMethodId} />
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Ref no.</label>
              <input value={refNo} onChange={(e) => setRefNo(e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" />
            </div>
            <QbSearchableSelect
              label="Currency"
              value={currencyId}
              options={(currenciesQuery.data ?? []).map((c) => ({ value: String(c.id), label: `${c.code} — ${c.name}` }))}
              onChange={setCurrencyId}
            />
          </div>
          </div>

          <div className="qb-section-divider">
            <ExpenseLineGrid
              lines={lines}
              currencyCode={currencyCode}
              taxMode={taxMode}
              onTaxModeChange={setTaxMode}
              taxOptions={taxOptions}
              categoryOptions={categoryAccounts.treeOptions}
              categoryOptionsLoading={categoryAccounts.isLoading}
              categoryOptionsError={categoryAccounts.isError}
              onUpdateLine={updateLine}
              onAddLine={addLine}
              onCopyLine={copyLine}
              onRemoveLine={removeLine}
              onClearLines={() => setLines([emptyLine()])}
              categoryLineErrors={fieldErrors.categoryLines ?? []}
            />
          </div>

          <QbDocumentTaxSummary {...liveTotals} currencyCode={currencyCode} />

          <div className="qb-section-divider">
            <h3 className="mb-4 text-sm font-semibold text-slate-800">Memo &amp; attachments</h3>
            <div className="grid gap-6 lg:grid-cols-2">
              <div className="flex min-h-[160px] flex-col">
                <label className="mb-1 block text-xs font-medium text-slate-600">Memo</label>
                <textarea
                  value={memo}
                  onChange={(e) => setMemo(e.target.value)}
                  className="qb-input min-h-[120px] flex-1 w-full rounded border px-3 py-2 text-sm"
                />
              </div>
              <div className="min-h-[160px]">
                <QbAttachmentZone
                  attachments={attachments}
                  uploading={uploadMutation.isPending}
                  onUpload={(file) => uploadMutation.mutate(file)}
                  onDelete={(attId) => deleteAttachmentMutation.mutate(attId)}
                />
              </div>
            </div>
          </div>
        </QbCard>
      </QbPageShell>

      {!isNew ? (
        <div className="mx-auto max-w-6xl px-4 pb-2">
          <button type="button" className="text-sm text-red-600 hover:underline" onClick={() => setDeleteOpen(true)}>
            Delete expense
          </button>
        </div>
      ) : null}

      <QbStickyFooter
        saving={saveMutation.isPending || saveAndNewMutation.isPending}
        onCancel={() => navigate("/dashboard/accounting-team/expenses")}
        onClear={clearForm}
        onPrint={() => {
          if (isNew || !id) {
            toast.error("Save the expense before printing.");
            return;
          }
          void downloadExpenseVoucherPdf(Number(id), refNo || id).catch(() => {
            toast.error("Could not generate expense voucher PDF.");
          });
        }}
        onSave={handleSave}
        onSaveAndNew={handleSaveAndNew}
      />
      <ConfirmDialog
        open={deleteOpen}
        title={`Delete expense ${refNo || id}?`}
        loading={deleteMutation.isPending}
        onClose={() => setDeleteOpen(false)}
        onConfirm={() => deleteMutation.mutate()}
      />
    </DashboardLayout>
  );
}
