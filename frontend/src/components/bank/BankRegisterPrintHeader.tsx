type Props = {
  accountCode: string;
  accountName: string;
  accountTypeLabel?: string;
  dateFrom?: string;
  dateTo?: string;
};

function formatPeriod(dateFrom?: string, dateTo?: string): string {
  if (dateFrom && dateTo) {
    if (dateFrom === dateTo) return `As of ${dateTo}`;
    return `${dateFrom} — ${dateTo}`;
  }
  if (dateTo) return `As of ${dateTo}`;
  if (dateFrom) return `From ${dateFrom}`;
  return "All dates";
}

export function BankRegisterPrintHeader({
  accountCode,
  accountName,
  accountTypeLabel,
  dateFrom,
  dateTo,
}: Props) {
  const period = formatPeriod(dateFrom, dateTo);
  const generatedAt = new Date().toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

  return (
    <div className="qb-register-print-header hidden border-b border-slate-200 px-4 py-3 print:block print:px-0 print:py-4">
      <div className="text-center print:mb-3">
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Sky-Line Tours</p>
        <h1 className="mt-1 text-lg font-semibold text-slate-900 print:text-xl">
          Account Register — {accountCode} {accountName}
        </h1>
        {accountTypeLabel ? <p className="text-xs text-slate-500">{accountTypeLabel}</p> : null}
        <p className="mt-1 text-sm text-slate-600">{period}</p>
        <p className="mt-1 text-xs text-slate-400">Generated {generatedAt}</p>
      </div>
    </div>
  );
}
