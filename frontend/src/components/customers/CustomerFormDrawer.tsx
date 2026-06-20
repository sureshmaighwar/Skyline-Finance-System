import { useEffect, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import api from "../../api";
import { apiData } from "../../envelope";
import { QbCurrencyRateBar } from "../accounting/qb/QbCurrencyRateBar";
import { QbDrawer } from "../expenses/qb/QbShell";
import {
  createCustomer,
  fetchBillPaymentTerms,
  fetchCustomer,
  updateCustomer,
  type CustomerDetail,
} from "../../lib/accountingDocs";

type Props = {
  open: boolean;
  customerId: number | null;
  onClose: () => void;
  onSaved: (customer?: CustomerDetail) => void;
};

const emptyForm = (): Record<string, string | boolean> => ({
  display_name: "",
  company_name: "",
  title: "",
  first_name: "",
  middle_name: "",
  last_name: "",
  suffix: "",
  email: "",
  phone: "",
  mobile: "",
  fax: "",
  email_cc: "",
  email_bcc: "",
  other: "",
  website: "",
  is_sub_customer: false,
  billing_address_line_1: "",
  billing_address_line_2: "",
  billing_city: "",
  billing_province: "",
  billing_postal_code: "",
  billing_country: "",
  shipping_same_as_billing: true,
  shipping_address_line_1: "",
  shipping_address_line_2: "",
  shipping_city: "",
  shipping_province: "",
  shipping_postal_code: "",
  shipping_country: "",
  payment_term_id: "",
  primary_payment_method_id: "",
  sales_form_delivery: "",
  invoice_language: "en",
  sales_tax_registration: "",
  opening_balance: "",
  opening_balance_as_of: "",
  notes: "",
  currency_id: "",
  exchange_rate: "",
  is_active: true,
});

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <h3 className="mb-3 text-sm font-semibold text-slate-800">{title}</h3>
      <div className="space-y-3">{children}</div>
    </div>
  );
}

function Field({
  label,
  value,
  onChange,
  type = "text",
  required,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  type?: string;
  required?: boolean;
}) {
  return (
    <div>
      <label className="mb-1 block text-xs font-medium text-slate-600">
        {label}
        {required ? " *" : ""}
      </label>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm"
      />
    </div>
  );
}

