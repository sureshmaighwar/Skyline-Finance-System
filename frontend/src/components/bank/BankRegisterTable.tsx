import { Eye, ExternalLink, Pencil, Trash2 } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { formatBankMoney, formatRegisterAmountDisplay, formatRegisterExchangeRate, type RegisterEntryRow } from "../../lib/bankAccounts";
import type { RegisterColumnId } from "./BankRegisterToolbar";

function RegisterAmountCell({
  row,
  currencyCode,
  ledgerAmount,
}: {
  row: RegisterEntryRow;
  currencyCode: string;
  ledgerAmount?: string;
}) {
  const display = formatRegisterAmountDisplay(row, currencyCode, ledgerAmount);
  if (!display.secondary) {
    return <span>{display.primary}</span>;
  }
  return (
    <div className="flex flex-col items-end leading-tight">
      <span>{display.primary}</span>
      <span className="text-xs text-slate-500">{display.secondary}</span>
    </div>
  );
}

type BankRegisterTableProps = {
  rows: RegisterEntryRow[];
  startingBalance: string;
  endingBalance?: string;
  currencyCode?: string;
  loading?: boolean;
  error?: string | null;
  visibleColumns: Set<RegisterColumnId>;
  selectedIds: Set<number>;
  onToggleSelect: (id: number) => void;
  onToggleSelectAll: (ids: number[]) => void;
  onView: (row: RegisterEntryRow) => void;
  onEdit: (row: RegisterEntryRow) => void;
  onDelete: (row: RegisterEntryRow) => void;
};

function rowCanEdit(row: RegisterEntryRow): boolean {
  if (row.can_edit === true && typeof row.id === "number") return true;
  return row.source === "manual" && row.editable !== false && typeof row.id === "number";
}

function rowCanDelete(row: RegisterEntryRow): boolean {
  if (row.can_delete === true && typeof row.id === "number") return true;
  return row.source === "manual" && row.editable !== false && typeof row.id === "number";
}

const REGISTER_SOURCE_LABELS: Record<string, { label: string; className: string }> = {
  manual: { label: "Manual", className: "bg-sky-100 text-sky-800" },
  receptionist: { label: "Receptionist", className: "bg-amber-100 text-amber-900" },
  bill_payment: { label: "Bill Payment", className: "bg-violet-100 text-violet-900" },
  bill: { label: "Bill", className: "bg-orange-100 text-orange-900" },
  invoice: { label: "Invoice", className: "bg-rose-100 text-rose-900" },
  expense: { label: "Expense", className: "bg-emerald-100 text-emerald-900" },
  journal: { label: "Journal", className: "bg-indigo-100 text-indigo-900" },
  transfer: { label: "Transfer", className: "bg-cyan-100 text-cyan-900" },
  invoice_payment: { label: "Invoice Payment", className: "bg-teal-100 text-teal-900" },
};

function registerSourceDisplay(source: string | undefined): { label: string; className: string } {
  if (!source) return { label: "System", className: "bg-slate-100 text-slate-800" };
  return REGISTER_SOURCE_LABELS[source] ?? { label: source.replace(/_/g, " "), className: "bg-slate-100 text-slate-800" };
}

function cell(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const text = String(value).trim();
  return text || "—";
}

