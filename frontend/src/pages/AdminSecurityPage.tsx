import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, CompactFilterBar, DataTable, Field, Input, Pagination, SectionHeader } from "../components/ui";
import { downloadBlob } from "../lib/utils";

type AuditRow = {
  id: number;
  created_at: string;
  action: string;
  success: boolean;
  user_email: string;
  actor_label: string;
  resource_type: string;
  resource_id: string;
  ip_address: string | null;
  detail: string;
  history_id: number | null;
  change_url: string;
};

type IpBlockRow = {
  id: number;
  ip_address: string;
  reason: string;
  is_auto: boolean;
  blocked_until: string | null;
  created_at: string;
};

type HealthData = {
  status: string;
  database: string;
  cache: string;
  cache_backend?: string;
  version: string;
  timestamp: string;
};

export default function AdminSecurityPage() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<"audit" | "ip" | "status">("audit");
  const [auditPage, setAuditPage] = useState(1);
  const [actionFilter, setActionFilter] = useState("");
  const [emailFilter, setEmailFilter] = useState("");
  const [blockIp, setBlockIp] = useState("");
  const [blockReason, setBlockReason] = useState("Manual block");
  const [blockHours, setBlockHours] = useState("24");

  const auditQuery = useQuery({
    queryKey: ["admin-audit", auditPage, actionFilter, emailFilter],
    enabled: tab === "audit",
    queryFn: async () =>
      apiData<{ count: number; results: AuditRow[]; limit: number }>(
        await api.get("/api/admin/security/audit-logs/", {
          params: {
            page: auditPage,
            limit: 20,
            action: actionFilter || undefined,
            email: emailFilter || undefined,
          },
        }),
      ),
  });

  const ipQuery = useQuery({
    queryKey: ["admin-ip-blocks"],
    enabled: tab === "ip",
    queryFn: async () => apiData<{ results: IpBlockRow[] }>(await api.get("/api/admin/security/ip-blocks/")),
  });

  const healthQuery = useQuery({
    queryKey: ["health-detail"],
    enabled: tab === "status",
    queryFn: async () => apiData<HealthData>(await api.get("/api/health/")),
  });

  const blockMutation = useMutation({
    mutationFn: async () =>
      apiData(
        await api.post("/api/admin/security/ip-blocks/", {
          ip_address: blockIp.trim(),
          reason: blockReason.trim(),
          duration_hours: Number.parseInt(blockHours, 10) || 24,
        }),
      ),
    onSuccess: () => {
      toast.success("IP blocked.");
      setBlockIp("");
      void queryClient.invalidateQueries({ queryKey: ["admin-ip-blocks"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Block failed."),
  });

  const unblockMutation = useMutation({
    mutationFn: async (id: number) => apiData(await api.delete(`/api/admin/security/ip-blocks/${id}/`)),
    onSuccess: () => {
      toast.success("IP unblocked.");
      void queryClient.invalidateQueries({ queryKey: ["admin-ip-blocks"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    },
  });

  const auditRows = auditQuery.data?.results ?? [];
  const auditTotalPages = Math.max(1, Math.ceil((auditQuery.data?.count ?? 0) / (auditQuery.data?.limit ?? 20)));

  const tabs = useMemo(
    () => [
      { id: "audit" as const, label: "Audit log" },
      { id: "ip" as const, label: "IP blocks" },
      { id: "status" as const, label: "System status" },
    ],
    [],
  );

  async function exportAuditCsv() {
    try {
      const res = await api.get("/api/admin/security/audit-logs/export", { responseType: "blob" });
      downloadBlob(res.data as Blob, `security-audit-log-${new Date().toISOString().slice(0, 10)}.csv`);
      toast.success("Audit export downloaded.");
    } catch {
      toast.error("Audit export failed.");
    }
  }

  return (
    <DashboardLayout
      role="admin"
      title="Security Center"
      subtitle="Audit trail, IP blocklist, and system health."
      actions={
        <DashboardPageActions>
          <Link to="/dashboard/admin">
            <Button variant="ghost" className="border border-slate-200 bg-white">
              Overview
            </Button>
          </Link>
          <Button
            variant="ghost"
            className="border border-slate-200 bg-white"
            onClick={exportAuditCsv}
          >
            Export audit CSV
          </Button>
        </DashboardPageActions>
      }
    >
      <div className="mb-4 flex flex-wrap gap-2">
        {tabs.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setTab(item.id)}
            className={`rounded-full px-4 py-2 text-sm font-medium ${
              tab === item.id ? "bg-indigo-600 text-white" : "border border-slate-200 bg-white text-slate-700"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === "audit" ? (
        <Card className="p-4 sm:p-6">
          <CompactFilterBar
            searchValue={emailFilter}
            onSearchChange={setEmailFilter}
            searchPlaceholder="Filter by email or actor"
            onClear={() => {
              setEmailFilter("");
              setActionFilter("");
              setAuditPage(1);
            }}
          />
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <Field label="Action">
              <Input value={actionFilter} onChange={(e) => setActionFilter(e.target.value)} placeholder="auth.login_fail" />
            </Field>
          </div>
          <div className="mt-4">
            <DataTable
              columns={["Time", "Action", "User", "Resource", "IP", "Status", "Detail", "Change"]}
              scrollClassName="max-h-[60vh] overflow-auto"
              stickyHeader
            >
              {auditRows.map((row) => (
                <tr key={row.id} className="hover:bg-slate-50/80">
                  <td className="px-4 py-3 whitespace-nowrap text-slate-600">{new Date(row.created_at).toLocaleString()}</td>
                  <td className="px-4 py-3 text-slate-900">{row.action}</td>
                  <td className="px-4 py-3 text-slate-600">{row.user_email || row.actor_label || "—"}</td>
                  <td className="px-4 py-3 text-slate-600">
                    {row.resource_type}:{row.resource_id}
                  </td>
                  <td className="px-4 py-3 text-slate-600">{row.ip_address || "—"}</td>
                  <td className="px-4 py-3">
                    <Badge className={row.success ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}>
                      {row.success ? "OK" : "Fail"}
                    </Badge>
                  </td>
                  <td className="max-w-xs truncate px-4 py-3 text-slate-600">{row.detail || "—"}</td>
                  <td className="px-4 py-3">
                    {row.history_id ? (
                      <Link to={row.change_url} className="text-sm font-medium text-indigo-600 hover:underline">
                        View change
                      </Link>
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </DataTable>
            {!auditRows.length ? <p className="mt-4 text-sm text-slate-500">No audit entries match your filters.</p> : null}
          </div>
          <Pagination page={auditPage} totalPages={auditTotalPages} onPageChange={setAuditPage} />
        </Card>
      ) : null}

      {tab === "ip" ? (
        <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
          <Card className="p-4 sm:p-6">
            <SectionHeader title="Active IP blocks" />
            <DataTable columns={["IP", "Reason", "Type", "Until", ""]} scrollClassName="max-h-[60vh] overflow-auto" stickyHeader>
              {(ipQuery.data?.results ?? []).map((row) => (
                <tr key={row.id} className="hover:bg-slate-50/80">
                  <td className="px-4 py-3 font-medium text-slate-900">{row.ip_address}</td>
                  <td className="px-4 py-3 text-slate-600">{row.reason}</td>
                  <td className="px-4 py-3 text-slate-600">{row.is_auto ? "Auto" : "Manual"}</td>
                  <td className="px-4 py-3 text-slate-600">
                    {row.blocked_until ? new Date(row.blocked_until).toLocaleString() : "Indefinite"}
                  </td>
                  <td className="px-4 py-3">
                    <Button variant="ghost" className="border border-slate-200 bg-white px-3 py-1 text-xs" onClick={() => unblockMutation.mutate(row.id)}>
                      Unblock
                    </Button>
                  </td>
                </tr>
              ))}
            </DataTable>
            {!ipQuery.data?.results?.length ? <p className="mt-4 text-sm text-slate-500">No blocked IPs.</p> : null}
          </Card>
          <Card className="p-4 sm:p-6">
            <SectionHeader title="Add manual block" />
            <div className="space-y-3">
              <Field label="IP address">
                <Input value={blockIp} onChange={(e) => setBlockIp(e.target.value)} placeholder="203.0.113.10" />
              </Field>
              <Field label="Reason">
                <Input value={blockReason} onChange={(e) => setBlockReason(e.target.value)} />
              </Field>
              <Field label="Duration (hours)">
                <Input value={blockHours} onChange={(e) => setBlockHours(e.target.value)} />
              </Field>
              <Button disabled={!blockIp.trim() || blockMutation.isPending} onClick={() => blockMutation.mutate()}>
                Block IP
              </Button>
            </div>
          </Card>
        </div>
      ) : null}

      {tab === "status" ? (
        <Card className="p-4 sm:p-6">
          <SectionHeader title="Health check" />
          <pre className="mt-4 overflow-x-auto rounded-lg bg-slate-950 p-4 text-xs text-emerald-100">
            {JSON.stringify(healthQuery.data ?? {}, null, 2)}
          </pre>
          <p className="mt-4 text-sm text-slate-600">
            See DOCS/runbooks/MONITORING.md for external uptime monitoring setup.
          </p>
        </Card>
      ) : null}
    </DashboardLayout>
  );
}
