import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ChevronDown, ChevronUp } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { BankRegisterEntryDrawer } from "../components/bank/BankRegisterEntryDrawer";
import { BankRegisterPrintHeader } from "../components/bank/BankRegisterPrintHeader";
import { BankRegisterTable } from "../components/bank/BankRegisterTable";
import { RegisterEntryDeleteModal } from "../components/bank/RegisterEntryDeleteModal";
import { BankRegisterToolbar, REGISTER_COLUMNS, type RegisterColumnId } from "../components/bank/BankRegisterToolbar";
import { BulkImportModal } from "../components/import/BulkImportModal";
import { QbChartAccountSelect } from "../components/bank/QbChartAccountSelect";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbBatchBar } from "../components/expenses/qb/QbBatchBar";
import { QbCard, QbDatePicker, QbInlineFormFooter, QbPageShell, QbSearchableSelect } from "../components/expenses/qb/QbShell";
import { QbGroupedUnitSelect } from "../components/accounting/qb/QbGroupedUnitSelect";
import { QbCurrencyRateBar } from "../components/accounting/qb/QbCurrencyRateBar";
import {
  buildRatesByCode,
  crossRateToEntryRateEgp,
  ledgerAmountFromCross,
} from "../lib/fxCrossRate";
import { Pagination } from "../components/ui";
import {
  deleteRegisterEntry,
  exportRegister,
  fetchBankAccount,
  fetchRegister,
  filterRegisterFormTxTypes,
  type RegisterEntryRow,
  type RegisterTxTypeOption,
} from "../lib/bankAccounts";
import { deskTodayIso, last12MonthsRange } from "../lib/expenses";
import type { ImportCommitResponse } from "../lib/imports";
import { computeRegisterEntryName, mergeRegisterUnitOptions, parseUnitSelection } from "../lib/rentalUnits";
import { getApiErrorMessage } from "../lib/apiErrors";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

type RoomOption = { id: number; label: string };

