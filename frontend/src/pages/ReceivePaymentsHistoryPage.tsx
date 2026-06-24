import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { QbListFooterMeta } from "../components/accounting/qb/QbListFooterMeta";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { deleteInvoicePayment, fetchReceivePayments, type ReceivePaymentListRow } from "../lib/invoices";
import { getApiErrorMessage } from "../lib/apiErrors";
import { formatExpenseMoney, last12MonthsRange } from "../lib/expenses";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-invoices.css";

export default function ReceivePaymentsHistoryPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const defaultRange = last12MonthsRange();

  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState(defaultRange.from);
  const [dateTo, setDateTo] = useState(defaultRange.to);
  const [page, setPage] = useState(1);
  const [deleteTarget, setDeleteTarget] = useState<ReceivePaymentListRow | null>(null);
  const listLimit = 20;
  const debouncedSearch = useDebouncedValue(search, 350);

  const listQuery = useQuery({
    queryKey: ["receive-payments-history", debouncedSearch, dateFrom, dateTo, page],
    queryFn: () =>
      fetchReceivePayments({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        page,
        limit: listLimit,
      }),
    placeholderData: keepPreviousData,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteInvoicePayment,
    onSuccess: () => {
      toast.success("Receive payment deleted.");
      setDeleteTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["receive-payments-history"] });
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  const rows = listQuery.data?.results ?? [];

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Receive payments" subtitle="Payment history">
      <QbBackButton fallbackPath="/dashboard/accounting-team/receive-payments" />
      <QbPageShell
        title="Receive payment history"
        className="qb-page-compact"
        actions={
          <button
            type="button"
            className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold"
            onClick={() => navigate("/dashboard/accounting-team/receive-payments")}
          >
            New receive payment
          </button>
        }
      >
        <QbCard className="overflow-hidden">
          <QbDocumentListShell
            colSpan={7}
            isLoading={listQuery.isLoading && !listQuery.data}
            isError={listQuery.isError}
            isEmpty={!listQuery.isLoading && rows.length === 0}
            emptyTitle="No receive payments yet"
            onRetry={() => void listQuery.refetch()}
            page={page}
            totalPages={listQuery.data?.total_pages ?? 1}
            onPageChange={setPage}
            footerExtra={
              <QbListFooterMeta page={page} limit={listLimit} totalCount={listQuery.data?.count ?? 0} itemLabel="payment" />
            }
            toolbar={
              <>
                <input
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Search payments…"
                  className="qb-input min-w-[220px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
                />
                <input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
                <input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
              </>
            }
            header={
              <thead className="border-b text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3 text-left font-semibold">Date</th>
                  <th className="px-4 py-3 text-left font-semibold">Ref no.</th>
                  <th className="px-4 py-3 text-left font-semibold">Customer</th>
                  <th className="px-4 py-3 text-left font-semibold">Deposit account</th>
                  <th className="px-4 py-3 text-right font-semibold">Amount</th>
                  <th className="px-4 py-3 text-left font-semibold">Memo</th>
                  <th className="px-4 py-3 text-left font-semibold">Actions</th>
                </tr>
              </thead>
            }
            rows={
              <>
                {rows.map((row) => (
                  <tr key={row.id} className="border-b hover:bg-sky-50/60">
                    <td className="px-4 py-3">{row.payment_date}</td>
                    <td className="px-4 py-3">{row.reference_no || "—"}</td>
                    <td className="px-4 py-3">{row.customer_label}</td>
                    <td className="px-4 py-3">{row.deposit_account_label}</td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      {formatExpenseMoney(row.amount_received, row.currency_code ?? "EGP")}
                    </td>
                    <td className="max-w-[200px] truncate px-4 py-3">{row.memo || "—"}</td>
                    <td className="px-4 py-3">
                      <button type="button" className="text-rose-600 text-xs font-semibold" onClick={() => setDeleteTarget(row)}>
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </>
            }
          />
        </QbCard>
      </QbPageShell>
      <ConfirmDialog
        open={deleteTarget !== null}
        title={deleteTarget ? `Delete receive payment #${deleteTarget.reference_no || deleteTarget.id}?` : "Delete payment?"}
        description="This removes the payment, unapplies invoice amounts, and clears related register rows."
        loading={deleteMutation.isPending}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
      />
    </DashboardLayout>
  );
}
