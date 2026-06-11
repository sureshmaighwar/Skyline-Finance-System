import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";

import api from "../../api";
import { apiData } from "../../envelope";
import { QbChartAccountSelect } from "../bank/QbChartAccountSelect";
import { QbDatePicker, QbDrawer, QbSearchableSelect } from "../expenses/qb/QbShell";
import { deleteRegisterEntry, type RegisterEntryRow, updateRegisterEntry } from "../../lib/bankAccounts";
import { mergeRegisterUnitOptions, parseUnitSelection, rentalUnitValue } from "../../lib/rentalUnits";

type TxType = { id: number; name: string; kind: string };
type RoomOption = { id: number; label: string };

type BankRegisterEntryDrawerProps = {
  open: boolean;
  mode: "view" | "edit";
  accountId: number;
  row: RegisterEntryRow | null;
  onClose: () => void;
  onSaved: () => void;
};

export function BankRegisterEntryDrawer({ open, mode, accountId, row, onClose, onSaved }: BankRegisterEntryDrawerProps) {
  const [entryDate, setEntryDate] = useState("");
  const [transactionTypeId, setTransactionTypeId] = useState("");
  const [unitValue, setUnitValue] = useState("");
  const [memo, setMemo] = useState("");
  const [chartAccountId, setChartAccountId] = useState("");
  const [side, setSide] = useState<"debit" | "credit">("debit");
  const [amount, setAmount] = useState("");
  const [productServiceId, setProductServiceId] = useState("");
  const [roomSearch, setRoomSearch] = useState("");

  const readOnly = mode === "view" || row?.source === "receptionist" || row?.editable === false;

  useEffect(() => {
    if (!row) return;
    setEntryDate(row.entry_date);
    setTransactionTypeId(row.transaction_type_id ? String(row.transaction_type_id) : "");
    if (row.unit_room_id) setUnitValue(String(row.unit_room_id));
    else if (row.unit_label) setUnitValue(rentalUnitValue(row.unit_label));
    else setUnitValue("");
    setMemo(row.memo || "");
    const acctId = (row as RegisterEntryRow & { chart_account_id?: number }).chart_account_id ?? row.category_id;
    setChartAccountId(acctId ? String(acctId) : "");
    setSide((row.side as "debit" | "credit") || "debit");
    setAmount(row.amount || "");
    setProductServiceId(row.product_service_id ? String(row.product_service_id) : "");
  }, [row]);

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

  const unitOptions = useMemo(() => mergeRegisterUnitOptions(roomsQuery.data ?? []), [roomsQuery.data]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!row || typeof row.id !== "number") throw new Error("Invalid entry.");
      const unitParsed = parseUnitSelection(unitValue);
      return updateRegisterEntry(accountId, row.id, {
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
      });
    },
    onSuccess: () => {
      toast.success("Entry updated.");
      onSaved();
      onClose();
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Update failed."),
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
    onError: (err) => toast.error(err instanceof Error ? err.message : "Delete failed."),
  });

  if (!row) return null;

  return (
    <QbDrawer
      open={open}
      title={readOnly ? "View register entry" : "Edit register entry"}
      subtitle={row.source === "receptionist" ? "Receptionist row (read-only)" : "Manual entry"}
      onClose={onClose}
      footer={
        !readOnly ? (
          <div className="flex justify-between gap-2">
            <button
              type="button"
              disabled={deleteMutation.isPending}
              onClick={() => {
                if (window.confirm("Delete this register entry?")) deleteMutation.mutate();
              }}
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
        ) : (
          <button type="button" onClick={onClose} className="w-full rounded border px-3 py-2 text-sm">
            Close
          </button>
        )
      }
    >
      <div className="space-y-4 text-sm">
        {readOnly ? (
          <dl className="space-y-2">
            <div>
              <dt className="text-xs font-semibold uppercase text-slate-500">Date</dt>
              <dd>{row.entry_date}</dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase text-slate-500">Type</dt>
              <dd>{row.transaction_type}</dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase text-slate-500">Name</dt>
              <dd>{row.name || "—"}</dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase text-slate-500">Memo</dt>
              <dd dir="auto" className="whitespace-pre-wrap">
                {row.memo || "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase text-slate-500">Amount</dt>
              <dd>{row.amount}</dd>
            </div>
          </dl>
        ) : (
          <>
            <QbDatePicker label="Date" value={entryDate} onChange={setEntryDate} />
            <QbSearchableSelect
              label="Transaction type"
              value={transactionTypeId}
              options={(txTypesQuery.data ?? []).map((t) => ({ value: String(t.id), label: t.name }))}
              onChange={setTransactionTypeId}
            />
            <QbSearchableSelect
              label="Unit"
              value={unitValue}
              options={unitOptions}
              onChange={setUnitValue}
              onSearchChange={setRoomSearch}
            />
            <div>
              <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Memo</label>
              <textarea value={memo} onChange={(e) => setMemo(e.target.value)} dir="auto" rows={3} className="w-full rounded-lg border px-3 py-2" />
            </div>
            <QbChartAccountSelect label="Category" value={chartAccountId} onChange={setChartAccountId} />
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
              <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Amount</label>
              <input type="number" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} className="w-full rounded-lg border px-3 py-2" />
            </div>
            <QbSearchableSelect
              label="Product/Service"
              value={productServiceId}
              options={(productsQuery.data ?? []).map((p) => ({ value: String(p.id), label: p.name }))}
              onChange={setProductServiceId}
            />
          </>
        )}
      </div>
    </QbDrawer>
  );
}
