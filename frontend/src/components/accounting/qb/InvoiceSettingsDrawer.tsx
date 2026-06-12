import { QbDrawer } from "../../expenses/qb/QbShell";

export type InvoiceFormSettings = {
  show_service_date: boolean;
  show_ship_to: boolean;
  show_sku: boolean;
  show_product_service: boolean;
  print_later: boolean;
  send_later: boolean;
  design_template: "modern" | "standard";
};

export const DEFAULT_INVOICE_FORM_SETTINGS: InvoiceFormSettings = {
  show_service_date: true,
  show_ship_to: false,
  show_sku: false,
  show_product_service: true,
  print_later: false,
  send_later: false,
  design_template: "standard",
};

type InvoiceSettingsDrawerProps = {
  open: boolean;
  onClose: () => void;
  settings: InvoiceFormSettings;
  onChange: (patch: Partial<InvoiceFormSettings>) => void;
  invoiceNo: string;
};

function ToggleRow({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <label className="flex items-center justify-between gap-3 py-2 text-sm">
      <span>{label}</span>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    </label>
  );
}

export function InvoiceSettingsDrawer({ open, onClose, settings, onChange, invoiceNo }: InvoiceSettingsDrawerProps) {
  return (
    <QbDrawer open={open} onClose={onClose} title={`Invoice ${invoiceNo || "new"}`}>
      <div className="space-y-6 p-4">
        <section>
          <div className="mb-2 flex items-center justify-between">
            <h4 className="font-semibold">Customisation</h4>
            <button type="button" className="qb-link text-xs">
              Edit default settings
            </button>
          </div>
          <ToggleRow label="Service date" checked={settings.show_service_date} onChange={(v) => onChange({ show_service_date: v })} />
          <ToggleRow label="Ship to" checked={settings.show_ship_to} onChange={(v) => onChange({ show_ship_to: v })} />
          <ToggleRow label="Product/service" checked={settings.show_product_service} onChange={(v) => onChange({ show_product_service: v })} />
          <ToggleRow label="SKU" checked={settings.show_sku} onChange={(v) => onChange({ show_sku: v })} />
        </section>
        <section className="border-t border-[var(--qb-border)] pt-4">
          <h4 className="mb-2 font-semibold">Design</h4>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              checked={settings.design_template === "modern"}
              onChange={() => onChange({ design_template: "modern" })}
            />
            Modern
          </label>
          <label className="mt-2 flex items-center gap-2 text-sm">
            <input
              type="radio"
              checked={settings.design_template === "standard"}
              onChange={() => onChange({ design_template: "standard" })}
            />
            Standard
          </label>
        </section>
        <section className="border-t border-[var(--qb-border)] pt-4">
          <h4 className="mb-2 font-semibold">Scheduling</h4>
          <ToggleRow label="Print later" checked={settings.print_later} onChange={(v) => onChange({ print_later: v })} />
          <ToggleRow label="Send later" checked={settings.send_later} onChange={(v) => onChange({ send_later: v })} />
        </section>
      </div>
    </QbDrawer>
  );
}
