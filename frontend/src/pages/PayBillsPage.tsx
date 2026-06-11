import { useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import { QbAccountSelect } from "../components/accounting/qb/QbAccountSelect";
import { QbTableState } from "../components/accounting/qb/QbTableState";
import { QbCurrencyRateBar } from "../components/accounting/qb/QbCurrencyRateBar";
import { QbDocumentFooter } from "../components/accounting/qb/QbDocumentFooter";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbDatePicker, QbPageShell } from "../components/expenses/qb/QbShell";
import { Pagination } from "../components/ui";
import { createBillPayment, fetchPayBills, type PayBillRow } from "../lib/accountingDocs";
import { deskTodayIso, last12MonthsRange } from "../lib/expenses";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function PayBillsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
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

  const listQuery = useQuery({
    queryKey: ["pay-bills", debouncedSearch, dateFrom, dateTo, page, limit, currencyId, paymentAccountId],
    queryFn: () =>
      fetchPayBills({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        page,
        limit,
        currency_id: currencyId || undefined,
        payment_account_id: paymentAccountId || undefined,
      }),
    placeholderData: keepPreviousData,
    enabled: Boolean(currencyId),
  });

  const rows = listQuery.data?.results ?? [];
  const showBillRows = Boolean(currencyId) && !listQuery.isLoading && !listQuery.isError && rows.length > 0;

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
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />
      <QbPageShell
        title="Pay Bills"
        className="qb-page-compact"
        actions={
          <div className="text-right">
            <p className="text-xs uppercase text-slate-500">Total payment amount</p>
            <p className="text-2xl font-semibold tabular-nums">{totalPayment.toFixed(2)}</p>
          </div>
        }
      >
        <QbCard className="mb-4 p-4">
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            <QbAccountSelect label="Payment account *" value={paymentAccountId} onChange={setPaymentAccountId} accountType="cash_and_equivalents" showBalance error={!paymentAccountId} />
            <QbDatePicker label="Payment date" value={paymentDate} onChange={setPaymentDate} />
            <div className="md:col-span-2">
              <QbCurrencyRateBar
                currencyId={currencyId}
                onCurrencyChange={(nextId) => {
                  setCurrencyId(nextId);
                  setExchangeRate("");
                  setPage(1);
                }}
                exchangeRate={exchangeRate}
                onExchangeRateChange={setExchangeRate}
              />
            </div>
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search payee or ref…"
              className="qb-input rounded border px-3 py-2 text-sm lg:col-span-2"
            />
          </div>
        </QbCard>
        <QbCard className="overflow-hidden">
          {!currencyId ? (
            <div className="px-4 py-12 text-center text-slate-500">
              <p>Select a currency to load open bills.</p>
              <button type="button" className="qb-btn-primary mt-4 rounded px-4 py-2 text-sm" onClick={() => navigate("/dashboard/accounting-team/bills/new")}>
                Enter new bill
              </button>
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead className="border-b text-[11px] uppercase text-slate-500">
                    <tr>
                      <th className="w-10 px-3 py-2" />
                      <th className="px-3 py-2 text-left">Payee</th>
                      <th className="px-3 py-2 text-left">Ref No.</th>
                      <th className="px-3 py-2 text-left">Due Date</th>
                      <th className="px-3 py-2 text-left">Status</th>
                      <th className="px-3 py-2 text-right">Open Balance</th>
                      <th className="px-3 py-2 text-right">Payment</th>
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
                        <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm" onClick={() => navigate("/dashboard/accounting-team/bills/new")}>
                          Enter new bill
                        </button>
                      }
                    />
                    {showBillRows
                      ? rows.map((row: PayBillRow) => (
                      <tr
                        key={row.id}
                        className="cursor-pointer border-b hover:bg-sky-50/60"
                        onClick={() => navigate(`/dashboard/accounting-team/bills/${row.id}`)}
                      >
                        <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                          <input type="checkbox" checked={selected.has(row.id)} onChange={() => toggleRow(row.id)} />
                        </td>
                        <td className="px-3 py-2">{row.supplier_label}</td>
                        <td className="px-3 py-2">{row.ref_no}</td>
                        <td className="px-3 py-2">{row.due_date}</td>
                        <td className="px-3 py-2">
                          <span className={`rounded-full px-2 py-0.5 text-xs ${row.status === "overdue" ? "bg-rose-100 text-rose-800" : "bg-slate-100 text-slate-700"}`}>
                            {row.status}
                          </span>
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums">{row.open_balance}</td>
                        <td className="px-3 py-2 text-right" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="number"
                            step="0.01"
                            className="w-28 rounded border px-2 py-1 text-right text-sm"
                            value={payments[row.id] ?? row.payment ?? row.open_balance}
                            onChange={(e) => setPayments((prev) => ({ ...prev, [row.id]: e.target.value }))}
                          />
                        </td>
                      </tr>
                    ))
                      : null}
                  </tbody>
                  <tfoot className="border-t bg-slate-50 font-semibold">
                    <tr>
                      <td colSpan={5} className="px-3 py-2 text-right text-xs uppercase text-slate-500">
                        Page totals
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">{pageTotals.open.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{pageTotals.pay.toFixed(2)}</td>
                    </tr>
                  </tfoot>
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
            onCancel={() => navigate("/dashboard/accounting-team/bank-accounts")}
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
              saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/bank-accounts") });
            }}
            saving={saveMutation.isPending}
            saveLabel="Save payment"
          />
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
