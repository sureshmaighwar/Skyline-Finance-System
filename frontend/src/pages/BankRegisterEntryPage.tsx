import { useCallback, useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { ChevronDown, ChevronUp } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { BankRegisterEntryDrawer } from "../components/bank/BankRegisterEntryDrawer";
import { BankRegisterTable } from "../components/bank/BankRegisterTable";
import { BankRegisterToolbar, REGISTER_COLUMNS, type RegisterColumnId } from "../components/bank/BankRegisterToolbar";
import { BulkImportModal } from "../components/import/BulkImportModal";
import { QbChartAccountSelect } from "../components/bank/QbChartAccountSelect";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbBatchBar } from "../components/expenses/qb/QbBatchBar";
import { QbCard, QbDatePicker, QbInlineFormFooter, QbPageShell, QbSearchableSelect } from "../components/expenses/qb/QbShell";
import { QbGroupedUnitSelect } from "../components/accounting/qb/QbGroupedUnitSelect";
import { Pagination } from "../components/ui";
import {
  deleteRegisterEntry,
  exportRegisterCsv,
  fetchBankAccount,
  fetchRegister,
  type RegisterEntryRow,
} from "../lib/bankAccounts";
import { deskTodayIso, last12MonthsRange } from "../lib/expenses";
import type { ImportCommitResponse } from "../lib/imports";
import { computeRegisterEntryName, mergeRegisterUnitOptions, parseUnitSelection } from "../lib/rentalUnits";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

type TxType = { id: number; name: string; kind: string };
type RoomOption = { id: number; label: string };

