import { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";

type GlMirrorSectionsHelpProps = {
  fileLineCount: number | null;
  fileRowsLoaded: number;
  parsedTransactionRows: number;
  willImportRows: number;
  skippedNonBank: number;
  bankSectionsOnly: boolean;
  createLinkedDocuments: boolean;
  /** Show funnel numbers only after preview is available */
  showCounts?: boolean;
};

export function GlMirrorSectionsHelp({
  fileLineCount,
  fileRowsLoaded,
  parsedTransactionRows,
  willImportRows,
  skippedNonBank,
  bankSectionsOnly,
  createLinkedDocuments,
  showCounts = false,
}: GlMirrorSectionsHelpProps) {
  const [open, setOpen] = useState(false);

  const parsedCount = parsedTransactionRows > 0 ? parsedTransactionRows : fileRowsLoaded;

  return (
    <div className="rounded-lg border border-slate-200 bg-white text-sm">
      <button
        type="button"
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left font-medium text-slate-800 hover:bg-slate-50"
        onClick={() => setOpen((prev) => !prev)}
      >
        <span>Samajhne ke liye / How it works</span>
        {open ? <ChevronUp className="h-4 w-4 shrink-0" /> : <ChevronDown className="h-4 w-4 shrink-0" />}
      </button>
      {open ? (
        <div className="space-y-4 border-t border-slate-100 px-3 pb-3 pt-2 text-slate-700">
          <div>
            <p className="font-medium text-slate-800">QuickBooks file mein rows kam kyun lagti hain?</p>
            <p className="mt-1 text-xs text-slate-600">
              General Ledger export har payment ko <strong>do dafa</strong> likhta hai — ek baar bank/cash account ke
              section mein, aur ek baar expense/AP/AR account ke section mein. Yeh duplicate lines hain, alag
              transactions nahi.
            </p>
          </div>

          {showCounts ? (
            <ol className="list-decimal space-y-1 pl-5 text-xs">
              <li>
                File lines (header + section names + totals):{" "}
                <strong>{fileLineCount ?? "—"}</strong>
              </li>
              <li>
                Parsed transaction rows: <strong>{parsedCount}</strong>
              </li>
              <li>
                {bankSectionsOnly ? (
                  <>
                    Will import (bank/cash only): <strong>{willImportRows}</strong>
                    {skippedNonBank > 0 ? (
                      <> — mirror sections skipped: <strong>{skippedNonBank}</strong> (data miss nahi)</>
                    ) : null}
                  </>
                ) : (
                  <>
                    Will import (all COA sections): <strong>{willImportRows}</strong> — har payment do dafa import ho
                    sakti hai
                  </>
                )}
              </li>
            </ol>
          ) : (
            <p className="text-xs text-slate-600">
              Preview ke baad yahan file → parsed → import hone wali rows ka exact count dikhega.
            </p>
          )}

          <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs">
            <p className="font-medium text-slate-800">Example — same cheque, do lines in CSV</p>
            <table className="mt-2 w-full border-collapse text-[11px]">
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500">
                  <th className="py-1 pr-2">Section</th>
                  <th className="py-1 pr-2">Type</th>
                  <th className="py-1 pr-2">No.</th>
                  <th className="py-1">Amount</th>
                </tr>
              </thead>
              <tbody className="font-mono">
                <tr className="border-b border-slate-100">
                  <td className="py-1 pr-2">11101 Cash</td>
                  <td className="py-1 pr-2">Bill Payment</td>
                  <td className="py-1 pr-2">65</td>
                  <td className="py-1">8,208</td>
                </tr>
                <tr>
                  <td className="py-1 pr-2">21100 AP</td>
                  <td className="py-1 pr-2">Bill Payment</td>
                  <td className="py-1 pr-2">65</td>
                  <td className="py-1">8,208</td>
                </tr>
              </tbody>
            </table>
            <p className="mt-2 text-slate-600">
              Dono lines <strong>ek hi</strong> cheque hain. Bank/cash sections only ON = sirf pehli line import hoti
              hai — poori history, kuch miss nahi.
            </p>
          </div>

          {!bankSectionsOnly ? (
            <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
              <p className="font-semibold">Duplicates kahan banengi? (checkbox OFF)</p>
              <ul className="mt-2 list-disc space-y-1 pl-4">
                <li>
                  <strong>Bank Register</strong> — Chart of Accounts → bank account khol kar Register page (har account
                  ka manual register). Same payment do register lines banayegi.
                </li>
                <li>
                  <strong>Expenses / Bills / Bill Payments / Journals / Transfers</strong> — jab{" "}
                  <em>Create linked documents</em> {createLinkedDocuments ? "ON hai" : "OFF hai"}.
                  {createLinkedDocuments
                    ? " Module pages par bhi double documents ban sakte hain."
                    : " Records-only mode mein zyada tar duplicate sirf register lines par hongi."}
                </li>
              </ul>
            </div>
          ) : (
            <div className="rounded-md border border-emerald-200 bg-emerald-50/80 p-3 text-xs text-emerald-950">
              <p className="font-semibold">Recommended (checkbox ON)</p>
              <p className="mt-1">
                Har unique payment/expense ek dafa import hoti hai. Mirror sections skip hoti hain — yeh data loss
                nahi, QuickBooks ki double listing avoid karna hai.
              </p>
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}

export function GlImportFunnelBanner({
  fileLineCount,
  fileRowsLoaded,
  parsedTransactionRows,
  willImportRows,
  skippedNonBank,
  bankSectionsOnly,
  createLinkedDocuments,
}: Omit<GlMirrorSectionsHelpProps, "showCounts">) {
  const parsedCount = parsedTransactionRows > 0 ? parsedTransactionRows : fileRowsLoaded;

  if (bankSectionsOnly) {
    return (
      <div className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-sky-950">
        <p className="font-medium">General Ledger row funnel</p>
        <p className="mt-1 text-xs text-sky-900/90">
          {fileLineCount !== null ? (
            <>File ~{fileLineCount} line(s) (headers, section labels, totals included). </>
          ) : null}
          {parsedCount > 0 ? (
            <>
              {parsedCount} transaction row(s) parsed → <strong>{willImportRows}</strong> bank/cash row(s) will import
              {skippedNonBank > 0 ? (
                <> ({skippedNonBank} mirror sections skipped — not missing data)</>
              ) : null}
              .
            </>
          ) : (
            <>
              Preview shows <strong>{willImportRows}</strong> bank/cash transaction(s). Mirror COA sections are skipped
              to avoid duplicate entries.
            </>
          )}
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
      <p className="font-medium">Importing ALL GL sections — duplicate risk</p>
      <p className="mt-1 text-xs">
        {fileLineCount !== null ? <>File ~{fileLineCount} line(s). </> : null}
        {parsedCount > 0 ? (
          <>
            {parsedCount} parsed → <strong>{willImportRows}</strong> rows will import (bank + expense/AP/AR mirrors).
          </>
        ) : (
          <>
            <strong>{willImportRows}</strong> rows will import from all COA sections.
          </>
        )}{" "}
        <strong className="text-amber-900">
          Same payment may appear twice on Bank Register
          {createLinkedDocuments ? " and on Expenses/Bills/Journals/Transfers pages" : ""}.
        </strong>
      </p>
    </div>
  );
}
