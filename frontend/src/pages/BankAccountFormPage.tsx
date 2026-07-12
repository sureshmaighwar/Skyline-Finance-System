import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import {
  QbCard,
  QbDatePicker,
  QbInlineFormFooter,
  QbPageShell,
  QbSearchableSelect,
  type QbSelectOption,
} from "../components/expenses/qb/QbShell";
import { ACCOUNT_TYPE_GROUPS, DETAIL_TYPES, accountTypeLabel } from "../lib/bankAccountTypes";
import { fetchBankAccount, fetchBankAccounts } from "../lib/bankAccounts";
import { deskTodayIso } from "../lib/expenses";
import { useChartAccountOptions } from "../lib/useChartAccountOptions";
import { cn } from "../lib/utils";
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
    queryKey: ["bank-accounts-parents", accountType],
    queryFn: () =>
      fetchBankAccounts({
        is_active: "true",
        account_type: accountType,
        limit: 200,
        page: 1,
        include_balance: "false",
      }),
  });

  useEffect(() => {
    if (!currencyId && currenciesQuery.data?.length) {
      const egp = currenciesQuery.data.find((c) => c.code === "EGP") ?? currenciesQuery.data[0];
      setCurrencyId(String(egp.id));
    }
  }, [currenciesQuery.data, currencyId]);

  const detailOptions = useMemo(() => DETAIL_TYPES[accountType] ?? [], [accountType]);

  const chartAccounts = useChartAccountOptions();
  const previewRowRef = useRef<HTMLDivElement | null>(null);
  const previewChartOptions = useMemo(() => {
    const selectedTypeGroupValue = `group:type:${accountType}`;
    const previewCode = code.trim();
    const previewLabel = previewCode ? `${previewCode} ${name.trim() || "New account"}` : "New account";
    let previewOption: QbSelectOption & { isPreview?: true } = {
      value: "new-account-preview",
      label: previewLabel,
      subLabel: "New account preview",
      kind: "account",
      indentLevel: 2,
      isPreview: true,
    };
    // If this will be a subaccount, show which parent it's under and increase indent
    if (isSubaccount) {
      const parentList = parentsQuery.data?.results ?? [];
      const parent = parentList.find((p: any) => String(p.id) === parentId);
      const parentLabel = parent ? `${parent.code} - ${parent.name}` : "Parent not selected";
      previewOption = { ...previewOption, subLabel: `Subaccount of ${parentLabel}`, indentLevel: 3 };
    }

    const section = ACCOUNT_TYPE_GROUPS.find((group) => group.options.some((opt) => opt.value === accountType));
    const result: QbSelectOption[] = [];
    let currentTypeGroup = false;
    let inserted = false;
    let typeGroupSeen = false;

    for (const option of chartAccounts.treeOptions) {
      if (option.kind === "group" && option.value === selectedTypeGroupValue) {
        currentTypeGroup = true;
        typeGroupSeen = true;
        result.push(option);
        continue;
      }

      if (option.kind === "group" && currentTypeGroup && option.value !== selectedTypeGroupValue) {
        if (!inserted) {
          result.push(previewOption);
          inserted = true;
        }
        currentTypeGroup = false;
      }

      if (currentTypeGroup && option.kind !== "group" && !inserted && previewCode) {
        const nextCode = String(option.label).split(" ")[0];
        if (previewCode.localeCompare(nextCode, undefined, { numeric: true, sensitivity: "base" }) <= 0) {
          result.push(previewOption);
          inserted = true;
        }
      }

      result.push(option);
    }

    if (currentTypeGroup && !inserted) {
      result.push(previewOption);
      inserted = true;
    }

    if (!typeGroupSeen && section) {
      const sectionGroupValue = `group:section:${section.label}`;
      const newResult: QbSelectOption[] = [];
      let insertedAfterSection = false;

      for (const option of result) {
        newResult.push(option);
        if (!insertedAfterSection && option.value === sectionGroupValue) {
          newResult.push({
            value: selectedTypeGroupValue,
            label: accountTypeLabel(accountType),
            kind: "group",
            indentLevel: 1,
          });
          newResult.push(previewOption);
          insertedAfterSection = true;
          inserted = true;
        }
      }

      if (!insertedAfterSection) {
        newResult.push({
          value: `group:section:${section.label}`,
          label: section.label.replace(/_/g, " "),
          kind: "group",
          indentLevel: 0,
        });
        newResult.push({
          value: selectedTypeGroupValue,
          label: accountTypeLabel(accountType),
          kind: "group",
          indentLevel: 1,
        });
        newResult.push(previewOption);
        inserted = true;
      }

      return newResult;
    }

    if (!inserted) {
      result.push(previewOption);
    }

    // If preview is a subaccount, try to place it immediately under its parent entry
    if (isSubaccount && parentId) {
      // remove any existing preview entry
      const filtered = result.filter((o) => o.value !== "new-account-preview");
      const parentIndex = filtered.findIndex((o) => o.value === parentId);
      if (parentIndex !== -1) {
        filtered.splice(parentIndex + 1, 0, previewOption);
        return filtered;
      }
      // if parent not found, fall back to the earlier result
    }

    return result;
  }, [chartAccounts.treeOptions, accountType, code, name, isSubaccount, parentId, parentsQuery.data?.results]);

  useEffect(() => {
    previewRowRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [previewChartOptions, parentId, isSubaccount]);

  const parentOptions = useMemo(
    () =>
      (parentsQuery.data?.results ?? [])
        .filter((p) => p.id !== editId && p.account_type === accountType)
        .map((p) => ({ value: String(p.id), label: `${p.code} - ${p.name}` })),
    [accountType, editId, parentsQuery.data?.results],
  );

  const accountTypeSelectOptions = useMemo<QbSelectOption[]>(
    () =>
      ACCOUNT_TYPE_GROUPS.flatMap((g) => [
        {
          value: `group:${g.label}`,
          label: g.label,
          kind: "group" as const,
          indentLevel: 0,
        },
        ...g.options.map((o) => ({
          value: o.value,
          label: o.label,
          indentLevel: 1,
        })),
      ]),
    [],
  );

  useEffect(() => {
    if (detailOptions.length && !detailOptions.some((d) => d.value === detailType)) {
      setDetailType(detailOptions[0]?.value ?? "");
    }
  }, [accountType, detailOptions, detailType]);

  useEffect(() => {
    if (parentId && !parentOptions.some((p) => p.value === parentId)) {
      setParentId("");
    }
  }, [parentId, parentOptions]);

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
    onSuccess: (savedAccount) => {
      toast.success(isEdit ? "Bank account updated." : "Bank account created.");
      if (isEdit && editId) {
        queryClient.setQueryData(["bank-account-edit", editId], savedAccount);
        void queryClient.invalidateQueries({ queryKey: ["bank-account-edit", editId] });
      }
      void queryClient.invalidateQueries({ queryKey: ["bank-accounts"] });
      void queryClient.invalidateQueries({ queryKey: ["chart-accounts"] });
      navigate("/dashboard/accounting-team/bank-accounts");
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const pageTitle = isEdit ? "Edit account" : "New account";

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title={pageTitle} subtitle="Chart of accounts">
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />

      <QbPageShell
        title={pageTitle}
        subtitle="Chart of accounts"
        className="qb-page-compact"
      >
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
              treeMode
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
                  options={parentOptions}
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
          <QbCard className="mx-auto mt-6 max-w-3xl overflow-hidden">
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 bg-slate-50 px-6 py-4">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">Balance Sheet</h2>
                <p className="text-sm text-slate-600">Active accounts as of {new Date().toLocaleDateString("en-US")}</p>
              </div>
              <span className="inline-flex rounded-full bg-sky-600 px-3 py-1.5 text-xs font-semibold uppercase tracking-[0.18em] text-white">
                NEW ACCOUNT PREVIEW
              </span>
            </div>
            <div className="max-h-[340px] overflow-y-auto bg-white px-6 py-4">
              {chartAccounts.isLoading ? (
                <p className="text-sm text-slate-500">Loading balance sheet preview…</p>
              ) : (
                <div className="space-y-1 text-sm">
                  {previewChartOptions.map((option) => (
                    <div
                      key={option.value}
                      ref={option.value === "new-account-preview" ? previewRowRef : undefined}
                      className={cn(
                        "flex items-center justify-between gap-3 rounded-lg px-3 py-2 text-sm",
                        option.value === "new-account-preview"
                          ? "border border-sky-300 bg-sky-50 text-slate-900"
                          : option.kind === "group"
                          ? "bg-slate-100 font-semibold text-slate-900"
                          : "text-slate-700",
                      )}
                      style={{ paddingLeft: `${(option.indentLevel ?? 0) * 1.25}rem` }}
                    >
                      <div className="min-w-0">
                        <div>{option.label}</div>
                        {option.subLabel ? <div className="text-xs text-slate-500">{option.subLabel}</div> : null}
                      </div>
                      {option.value === "new-account-preview" ? (
                        <span className="rounded-full bg-sky-600 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.2em] text-white">
                          New account
                        </span>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </QbCard>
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