export default function BankRegisterEntryPage() {
  const { accountId } = useParams();
  const id = Number(accountId);
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [entryDate, setEntryDate] = useState(deskTodayIso());
  const [transactionTypeId, setTransactionTypeId] = useState("");
  const [unitValue, setUnitValue] = useState("");
  const [memo, setMemo] = useState("");
  const [chartAccountId, setChartAccountId] = useState("");
  const [side, setSide] = useState<"debit" | "credit">("debit");
  const [amount, setAmount] = useState("");
  const [productServiceId, setProductServiceId] = useState("");
  const [roomSearch, setRoomSearch] = useState("");
  const [regPage, setRegPage] = useState(1);
  const [regSearch, setRegSearch] = useState("");
  const defaultRange = last12MonthsRange();
  const [dateFrom, setDateFrom] = useState(defaultRange.from);
  const [dateTo, setDateTo] = useState(defaultRange.to);
  const [formExpanded, setFormExpanded] = useState(true);
  const [visibleColumns, setVisibleColumns] = useState<Set<RegisterColumnId>>(
    () => new Set(REGISTER_COLUMNS.filter((c) => c.default).map((c) => c.id)),
  );
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [drawerRow, setDrawerRow] = useState<RegisterEntryRow | null>(null);
  const [drawerMode, setDrawerMode] = useState<"view" | "edit">("view");
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{ date?: boolean; txType?: boolean; side?: boolean; amount?: boolean }>({});

  const debouncedSearch = useDebouncedValue(regSearch, 350);

  const accountQuery = useQuery({
    queryKey: ["bank-account", id],
    enabled: Number.isFinite(id),
    queryFn: () => fetchBankAccount(id, { include_balance: "false" }),
  });

  const txTypesQuery = useQuery({
    queryKey: ["bank-tx-types"],
    queryFn: async () => apiData<TxType[]>(await api.get("/api/bank-register/transaction-types/?is_active=true")),
  });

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

  const registerQuery = useQuery({
    queryKey: ["bank-register", id, regPage, debouncedSearch, dateFrom, dateTo],
    enabled: Number.isFinite(id),
    queryFn: () =>
      fetchRegister(id, {
        page: regPage,
        limit: 25,
        search: debouncedSearch,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        ordering: "-entry_date",
      }),
  });

  const txTypeOptions = useMemo(
    () => (txTypesQuery.data ?? []).map((t) => ({ value: String(t.id), label: t.name, kind: t.kind })),
    [txTypesQuery.data],
  );

  useEffect(() => {
    const selected = txTypesQuery.data?.find((t) => String(t.id) === transactionTypeId);
    if (!selected) return;
    if (selected.kind === "expense") setSide("credit");
    else if (selected.kind === "payment") setSide("debit");
  }, [transactionTypeId, txTypesQuery.data]);

  const refetchRegister = useCallback(() => {
    void registerQuery.refetch();
    void accountQuery.refetch();
    void queryClient.invalidateQueries({ queryKey: ["bank-accounts"] });
  }, [registerQuery, accountQuery, queryClient]);

  const unitOptions = useMemo(
    () => mergeRegisterUnitOptions(roomsQuery.data ?? []),
    [roomsQuery.data],
  );

  const entryNamePreview = useMemo(() => computeRegisterEntryName(unitValue, unitOptions), [unitValue, unitOptions]);

  const validateForm = (): boolean => {
    const errors: { date?: boolean; txType?: boolean; side?: boolean; amount?: boolean } = {};
    if (!entryDate) errors.date = true;
    if (!transactionTypeId) errors.txType = true;
    if (!side) errors.side = true;
    if (!(Number.parseFloat(amount) > 0)) errors.amount = true;
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      toast.error("Date, transaction type, side, and amount (> 0) are required.");
      return false;
    }
    return true;
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      const unitParsed = parseUnitSelection(unitValue);
      const payload = {
        entry_date: entryDate,
        transaction_type_id: Number(transactionTypeId),
        unit_room_id: unitParsed.unit_room_id ?? null,
        unit_label: unitParsed.unit_label ?? null,
        memo,
        chart_account_id: chartAccountId ? Number(chartAccountId) : null,
        category_id: chartAccountId ? Number(chartAccountId) : null,
        side,
        amount,
        product_service_id: productServiceId ? Number(productServiceId) : null,
      };
      return apiData(await api.post(`/api/bank-accounts/${id}/register/`, payload));
    },
    onSuccess: () => {
      toast.success("Entry saved.");
      setMemo("");
      setAmount("");
      refetchRegister();
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const account = accountQuery.data;
  const title = account ? `${account.code} — ${account.name}` : "Register";

  const clearForm = () => {
    setMemo("");
    setAmount("");
    setUnitValue("");
    setChartAccountId("");
    setProductServiceId("");
    setFieldErrors({});
  };

  const printRegisterReport = () => {
    document.body.classList.add("qb-printing-register");
    window.print();
    window.setTimeout(() => document.body.classList.remove("qb-printing-register"), 500);
  };

  const handleColumnsChange = useCallback((cols: Set<RegisterColumnId>) => {
    setVisibleColumns(cols);
  }, []);

  const toggleSelect = (rowId: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(rowId)) next.delete(rowId);
      else next.add(rowId);
      return next;
    });
  };

  const toggleSelectAll = (ids: number[]) => {
    setSelectedIds((prev) => {
      const allSelected = ids.every((i) => prev.has(i));
      if (allSelected) return new Set();
      return new Set(ids);
    });
  };

  const handleDeleteRow = async (row: RegisterEntryRow) => {
    if (typeof row.id !== "number") return;
    if (!window.confirm("Delete this register entry?")) return;
    try {
      await deleteRegisterEntry(id, row.id);
      toast.success("Entry deleted.");
      refetchRegister();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Delete failed.");
    }
  };

  const handleBulkDelete = async () => {
    if (selectedIds.size === 0) return;
    if (!window.confirm(`Delete ${selectedIds.size} selected entries?`)) return;
    setBulkDeleting(true);
    try {
      for (const entryId of selectedIds) {
        await deleteRegisterEntry(id, entryId);
      }
      toast.success("Selected entries deleted.");
      setSelectedIds(new Set());
      refetchRegister();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Bulk delete failed.");
    } finally {
      setBulkDeleting(false);
    }
  };

  const handleImportSuccess = useCallback(
    (result: ImportCommitResponse) => {
      setDateFrom("");
      setDateTo("");
      setRegPage(1);
      void queryClient.invalidateQueries({ queryKey: ["bank-register", id] });
      void queryClient.invalidateQueries({ queryKey: ["bank-account", id] });
      void queryClient.invalidateQueries({ queryKey: ["bank-accounts"] });
      if ((result.created ?? 0) > 0) {
        toast.success(`${result.created} register ${result.created === 1 ? "entry" : "entries"} imported.`);
      }
    },
    [id, queryClient],
  );

  const registerError =
    registerQuery.isError && registerQuery.error instanceof Error ? registerQuery.error.message : null;

  return (
    <DashboardLayout
      role="accounting_team"
      contentWidth="full"
      title={title}
      subtitle={account ? `${account.account_type_label} · ${account.currency_code}` : "Loading…"}
    >
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />

      <QbPageShell title={title} className="qb-page-compact">
        <QbCard className="qb-no-print mb-6 overflow-hidden p-0">
          <BankRegisterToolbar
            search={regSearch}
            onSearchChange={(v) => {
              setRegSearch(v);
              setRegPage(1);
            }}
            dateFrom={dateFrom}
            dateTo={dateTo}
            onDateFromChange={(v) => {
              setDateFrom(v);
              setRegPage(1);
            }}
            onDateToChange={(v) => {
              setDateTo(v);
              setRegPage(1);
            }}
            onExport={() => void exportRegisterCsv(id, { search: debouncedSearch, date_from: dateFrom, date_to: dateTo })}
            onPrint={printRegisterReport}
            onColumnsChange={handleColumnsChange}
            onImport={() => setImportOpen(true)}
          />
          {selectedIds.size > 0 ? (
            <QbBatchBar
              label={`${selectedIds.size} selected`}
              onDelete={() => void handleBulkDelete()}
              onClearSelection={() => setSelectedIds(new Set())}
              deleting={bulkDeleting}
            />
          ) : null}
          <BankRegisterTable
            rows={registerQuery.data?.results ?? []}
            startingBalance={registerQuery.data?.starting_balance ?? account?.starting_balance ?? "0"}
            endingBalance={registerQuery.data?.ending_balance}
            currencyCode={account?.currency_code}
            loading={registerQuery.isLoading}
            error={registerError}
            visibleColumns={visibleColumns}
            selectedIds={selectedIds}
            onToggleSelect={toggleSelect}
            onToggleSelectAll={toggleSelectAll}
            onView={(row) => {
              setDrawerRow(row);
              setDrawerMode("view");
            }}
            onEdit={(row) => {
              setDrawerRow(row);
              setDrawerMode("edit");
            }}
            onDelete={(row) => void handleDeleteRow(row)}
          />
          {registerQuery.data && registerQuery.data.total_pages > 1 ? (
            <div className="qb-no-print border-t border-slate-100 px-4 py-3">
              <Pagination page={regPage} totalPages={registerQuery.data.total_pages} onPageChange={setRegPage} />
            </div>
          ) : null}
        </QbCard>

        <QbCard className="qb-no-print p-4 sm:p-6">
          <button
            type="button"
            className="qb-no-print mb-4 flex w-full items-center justify-between text-left"
            onClick={() => setFormExpanded((e) => !e)}
          >
            <h2 className="text-lg font-semibold text-slate-800">New entry</h2>
            {formExpanded ? <ChevronUp className="h-5 w-5 text-slate-500" /> : <ChevronDown className="h-5 w-5 text-slate-500" />}
          </button>
          {formExpanded ? (
            <>
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                <div className={fieldErrors.date ? "rounded-lg ring-2 ring-rose-100" : ""}>
                  <QbDatePicker label="Date" value={entryDate} onChange={setEntryDate} />
                </div>
                <QbSearchableSelect
                  label="Transaction type"
                  value={transactionTypeId}
                  options={txTypeOptions.map((o) => ({ value: o.value, label: o.label }))}
                  onChange={setTransactionTypeId}
                  error={fieldErrors.txType}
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
                {entryNamePreview ? (
                  <div className="md:col-span-2 lg:col-span-3 rounded-lg border border-sky-100 bg-sky-50/50 px-3 py-2 text-sm text-sky-900">
                    <span className="text-xs font-semibold uppercase text-sky-700">Name preview: </span>
                    {entryNamePreview}
                  </div>
                ) : null}
                <div className="md:col-span-2 lg:col-span-3">
                  <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Memo/Description</label>
                  <textarea
                    value={memo}
                    onChange={(e) => setMemo(e.target.value)}
                    dir="auto"
                    rows={2}
                    className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
                <QbChartAccountSelect label="Category" value={chartAccountId} onChange={setChartAccountId} />
                <div>
                  <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Debit or Credit</label>
                  <div className="flex gap-2">
                    {(["debit", "credit"] as const).map((s) => (
                      <button
                        key={s}
                        type="button"
                        onClick={() => setSide(s)}
                        className={`flex-1 rounded-lg border px-3 py-2 text-sm font-semibold capitalize ${
                          side === s ? "border-sky-500 bg-sky-50 text-sky-800" : "border-slate-200 bg-white text-slate-600"
                        } ${fieldErrors.side ? "border-rose-500" : ""}`}
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Amount</label>
                  <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={amount}
                    onChange={(e) => setAmount(e.target.value)}
                    className={`w-full rounded-lg border px-3 py-2 text-sm ${fieldErrors.amount ? "border-rose-500 ring-2 ring-rose-100" : "border-slate-200"}`}
                  />
                </div>
                <QbSearchableSelect
                  label="Product/Service"
                  value={productServiceId}
                  options={(productsQuery.data ?? []).map((p) => ({ value: String(p.id), label: p.name }))}
                  onChange={setProductServiceId}
                />
              </div>
              <QbInlineFormFooter
                onCancel={() => navigate("/dashboard/accounting-team/bank-accounts")}
                onClear={clearForm}
                onPrint={printRegisterReport}
                onSave={() => validateForm() && saveMutation.mutate()}
                onSaveAndNew={() => {
                  if (validateForm()) saveMutation.mutate(undefined, { onSuccess: () => clearForm() });
                }}
                saving={saveMutation.isPending}
              />
            </>
          ) : null}
        </QbCard>
      </QbPageShell>

      <BankRegisterEntryDrawer
        open={drawerRow !== null}
        mode={drawerMode}
        accountId={id}
        row={drawerRow}
        onClose={() => setDrawerRow(null)}
        onSaved={refetchRegister}
      />

      {importOpen ? (
        <BulkImportModal
          open
          entity="account_history"
          bankAccountId={id}
          onClose={() => setImportOpen(false)}
          onComplete={() => {
            void queryClient.invalidateQueries({ queryKey: ["bank-register", id] });
            void queryClient.invalidateQueries({ queryKey: ["bank-account", id] });
          }}
          onImportSuccess={handleImportSuccess}
        />
      ) : null}
    </DashboardLayout>
  );
}
