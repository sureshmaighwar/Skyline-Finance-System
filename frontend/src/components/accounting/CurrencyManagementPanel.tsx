import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Lock, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";

import api from "../../api";
import { apiData } from "../../envelope";
import {
  foreignToEgp,
  formatRateToEgp,
  formatRateToEgpForApi,
  formatUnitsPerEgp,
  oneEgpEqualsLabel,
  parsePositiveNumber,
  rateFromUnitsPerEgp,
  rateFromUnitsPerEgpForApi,
  unitsPerEgp,
} from "../../lib/currencyRate";
import { getApiErrorMessage } from "../../lib/apiErrors";
import { Badge, Button, Card, DataTable, Drawer, EmptyState, Field, Input, Modal, SectionHeader, SkeletonRows, SortHeader } from "../ui";

type Currency = {
  id: number;
  code: string;
  name: string;
  arabic_name: string;
  conversion_rate_to_egp: string;
  is_fixed: boolean;
  is_active: boolean;
  last_updated_by_name?: string;
};

type EditableCurrency = {
  id?: number;
  code: string;
  name: string;
  arabic_name: string;
  conversion_rate_to_egp: string;
  is_active: boolean;
};

function currencyRateHint(currency: { code: string; conversion_rate_to_egp: string }): string | null {
  if (currency.code === "EGP") return null;
  const rate = Number(currency.conversion_rate_to_egp);
  if (!Number.isFinite(rate) || rate <= 0) return null;
  const units = unitsPerEgp(rate);
  if (units == null) return null;
  return oneEgpEqualsLabel(units, currency.code);
}

