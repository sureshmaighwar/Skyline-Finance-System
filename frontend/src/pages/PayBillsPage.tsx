import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import { QbAccountSelect } from "../components/accounting/qb/QbAccountSelect";
import { QbTableState } from "../components/accounting/qb/QbTableState";
import { QbCurrencyRateBar } from "../components/accounting/qb/QbCurrencyRateBar";
import { QbDocumentFooter } from "../components/accounting/qb/QbDocumentFooter";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbDatePicker, QbPageShell } from "../components/expenses/qb/QbShell";
import { Pagination } from "../components/ui";
import { createBillPayment, fetchPayBills, fetchSupplier, type PayBillRow } from "../lib/accountingDocs";
import { deskTodayIso, last12MonthsRange } from "../lib/expenses";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import { formatAccountingMoney } from "../lib/utils";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function PayBillsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const supplierFilterId = searchParams.get("supplier") || "";
  const defaultRange = last12MonthsRange();

  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState(defaultRange.from);
  const [dateTo, setDateTo] = useState(defaultRange.to);
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(20);
  const [paymentAccountId, setPaymentAccountId] = useState("");
  const [paymentDate, setPaymentDate] = useState(deskTodayIso());
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [payments, setPayments] = useState<Record<number, string>>({});

  const debouncedSearch = useDebouncedValue(search, 350);

  const supplierQuery = useQuery({
    queryKey: ["supplier", supplierFilterId],
    queryFn: () => fetchSupplier(Number(supplierFilterId)),
    enabled: Boolean(supplierFilterId) && Number.isFinite(Number(supplierFilterId)),
  });

  useEffect(() => {
    if (supplierQuery.data?.currency_id) {
      setCurrencyId(String(supplierQuery.data.currency_id));
    }
  }, [supplierQuery.data?.currency_id]);

  const listQuery = useQuery({
    queryKey: [
      "pay-bills",
      debouncedSearch,
      dateFrom,
      dateTo,
      page,
      limit,
      currencyId,
      paymentAccountId,
      supplierFilterId,
    ],
    queryFn: () =>
      fetchPayBills({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        page,
        limit,
        currency_id: currencyId || undefined,
        payment_account_id: paymentAccountId || undefined,
        supplier_id: supplierFilterId || undefined,
      }),
    placeholderData: keepPreviousData,
    enabled: Boolean(currencyId),
  });

  const rows = listQuery.data?.results ?? [];
  const showBillRows = Boolean(currencyId) && !listQuery.isLoading && !listQuery.isError && rows.length > 0;
  const currencyCode = supplierQuery.data?.currency_code || "EGP";

  const totalPayment = useMemo(() => {
    let sum = 0;
    for (const row of rows) {
      if (!selected.has(row.id)) continue;
      sum += Number.parseFloat(payments[row.id] ?? row.payment ?? row.open_balance) || 0;
    }
    return sum;
  }, [rows, selected, payments]);

  const pageTotals = useMemo(() => {
    let open = 0;
    let pay = 0;
    for (const row of rows) {
      open += Number.parseFloat(row.open_balance) || 0;
      pay += Number.parseFloat(payments[row.id] ?? row.payment) || 0;
    }
    return { open, pay };
  }, [rows, payments]);

  const saveMutation = useMutation({
    mutationFn: () =>
      createBillPayment({
        payment_account_id: Number(paymentAccountId),
        payment_date: paymentDate,
        currency_id: Number(currencyId),
        exchange_rate: exchangeRate || "1",
        lines: [...selected].map((billId) => ({
          bill_id: billId,
          payment_amount: payments[billId] ?? rows.find((r) => r.id === billId)?.open_balance ?? "0",
        })),
      }),
    onSuccess: () => {
      toast.success("Bill payment saved.");
      setSelected(new Set());
      void queryClient.invalidateQueries({ queryKey: ["pay-bills"] });
      void queryClient.invalidateQueries({ queryKey: ["bills"] });
      void queryClient.invalidateQueries({ queryKey: ["suppliers-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["suppliers"] });
      void queryClient.invalidateQueries({ queryKey: ["supplier-transactions"] });
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Payment failed."),
  });

  const toggleRow = (id: number) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Pay Bills" subtitle="Pay open supplier bills from a bank account.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/suppliers" />
      <QbPageShell
        title="Pay Bills"
        className="qb-page-compact"
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              className="rounded border border-slate-200 px-3 py-2 text-sm hover:bg-slate-50"
              onClick={() => navigate("/dashboard/accounting-team/bill-payments/history")}
            >
              Payment history
            </button>
            <div className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-right shadow-sm">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Total payment amount</p>
              <p className="text-2xl font-semibold tabular-nums text-slate-900">
                {formatAccountingMoney(String(totalPayment.toFixed(2)), currencyCode)}
              </p>
              <p className="text-xs text-slate-500">{selected.size} bill(s) selected</p>
            </div>
          </div>
        }
      >
        {supplierFilterId && supplierQuery.data ? (
          <div className="mb-4 rounded-lg border border-sky-100 bg-sky-50/70 px-4 py-3 text-sm text-slate-700">
            Showing open bills for{" "}
            <span className="font-semibold text-slate-900">{supplierQuery.data.display_name}</span>
            {" · "}
            <button
              type="button"
              className="text-sky-700 font-semibold hover:underline"
              onClick={() => navigate(`/dashboard/accounting-team/suppliers/${supplierFilterId}/transactions`)}
            >
              Back to supplier
            </button>
          </div>
        ) : null}

        <QbCard className="mb-4 border-sky-100 bg-sky-50/50 p-4">
          <h3 className="text-sm font-semibold text-slate-800">How to pay bills</h3>
          <ol className="mt-2 grid gap-1 text-sm text-slate-600 sm:grid-cols-2">
            <li>1. Select payment currency</li>
            <li>2. Choose a payment account in the same currency</li>
            <li>3. Check bills and enter payment amounts</li>
            <li>4. Save payment</li>
          </ol>
        </QbCard>

        <QbCard className="mb-4 p-4">
          <div className="grid gap-4 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <QbCurrencyRateBar
                currencyId={currencyId}
                onCurrencyChange={(nextId) => {
                  setCurrencyId(nextId);
                  setExchangeRate("");
                  setPaymentAccountId("");
                  setPage(1);
                }}
                exchangeRate={exchangeRate}
                onExchangeRateChange={setExchangeRate}
              />
            </div>
            <div className="lg:col-span-3">
              <QbAccountSelect
                label="Payment account *"
                value={paymentAccountId}
                onChange={setPaymentAccountId}
                accountType="cash_and_equivalents"
                pickerContext="expense_payment"
                currencyId={currencyId || undefined}
                showBalance
                error={Boolean(currencyId) && !paymentAccountId}
                disabled={!currencyId}
              />
            </div>
            <div className="lg:col-span-4">
              <QbDatePicker label="Payment date" value={paymentDate} onChange={setPaymentDate} />
            </div>
          </div>
          <div className="mt-4 grid gap-4 border-t border-slate-100 pt-4 lg:grid-cols-12">
            <div className="lg:col-span-3">
              <QbDatePicker label="Bill date from" value={dateFrom} onChange={(v) => { setDateFrom(v); setPage(1); }} />
            </div>
            <div className="lg:col-span-3">
              <QbDatePicker label="Bill date to" value={dateTo} onChange={(v) => { setDateTo(v); setPage(1); }} />
            </div>
            <div className="lg:col-span-6">
              <label className="mb-1 block text-xs font-medium text-slate-600">Search payee or ref</label>
              <input
                value={search}
                onChange={(e) => { setSearch(e.target.value); setPage(1); }}
                placeholder="Filter by supplier name or bill number…"
                className="qb-input h-[38px] w-full rounded border border-[var(--qb-border)] px-3 text-sm"
              />
            </div>
          </div>
        </QbCard>

        <QbCard className="overflow-hidden">
          {!currencyId ? (
            <div className="flex flex-col items-center px-6 py-16 text-center">
              <p className="text-base font-medium text-slate-700">Select a currency to load open bills</p>
              <p className="mt-1 max-w-md text-sm text-slate-500">
                Choose the bill currency first, then pick a bank account in that currency to pay from.
              </p>
              <button
                type="button"
                className="qb-btn-primary mt-6 rounded px-4 py-2 text-sm font-semibold"
                onClick={() => navigate("/dashboard/accounting-team/bills/new")}
              >
                Enter new bill
              </button>
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead className="sticky top-0 z-10 border-b bg-slate-50 text-[11px] uppercase text-slate-500">
                    <tr>
                      <th className="w-10 px-3 py-2.5" />
                      <th className="px-3 py-2.5 text-left">Payee</th>
                      <th className="px-3 py-2.5 text-left">Ref no.</th>
                      <th className="px-3 py-2.5 text-left">Due date</th>
                      <th className="px-3 py-2.5 text-left">Status</th>
                      <th className="px-3 py-2.5 text-right">Open balance</th>
                      <th className="px-3 py-2.5 text-right">Payment</th>
                    </tr>
                  </thead>
                  <tbody>
                    <QbTableState
                      colSpan={7}
                      isLoading={listQuery.isLoading && !listQuery.data}
                      isError={listQuery.isError}
                      isEmpty={!listQuery.isLoading && rows.length === 0}
                      emptyTitle="No open bills for this currency"
                      onRetry={() => void listQuery.refetch()}
                      emptyAction={
                        <button
                          type="button"
                          className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold"
                          onClick={() => navigate("/dashboard/accounting-team/bills/new")}
                        >
                          Enter new bill
                        </button>
                      }
                    />
                    {showBillRows
                      ? rows.map((row: PayBillRow, index: number) => (
                          <tr
                            key={row.id}
                            className={`cursor-pointer border-b hover:bg-sky-50/60 ${index % 2 === 1 ? "bg-slate-50/40" : ""}`}
                            onClick={() => navigate(`/dashboard/accounting-team/bills/${row.id}`)}
                          >
                            <td className="px-3 py-2.5" onClick={(e) => e.stopPropagation()}>
                              <input type="checkbox" checked={selected.has(row.id)} onChange={() => toggleRow(row.id)} />
                            </td>
                            <td className="px-3 py-2.5 font-medium text-slate-900">{row.supplier_label}</td>
                            <td className="px-3 py-2.5">{row.ref_no}</td>
                            <td className="px-3 py-2.5 tabular-nums">{row.due_date || "—"}</td>
                            <td className="px-3 py-2.5">
                              <span
                                className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                                  row.status === "overdue" ? "bg-rose-100 text-rose-800" : "bg-slate-100 text-slate-700"
                                }`}
                              >
                                {row.status}
                              </span>
                            </td>
                            <td className="px-3 py-2.5 text-right tabular-nums">{row.open_balance}</td>
                            <td className="px-3 py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                              <input
                                type="number"
                                step="0.01"
                                className="h-[34px] w-28 rounded border border-[var(--qb-border)] px-2 text-right text-sm"
                                value={payments[row.id] ?? row.payment ?? row.open_balance}
                                onChange={(e) => setPayments((prev) => ({ ...prev, [row.id]: e.target.value }))}
                              />
                            </td>
                          </tr>
                        ))
                      : null}
                  </tbody>
                  {showBillRows ? (
                    <tfoot className="border-t bg-slate-50 font-semibold">
                      <tr>
                        <td colSpan={5} className="px-3 py-2.5 text-right text-xs uppercase text-slate-500">
                          Page totals
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{pageTotals.open.toFixed(2)}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums">{pageTotals.pay.toFixed(2)}</td>
                      </tr>
                    </tfoot>
                  ) : null}
                </table>
              </div>
              <div className="flex flex-col gap-2 border-t px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                <select value={limit} onChange={(e) => setLimit(Number(e.target.value))} className="rounded border px-2 py-1 text-sm">
                  {[10, 20, 50, 100].map((n) => (
                    <option key={n} value={n}>
                      {n} / page
                    </option>
                  ))}
                </select>
                <Pagination page={page} totalPages={Math.max(1, listQuery.data?.total_pages ?? 1)} onPageChange={setPage} />
              </div>
            </>
          )}
          <QbDocumentFooter
            onCancel={() =>
              navigate(
                supplierFilterId
                  ? `/dashboard/accounting-team/suppliers/${supplierFilterId}/transactions`
                  : "/dashboard/accounting-team/suppliers",
              )
            }
            onSave={() => {
              if (!paymentAccountId) {
                toast.error("Payment account is required.");
                return;
              }
              if (selected.size === 0) {
                toast.error("Select at least one bill.");
                return;
              }
              saveMutation.mutate();
            }}
            onSaveAndClose={() => {
              if (!paymentAccountId || selected.size === 0) {
                toast.error("Payment account and bill selection required.");
                return;
              }
              saveMutation.mutate(undefined, {
                onSuccess: () =>
                  navigate(
                    supplierFilterId
                      ? `/dashboard/accounting-team/suppliers/${supplierFilterId}/transactions`
                      : "/dashboard/accounting-team/suppliers",
                  ),
              });
            }}
            saving={saveMutation.isPending}
            saveLabel="Save payment"
          />
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