export function BankRegisterTable({
  rows,
  startingBalance: _startingBalance,
  endingBalance: _endingBalance,
  currencyCode = "EGP",
  loading,
  error,
  visibleColumns,
  selectedIds,
  onToggleSelect,
  onToggleSelectAll,
  onView,
  onEdit,
  onDelete,
}: BankRegisterTableProps) {
  const navigate = useNavigate();
  const deletableIds = rows.filter(rowCanDelete).map((r) => r.id as number);
  const allDeletableSelected = deletableIds.length > 0 && deletableIds.every((id) => selectedIds.has(id));
  const col = (id: RegisterColumnId) => visibleColumns.has(id);

  return (
    <div className="qb-register-table-wrap">
      {error ? (
        <p className="mx-4 mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</p>
      ) : null}
      <div className="overflow-x-auto border-t border-[var(--qb-border,#d4d7dc)]">
        <table className="qb-register-table min-w-[1400px] w-full text-left text-sm">
          <thead className="text-[11px] uppercase tracking-wide text-slate-700">
            <tr>
              <th className="qb-no-print w-10 px-3 py-2">
                <input
                  type="checkbox"
                  checked={allDeletableSelected}
                  onChange={() => onToggleSelectAll(deletableIds)}
                  aria-label="Select all deletable rows"
                />
              </th>
              <th className="px-3 py-2 font-semibold">Date</th>
              <th className="px-3 py-2 font-semibold">Transaction Type</th>
              {col("ref_no") ? <th className="px-3 py-2 font-semibold">No.</th> : null}
              {col("supplier") ? <th className="px-3 py-2 font-semibold">Supplier</th> : null}
              {col("customer") ? <th className="px-3 py-2 font-semibold">Customer</th> : null}
              {col("unit") ? <th className="px-3 py-2 font-semibold">Unit</th> : null}
              {col("recorded_at") ? <th className="px-3 py-2 font-semibold">Recorded At</th> : null}
              {col("name") ? <th className="px-3 py-2 font-semibold">Name</th> : null}
              {col("memo") ? <th className="px-3 py-2 font-semibold">Memo/Description</th> : null}
              {col("category") ? <th className="px-3 py-2 font-semibold">Category / Split</th> : null}
              {col("product") ? <th className="px-3 py-2 font-semibold">Product/Service</th> : null}
              {col("project") ? <th className="px-3 py-2 font-semibold">Project</th> : null}
              {col("quantity") ? <th className="px-3 py-2 font-semibold">Qty</th> : null}
              {col("rate") ? <th className="px-3 py-2 font-semibold">Rate</th> : null}
              {col("sales_rep") ? <th className="px-3 py-2 font-semibold">Sales Rep</th> : null}
              {col("service_date") ? <th className="px-3 py-2 font-semibold">Service Date</th> : null}
              {col("tax_code") ? <th className="px-3 py-2 font-semibold">Tax Code</th> : null}
              {col("tax_amount") ? <th className="px-3 py-2 font-semibold">Tax Amount</th> : null}
              {col("bill_nos") ? <th className="px-3 py-2 font-semibold">Bill No.</th> : null}
              {col("invoice_no") ? <th className="px-3 py-2 font-semibold">Invoice No.</th> : null}
              {col("attachments") ? <th className="px-3 py-2 font-semibold">Files</th> : null}
              {col("source") ? <th className="px-3 py-2 font-semibold">Source</th> : null}
              {col("linked_doc") ? <th className="px-3 py-2 font-semibold">Linked document</th> : null}
              {col("debit") ? <th className="px-3 py-2 font-semibold text-right">Debit</th> : null}
              {col("credit") ? <th className="px-3 py-2 font-semibold text-right">Credit</th> : null}
              {col("amount") ? <th className="px-3 py-2 font-semibold text-right">Amount</th> : null}
              {col("balance") ? <th className="px-3 py-2 font-semibold text-right">Balance</th> : null}
              <th className="qb-no-print px-3 py-2 font-semibold">Actions</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={30} className="px-4 py-8 text-center text-slate-400">
                  Loading register…
                </td>
              </tr>
            ) : rows.length === 0 ? (
              <tr>
                <td colSpan={30} className="px-4 py-8 text-center text-slate-400">
                  No register entries yet.
                </td>
              </tr>
            ) : (
              rows.map((row) => {
                const canEdit = rowCanEdit(row);
                const canDelete = rowCanDelete(row);
                const rowId = typeof row.id === "number" ? row.id : null;
                const src = registerSourceDisplay(row.source);
                const linkedPath = row.linked_doc_path || row.source_edit_path;
                return (
                  <tr key={String(row.id)} className="border-t border-slate-200">
                    <td className="qb-no-print px-3 py-2">
                      {canDelete && rowId != null ? (
                        <input
                          type="checkbox"
                          checked={selectedIds.has(rowId)}
                          onChange={() => onToggleSelect(rowId)}
                          aria-label={`Select row ${rowId}`}
                        />
                      ) : null}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">{row.entry_date}</td>
                    <td className="px-3 py-2">{row.transaction_type}</td>
                    {col("ref_no") ? <td className="px-3 py-2">{cell(row.ref_no)}</td> : null}
                    {col("supplier") ? <td className="px-3 py-2">{cell(row.supplier_label)}</td> : null}
                    {col("customer") ? <td className="px-3 py-2">{cell(row.customer_label)}</td> : null}
                    {col("unit") ? <td className="px-3 py-2">{cell(row.unit_label)}</td> : null}
                    {col("recorded_at") ? (
                      <td className="px-3 py-2 whitespace-nowrap text-xs text-slate-600">
                        {row.recorded_at ? new Date(row.recorded_at).toLocaleString() : "—"}
                      </td>
                    ) : null}
                    {col("name") ? <td className="px-3 py-2">{row.name || "—"}</td> : null}
                    {col("memo") ? (
                      <td className="px-3 py-2 max-w-[200px] truncate" dir="auto" title={row.memo}>
                        {row.memo || "—"}
                      </td>
                    ) : null}
                    {col("category") ? <td className="px-3 py-2">{cell(row.category_label)}</td> : null}
                    {col("product") ? <td className="px-3 py-2">{cell(row.product_service_label)}</td> : null}
                    {col("project") ? <td className="px-3 py-2">{cell(row.project_label)}</td> : null}
                    {col("quantity") ? <td className="px-3 py-2">{cell(row.quantity)}</td> : null}
                    {col("rate") ? <td className="px-3 py-2">{cell(formatRegisterExchangeRate(row) || row.rate)}</td> : null}
                    {col("sales_rep") ? <td className="px-3 py-2">{cell(row.sales_rep)}</td> : null}
                    {col("service_date") ? <td className="px-3 py-2">{cell(row.service_date)}</td> : null}
                    {col("tax_code") ? <td className="px-3 py-2">{cell(row.tax_code)}</td> : null}
                    {col("tax_amount") ? <td className="px-3 py-2">{cell(row.tax_amount)}</td> : null}
                    {col("bill_nos") ? <td className="px-3 py-2">{cell(row.bill_nos)}</td> : null}
                    {col("invoice_no") ? <td className="px-3 py-2">{cell(row.invoice_no)}</td> : null}
                    {col("attachments") ? (
                      <td className="px-3 py-2">{row.attachment_count && row.attachment_count > 0 ? row.attachment_count : "—"}</td>
                    ) : null}
                    {col("source") ? (
                      <td className="px-3 py-2">
                        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${src.className}`}>{src.label}</span>
                      </td>
                    ) : null}
                    {col("linked_doc") ? (
                      <td className="px-3 py-2">
                        {linkedPath && row.linked_doc_label ? (
                          <button
                            type="button"
                            onClick={() => navigate(linkedPath)}
                            className="text-left text-indigo-700 hover:underline"
                          >
                            {row.linked_doc_label}
                          </button>
                        ) : (
                          cell(row.linked_doc_label)
                        )}
                      </td>
                    ) : null}
                    {col("debit") ? (
                      <td className="px-3 py-2 text-right tabular-nums">
                        {row.debit ? <RegisterAmountCell row={row} currencyCode={currencyCode} ledgerAmount={row.debit} /> : ""}
                      </td>
                    ) : null}
                    {col("credit") ? (
                      <td className="px-3 py-2 text-right tabular-nums">
                        {row.credit ? <RegisterAmountCell row={row} currencyCode={currencyCode} ledgerAmount={row.credit} /> : ""}
                      </td>
                    ) : null}
                    {col("amount") ? (
                      <td className="px-3 py-2 text-right tabular-nums">
                        <RegisterAmountCell row={row} currencyCode={currencyCode} ledgerAmount={row.amount} />
                      </td>
                    ) : null}
                    {col("balance") ? (
                      <td className="px-3 py-2 text-right tabular-nums font-medium">
                        {row.balance ? formatBankMoney(row.balance, currencyCode) : "—"}
                      </td>
                    ) : null}
                    <td className="qb-no-print px-3 py-2">
                      <div className="flex items-center gap-1">
                        <button type="button" onClick={() => onView(row)} className="rounded p-1 text-slate-500 hover:bg-slate-100" title="View">
                          <Eye className="h-4 w-4" />
                        </button>
                        {linkedPath ? (
                          <button
                            type="button"
                            onClick={() => navigate(linkedPath)}
                            className="rounded p-1 text-indigo-600 hover:bg-indigo-50"
                            title="Open linked document"
                          >
                            <ExternalLink className="h-4 w-4" />
                          </button>
                        ) : null}
                        {canEdit ? (
                          <button type="button" onClick={() => onEdit(row)} className="rounded p-1 text-sky-600 hover:bg-sky-50" title="Edit">
                            <Pencil className="h-4 w-4" />
                          </button>
                        ) : null}
                        {canDelete ? (
                          <button
                            type="button"
                            onClick={() => onDelete(row)}
                            className="rounded p-1 text-rose-600 hover:bg-rose-50"
                            title="Delete"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
