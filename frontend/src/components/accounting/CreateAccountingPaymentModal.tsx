import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";

import api from "../../api";
import { apiData } from "../../envelope";
import { Badge, Button, Card, Field, Input, Modal, Select } from "../ui";
import { AmountInput } from "../AmountInput";
import { parseAmountInput } from "../../lib/numberFormat";
import { formatCurrency } from "../../lib/utils";

type Currency = { code: string; conversion_rate_to_egp: string };
type ReservationHit = {
  id: number;
  reservation_id_display: string;
  room_display?: string;
  check_in: string;
  check_out: string;
  total_payment: string;
  user_name?: string;
};

export function CreateAccountingPaymentModal({
  open,
  onClose,
  onSuccess,
}: {
  open: boolean;
  onClose: () => void;
  onSuccess: () => void;
}) {
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [selected, setSelected] = useState<ReservationHit | null>(null);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("Cash");
  const [currencyCode, setCurrencyCode] = useState("EGP");
  const [rate, setRate] = useState("1");
  const [notes, setNotes] = useState("");

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedSearch(search.trim()), 350);
    return () => window.clearTimeout(t);
  }, [search]);

  useEffect(() => {
    if (!open) {
      setSearch("");
      setSelected(null);
      setAmount("");
      setMethod("Cash");
      setCurrencyCode("EGP");
      setRate("1");
      setNotes("");
    }
  }, [open]);

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    enabled: open,
    queryFn: async () => apiData<Currency[]>(await api.get("/api/config/currencies/")),
  });

  const searchQuery = useQuery({
    queryKey: ["reservation-search-accounting", debouncedSearch],
    enabled: open && debouncedSearch.length >= 2,
    queryFn: async () =>
      apiData<{ results: ReservationHit[] }>(
        await api.get("/api/reservations/search/", { params: { q: debouncedSearch, limit: 10 } }),
      ),
  });

  const currencyLocked = method === "Instapay" || method === "Visa";
  const notesRequired = method === "Other";

  useEffect(() => {
    if (currencyLocked) {
      setCurrencyCode("EGP");
      setRate("1");
    }
  }, [currencyLocked]);

  useEffect(() => {
    const hit = currenciesQuery.data?.find((c) => c.code === currencyCode);
    if (hit && !currencyLocked) {
      setRate(hit.conversion_rate_to_egp);
    }
  }, [currencyCode, currenciesQuery.data, currencyLocked]);

  const amountEgp = useMemo(() => {
    const a = Number(parseAmountInput(amount));
    const r = Number(rate);
    if (!Number.isFinite(a) || !Number.isFinite(r)) return 0;
    return Math.round(a * r * 100) / 100;
  }, [amount, rate]);

  const createMutation = useMutation({
    mutationFn: async () => {
      if (!selected) throw new Error("Select a reservation first.");
      return apiData(
        await api.post("/api/transactions/receptionist/", {
          reservation_id: selected.id,
          transaction_type: method,
          currency_code: currencyCode,
          currency_rate: rate,
          amount: parseAmountInput(amount),
          notes,
        }),
      );
    },
    onSuccess: () => {
      toast.success("Payment created.");
      onSuccess();
      onClose();
    },
    onError: (error: unknown) => {
      const message =
        error && typeof error === "object" && "response" in error
          ? String(
              (error as { response?: { data?: { error?: string; message?: string } } }).response?.data?.error ||
                (error as { response?: { data?: { message?: string } } }).response?.data?.message ||
                "Create failed.",
            )
          : "Create failed.";
      toast.error(message);
    },
  });

  return (
    <Modal open={open} onClose={onClose} title="Create payment" maxWidthClass="max-w-xl">
      <div className="space-y-4">
        <Field label="Search reservation (ID, guest, phone, room)">
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Type to search…" />
        </Field>
        {searchQuery.data?.results?.length ? (
          <div className="max-h-40 space-y-2 overflow-y-auto rounded-xl border border-slate-200 p-2">
            {searchQuery.data.results.map((hit) => (
              <button
                key={hit.id}
                type="button"
                className={`w-full rounded-lg border px-3 py-2 text-left text-sm ${
                  selected?.id === hit.id ? "border-indigo-300 bg-indigo-50" : "border-slate-200 hover:bg-slate-50"
                }`}
                onClick={() => setSelected(hit)}
              >
                <span className="font-semibold">{hit.reservation_id_display || hit.id}</span>
                <span className="text-slate-500"> · {hit.room_display || "Room"}</span>
              </button>
            ))}
          </div>
        ) : null}
        {selected ? (
          <Card className="border-emerald-100 bg-emerald-50/50 p-3 text-sm shadow-none">
            <p className="font-semibold">{selected.reservation_id_display}</p>
            <p>{selected.room_display}</p>
            <p>
              {selected.check_in.slice(0, 10)} → {selected.check_out.slice(0, 10)}
            </p>
            <p>Stay total: {formatCurrency(selected.total_payment)}</p>
          </Card>
        ) : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Amount">
            <AmountInput value={amount} onChange={setAmount} />
          </Field>
          <Field label="Payment method">
            <Select value={method} onChange={(e) => setMethod(e.target.value)}>
              <option value="Cash">Cash</option>
              <option value="Instapay">Instapay</option>
              <option value="Visa">Visa</option>
              <option value="Other">Other</option>
            </Select>
          </Field>
          <Field label="Currency">
            <Select value={currencyCode} disabled={currencyLocked} onChange={(e) => setCurrencyCode(e.target.value)}>
              {(currenciesQuery.data || []).map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Rate to EGP">
            <Input inputMode="decimal" value={rate} disabled={currencyLocked} onChange={(e) => setRate(e.target.value)} />
          </Field>
        </div>
        <Badge className="border-indigo-200 bg-indigo-50 text-indigo-800">≈ {formatCurrency(amountEgp)} EGP</Badge>
        <Field label={notesRequired ? "Notes (required)" : "Notes"}>
          <Input value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={createMutation.isPending}
            disabled={!selected || !amount || (notesRequired && notes.trim().length < 10)}
            onClick={() => createMutation.mutate()}
          >
            Create payment
          </Button>
        </div>
      </div>
    </Modal>
  );
}
