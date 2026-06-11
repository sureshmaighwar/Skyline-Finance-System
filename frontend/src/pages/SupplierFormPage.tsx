import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { QbCurrencyRateBar } from "../components/accounting/qb/QbCurrencyRateBar";
import { QbDocumentFooter } from "../components/accounting/qb/QbDocumentFooter";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbAttachmentZone, QbCard, QbPageShell, QbSearchableSelect } from "../components/expenses/qb/QbShell";
import { createSupplier, fetchBillPaymentTerms, fetchSupplier, updateSupplier, type SupplierDetail } from "../lib/accountingDocs";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

const EMPTY: Partial<SupplierDetail> = {
  display_name: "",
  company_name: "",
  email: "",
  phone: "",
  mobile: "",
  notes: "",
  street_address_1: "",
  city: "",
  country: "",
  is_active: true,
};

export default function SupplierFormPage() {
  const { id } = useParams();
  const isNew = !id || id === "new";
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [form, setForm] = useState<Partial<SupplierDetail>>(EMPTY);
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");

  const detailQuery = useQuery({
    queryKey: ["supplier", id],
    enabled: !isNew && Boolean(id),
    queryFn: () => fetchSupplier(Number(id)),
  });

  const termsQuery = useQuery({
    queryKey: ["bill-payment-terms"],
    queryFn: fetchBillPaymentTerms,
  });

  const categoriesQuery = useQuery({
    queryKey: ["expense-categories-dropdown"],
    queryFn: async () => apiData<{ id: number; name: string }[]>(await api.get("/api/expenses/categories/?is_active=true&limit=500")),
  });

  const termOptions = (termsQuery.data ?? []).map((t) => ({ value: String(t.id), label: t.name }));

  useEffect(() => {
    const d = detailQuery.data;
    if (!d || isNew) return;
    setForm(d);
    setCurrencyId(String(d.currency_id));
  }, [detailQuery.data, isNew]);

  const patch = (key: keyof SupplierDetail, value: unknown) => setForm((prev) => ({ ...prev, [key]: value }));

  const validate = (): boolean => {
    if (!form.display_name?.trim()) {
      toast.error("Display name is required.");
      return false;
    }
    if (!currencyId) {
      toast.error("Currency is required.");
      return false;
    }
    return true;
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = { ...form, currency_id: Number(currencyId) };
      if (isNew) return createSupplier(payload);
      return updateSupplier(Number(id), payload);
    },
    onSuccess: (data) => {
      toast.success("Supplier saved.");
      void queryClient.invalidateQueries({ queryKey: ["suppliers"] });
      navigate(`/dashboard/accounting-team/suppliers/${data.id}`);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const currencyLocked = Boolean(form.currency_locked);

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title={isNew ? "New Supplier" : form.display_name || "Supplier"} subtitle="QuickBooks-style supplier profile.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/suppliers" />
      <QbPageShell title={isNew ? "New Supplier" : form.display_name || "Supplier"} className="qb-page-compact">
        <QbCard className="space-y-6 p-4 sm:p-6">
          <section>
            <h3 className="mb-3 text-sm font-semibold text-slate-800">Currency</h3>
            <QbCurrencyRateBar
              currencyId={currencyId}
              onCurrencyChange={(nextId) => {
                setCurrencyId(nextId);
                setExchangeRate("");
              }}
              exchangeRate={exchangeRate}
              onExchangeRateChange={setExchangeRate}
              disabled={currencyLocked}
            />
            {currencyLocked ? <p className="mt-2 text-xs text-slate-500">After you save this supplier you cannot change their currency.</p> : null}
          </section>
          <section>
            <h3 className="mb-3 text-sm font-semibold text-slate-800">Name and contact</h3>
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">Display name *</label>
                <input value={form.display_name ?? ""} onChange={(e) => patch("display_name", e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">Company name</label>
                <input value={form.company_name ?? ""} onChange={(e) => patch("company_name", e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">Email</label>
                <input type="email" value={form.email ?? ""} onChange={(e) => patch("email", e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">Phone</label>
                <input value={form.phone ?? ""} onChange={(e) => patch("phone", e.target.value)} className="qb-input w-full rounded border px-3 py-2 text-sm" />
              </div>
            </div>
          </section>
          <section>
            <h3 className="mb-3 text-sm font-semibold text-slate-800">Address</h3>
            <div className="grid gap-4 md:grid-cols-2">
              <input placeholder="Street address 1" value={form.street_address_1 ?? ""} onChange={(e) => patch("street_address_1", e.target.value)} className="qb-input rounded border px-3 py-2 text-sm md:col-span-2" />
              <input placeholder="City" value={form.city ?? ""} onChange={(e) => patch("city", e.target.value)} className="qb-input rounded border px-3 py-2 text-sm" />
              <input placeholder="Country" value={form.country ?? ""} onChange={(e) => patch("country", e.target.value)} className="qb-input rounded border px-3 py-2 text-sm" />
            </div>
          </section>
          <section>
            <h3 className="mb-3 text-sm font-semibold text-slate-800">Notes and attachments</h3>
            <textarea value={form.notes ?? ""} onChange={(e) => patch("notes", e.target.value)} dir="auto" rows={3} className="mb-4 w-full rounded border px-3 py-2 text-sm" />
            {!isNew ? (
              <QbAttachmentZone
                attachments={form.attachments ?? []}
                onUpload={async (file) => {
                  const fd = new FormData();
                  fd.append("file", file);
                  await api.post(`/api/suppliers/${id}/attachments/`, fd);
                  void detailQuery.refetch();
                }}
                onDelete={async (attId) => {
                  await api.delete(`/api/suppliers/attachments/${attId}/`);
                  void detailQuery.refetch();
                }}
              />
            ) : null}
          </section>
          <section>
            <h3 className="mb-3 text-sm font-semibold text-slate-800">Additional info</h3>
            <div className="grid gap-4 md:grid-cols-2">
              <QbSearchableSelect
                label="Payment terms"
                value={form.payment_term_id ? String(form.payment_term_id) : ""}
                options={termOptions}
                onChange={(v) => patch("payment_term_id", v ? Number(v) : null)}
              />
              <QbSearchableSelect
                label="Default expense category"
                value={form.default_expense_category_id ? String(form.default_expense_category_id) : ""}
                options={(categoriesQuery.data ?? []).map((c) => ({ value: String(c.id), label: c.name }))}
                onChange={(v) => patch("default_expense_category_id", v ? Number(v) : null)}
                isLoading={categoriesQuery.isLoading}
                isError={categoriesQuery.isError}
                emptyMessage="No categories yet — add in Expense Categories"
              />
            </div>
          </section>
          <QbDocumentFooter
            onCancel={() => navigate("/dashboard/accounting-team/suppliers")}
            onSave={() => validate() && saveMutation.mutate()}
            onSaveAndNew={() => validate() && saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/suppliers/new") })}
            onSaveAndClose={() => validate() && saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/suppliers") })}
            saving={saveMutation.isPending}
          />
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
