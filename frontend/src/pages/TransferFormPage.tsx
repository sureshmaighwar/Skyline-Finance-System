import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";

import { QbAccountSelect } from "../components/accounting/qb/QbAccountSelect";
import { QbCurrencyRateBar } from "../components/accounting/qb/QbCurrencyRateBar";
import { QbDocumentFooter } from "../components/accounting/qb/QbDocumentFooter";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbDatePicker, QbPageShell } from "../components/expenses/qb/QbShell";
import { createTransfer, fetchTransfer, updateTransfer } from "../lib/accountingDocs";
import { downloadTransferPdf } from "../lib/documentPdf";
import { deskTodayIso } from "../lib/expenses";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function TransferFormPage() {
  const { id } = useParams();
  const isNew = !id || id === "new";
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [fromAccountId, setFromAccountId] = useState("");
  const [toAccountId, setToAccountId] = useState("");
  const [amount, setAmount] = useState("");
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");
  const [transferDate, setTransferDate] = useState(deskTodayIso());
  const [memo, setMemo] = useState("");

  const detailQuery = useQuery({
    queryKey: ["transfer", id],
    enabled: !isNew && Boolean(id),
    queryFn: () => fetchTransfer(Number(id)),
  });

  useEffect(() => {
    const d = detailQuery.data;
    if (!d || isNew) return;
    setFromAccountId(String(d.from_account_id));
    setToAccountId(String(d.to_account_id));
    setAmount(d.amount);
    setCurrencyId(String(d.currency_id));
    setExchangeRate(d.exchange_rate);
    setTransferDate(d.transfer_date);
    setMemo(d.memo);
  }, [detailQuery.data, isNew]);

  const validate = (): boolean => {
    if (!fromAccountId || !toAccountId) {
      toast.error("From and to accounts are required.");
      return false;
    }
    if (fromAccountId === toAccountId) {
      toast.error("From and to accounts must differ.");
      return false;
    }
    if (!(Number.parseFloat(amount) > 0)) {
      toast.error("Amount must be greater than zero.");
      return false;
    }
    if (!currencyId) {
      toast.error("Transfer currency is required.");
      return false;
    }
    if (!transferDate) {
      toast.error("Transfer date is required.");
      return false;
    }
    return true;
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = {
        from_account_id: Number(fromAccountId),
        to_account_id: Number(toAccountId),
        amount,
        currency_id: Number(currencyId),
        exchange_rate: exchangeRate || null,
        transfer_date: transferDate,
        memo,
      };
      if (isNew) return createTransfer(payload);
      return updateTransfer(Number(id), payload);
    },
    onSuccess: (data) => {
      toast.success("Transfer saved.");
      void queryClient.invalidateQueries({ queryKey: ["transfers"] });
      navigate(`/dashboard/accounting-team/transfers/${data.id}`);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Transfer" subtitle="Move funds between accounts.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/transfers" />
      <QbPageShell title="Transfer" className="qb-page-compact">
        <QbCard className="p-4 sm:p-6">
          <div className="grid gap-4 md:grid-cols-2">
            <QbAccountSelect label="Transfer funds from" value={fromAccountId} onChange={setFromAccountId} accountType="cash_and_equivalents" showBalance />
            <QbAccountSelect label="Transfer funds to" value={toAccountId} onChange={setToAccountId} accountType="cash_and_equivalents" showBalance />
            <QbCurrencyRateBar
              currencyId={currencyId}
              onCurrencyChange={(nextId) => {
                setCurrencyId(nextId);
                setExchangeRate("");
              }}
              exchangeRate={exchangeRate}
              onExchangeRateChange={setExchangeRate}
            />
            <QbDatePicker label="Transfer date" value={transferDate} onChange={setTransferDate} />
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Transfer amount</label>
              <input type="number" step="0.01" min="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" />
            </div>
            <div className="md:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-600">Memo</label>
              <textarea value={memo} onChange={(e) => setMemo(e.target.value)} dir="auto" rows={2} className="w-full rounded border px-3 py-2 text-sm" />
            </div>
          </div>
          <QbDocumentFooter
            onCancel={() => navigate("/dashboard/accounting-team/transfers")}
            onClear={() => {
              setFromAccountId("");
              setToAccountId("");
              setAmount("");
              setMemo("");
            }}
            onPrint={() => {
              if (isNew || !id) {
                toast.error("Save the transfer before printing.");
                return;
              }
              void downloadTransferPdf(Number(id)).catch(() => {
                toast.error("Could not generate transfer PDF.");
              });
            }}
            onSave={() => validate() && saveMutation.mutate()}
            onSaveAndNew={() => validate() && saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/transfers/new") })}
            onSaveAndClose={() => validate() && saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/transfers") })}
            saving={saveMutation.isPending}
          />
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
