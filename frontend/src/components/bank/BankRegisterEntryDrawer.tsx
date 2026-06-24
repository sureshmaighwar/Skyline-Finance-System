import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ExternalLink, Trash2 } from "lucide-react";
import { toast } from "sonner";

import api from "../../api";
import { apiData } from "../../envelope";
import { QbChartAccountSelect } from "../bank/QbChartAccountSelect";
import { QbCurrencyRateBar } from "../accounting/qb/QbCurrencyRateBar";
import { QbDatePicker, QbDrawer, QbSearchableSelect } from "../expenses/qb/QbShell";
import { QbGroupedUnitSelect } from "../accounting/qb/QbGroupedUnitSelect";
import {
  deleteRegisterEntry,
  filterRegisterFormTxTypes,
  formatRegisterAmountDisplay,
  formatRegisterExchangeRate,
  type RegisterEntryRow,
  type RegisterTxTypeOption,
  updateRegisterEntry,
} from "../../lib/bankAccounts";
import {
  buildRatesByCode,
  crossRateToEntryRateEgp,
  entryRateEgpToCrossDisplay,
  ledgerAmountFromCross,
} from "../../lib/fxCrossRate";
import { getApiErrorMessage } from "../../lib/apiErrors";
import { mergeRegisterUnitOptions, parseUnitSelection, rentalUnitValue } from "../../lib/rentalUnits";
import { RegisterEntryDeleteModal } from "./RegisterEntryDeleteModal";

type RoomOption = { id: number; label: string };

const SOURCE_BADGES: Record<string, { label: string; className: string }> = {
  manual: { label: "Manual", className: "bg-sky-100 text-sky-800" },
  receptionist: { label: "Receptionist", className: "bg-amber-100 text-amber-900" },
  bill_payment: { label: "Bill Payment", className: "bg-violet-100 text-violet-900" },
  expense: { label: "Expense", className: "bg-emerald-100 text-emerald-900" },
  journal: { label: "Journal", className: "bg-indigo-100 text-indigo-900" },
  transfer: { label: "Transfer", className: "bg-cyan-100 text-cyan-900" },
  invoice_payment: { label: "Invoice Payment", className: "bg-teal-100 text-teal-900" },
};

function sourceBadge(source: string | undefined) {
  if (!source) return { label: "System", className: "bg-slate-100 text-slate-800" };
  return SOURCE_BADGES[source] ?? { label: source.replace(/_/g, " "), className: "bg-slate-100 text-slate-800" };
}

type BankRegisterEntryDrawerProps = {
  open: boolean;
  mode: "view" | "edit";
  accountId: number;
  row: RegisterEntryRow | null;
  currencyCode?: string;
  accountCurrencyId?: number;
  onClose: () => void;
  onSaved: () => void;
};