export function CurrencyManagementPanel() {
  const [currencyDrawerOpen, setCurrencyDrawerOpen] = useState(false);
  const [editingCurrency, setEditingCurrency] = useState<EditableCurrency | null>(null);
  const [unitsPerEgpInput, setUnitsPerEgpInput] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<Currency | null>(null);
  const [sortBy, setSortBy] = useState<"code" | "name" | "rate" | "status" | "updated_by">("code");
  const [sortDirection, setSortDirection] = useState<"asc" | "desc">("asc");

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<Currency[]>(await api.get("/api/config/currencies/")),
  });

  const createCurrencyMutation = useMutation({
    mutationFn: async (payload: EditableCurrency) => {
      const rateNum = parsePositiveNumber(payload.conversion_rate_to_egp);
      if (!rateNum) throw new Error("Enter a valid rate greater than zero.");
      return apiData(
        await api.post("/api/config/currencies/", {
          code: payload.code.trim().toUpperCase(),
          name: payload.name,
          arabic_name: payload.arabic_name,
          conversion_rate_to_egp: formatRateToEgpForApi(rateNum),
        }),
      );
    },
    onSuccess: () => {
      toast.success("Currency created.");
      setCurrencyDrawerOpen(false);
      setEditingCurrency(null);
      setUnitsPerEgpInput("");
      void currenciesQuery.refetch();
    },
    onError: (error) => toast.error(getApiErrorMessage(error, "Failed to create currency.")),
  });

  const updateCurrencyMutation = useMutation({
    mutationFn: async (payload: EditableCurrency) => {
      const rateNum = parsePositiveNumber(payload.conversion_rate_to_egp);
      if (!rateNum) throw new Error("Enter a valid rate greater than zero.");
      return apiData(
        await api.put(`/api/config/currencies/${payload.id}/`, {
          name: payload.name,
          arabic_name: payload.arabic_name,
          conversion_rate_to_egp: formatRateToEgpForApi(rateNum),
          is_active: payload.is_active,
        }),
      );
    },
    onSuccess: () => {
      toast.success("Currency updated.");
      setCurrencyDrawerOpen(false);
      setEditingCurrency(null);
      setUnitsPerEgpInput("");
      void currenciesQuery.refetch();
    },
    onError: (error) => toast.error(getApiErrorMessage(error, "Failed to update currency.")),
  });

  const deleteCurrencyMutation = useMutation({
    mutationFn: async (currencyId: number) => apiData(await api.delete(`/api/config/currencies/${currencyId}/`)),
    onSuccess: () => {
      toast.success("Currency deactivated.");
      void currenciesQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Failed to deactivate currency."),
  });

  const currencies = useMemo(() => {
    const rows = [...(currenciesQuery.data || [])];
    const mult = sortDirection === "asc" ? 1 : -1;
    rows.sort((left, right) => {
      switch (sortBy) {
        case "code":
          return left.code.localeCompare(right.code) * mult;
        case "name":
          return left.name.localeCompare(right.name) * mult;
        case "rate":
          return (Number(left.conversion_rate_to_egp) - Number(right.conversion_rate_to_egp)) * mult;
        case "status":
          return Number(left.is_active) === Number(right.is_active) ? 0 : left.is_active ? -1 * mult : 1 * mult;
        case "updated_by":
          return (left.last_updated_by_name || "").localeCompare(right.last_updated_by_name || "") * mult;
        default:
          return 0;
      }
    });
    return rows;
  }, [currenciesQuery.data, sortBy, sortDirection]);

  const summary = useMemo(
    () => ({
      total: currencies.length,
      active: currencies.filter((currency) => currency.is_active).length,
      locked: currencies.filter((currency) => currency.code === "EGP" || currency.is_fixed).length,
    }),
    [currencies],
  );

  function beginCreateCurrency() {
    setEditingCurrency({
      code: "",
      name: "",
      arabic_name: "",
      conversion_rate_to_egp: "1.00",
      is_active: true,
    });
    setUnitsPerEgpInput("1");
    setCurrencyDrawerOpen(true);
  }

  function beginEditCurrency(currency: Currency) {
    const rate = Number(currency.conversion_rate_to_egp);
    setEditingCurrency({
      id: currency.id,
      code: currency.code,
      name: currency.name,
      arabic_name: currency.arabic_name || "",
      conversion_rate_to_egp: formatRateToEgp(rate),
      is_active: currency.is_active,
    });
    setUnitsPerEgpInput(rate > 0 ? formatUnitsPerEgp(rate) : "");
    setCurrencyDrawerOpen(true);
  }

  function handleCurrencyRateInput(value: string) {
    setEditingCurrency((prev) => (prev ? { ...prev, conversion_rate_to_egp: value } : prev));
    const parsed = parsePositiveNumber(value);
    if (parsed != null) {
      setUnitsPerEgpInput(formatUnitsPerEgp(parsed));
    }
  }

  function handleUnitsPerEgpInput(value: string) {
    setUnitsPerEgpInput(value);
    const parsed = parsePositiveNumber(value);
    if (parsed != null) {
      setEditingCurrency((prev) =>
        prev ? { ...prev, conversion_rate_to_egp: rateFromUnitsPerEgpForApi(parsed) } : prev,
      );
    }
  }

  function submitCurrency() {
    if (!editingCurrency) return;
    const rateNum = parsePositiveNumber(editingCurrency.conversion_rate_to_egp);
    if (!rateNum) {
      toast.error("Enter a valid rate greater than zero.");
      return;
    }
    const payload: EditableCurrency = {
      ...editingCurrency,
      code: editingCurrency.code.trim().toUpperCase(),
      conversion_rate_to_egp: formatRateToEgpForApi(rateNum),
    };
    if (!payload.id && payload.code.length < 3) {
      toast.error("Enter a currency code (e.g. AED, USD) matching QuickBooks Account List.");
      return;
    }
    if (payload.id) {
      updateCurrencyMutation.mutate(payload);
    } else {
      createCurrencyMutation.mutate(payload);
    }
  }

  function toggleSort(next: typeof sortBy) {
    if (sortBy === next) {
      setSortDirection((prev) => (prev === "asc" ? "desc" : "asc"));
      return;
    }
    setSortBy(next);
    setSortDirection("asc");
  }

  return (
    <>
      <Card>
        <SectionHeader
          title="Currencies"
          description="Manage available currencies and their rate to EGP. EGP remains fixed and protected."
          action={
            <Button className="w-auto" onClick={beginCreateCurrency}>
              <Plus className="h-4 w-4" />
              Add currency
            </Button>
          }
        />
        <div className="grid gap-4 px-4 pb-4 sm:grid-cols-2 sm:px-6 sm:pb-6 xl:grid-cols-3">
          <Card className="p-4 shadow-none">
            <p className="text-sm text-slate-500">Total currencies</p>
            <p className="mt-2 text-2xl font-semibold text-slate-900">{summary.total}</p>
          </Card>
          <Card className="p-4 shadow-none">
            <p className="text-sm text-slate-500">Active</p>
            <p className="mt-2 text-2xl font-semibold text-slate-900">{summary.active}</p>
          </Card>
          <Card className="p-4 shadow-none">
            <p className="text-sm text-slate-500">Locked</p>
            <p className="mt-2 text-2xl font-semibold text-slate-900">{summary.locked}</p>
          </Card>
        </div>

        <div className="px-4 pb-4 sm:px-6 sm:pb-6">
          {currenciesQuery.isLoading ? (
            <SkeletonRows rows={6} />
          ) : currencies.length ? (
            <>
              <div className="space-y-3 md:hidden">
                {currencies.map((currency) => {
                  const locked = currency.code === "EGP" || currency.is_fixed;
                  const rateHint = currencyRateHint(currency);
                  return (
                    <Card key={currency.id} className="p-4 shadow-none">
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <p className="text-base font-semibold text-slate-900">{currency.code}</p>
                          <p className="text-sm text-slate-500">{currency.name}</p>
                          {currency.arabic_name ? (
                            <p className="text-sm text-slate-500" dir="rtl">
                              {currency.arabic_name}
                            </p>
                          ) : null}
                        </div>
                        <Badge
                          className={
                            currency.is_active
                              ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                              : "border-rose-200 bg-rose-50 text-rose-700"
                          }
                        >
                          {currency.is_active ? "Active" : "Inactive"}
                        </Badge>
                      </div>
                      <div className="mt-4 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                        <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Rate to EGP</p>
                        <p className="mt-2 text-sm font-medium text-slate-900">
                          {formatRateToEgp(Number(currency.conversion_rate_to_egp) || 0)}
                        </p>
                        {rateHint ? <p className="mt-1 text-xs text-slate-500">{rateHint}</p> : null}
                      </div>
                      <p className="mt-3 text-xs text-slate-500">
                        Last updated by: {currency.last_updated_by_name || "—"}
                      </p>
                      <div className="mt-4 flex flex-col gap-2 sm:flex-row">
                        <Button
                          variant="ghost"
                          className="w-full border border-slate-200 bg-white sm:w-auto"
                          onClick={() => beginEditCurrency(currency)}
                          disabled={locked}
                        >
                          {locked ? <Lock className="h-4 w-4" /> : null}
                          Edit
                        </Button>
                        <Button
                          variant="danger"
                          className="w-full sm:w-auto"
                          disabled={locked || deleteCurrencyMutation.isPending}
                          onClick={() => setDeleteTarget(currency)}
                        >
                          <Trash2 className="h-4 w-4" />
                          Delete
                        </Button>
                      </div>
                    </Card>
                  );
                })}
              </div>

              <div className="hidden md:block">
                <DataTable
                  columns={[
                    <SortHeader key="code" label="Code" active={sortBy === "code"} direction={sortDirection} onClick={() => toggleSort("code")} />,
                    <SortHeader key="name" label="English / Arabic Name" active={sortBy === "name"} direction={sortDirection} onClick={() => toggleSort("name")} />,
                    <SortHeader key="rate" label="Rate → EGP" active={sortBy === "rate"} direction={sortDirection} onClick={() => toggleSort("rate")} />,
                    <SortHeader key="status" label="Status" active={sortBy === "status"} direction={sortDirection} onClick={() => toggleSort("status")} />,
                    <SortHeader
                      key="updated_by"
                      label="Last updated by"
                      active={sortBy === "updated_by"}
                      direction={sortDirection}
                      onClick={() => toggleSort("updated_by")}
                    />,
                    "Actions",
                  ]}
                  scrollClassName="max-h-[50vh] overflow-auto"
                  stickyHeader
                >
                  {currencies.map((currency) => {
                    const locked = currency.code === "EGP" || currency.is_fixed;
                    const rateHint = currencyRateHint(currency);
                    return (
                      <tr key={currency.id} className="hover:bg-slate-50/80">
                        <td className="px-4 py-3 font-medium text-slate-900">{currency.code}</td>
                        <td className="px-4 py-3 text-slate-600">
                          <div className="font-medium text-slate-800">{currency.name}</div>
                          <div className="text-xs text-slate-500" dir="rtl">
                            {currency.arabic_name || "—"}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-slate-900">
                          <div>{formatRateToEgp(Number(currency.conversion_rate_to_egp) || 0)}</div>
                          {rateHint ? <div className="mt-0.5 text-xs text-slate-500">{rateHint}</div> : null}
                        </td>
                        <td className="px-4 py-3">
                          <Badge
                            className={
                              currency.is_active
                                ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                                : "border-rose-200 bg-rose-50 text-rose-700"
                            }
                          >
                            {currency.is_active ? "Active" : "Inactive"}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-slate-600">{currency.last_updated_by_name || "—"}</td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap gap-2">
                            <Button
                              variant="ghost"
                              className="w-auto border border-slate-200 bg-white"
                              onClick={() => beginEditCurrency(currency)}
                              disabled={locked}
                            >
                              {locked ? <Lock className="h-4 w-4" /> : null}
                              Edit
                            </Button>
                            <Button
                              variant="danger"
                              className="w-auto"
                              disabled={locked || deleteCurrencyMutation.isPending}
                              onClick={() => setDeleteTarget(currency)}
                            >
                              <Trash2 className="h-4 w-4" />
                              Delete
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </DataTable>
              </div>
            </>
          ) : (
            <EmptyState title="No currencies available" description="Create the first currency to begin finance configuration." />
          )}
        </div>
      </Card>

      <Drawer
        open={currencyDrawerOpen && editingCurrency !== null}
        onClose={() => {
          setCurrencyDrawerOpen(false);
          setEditingCurrency(null);
          setUnitsPerEgpInput("");
        }}
        title={editingCurrency?.id ? "Edit currency" : "Add currency"}
        description="Keep EGP locked at rate 1. For PKR-style quotes (1 EGP = 5.3 PKR), use the helper below or enter the EGP-per-unit rate directly."
      >
        {editingCurrency ? (
          <div className="space-y-4">
            {!editingCurrency.id ? (
              <Field label="Currency code (QuickBooks match)">
                <Input
                  value={editingCurrency.code}
                  placeholder="AED"
                  maxLength={10}
                  onChange={(event) =>
                    setEditingCurrency((prev) =>
                      prev ? { ...prev, code: event.target.value.toUpperCase().replace(/[^A-Z0-9$]/g, "") } : prev,
                    )
                  }
                />
                <p className="mt-1 text-xs text-slate-500">
                  Must match the Currency column in QuickBooks Account List exactly (e.g. AED for UAE Dirham, not UAE).
                </p>
              </Field>
            ) : null}
            <Field label="English Name for currency">
              <Input
                value={editingCurrency.name}
                placeholder="US Dollar"
                onChange={(event) => setEditingCurrency((prev) => (prev ? { ...prev, name: event.target.value } : prev))}
              />
            </Field>
            <Field label="Arabic Name for Currency">
              <Input
                value={editingCurrency.arabic_name}
                placeholder="دولار أمريكي"
                dir="rtl"
                onChange={(event) => setEditingCurrency((prev) => (prev ? { ...prev, arabic_name: event.target.value } : prev))}
              />
            </Field>
            {(() => {
              const isEgpLocked = editingCurrency.code === "EGP";
              const foreignLabel =
                editingCurrency.code.trim() ||
                editingCurrency.name.trim().slice(0, 3).toUpperCase() ||
                "units";
              const rateNum = parsePositiveNumber(editingCurrency.conversion_rate_to_egp);
              const previewLine =
                rateNum && !isEgpLocked ? `100 ${foreignLabel} ≈ ${foreignToEgp(100, rateNum).toFixed(2)} EGP` : null;

              return (
                <>
                  <Field label="Rate to EGP (EGP per 1 unit of currency)">
                    <Input
                      value={editingCurrency.conversion_rate_to_egp}
                      disabled={isEgpLocked}
                      placeholder="48.00"
                      step="0.01"
                      inputMode="decimal"
                      onChange={(event) => handleCurrencyRateInput(event.target.value)}
                    />
                    <p className="mt-1 text-xs text-slate-500">
                      Stored multiplier: payment EGP = amount × this rate. USD example: enter 48 if 1 USD = 48 EGP.
                    </p>
                  </Field>
                  {!isEgpLocked ? (
                    <Field label={`1 EGP equals (${foreignLabel})`}>
                      <Input
                        value={unitsPerEgpInput}
                        placeholder="5.3"
                        onChange={(event) => handleUnitsPerEgpInput(event.target.value)}
                      />
                      <p className="mt-1 text-xs text-slate-500">
                        For PKR: if 1 EGP = 5.3 PKR, enter 5.3 here OR enter 0.19 in Rate to EGP.
                      </p>
                    </Field>
                  ) : null}
                  {previewLine ? (
                    <p className="rounded-xl border border-indigo-100 bg-indigo-50/60 px-4 py-3 text-sm text-indigo-900">
                      {previewLine}
                    </p>
                  ) : null}
                </>
              );
            })()}
            {editingCurrency.id ? (
              <label className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
                <input
                  type="checkbox"
                  checked={editingCurrency.is_active}
                  onChange={(event) => setEditingCurrency((prev) => (prev ? { ...prev, is_active: event.target.checked } : prev))}
                />
                Active currency
              </label>
            ) : null}
            <div className="flex flex-col gap-3 sm:flex-row">
              <Button
                className="w-full"
                loading={createCurrencyMutation.isPending || updateCurrencyMutation.isPending}
                disabled={
                  !editingCurrency.name.trim() ||
                  !editingCurrency.arabic_name.trim() ||
                  Number(editingCurrency.conversion_rate_to_egp) <= 0 ||
                  (!editingCurrency.id && editingCurrency.code.trim().length < 3)
                }
                onClick={submitCurrency}
              >
                {editingCurrency.id ? "Save changes" : "Create currency"}
              </Button>
              <Button
                variant="ghost"
                className="w-full border border-slate-200 bg-white"
                onClick={() => {
                  setCurrencyDrawerOpen(false);
                  setEditingCurrency(null);
                  setUnitsPerEgpInput("");
                }}
              >
                Cancel
              </Button>
            </div>
          </div>
        ) : null}
      </Drawer>

      <Modal
        open={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        title="Deactivate currency"
        description={deleteTarget ? `This will mark ${deleteTarget.code} as inactive.` : undefined}
      >
        <div className="space-y-4">
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            Historical finance records stay intact, but the currency will no longer be offered to operational users.
          </div>
          <div className="flex flex-col gap-3 sm:flex-row">
            <Button
              variant="danger"
              className="w-full"
              loading={deleteCurrencyMutation.isPending}
              onClick={() => {
                if (!deleteTarget) return;
                deleteCurrencyMutation.mutate(deleteTarget.id, {
                  onSuccess: () => setDeleteTarget(null),
                });
              }}
            >
              Confirm deactivate
            </Button>
            <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
          </div>
        </div>
      </Modal>
    </>
  );
}