export function CustomerFormDrawer({ open, customerId, onClose, onSaved }: Props) {
  const queryClient = useQueryClient();
  const isEdit = customerId != null;
  const [form, setForm] = useState(emptyForm);

  const detailQuery = useQuery({
    queryKey: ["customer-detail", customerId],
    queryFn: () => fetchCustomer(customerId!),
    enabled: open && isEdit,
  });

  const paymentMethodsQuery = useQuery({
    queryKey: ["expense-payment-methods", "active"],
    queryFn: async () =>
      apiData<{ id: number; name: string }[]>(await api.get("/api/expenses/payment-methods/?is_active=true")),
    enabled: open,
  });

  const paymentTermsQuery = useQuery({
    queryKey: ["bill-payment-terms"],
    queryFn: fetchBillPaymentTerms,
    enabled: open,
  });

  useEffect(() => {
    if (!open) {
      setForm(emptyForm());
      return;
    }
    if (isEdit && detailQuery.data) {
      const d = detailQuery.data;
      setForm({
        display_name: d.display_name || d.name || "",
        company_name: d.company_name || "",
        title: d.title || "",
        first_name: d.first_name || "",
        middle_name: d.middle_name || "",
        last_name: d.last_name || "",
        suffix: d.suffix || "",
        email: d.email || "",
        phone: d.phone || "",
        mobile: d.mobile || "",
        fax: d.fax || "",
        email_cc: d.email_cc || "",
        email_bcc: d.email_bcc || "",
        other: d.other || "",
        website: d.website || "",
        is_sub_customer: d.is_sub_customer,
        billing_address_line_1: d.billing_address_line_1 || "",
        billing_address_line_2: d.billing_address_line_2 || "",
        billing_city: d.billing_city || "",
        billing_province: d.billing_province || "",
        billing_postal_code: d.billing_postal_code || "",
        billing_country: d.billing_country || "",
        shipping_same_as_billing: d.shipping_same_as_billing,
        shipping_address_line_1: d.shipping_address_line_1 || "",
        shipping_address_line_2: d.shipping_address_line_2 || "",
        shipping_city: d.shipping_city || "",
        shipping_province: d.shipping_province || "",
        shipping_postal_code: d.shipping_postal_code || "",
        shipping_country: d.shipping_country || "",
        payment_term_id: d.payment_term_id ? String(d.payment_term_id) : "",
        primary_payment_method_id: d.primary_payment_method_id ? String(d.primary_payment_method_id) : "",
        sales_form_delivery: d.sales_form_delivery || "",
        invoice_language: d.invoice_language || "en",
        sales_tax_registration: d.sales_tax_registration || "",
        opening_balance: d.opening_balance ?? "",
        opening_balance_as_of: d.opening_balance_as_of ?? "",
        notes: d.notes || "",
        currency_id: d.currency_id ? String(d.currency_id) : "",
        exchange_rate: "",
        is_active: d.is_active,
      });
    }
  }, [open, isEdit, detailQuery.data]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload: Record<string, unknown> = {
        display_name: String(form.display_name).trim(),
        company_name: form.company_name,
        title: form.title,
        first_name: form.first_name,
        middle_name: form.middle_name,
        last_name: form.last_name,
        suffix: form.suffix,
        email: form.email,
        phone: form.phone,
        mobile: form.mobile,
        fax: form.fax,
        email_cc: form.email_cc,
        email_bcc: form.email_bcc,
        other: form.other,
        website: form.website,
        is_sub_customer: form.is_sub_customer,
        billing_address_line_1: form.billing_address_line_1,
        billing_address_line_2: form.billing_address_line_2,
        billing_city: form.billing_city,
        billing_province: form.billing_province,
        billing_postal_code: form.billing_postal_code,
        billing_country: form.billing_country,
        shipping_same_as_billing: form.shipping_same_as_billing,
        shipping_address_line_1: form.shipping_address_line_1,
        shipping_address_line_2: form.shipping_address_line_2,
        shipping_city: form.shipping_city,
        shipping_province: form.shipping_province,
        shipping_postal_code: form.shipping_postal_code,
        shipping_country: form.shipping_country,
        payment_term_id: form.payment_term_id ? Number(form.payment_term_id) : null,
        primary_payment_method_id: form.primary_payment_method_id ? Number(form.primary_payment_method_id) : null,
        sales_form_delivery: form.sales_form_delivery,
        invoice_language: form.invoice_language,
        sales_tax_registration: form.sales_tax_registration,
        opening_balance: form.opening_balance ? form.opening_balance : null,
        opening_balance_as_of: form.opening_balance_as_of || null,
        notes: form.notes,
        currency_id: form.currency_id ? Number(form.currency_id) : null,
        is_active: form.is_active,
      };
      if (isEdit && customerId) return updateCustomer(customerId, payload);
      return createCustomer(payload);
    },
    onSuccess: (data) => {
      toast.success(isEdit ? "Customer updated." : "Customer created.");
      void queryClient.invalidateQueries({ queryKey: ["customers-dropdown"] });
      onSaved(data);
      onClose();
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const set = (key: string, value: string | boolean) => setForm((prev) => ({ ...prev, [key]: value }));

  return (
    <QbDrawer
      open={open}
      title={isEdit ? "Edit customer" : "New customer"}
      onClose={onClose}
      footer={
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="rounded border px-3 py-2 text-sm">
            Cancel
          </button>
          <button
            type="button"
            disabled={saveMutation.isPending || (isEdit && detailQuery.isLoading)}
            onClick={() => {
              if (!String(form.display_name).trim()) {
                toast.error("Customer display name is required.");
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
      <div className="space-y-4 p-4">
        <QbCurrencyRateBar
          currencyId={String(form.currency_id)}
          onCurrencyChange={(v) => set("currency_id", v)}
          exchangeRate={String(form.exchange_rate)}
          onExchangeRateChange={(v) => set("exchange_rate", v)}
        />

        <Section title="Name and contact">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Title" value={String(form.title)} onChange={(v) => set("title", v)} />
            <Field label="First name" value={String(form.first_name)} onChange={(v) => set("first_name", v)} />
            <Field label="Middle name" value={String(form.middle_name)} onChange={(v) => set("middle_name", v)} />
            <Field label="Last name" value={String(form.last_name)} onChange={(v) => set("last_name", v)} />
          </div>
          <Field label="Customer display name" value={String(form.display_name)} onChange={(v) => set("display_name", v)} required />
          <Field label="Company name" value={String(form.company_name)} onChange={(v) => set("company_name", v)} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Email" value={String(form.email)} onChange={(v) => set("email", v)} type="email" />
            <Field label="Phone" value={String(form.phone)} onChange={(v) => set("phone", v)} />
            <Field label="Mobile" value={String(form.mobile)} onChange={(v) => set("mobile", v)} />
            <Field label="Fax" value={String(form.fax)} onChange={(v) => set("fax", v)} />
            <Field label="Cc" value={String(form.email_cc)} onChange={(v) => set("email_cc", v)} />
            <Field label="Bcc" value={String(form.email_bcc)} onChange={(v) => set("email_bcc", v)} />
            <Field label="Other" value={String(form.other)} onChange={(v) => set("other", v)} />
            <Field label="Website" value={String(form.website)} onChange={(v) => set("website", v)} />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={Boolean(form.is_sub_customer)} onChange={(e) => set("is_sub_customer", e.target.checked)} />
            Is a sub-customer
          </label>
        </Section>

        <Section title="Billing address">
          <Field label="Street 1" value={String(form.billing_address_line_1)} onChange={(v) => set("billing_address_line_1", v)} />
          <Field label="Street 2" value={String(form.billing_address_line_2)} onChange={(v) => set("billing_address_line_2", v)} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="City" value={String(form.billing_city)} onChange={(v) => set("billing_city", v)} />
            <Field label="Province" value={String(form.billing_province)} onChange={(v) => set("billing_province", v)} />
            <Field label="Postal code" value={String(form.billing_postal_code)} onChange={(v) => set("billing_postal_code", v)} />
            <Field label="Country" value={String(form.billing_country)} onChange={(v) => set("billing_country", v)} />
          </div>
        </Section>

        <Section title="Shipping address">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={Boolean(form.shipping_same_as_billing)}
              onChange={(e) => set("shipping_same_as_billing", e.target.checked)}
            />
            Same as billing address
          </label>
          {!form.shipping_same_as_billing ? (
            <>
              <Field label="Street 1" value={String(form.shipping_address_line_1)} onChange={(v) => set("shipping_address_line_1", v)} />
              <Field label="Street 2" value={String(form.shipping_address_line_2)} onChange={(v) => set("shipping_address_line_2", v)} />
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="City" value={String(form.shipping_city)} onChange={(v) => set("shipping_city", v)} />
                <Field label="Province" value={String(form.shipping_province)} onChange={(v) => set("shipping_province", v)} />
                <Field label="Postal code" value={String(form.shipping_postal_code)} onChange={(v) => set("shipping_postal_code", v)} />
                <Field label="Country" value={String(form.shipping_country)} onChange={(v) => set("shipping_country", v)} />
              </div>
            </>
          ) : null}
        </Section>

        <Section title="Payments">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Payment terms</label>
              <select
                value={String(form.payment_term_id)}
                onChange={(e) => set("payment_term_id", e.target.value)}
                className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm"
              >
                <option value="">Select terms</option>
                {(paymentTermsQuery.data ?? []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Primary payment method</label>
              <select
                value={String(form.primary_payment_method_id)}
                onChange={(e) => set("primary_payment_method_id", e.target.value)}
                className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm"
              >
                <option value="">Select method</option>
                {(paymentMethodsQuery.data ?? []).map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </div>
            <Field label="Sales form delivery" value={String(form.sales_form_delivery)} onChange={(v) => set("sales_form_delivery", v)} />
            <Field label="Invoice language" value={String(form.invoice_language)} onChange={(v) => set("invoice_language", v)} />
          </div>
        </Section>

        <Section title="Additional info">
          <Field label="Sales tax registration" value={String(form.sales_tax_registration)} onChange={(v) => set("sales_tax_registration", v)} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Opening balance (reference)" value={String(form.opening_balance)} onChange={(v) => set("opening_balance", v)} />
            <Field label="As of" value={String(form.opening_balance_as_of)} onChange={(v) => set("opening_balance_as_of", v)} type="date" />
          </div>
          <p className="text-xs text-slate-500">Opening balance is stored for reference only and does not post to the ledger.</p>
        </Section>

        <Section title="Notes">
          <textarea
            value={String(form.notes)}
            onChange={(e) => set("notes", e.target.value)}
            rows={4}
            className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm"
            placeholder="Add details you want to remember."
          />
        </Section>
      </div>
    </QbDrawer>
  );
}