export function BankRegisterEntryDrawer({
  open,
  mode,
  accountId,
  row,
  currencyCode = "EGP",
  accountCurrencyId,
  onClose,
  onSaved,
}: BankRegisterEntryDrawerProps) {
  const navigate = useNavigate();
  const [entryDate, setEntryDate] = useState("");
  const [transactionTypeId, setTransactionTypeId] = useState("");
  const [unitValue, setUnitValue] = useState("");
  const [memo, setMemo] = useState("");
  const [chartAccountId, setChartAccountId] = useState("");
  const [side, setSide] = useState<"debit" | "credit">("debit");
  const [amount, setAmount] = useState("");
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");
  const [productServiceId, setProductServiceId] = useState("");
  const [roomSearch, setRoomSearch] = useState("");
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);

  const inlineEditable = row?.source === "manual" && row?.editable !== false && mode === "edit";
  const readOnly = mode === "view" || !inlineEditable;
  const canEdit = row?.can_edit === true || inlineEditable;
  const canDelete = row?.can_delete === true || (row?.source === "manual" && row?.editable !== false);
  const badge = sourceBadge(row?.source);

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () =>
      apiData<{ id: number; code: string; name: string; conversion_rate_to_egp?: string }[]>(
        await api.get("/api/config/currencies/"),
      ),
    staleTime: 60_000,
  });

  const entryCurrencyCode =
    currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.code ?? row?.entry_currency_code ?? currencyCode;
  const accountCurrencyCode = currencyCode;

  useEffect(() => {
    if (!row) return;
    setEntryDate(row.entry_date);
    setTransactionTypeId(row.transaction_type_id ? String(row.transaction_type_id) : "");
    if (row.unit_room_id) setUnitValue(String(row.unit_room_id));
    else if (row.unit_label) setUnitValue(rentalUnitValue(row.unit_label));
    else setUnitValue("");
    setMemo(row.memo || "");
    const acctId = row.chart_account_id ?? row.category_id;
    setChartAccountId(acctId ? String(acctId) : "");
    setSide((row.side as "debit" | "credit") || "debit");
    setAmount(row.foreign_amount || row.amount || "");
    if (row.entry_currency_id) {
      setCurrencyId(String(row.entry_currency_id));
      const rates = buildRatesByCode(currenciesQuery.data);
      setExchangeRate(
        entryRateEgpToCrossDisplay(
          row.exchange_rate,
          row.entry_currency_code ?? currencyCode,
          currencyCode,
          rates,
        ),
      );
    } else if (accountCurrencyId) {
      setCurrencyId(String(accountCurrencyId));
      setExchangeRate("");
    } else {
      setCurrencyId("");
      setExchangeRate("");
    }
    setProductServiceId(row.product_service_id ? String(row.product_service_id) : "");
  }, [row, accountCurrencyId, currenciesQuery.data, currencyCode]);

  const convertedAmountHint = useMemo(() => {
    const foreign = Number.parseFloat(amount);
    if (!Number.isFinite(foreign) || foreign <= 0 || entryCurrencyCode === accountCurrencyCode) return null;
    const rates = buildRatesByCode(currenciesQuery.data);
    const cross = Number.parseFloat(exchangeRate);
    if (!Number.isFinite(cross) || cross <= 0) {
      if (entryCurrencyCode === "EGP" && accountCurrencyCode !== "EGP") {
        const accountRate = rates[accountCurrencyCode.toUpperCase()] ?? 0;
        if (accountRate > 0) return (foreign / accountRate).toFixed(2);
      }
      return null;
    }
    return ledgerAmountFromCross(amount, exchangeRate);
  }, [amount, exchangeRate, entryCurrencyCode, accountCurrencyCode, currenciesQuery.data]);

  const txTypesQuery = useQuery({
    queryKey: ["bank-tx-types"],
    queryFn: async () => apiData<RegisterTxTypeOption[]>(await api.get("/api/bank-register/transaction-types/?is_active=true")),
  });

  const manualRegisterTxTypeOptions = useMemo(() => {
    const filtered = filterRegisterFormTxTypes(txTypesQuery.data ?? []);
    return filtered.map((t) => ({ value: String(t.id), label: t.name }));
  }, [txTypesQuery.data]);

  useEffect(() => {
    if (!transactionTypeId || !txTypesQuery.data) return;
    const selected = txTypesQuery.data.find((t) => String(t.id) === transactionTypeId);
    if (!selected) return;
    if (selected.kind === "expense") setSide("credit");
    else if (selected.kind === "payment") setSide("debit");
  }, [transactionTypeId, txTypesQuery.data]);

  const productsQuery = useQuery({
    queryKey: ["bank-products"],
    queryFn: async () => apiData<{ id: number; name: string }[]>(await api.get("/api/bank-register/product-services/?is_active=true")),
  });

  const roomsQuery = useQuery({
    queryKey: ["rooms-dropdown", roomSearch],
    queryFn: async () => {
      const q = roomSearch ? `?search=${encodeURIComponent(roomSearch)}` : "";
      return apiData<RoomOption[]>(await api.get(`/api/rooms/dropdown/${q}`));
    },
  });

  const unitOptions = useMemo(() => mergeRegisterUnitOptions(roomsQuery.data ?? []), [roomsQuery.data]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!row || typeof row.id !== "number") throw new Error("Invalid entry.");
      const parsed = Number.parseFloat(amount);
      if (amount.trim() === "" || !Number.isFinite(parsed)) {
        toast.error("Amount is required.");
        throw new Error("Amount is required.");
      }
      if (parsed === 0) {
        toast.error("Amount cannot be zero.");
        throw new Error("Amount cannot be zero.");
      }
      const unitParsed = parseUnitSelection(unitValue);
      const rates = buildRatesByCode(currenciesQuery.data);
      const sameCurrency = entryCurrencyCode.toUpperCase() === accountCurrencyCode.toUpperCase();
      const entryRateEgp = sameCurrency
        ? null
        : crossRateToEntryRateEgp(exchangeRate, entryCurrencyCode, accountCurrencyCode, rates) || null;
      return updateRegisterEntry(accountId, row.id, {
        entry_date: entryDate,
        transaction_type_id: Number(transactionTypeId),
        unit_room_id: unitParsed.unit_room_id ?? null,
        unit_label: unitParsed.unit_label ?? "",
        memo,
        chart_account_id: chartAccountId ? Number(chartAccountId) : null,
        side,
        amount,
        entry_currency_id: sameCurrency ? null : currencyId ? Number(currencyId) : null,
        exchange_rate: entryRateEgp,
        product_service_id: productServiceId ? Number(productServiceId) : null,
      });
    },
    onSuccess: () => {
      toast.success("Entry updated.");
      onSaved();
      onClose();
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Update failed.")),
  });

  const deleteMutation = useMutation({
    mutationFn: async () => {
      if (!row || typeof row.id !== "number") throw new Error("Invalid entry.");
      return deleteRegisterEntry(accountId, row.id);
    },
    onSuccess: () => {
      toast.success("Entry deleted.");
      onSaved();
      onClose();
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  const handleDelete = () => {
    setDeleteConfirmOpen(true);
  };

  useEffect(() => {
    if (!open) setDeleteConfirmOpen(false);
  }, [open]);

  if (!row) return null;

  const amountDisplay = row.debit
    ? { label: "Debit", value: row.debit, className: "text-emerald-700 bg-emerald-50 border-emerald-100" }
    : row.credit
      ? { label: "Credit", value: row.credit, className: "text-rose-700 bg-rose-50 border-rose-100" }
      : { label: "Amount", value: row.amount, className: "text-slate-800 bg-slate-50 border-slate-200" };
  const amountLines = formatRegisterAmountDisplay(row, currencyCode, amountDisplay.value);

  return (
    <>
    <QbDrawer
      open={open}
      title={readOnly ? "Register entry" : "Edit register entry"}
      subtitle={readOnly ? undefined : "Manual entry"}
      onClose={onClose}
      footer={
        readOnly ? (
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-wrap gap-2">
              {(row.linked_doc_path || row.source_edit_path) ? (
                <button
                  type="button"
                  onClick={() => {
                    navigate(row.linked_doc_path || row.source_edit_path!);
                    onClose();
                  }}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-sm font-medium text-sky-800 hover:bg-sky-100"
                >
                  <ExternalLink className="h-4 w-4" />
                  {row.linked_doc_label || "Open linked document"}
                </button>
              ) : null}
              {canDelete ? (
                <button
                  type="button"
                  disabled={deleteMutation.isPending}
                  onClick={handleDelete}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 px-3 py-2 text-sm text-rose-700 hover:bg-rose-50"
                >
                  <Trash2 className="h-4 w-4" />
                  Delete
                </button>
              ) : null}
            </div>
            <button type="button" onClick={onClose} className="rounded-lg border border-slate-200 px-4 py-2 text-sm hover:bg-slate-50">
              Close
            </button>
          </div>
        ) : (
          <div className="flex justify-between gap-2">
            <button
              type="button"
              disabled={deleteMutation.isPending}
              onClick={handleDelete}
              className="rounded border border-rose-200 px-3 py-2 text-sm text-rose-700 hover:bg-rose-50"
            >
              Delete
            </button>
            <div className="flex gap-2">
              <button type="button" onClick={onClose} className="rounded border px-3 py-2 text-sm">
                Cancel
              </button>
              <button
                type="button"
                disabled={saveMutation.isPending}
                onClick={() => saveMutation.mutate()}
                className="qb-btn-primary rounded px-4 py-2 text-sm"
              >
                Save
              </button>
            </div>
          </div>
        )
      }
    >
      {readOnly ? (
        <div className="space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1">
              <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${badge.className}`}>{badge.label}</span>
              <p className="text-sm text-slate-500">{row.transaction_type}</p>
              <p className="text-xs text-slate-400">{row.entry_date}</p>
            </div>
            <div className={`rounded-xl border px-4 py-3 text-right ${amountDisplay.className}`}>
              <p className="text-[10px] font-semibold uppercase tracking-wide opacity-80">{amountDisplay.label}</p>
              <p className="text-2xl font-bold tabular-nums">{amountLines.primary}</p>
              {amountLines.secondary ? (
                <p className="mt-1 text-xs font-medium opacity-80">{amountLines.secondary}</p>
              ) : null}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {[
              { label: "No.", value: row.ref_no || "—" },
              { label: "Supplier", value: row.supplier_label || "—" },
              { label: "Customer", value: row.customer_label || "—" },
              { label: "Unit", value: row.unit_label || "—" },
              { label: "Name", value: row.name || "—" },
              { label: "Category / Split", value: row.category_label || "—" },
              { label: "Product / Service", value: row.product_service_label || "—" },
              { label: "Project", value: row.project_label || "—" },
              { label: "Quantity", value: row.quantity || "—" },
              { label: "Rate", value: formatRegisterExchangeRate(row) || row.rate || "—" },
              { label: "Tax Code", value: row.tax_code || "—" },
              { label: "Tax Amount", value: row.tax_amount || "—" },
              { label: "Bill No.", value: row.bill_nos || "—" },
              { label: "Invoice No.", value: row.invoice_no || "—" },
              {
                label: "Recorded at",
                value: row.recorded_at ? new Date(row.recorded_at).toLocaleString() : "—",
              },
              {
                label: "Balance impact",
                value: row.affects_balance === false ? "History only (frozen)" : "Updates running balance",
              },
            ].map((field) => (
              <div key={field.label} className="rounded-lg border border-slate-100 bg-slate-50/80 px-3 py-2.5">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{field.label}</p>
                <p className="mt-0.5 text-sm text-slate-900">{field.value}</p>
              </div>
            ))}
          </div>

          <div className="rounded-lg border border-slate-100 bg-white px-3 py-3 shadow-sm">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Memo / Description</p>
            <p dir="auto" className="mt-1 whitespace-pre-wrap text-sm text-slate-800">
              {row.memo || "—"}
            </p>
          </div>
        </div>
      ) : (
        <div className="space-y-4 text-sm">
          <QbCurrencyRateBar
            currencyId={currencyId}
            targetCurrencyCode={accountCurrencyCode}
            onCurrencyChange={(nextId) => {
              setCurrencyId(nextId);
              setExchangeRate("");
            }}
            exchangeRate={exchangeRate}
            onExchangeRateChange={setExchangeRate}
          />
          <QbDatePicker label="Date" value={entryDate} onChange={setEntryDate} />
          <QbSearchableSelect
            label="Transaction type"
            value={transactionTypeId}
            options={manualRegisterTxTypeOptions}
            onChange={setTransactionTypeId}
          />
          <QbGroupedUnitSelect
            label="Unit"
            value={unitValue}
            options={unitOptions}
            onChange={setUnitValue}
            onSearchChange={setRoomSearch}
            isLoading={roomsQuery.isLoading}
            isError={roomsQuery.isError}
          />
          <div>
            <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Memo</label>
            <textarea value={memo} onChange={(e) => setMemo(e.target.value)} dir="auto" rows={3} className="w-full rounded-lg border px-3 py-2" />
          </div>
          <QbChartAccountSelect label="Category" value={chartAccountId} onChange={setChartAccountId} pickerContext="register_line" />
          <div className="flex gap-2">
            {(["debit", "credit"] as const).map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setSide(s)}
                className={`flex-1 rounded-lg border px-3 py-2 capitalize ${side === s ? "border-sky-500 bg-sky-50" : ""}`}
              >
                {s}
              </button>
            ))}
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">
              Amount ({entryCurrencyCode})
            </label>
            <input type="number" step="any" value={amount} onChange={(e) => setAmount(e.target.value)} className="w-full rounded-lg border px-3 py-2" />
            {convertedAmountHint ? (
              <p className="mt-1 text-xs text-slate-500">Posted in {accountCurrencyCode}: {convertedAmountHint}</p>
            ) : null}
          </div>
          <QbSearchableSelect
            label="Product/Service"
            value={productServiceId}
            options={(productsQuery.data ?? []).map((p) => ({ value: String(p.id), label: p.name }))}
            onChange={setProductServiceId}
          />
        </div>
      )}
    </QbDrawer>

    <RegisterEntryDeleteModal
      open={deleteConfirmOpen}
      rows={[row]}
      currencyCode={currencyCode}
      onClose={() => setDeleteConfirmOpen(false)}
      onConfirm={() => deleteMutation.mutate()}
      deleting={deleteMutation.isPending}
    />
    </>
  );
}
