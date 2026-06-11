import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import api from "../../api";
import { apiData } from "../../envelope";
import { QbCurrencyRateBar } from "./qb/QbCurrencyRateBar";
import { QbDrawer, QbSearchableSelect } from "../expenses/qb/QbShell";
import { createSupplier } from "../../lib/accountingDocs";

type SupplierFormDrawerProps = {
  open: boolean;
  onClose: () => void;
  onSaved: (supplierId: number) => void;
};

export function SupplierFormDrawer({ open, onClose, onSaved }: SupplierFormDrawerProps) {
  const queryClient = useQueryClient();
  const [displayName, setDisplayName] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [email, setEmail] = useState("");
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");

  useEffect(() => {
    if (!open) {
      setDisplayName("");
      setCompanyName("");
      setEmail("");
      setCurrencyId("");
      setExchangeRate("");
    }
  }, [open]);

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<{ id: number; code: string }[]>(await api.get("/api/config/currencies/")),
    enabled: open,
  });

  useEffect(() => {
    if (open && currenciesQuery.data?.length && !currencyId) {
      const egp = currenciesQuery.data.find((c) => c.code === "EGP") ?? currenciesQuery.data[0];
      setCurrencyId(String(egp.id));
    }
  }, [open, currenciesQuery.data, currencyId]);

  const saveMutation = useMutation({
    mutationFn: () =>
      createSupplier({
        display_name: displayName.trim(),
        company_name: companyName,
        email,
        currency_id: Number(currencyId),
        is_active: true,
      }),
    onSuccess: (data) => {
      toast.success("Supplier created.");
      void queryClient.invalidateQueries({ queryKey: ["suppliers-dropdown"] });
      onSaved(data.id);
      onClose();
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  return (
    <QbDrawer
      open={open}
      title="Add supplier"
      subtitle="Quick create — edit full profile later."
      onClose={onClose}
      footer={
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="rounded border px-3 py-2 text-sm">
            Cancel
          </button>
          <button
            type="button"
            disabled={saveMutation.isPending}
            onClick={() => {
              if (!displayName.trim()) {
                toast.error("Display name is required.");
                return;
              }
              saveMutation.mutate();
            }}
            className="qb-btn-primary rounded px-4 py-2 text-sm"
          >
            Save
          </button>
        </div>
      }
    >
      <div className="space-y-4 text-sm">
        <QbCurrencyRateBar currencyId={currencyId} onCurrencyChange={setCurrencyId} exchangeRate={exchangeRate} onExchangeRateChange={setExchangeRate} />
        <div>
          <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Display name *</label>
          <input value={displayName} onChange={(e) => setDisplayName(e.target.value)} className="w-full rounded-lg border px-3 py-2" />
        </div>
        <div>
          <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Company</label>
          <input value={companyName} onChange={(e) => setCompanyName(e.target.value)} className="w-full rounded-lg border px-3 py-2" />
        </div>
        <div>
          <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Email</label>
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="w-full rounded-lg border px-3 py-2" />
        </div>
      </div>
    </QbDrawer>
  );
}
