import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { RefreshCw, Search, Trash2 } from "lucide-react";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout } from "../components/dashboard-layout";
import { Badge, Button, Card, DataTable, EmptyState, Field, Input, Pagination, SectionHeader, SkeletonRows } from "../components/ui";
import { formatDateTime } from "../components/payment-clearance";
import { getApiErrorMessage } from "../lib/apiErrors";
import { formatAccountingMoney } from "../lib/utils";
import { useDebouncedValue } from "../lib/useDebouncedValue";

type DeletedTransactionRow = {
  id: number;
  reservation_id: number | null;
  room: string;
  room_number: string;
  amount: string;
  currency_code: string;
  payment_method: string;
  payment_reference: string;
  transaction_type: string;
  processed_at: string | null;
  created_by: string;
  deleted_at: string | null;
  deleted_by: string;
  deleted_role: string;
  delete_reason: string;
  previous_status: string;
  next_status: string;
  notes: string;
};

type DeletedTransactionResponse = {
  count: number;
  page: number;
  limit: number;
  total_pages: number;
  results: DeletedTransactionRow[];
};

function roleLabel(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

export default function DeletedTransactionsPage() {
  const [search, setSearch] = useState("");
  const [reservationId, setReservationId] = useState("");
  const [method, setMethod] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);
  const limit = 20;
  const debouncedSearch = useDebouncedValue(search, 350);

  const query = useQuery({
    queryKey: ["deleted-transactions", debouncedSearch, reservationId, method, dateFrom, dateTo, page],
    queryFn: async () =>
      apiData<DeletedTransactionResponse>(
        await api.get("/api/transactions/deleted/", {
          params: {
            search: debouncedSearch || undefined,
            reservation_id: reservationId || undefined,
            method: method || undefined,
            date_from: dateFrom || undefined,
            date_to: dateTo || undefined,
            page,
            limit,
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });

  const rows = query.data?.results ?? [];
  const totalPages = query.data?.total_pages ?? 1;
  const hasFilters = Boolean(search || reservationId || method || dateFrom || dateTo);

  const clearFilters = () => {
    setSearch("");
    setReservationId("");
    setMethod("");
    setDateFrom("");
    setDateTo("");
    setPage(1);
  };

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Deleted transactions" subtitle="Recently deleted payment audit log">
      <Card className="overflow-hidden">
        <SectionHeader
          title="Deleted payment transactions"
          description="Review soft-deleted payment records, deletion reasons, and the user who performed the action."
          action={
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => void query.refetch()}>
              <RefreshCw className="h-4 w-4" />
              Refresh
            </Button>
          }
        />

        <div className="grid gap-3 border-b border-slate-200 px-4 pb-4 sm:px-6 lg:grid-cols-[minmax(0,1.2fr)_160px_160px_150px_150px_auto] lg:items-end">
          <Field label="Search">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <Input
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPage(1);
                }}
                className="pl-10"
                placeholder="Transaction, room, reference, user..."
              />
            </div>
          </Field>
          <Field label="Reservation">
            <Input
              value={reservationId}
              onChange={(event) => {
                setReservationId(event.target.value.replace(/\D/g, ""));
                setPage(1);
              }}
              inputMode="numeric"
              placeholder="ID"
            />
          </Field>
          <Field label="Method">
            <Input
              value={method}
              onChange={(event) => {
                setMethod(event.target.value);
                setPage(1);
              }}
              placeholder="Cash, Visa..."
            />
          </Field>
          <Field label="Deleted from">
            <Input type="date" value={dateFrom} onChange={(event) => { setDateFrom(event.target.value); setPage(1); }} />
          </Field>
          <Field label="Deleted to">
            <Input type="date" value={dateTo} onChange={(event) => { setDateTo(event.target.value); setPage(1); }} />
          </Field>
          <Button variant="ghost" className="border border-slate-200 bg-white" onClick={clearFilters} disabled={!hasFilters}>
            Clear
          </Button>
        </div>

        <div className="p-4 sm:p-6">
          {query.isLoading && !query.data ? (
            <SkeletonRows rows={6} />
          ) : query.isError ? (
            <EmptyState
              title="Deleted transactions could not load"
              description={getApiErrorMessage(query.error, "Please try again.")}
              action={
                <Button variant="secondary" onClick={() => void query.refetch()}>
                  Retry
                </Button>
              }
            />
          ) : rows.length === 0 ? (
            <EmptyState
              title="No deleted transactions found"
              description={hasFilters ? "Adjust the filters to widen the audit search." : "Deleted payment transactions will appear here."}
            />
          ) : (
            <>
              <DataTable
                stickyHeader
                scrollClassName="max-h-[68vh]"
                columns={["Deleted", "Transaction", "Reservation", "Room", "Amount", "Method", "Deleted by", "Reason"]}
                columnKeys={["deleted", "transaction", "reservation", "room", "amount", "method", "deleted_by", "reason"]}
              >
                {rows.map((row) => (
                  <tr key={row.id} className="border-b border-slate-100 align-top hover:bg-slate-50">
                    <td className="whitespace-nowrap px-4 py-3 text-slate-700">{formatDateTime(row.deleted_at)}</td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <div className="font-semibold text-slate-900">#{row.id}</div>
                      <div className="text-xs text-slate-500">{row.transaction_type || row.payment_reference || "Payment"}</div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-700">{row.reservation_id ? `#${row.reservation_id}` : "-"}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-700">{row.room || row.room_number || "-"}</td>
                    <td className="whitespace-nowrap px-4 py-3 font-semibold text-slate-900">
                      {formatAccountingMoney(row.amount, row.currency_code)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <Badge>{row.payment_method || "-"}</Badge>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <div className="text-slate-900">{row.deleted_by || "-"}</div>
                      {row.deleted_role ? <div className="text-xs text-slate-500">{roleLabel(row.deleted_role)}</div> : null}
                    </td>
                    <td className="min-w-[260px] max-w-[420px] px-4 py-3">
                      <div className="flex items-start gap-2 text-slate-700">
                        <Trash2 className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" />
                        <span className="line-clamp-3">{row.delete_reason || row.notes || "-"}</span>
                      </div>
                    </td>
                  </tr>
                ))}
              </DataTable>
              <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-sm text-slate-500">
                  Showing {rows.length} of {query.data?.count ?? 0} deleted transaction{(query.data?.count ?? 0) === 1 ? "" : "s"}
                </p>
                <Pagination page={page} totalPages={totalPages} onPageChange={setPage} />
              </div>
            </>
          )}
        </div>
      </Card>
    </DashboardLayout>
  );
}
