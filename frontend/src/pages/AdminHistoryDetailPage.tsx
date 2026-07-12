import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, DataTable, SectionHeader } from "../components/ui";

type ChangeValue = {
  from?: unknown;
  to?: unknown;
};

type HistoryDetail = {
  id: number;
  created_at: string;
  action: "create" | "update" | "delete";
  app_label: string;
  model_name: string;
  object_pk: string;
  object_repr: string;
  actor_email: string;
  actor_label: string;
  request_path: string;
  ip_address: string | null;
  user_agent: string;
  changes: Record<string, ChangeValue>;
  audit_log_id: number | null;
};

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

export default function AdminHistoryDetailPage() {
  const { historyId } = useParams();
  const numericHistoryId = Number(historyId);

  const detailQuery = useQuery({
    queryKey: ["admin-history-detail", numericHistoryId],
    enabled: Number.isFinite(numericHistoryId) && numericHistoryId > 0,
    queryFn: async () =>
      apiData<HistoryDetail>(await api.get(`/api/admin/security/history/${numericHistoryId}/`)),
  });

  const detail = detailQuery.data;
  const changeRows = useMemo(
    () =>
      Object.entries(detail?.changes ?? {}).map(([field, change]) => ({
        field,
        from: formatValue(change?.from),
        to: formatValue(change?.to),
      })),
    [detail?.changes],
  );

  return (
    <DashboardLayout
      role="admin"
      title="Change history"
      subtitle="Exact field-level change captured by the lightweight model history system."
      actions={
        <DashboardPageActions>
          <Link to="/dashboard/admin/security">
            <Button variant="ghost" className="border border-slate-200 bg-white">
              Back to audit log
            </Button>
          </Link>
        </DashboardPageActions>
      }
    >
      <Card className="overflow-hidden">
        <SectionHeader
          title={detail ? `${detail.model_name} #${detail.object_pk}` : "Change detail"}
          description={detail?.object_repr || "Loading change details..."}
          action={
            detail ? (
              <Badge
                className={
                  detail.action === "delete"
                    ? "border-rose-200 bg-rose-50 text-rose-700"
                    : detail.action === "create"
                      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                      : "border-indigo-200 bg-indigo-50 text-indigo-700"
                }
              >
                {detail.action}
              </Badge>
            ) : null
          }
        />
        {detailQuery.isLoading ? (
          <p className="px-6 pb-6 text-sm text-slate-500">Loading…</p>
        ) : detailQuery.isError || !detail ? (
          <p className="px-6 pb-6 text-sm text-rose-600">Could not load this history entry.</p>
        ) : (
          <div className="space-y-6 px-4 pb-6 sm:px-6">
            <div className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Time</p>
                <p className="mt-1 text-slate-700">{new Date(detail.created_at).toLocaleString()}</p>
              </div>
              <div>
                <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Actor</p>
                <p className="mt-1 text-slate-700">{detail.actor_email || detail.actor_label || "system"}</p>
              </div>
              <div>
                <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Model</p>
                <p className="mt-1 text-slate-700">
                  {detail.app_label}.{detail.model_name}
                </p>
              </div>
              <div>
                <p className="text-xs font-medium uppercase tracking-wide text-slate-400">IP</p>
                <p className="mt-1 text-slate-700">{detail.ip_address || "—"}</p>
              </div>
            </div>

            {detail.request_path ? (
              <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
                Request: <span className="font-mono">{detail.request_path}</span>
              </div>
            ) : null}

            <DataTable columns={["Field", "Before", "After"]} scrollClassName="max-h-[60vh] overflow-auto" stickyHeader>
              {changeRows.map((row) => (
                <tr key={row.field} className="border-b border-slate-100 align-top last:border-0">
                  <td className="px-4 py-3 font-medium text-slate-900">{row.field}</td>
                  <td className="max-w-md whitespace-pre-wrap px-4 py-3 font-mono text-xs text-slate-600">{row.from}</td>
                  <td className="max-w-md whitespace-pre-wrap px-4 py-3 font-mono text-xs text-slate-600">{row.to}</td>
                </tr>
              ))}
            </DataTable>
            {!changeRows.length ? <p className="text-sm text-slate-500">No field changes were recorded.</p> : null}
          </div>
        )}
      </Card>
    </DashboardLayout>
  );
}
