import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Printer, Upload } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { fetchBankAccounts } from "../lib/bankAccounts";
import { downloadJournalPdf } from "../lib/documentPdf";
import { QbCurrencyRateBar } from "../components/accounting/qb/QbCurrencyRateBar";
import { QbDocumentFooter } from "../components/accounting/qb/QbDocumentFooter";
import { QbDocumentTaxSummary } from "../components/accounting/qb/QbDocumentTaxSummary";
import { JournalEntryLineGrid } from "../components/accounting/qb/JournalEntryLineGrid";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbDatePicker, QbPageShell } from "../components/expenses/qb/QbShell";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import {
  createJournalEntry,
  deleteJournalEntry,
  emptyJournalLine,
  fetchJournalEntry,
  fetchNextJournalNo,
  parseJournalCsv,
  sumJournalLines,
  updateJournalEntry,
  type JournalEntryLine,
} from "../lib/accountingDocs";
import { deskTodayIso, type ExpenseDetail } from "../lib/expenses";
import { buildTaxRatesById, computeJournalTaxSummary } from "../lib/taxTotals";
import { getApiErrorMessage } from "../lib/apiErrors";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function JournalEntryFormPage() {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const isNew = !id || id === "new";
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);

  const [journalNo, setJournalNo] = useState("");
  const [journalDate, setJournalDate] = useState(deskTodayIso());
  const [currencyId, setCurrencyId] = useState("");
  const [exchangeRate, setExchangeRate] = useState("");
  const [memo, setMemo] = useState("");
  const [taxMode, setTaxMode] = useState<ExpenseDetail["tax_mode"]>("exclusive");
  const [lines, setLines] = useState<JournalEntryLine[]>([emptyJournalLine(), emptyJournalLine()]);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const detailQuery = useQuery({
    queryKey: ["journal-entry", id],
    enabled: !isNew && Boolean(id),
    queryFn: () => fetchJournalEntry(Number(id)),
  });

  const nextNoQuery = useQuery({
    queryKey: ["journal-next-no"],
    enabled: isNew,
    queryFn: fetchNextJournalNo,
  });

  const taxRatesQuery = useQuery({
    queryKey: ["expense-tax-rates", "active"],
    queryFn: async () =>
      apiData<{ id: number; name: string; rate_percent: string }[]>(
        await api.get("/api/expenses/tax-rates/?is_active=true"),
      ),
  });

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () =>
      apiData<{ id: number; code: string; name: string; conversion_rate_to_egp?: string }[]>(
        await api.get("/api/config/currencies/"),
      ),
  });

  const taxRatesById = useMemo(() => buildTaxRatesById(taxRatesQuery.data ?? []), [taxRatesQuery.data]);

  const currencyCode =
    currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.code ?? detailQuery.data?.currency_code ?? "EGP";

  const conversionRateToEgp = Number.parseFloat(
    exchangeRate ||
      currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.conversion_rate_to_egp ||
      "1",
  );

  const lineTotals = useMemo(() => sumJournalLines(lines), [lines]);

  const taxSummary = useMemo(
    () => computeJournalTaxSummary(lines, taxMode, taxRatesById, conversionRateToEgp, currencyCode),
    [lines, taxMode, taxRatesById, conversionRateToEgp, currencyCode],
  );

  useEffect(() => {
    if (isNew && nextNoQuery.data) setJournalNo(String(nextNoQuery.data.journal_no));
  }, [isNew, nextNoQuery.data]);

  useEffect(() => {
    if (!isNew || currencyId || !currenciesQuery.data?.length) return;
    const egp = currenciesQuery.data.find((c) => c.code === "EGP");
    if (egp) setCurrencyId(String(egp.id));
  }, [isNew, currencyId, currenciesQuery.data]);

  useEffect(() => {
    const d = detailQuery.data;
    if (!d || isNew) return;
    setJournalNo(String(d.journal_no));
    setJournalDate(d.journal_date);
    setCurrencyId(String(d.currency_id));
    setExchangeRate(d.exchange_rate);
    setMemo(d.memo);
    setLines(d.lines.length ? d.lines : [emptyJournalLine(), emptyJournalLine()]);
  }, [detailQuery.data, isNew]);

  useEffect(() => {
    if (isNew && searchParams.get("import") === "1") fileRef.current?.click();
  }, [isNew, searchParams]);

  const readOnly = Boolean(detailQuery.data?.is_voided);

  const deleteMutation = useMutation({
    mutationFn: () => deleteJournalEntry(Number(id)),
    onSuccess: () => {
      toast.success("Journal entry deleted.");
      void queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
      navigate("/dashboard/accounting-team/journal-entries");
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  const validate = (): boolean => {
    if (!journalDate) {
      toast.error("Journal date is required.");
      return false;
    }
    if (!journalNo) {
      toast.error("Journal number is required.");
      return false;
    }
    if (!currencyId) {
      toast.error("Currency is required.");
      return false;
    }
    const totals = sumJournalLines(lines);
    if (totals.debit !== totals.credit || totals.debit <= 0) {
      toast.error("Journal must be balanced with debits equal to credits.");
      return false;
    }
    if (!lines.some((ln) => ln.bank_account_id)) {
      toast.error("At least one line needs an account.");
      return false;
    }
    return true;
  };

  const buildPayload = () => ({
    journal_no: Number(journalNo),
    journal_date: journalDate,
    currency_id: Number(currencyId),
    exchange_rate: exchangeRate || "1",
    memo,
    lines: lines.map((ln, i) => ({
      line_no: i + 1,
      bank_account_id: ln.bank_account_id,
      debit: ln.debit || "0",
      credit: ln.credit || "0",
      description: ln.description,
      customer_id: ln.customer_id,
      project_id: ln.project_id ?? null,
      tax_rate_id: taxMode === "out_of_scope" ? null : ln.tax_rate_id,
    })),
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      if (isNew) return createJournalEntry(payload);
      return updateJournalEntry(Number(id), payload);
    },
    onSuccess: (data) => {
      toast.success("Journal entry saved.");
      void queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
      navigate(`/dashboard/accounting-team/journal-entries/${data.id}`);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const handleImport = async (file: File) => {
    const text = await file.text();
    const parsed = parseJournalCsv(text);
    if (!parsed.length) {
      toast.error("No valid rows in CSV.");
      return;
    }
    const { results: accounts } = await fetchBankAccounts({ is_active: "true", limit: 500, include_balance: "false" });
    const mapped: JournalEntryLine[] = parsed.map((row) => {
      const hit = accounts.find((a) => `${a.code} ${a.name}`.includes(row.account) || a.code === row.account);
      return {
        bank_account_id: hit?.id ?? null,
        debit: row.debit,
        credit: row.credit,
        description: row.description,
        customer_id: null,
        tax_rate_id: null,
      };
    });
    setLines(mapped);
    toast.success(`Imported ${mapped.length} lines.`);
  };

  const updateLine = (index: number, patch: Partial<JournalEntryLine>) => {
    setLines((prev) => prev.map((ln, i) => (i === index ? { ...ln, ...patch } : ln)));
  };

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title={`Journal Entry #${journalNo || "…"}`} subtitle="Balanced journal posting to register.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/journal-entries" />
      <QbPageShell
        title={`Journal Entry #${journalNo || "…"}`}
        className="qb-page-compact"
        actions={
          !readOnly ? (
            <>
              <input ref={fileRef} type="file" accept=".csv" className="hidden" onChange={(e) => e.target.files?.[0] && void handleImport(e.target.files[0])} />
              <button type="button" onClick={() => fileRef.current?.click()} className="inline-flex items-center gap-2 rounded border px-3 py-2 text-sm hover:bg-slate-50">
                <Upload className="h-4 w-4" />
                Import
              </button>
            </>
          ) : null
        }
      >
        <QbCard className="p-4 sm:p-6">
          <div className="mb-6 grid gap-4 md:grid-cols-2">
            <QbCurrencyRateBar
              currencyId={currencyId}
              onCurrencyChange={(nextId) => {
                setCurrencyId(nextId);
                setExchangeRate("");
              }}
              exchangeRate={exchangeRate}
              onExchangeRateChange={setExchangeRate}
              disabled={readOnly}
            />
            <QbDatePicker label="Journal date" value={journalDate} onChange={setJournalDate} />
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Journal no.</label>
              <input
                value={journalNo}
                onChange={(e) => setJournalNo(e.target.value.replace(/\D/g, ""))}
                disabled={readOnly}
                className="qb-input w-full rounded border border-[var(--qb-border)] px-3 py-2 text-sm"
              />
            </div>
          </div>
          <JournalEntryLineGrid
            lines={lines}
            currencyCode={currencyCode}
            taxMode={taxMode}
            onTaxModeChange={setTaxMode}
            onUpdateLine={updateLine}
            onAddLine={() => setLines((prev) => [...prev, emptyJournalLine()])}
            onCopyLine={(i) => setLines((prev) => [...prev.slice(0, i + 1), { ...prev[i] }, ...prev.slice(i + 1)])}
            onRemoveLine={(i) => setLines((prev) => (prev.length <= 2 ? prev : prev.filter((_, idx) => idx !== i)))}
            readOnly={readOnly}
          />
          <QbDocumentTaxSummary
            {...taxSummary}
            currencyCode={currencyCode}
            balanceLabel={`Debit total (${currencyCode})`}
          />
          <div className="mt-2 rounded border border-[var(--qb-border)] bg-white px-4 py-3 text-sm">
            <div className="flex flex-wrap justify-end gap-x-8 gap-y-1">
              <span>
                Debits: <strong>{lineTotals.debit.toFixed(2)}</strong>
              </span>
              <span>
                Credits: <strong>{lineTotals.credit.toFixed(2)}</strong>
              </span>
              <span className={lineTotals.debit === lineTotals.credit ? "text-emerald-700" : "text-rose-600"}>
                {lineTotals.debit === lineTotals.credit ? "Balanced" : `Out of balance by ${Math.abs(lineTotals.debit - lineTotals.credit).toFixed(2)}`}
              </span>
              {currencyCode !== "EGP" ? (
                <span className="text-slate-600">
                  Total EGP: <strong>{(lineTotals.debit * conversionRateToEgp).toFixed(2)}</strong>
                </span>
              ) : null}
            </div>
          </div>
          <div className="mt-4">
            <label className="mb-1 block text-xs font-medium text-slate-600">Memo</label>
            <textarea value={memo} onChange={(e) => setMemo(e.target.value)} dir="auto" rows={2} disabled={readOnly} className="w-full rounded border px-3 py-2 text-sm" />
          </div>
          {!readOnly ? (
            <QbDocumentFooter
              onCancel={() => navigate("/dashboard/accounting-team/journal-entries")}
              onClear={() => {
                setLines([emptyJournalLine(), emptyJournalLine()]);
                setMemo("");
              }}
              onPrint={() => {
                if (isNew || !id) {
                  toast.error("Save the journal entry before printing.");
                  return;
                }
                void downloadJournalPdf(Number(id), journalNo || id).catch(() => {
                  toast.error("Could not generate journal entry PDF.");
                });
              }}
              onSave={() => {
                if (validate()) saveMutation.mutate();
              }}
              onSaveAndNew={() => {
                if (validate()) saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/journal-entries/new") });
              }}
              onSaveAndClose={() => {
                if (validate()) saveMutation.mutate(undefined, { onSuccess: () => navigate("/dashboard/accounting-team/journal-entries") });
              }}
              saving={saveMutation.isPending}
            />
          ) : (
            <div className="mt-4 flex flex-wrap items-center justify-end gap-3 border-t border-[var(--qb-border)] pt-4">
              <button
                type="button"
                onClick={() => navigate("/dashboard/accounting-team/journal-entries")}
                className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-50"
              >
                Back to list
              </button>
              {!isNew ? (
                <button
                  type="button"
                  onClick={() => setDeleteOpen(true)}
                  className="rounded border border-red-200 px-4 py-2 text-sm font-medium text-red-600 hover:bg-red-50"
                >
                  Delete
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => {
                  if (isNew || !id) {
                    toast.error("Save the journal entry before printing.");
                    return;
                  }
                  void downloadJournalPdf(Number(id), journalNo || id).catch(() => {
                    toast.error("Could not generate journal entry PDF.");
                  });
                }}
                className="inline-flex items-center gap-2 rounded bg-[var(--qb-green,#2ca01c)] px-4 py-2 text-sm font-semibold text-white hover:opacity-90"
              >
                <Printer className="h-4 w-4" />
                Print / Download PDF
              </button>
            </div>
          )}
        </QbCard>
      </QbPageShell>
      <ConfirmDialog
        open={deleteOpen}
        title={`Delete journal #${journalNo || id}?`}
        description="This permanently removes the journal entry and all related register rows, including void reversals."
        loading={deleteMutation.isPending}
        onClose={() => setDeleteOpen(false)}
        onConfirm={() => deleteMutation.mutate()}
      />
    </DashboardLayout>
  );
}