export default function BankRegisterEntryPage() {
  const { accountId } = useParams();
  const [searchParams] = useSearchParams();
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
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");
  const [productServiceId, setProductServiceId] = useState("");
  const [roomSearch, setRoomSearch] = useState("");
  const [regPage, setRegPage] = useState(1);
  const [regSearch, setRegSearch] = useState("");
  const defaultRange = last12MonthsRange();
  const [dateFrom, setDateFrom] = useState(() => searchParams.get("date_from") || defaultRange.from);
  const [dateTo, setDateTo] = useState(() => searchParams.get("date_to") || defaultRange.to);
  const [formExpanded, setFormExpanded] = useState(true);
  const [visibleColumns, setVisibleColumns] = useState<Set<RegisterColumnId>>(
    () => new Set(REGISTER_COLUMNS.filter((c) => c.default).map((c) => c.id)),
  );
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [drawerRow, setDrawerRow] = useState<RegisterEntryRow | null>(null);
  const [drawerMode, setDrawerMode] = useState<"view" | "edit">("view");
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [deleteConfirmRows, setDeleteConfirmRows] = useState<RegisterEntryRow[] | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [printRows, setPrintRows] = useState<RegisterEntryRow[] | null>(null);
  const [printMeta, setPrintMeta] = useState<{ starting_balance: string; ending_balance?: string; count: number } | null>(null);
  const [printing, setPrinting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{ date?: boolean; txType?: boolean; side?: boolean; amount?: boolean }>({});
  const categoryTouchedRef = useRef(false);

  const debouncedSearch = useDebouncedValue(regSearch, 350);

  const accountQuery = useQuery({
    queryKey: ["bank-account", id],
    enabled: Number.isFinite(id),
    queryFn: () => fetchBankAccount(id, { include_balance: "false" }),
  });

  const txTypesQuery = useQuery({
    queryKey: ["bank-tx-types"],
    queryFn: async () => apiData<RegisterTxTypeOption[]>(await api.get("/api/bank-register/transaction-types/?is_active=true")),
  });

  const productsQuery = useQuery({
    queryKey: ["bank-products"],
    queryFn: async () => apiData<{ id: number; name: string }[]>(await api.get("/api/bank-register/product-services/?is_active=true")),
  });

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () =>
      apiData<{ id: number; code: string; name: string; conversion_rate_to_egp?: string }[]>(
        await api.get("/api/config/currencies/"),
      ),
    staleTime: 60_000,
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
        date_from: debouncedSearch.trim() ? undefined : dateFrom || undefined,
        date_to: debouncedSearch.trim() ? undefined : dateTo || undefined,
        ordering: "-entry_date",
      }),
  });

  const manualRegisterTxTypes = useMemo(
    () => filterRegisterFormTxTypes(txTypesQuery.data ?? []),
    [txTypesQuery.data],
  );

  const txTypeOptions = useMemo(
    () => manualRegisterTxTypes.map((t) => ({ value: String(t.id), label: t.name, kind: t.kind })),
    [manualRegisterTxTypes],
  );
  const selectedTxType = useMemo(
    () => txTypesQuery.data?.find((t) => String(t.id) === transactionTypeId),
    [transactionTypeId, txTypesQuery.data],
  );
  const isTransferType = (selectedTxType?.name || "").trim().toLowerCase() === "transfer";

  useEffect(() => {
    if (!transactionTypeId || !txTypesQuery.data) return;
    const selected = txTypesQuery.data.find((t) => String(t.id) === transactionTypeId);
    if (!selected) return;
    if (selected.kind === "expense") setSide("credit");
    else if (selected.kind === "payment") setSide("debit");
  }, [transactionTypeId, txTypesQuery.data]);

  useEffect(() => {
    categoryTouchedRef.current = false;
  }, [id]);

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
    const parsed = Number.parseFloat(amount);
    if (amount.trim() === "" || !Number.isFinite(parsed)) errors.amount = true;
    else if (parsed === 0) errors.amount = true;
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      if (parsed === 0) {
        toast.error("Amount cannot be zero.");
      } else {
        toast.error("Date, transaction type, side, and amount are required.");
      }
      return false;
    }
    if (isTransferType) {
      if (!chartAccountId) {
        toast.error("Choose the other bank/cash account in Category for a transfer.");
        return false;
      }
      if (chartAccountId === String(account?.id)) {
        toast.error("Transfer Category must be a different bank/cash account.");
        return false;
      }
    }
    return true;
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      const unitParsed = parseUnitSelection(unitValue);
      const rates = buildRatesByCode(currenciesQuery.data);
      const sameCurrency = entryCurrencyCode.toUpperCase() === accountCurrencyCode.toUpperCase();
      const entryRateEgp = sameCurrency
        ? null
        : crossRateToEntryRateEgp(exchangeRate, entryCurrencyCode, accountCurrencyCode, rates) || null;
      const payload = {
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
      };
      return apiData(await api.post(`/api/bank-accounts/${id}/register/`, payload));
    },
    onSuccess: () => {
      toast.success("Entry saved.");
      setMemo("");
      setAmount("");
      refetchRegister();
      void queryClient.invalidateQueries({ queryKey: ["expenses"] });
      void queryClient.invalidateQueries({ queryKey: ["bills"] });
      void queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
      void queryClient.invalidateQueries({ queryKey: ["transfers"] });
      void queryClient.invalidateQueries({ queryKey: ["invoice-payments"] });
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Save failed.")),
  });

  const account = accountQuery.data;
  const title = account ? `${account.code} — ${account.name}` : "Register";
  const entryCurrencyCode =
    currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.code ?? account?.currency_code ?? "EGP";
  const accountCurrencyCode = account?.currency_code ?? "EGP";

  useEffect(() => {
    if (account?.currency_id) {
      setCurrencyId(String(account.currency_id));
      setExchangeRate("");
    }
  }, [account?.currency_id]);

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

  useEffect(() => {
    if (!isTransferType) return;
    if (chartAccountId && chartAccountId === String(account?.id)) {
      setChartAccountId("");
      categoryTouchedRef.current = true;
    }
  }, [account?.id, chartAccountId, isTransferType]);

  const clearForm = () => {
    setMemo("");
    setAmount("");
    setUnitValue("");
    categoryTouchedRef.current = false;
    setChartAccountId("");
    setProductServiceId("");
    setFieldErrors({});
  };

  const printRegisterReport = useCallback(async () => {
    if (!Number.isFinite(id) || printing) return;
    setPrinting(true);
    try {
      const data = await fetchRegister(id, {
        export_all: 1,
        search: debouncedSearch,
        date_from: debouncedSearch.trim() ? undefined : dateFrom || undefined,
        date_to: debouncedSearch.trim() ? undefined : dateTo || undefined,
        ordering: "-entry_date",
      });
      setPrintRows(data.results);
      setPrintMeta({
        starting_balance: data.starting_balance,
        ending_balance: data.ending_balance,
        count: data.count ?? data.results.length,
      });
      await new Promise<void>((resolve) => {
        requestAnimationFrame(() => {
          document.body.classList.add("qb-printing-register");
          const cleanup = () => {
            document.body.classList.remove("qb-printing-register");
            setPrintRows(null);
            setPrintMeta(null);
            window.removeEventListener("afterprint", cleanup);
            resolve();
          };
          window.addEventListener("afterprint", cleanup);
          window.print();
        });
      });
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Could not prepare register for printing."));
    } finally {
      setPrinting(false);
    }
  }, [id, printing, debouncedSearch, dateFrom, dateTo]);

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

  const handleDeleteRow = (row: RegisterEntryRow) => {
    if (typeof row.id !== "number") return;
    setDeleteConfirmRows([row]);
  };

  const handleBulkDelete = () => {
    if (selectedIds.size === 0) return;
    const rows = (registerQuery.data?.results ?? []).filter(
      (r): r is RegisterEntryRow & { id: number } => typeof r.id === "number" && selectedIds.has(r.id),
    );
    if (rows.length === 0) return;
    setDeleteConfirmRows(rows);
  };

  const confirmDeleteRows = async () => {
    if (!deleteConfirmRows?.length) return;
    setBulkDeleting(true);
    try {
      for (const row of deleteConfirmRows) {
        if (typeof row.id === "number") {
          await deleteRegisterEntry(id, row.id);
        }
      }
      const count = deleteConfirmRows.length;
      toast.success(count === 1 ? "Entry deleted." : `${count} entries deleted.`);
      setSelectedIds(new Set());
      setDeleteConfirmRows(null);
      refetchRegister();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Delete failed.");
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

  const displayRows = printRows ?? registerQuery.data?.results ?? [];
  const displayStartingBalance =
    printMeta?.starting_balance ?? registerQuery.data?.starting_balance ?? account?.starting_balance ?? "0";
  const displayEndingBalance = printMeta?.ending_balance ?? registerQuery.data?.ending_balance;

  return (
    <DashboardLayout
      role="accounting_team"
      contentWidth="full"
      title={title}
      subtitle={account ? `${account.account_type_label} · ${account.currency_code}` : "Loading…"}
    >
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />

      <QbPageShell title={title} className="qb-page-compact">
        <QbCard className="mb-6 overflow-hidden p-0">
          <div className="qb-no-print">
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
              onExport={(format) =>
                void exportRegister(id, format, {
                  search: debouncedSearch,
                  date_from: debouncedSearch.trim() ? undefined : dateFrom,
                  date_to: debouncedSearch.trim() ? undefined : dateTo,
                })
              }
              onPrint={() => void printRegisterReport()}
              printing={printing}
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
            {registerQuery.data?.has_frozen_balance_rows ? (
              <div className="border-b border-amber-100 bg-amber-50 px-4 py-3 text-sm text-amber-950">
                Some imported rows are history-only and do not affect the running balance or COA grid. Re-import with{" "}
                <strong>Update Chart of Accounts balances</strong> checked to post them, or add new manual entries to
                update balance going forward.
              </div>
            ) : null}
          </div>
          <div className="qb-print-register">
            <BankRegisterPrintHeader
              accountCode={account?.code ?? ""}
              accountName={account?.name ?? title}
              accountTypeLabel={account?.account_type_label}
              dateFrom={debouncedSearch.trim() ? undefined : dateFrom}
              dateTo={debouncedSearch.trim() ? undefined : dateTo}
            />
            <BankRegisterTable
              rows={displayRows}
              startingBalance={displayStartingBalance}
              endingBalance={displayEndingBalance}
              currencyCode={account?.currency_code}
              loading={registerQuery.isLoading && !printRows}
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
                if (row.source_edit_path) {
                  navigate(row.source_edit_path);
                  return;
                }
                setDrawerRow(row);
                setDrawerMode("edit");
              }}
              onDelete={(row) => handleDeleteRow(row)}
            />
          </div>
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
              <div className="mb-4">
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
              </div>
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
                <QbChartAccountSelect
                  label={isTransferType ? "Transfer account" : "Category"}
                  value={chartAccountId}
                  accountType={isTransferType ? "cash_and_equivalents" : undefined}
                  pickerContext="register_line"
                  onChange={(value) => {
                    categoryTouchedRef.current = true;
                    setChartAccountId(value);
                  }}
                  placeholder={isTransferType ? "Select other bank/cash account..." : undefined}
                />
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
                  <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">
                    Amount ({entryCurrencyCode})
                  </label>
                  <input
                    type="number"
                    step="any"
                    value={amount}
                    onChange={(e) => setAmount(e.target.value)}
                    className={`w-full rounded-lg border px-3 py-2 text-sm ${fieldErrors.amount ? "border-rose-500 ring-2 ring-rose-100" : "border-slate-200"}`}
                  />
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
              <QbInlineFormFooter
                onCancel={() => navigate("/dashboard/accounting-team/bank-accounts")}
                onClear={clearForm}
                onPrint={() => void printRegisterReport()}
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
        currencyCode={account?.currency_code}
        accountCurrencyId={account?.currency_id}
        onClose={() => setDrawerRow(null)}
        onSaved={refetchRegister}
      />

      <RegisterEntryDeleteModal
        open={deleteConfirmRows !== null && deleteConfirmRows.length > 0}
        rows={deleteConfirmRows ?? []}
        currencyCode={account?.currency_code}
        onClose={() => setDeleteConfirmRows(null)}
        onConfirm={() => void confirmDeleteRows()}
        deleting={bulkDeleting}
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
