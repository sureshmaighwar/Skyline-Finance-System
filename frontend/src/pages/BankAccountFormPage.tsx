import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbDatePicker, QbInlineFormFooter, QbPageShell, QbSearchableSelect } from "../components/expenses/qb/QbShell";
import { ACCOUNT_TYPE_GROUPS, DETAIL_TYPES } from "../lib/bankAccountTypes";
import { fetchBankAccount, fetchBankAccounts } from "../lib/bankAccounts";
import { deskTodayIso } from "../lib/expenses";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

type Currency = { id: number; code: string; name: string };

export default function BankAccountFormPage() {
  const navigate = useNavigate();
  const { accountId } = useParams();
  const editId = accountId ? Number(accountId) : null;
  const isEdit = Number.isFinite(editId);
  const queryClient = useQueryClient();

  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [accountType, setAccountType] = useState("cash_and_equivalents");
  const [detailType, setDetailType] = useState("cash_on_hand");
  const [isSubaccount, setIsSubaccount] = useState(false);
  const [parentId, setParentId] = useState("");
  const [currencyId, setCurrencyId] = useState("");
  const [startingBalance, setStartingBalance] = useState("0");
  const [balanceAsOf, setBalanceAsOf] = useState(deskTodayIso());

  const accountQuery = useQuery({
    queryKey: ["bank-account-edit", editId],
    enabled: isEdit,
    queryFn: () => fetchBankAccount(editId!),
  });

  useEffect(() => {
    const a = accountQuery.data;
    if (!a) return;
    setCode(a.code);
    setName(a.name);
    setDescription(a.description || "");
    setAccountType(a.account_type);
    setDetailType(a.detail_type);
    setIsSubaccount(a.is_subaccount);
    setParentId(a.parent_id ? String(a.parent_id) : "");
    setCurrencyId(String(a.currency_id));
    setStartingBalance(a.starting_balance);
    setBalanceAsOf(a.balance_as_of_date || deskTodayIso());
  }, [accountQuery.data]);

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<Currency[]>(await api.get("/api/config/currencies/")),
  });

  const parentsQuery = useQuery({
    queryKey: ["bank-accounts-parents"],
    queryFn: () => fetchBankAccounts({ is_active: "true", limit: 200, page: 1, include_balance: "false" }),
  });

  useEffect(() => {
    if (!currencyId && currenciesQuery.data?.length) {
      const egp = currenciesQuery.data.find((c) => c.code === "EGP") ?? currenciesQuery.data[0];
      setCurrencyId(String(egp.id));
    }
  }, [currenciesQuery.data, currencyId]);

  const detailOptions = useMemo(() => DETAIL_TYPES[accountType] ?? [], [accountType]);

  const accountTypeSelectOptions = useMemo(
    () =>
      ACCOUNT_TYPE_GROUPS.flatMap((g) =>
        g.options.map((o) => ({
          value: o.value,
          label: o.label,
          subLabel: g.label,
        })),
      ),
    [],
  );

  useEffect(() => {
    if (detailOptions.length && !detailOptions.some((d) => d.value === detailType)) {
      setDetailType(detailOptions[0]?.value ?? "");
    }
  }, [accountType, detailOptions, detailType]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = {
        code: code.trim(),
        name: name.trim(),
        description,
        account_type: accountType,
        detail_type: detailType,
        is_subaccount: isSubaccount,
        parent_id: isSubaccount && parentId ? Number(parentId) : null,
        currency_id: Number(currencyId),
        starting_balance: startingBalance || "0",
        balance_as_of_date: balanceAsOf || null,
        is_active: true,
      };
      if (isEdit) {
        return apiData(await api.put(`/api/bank-accounts/${editId}/`, payload));
      }
      return apiData(await api.post("/api/bank-accounts/", payload));
    },
    onSuccess: () => {
      toast.success(isEdit ? "Bank account updated." : "Bank account created.");
      void queryClient.invalidateQueries({ queryKey: ["bank-accounts"] });
      navigate("/dashboard/accounting-team/bank-accounts");
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const pageTitle = isEdit ? "Edit account" : "New account";

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title={pageTitle} subtitle="Chart of accounts">
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />

      <QbPageShell title={pageTitle} className="qb-page-compact">
        <QbCard className="mx-auto max-w-3xl p-6">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Account name *</label>
              <input value={name} onChange={(e) => setName(e.target.value)} className="qb-input w-full rounded-lg border px-3 py-2.5 text-sm" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Account number</label>
              <input value={code} onChange={(e) => setCode(e.target.value)} className="qb-input w-full rounded-lg border px-3 py-2.5 text-sm" />
            </div>
            <QbSearchableSelect
              label="Account type *"
              value={accountType}
              options={accountTypeSelectOptions}
              onChange={(nextType) => {
                setAccountType(nextType);
                const opts = DETAIL_TYPES[nextType] ?? [];
                setDetailType(opts[0]?.value ?? "");
              }}
            />
            <QbSearchableSelect
              label="Detail type *"
              value={detailType}
              options={detailOptions.map((o) => ({ value: o.value, label: o.label }))}
              onChange={setDetailType}
            />
            <div className="sm:col-span-2">
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={isSubaccount} onChange={(e) => setIsSubaccount(e.target.checked)} />
                Make this a subaccount
              </label>
            </div>
            {isSubaccount ? (
              <div className="sm:col-span-2">
                <QbSearchableSelect
                  label="Parent account *"
                  value={parentId}
                  options={(parentsQuery.data?.results ?? [])
                    .filter((p) => p.id !== editId)
                    .map((p) => ({ value: String(p.id), label: `${p.code} — ${p.name}` }))}
                  onChange={setParentId}
                />
              </div>
            ) : null}
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Description</label>
              <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={2} className="w-full rounded-lg border px-3 py-2.5 text-sm" />
            </div>
            <QbSearchableSelect
              label="Currency"
              value={currencyId}
              options={(currenciesQuery.data ?? []).map((c) => ({ value: String(c.id), label: `${c.code} — ${c.name}` }))}
              onChange={setCurrencyId}
            />
            <div>
              <label className="mb-1 block text-xs font-semibold uppercase text-slate-500">Starting balance</label>
              <input
                type="number"
                step="0.01"
                value={startingBalance}
                onChange={(e) => setStartingBalance(e.target.value)}
                className="w-full rounded-lg border px-3 py-2.5 text-sm"
              />
            </div>
            <QbDatePicker label="Balance as of" value={balanceAsOf} onChange={setBalanceAsOf} />
          </div>
          <QbInlineFormFooter
            onCancel={() => navigate("/dashboard/accounting-team/bank-accounts")}
            onClear={() => {
              if (!isEdit) {
                setCode("");
                setName("");
                setDescription("");
              }
            }}
            onPrint={() => window.print()}
            onSave={() => saveMutation.mutate()}
            onSaveAndNew={() => saveMutation.mutate()}
            saving={saveMutation.isPending}
          />
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
