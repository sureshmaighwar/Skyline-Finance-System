import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, StatCard } from "../components/ui";

type OverviewData = {
  active_users: number;
  failed_logins_24h: number;
  blocked_ips: number;
  recent_audit: { id: number; action: string; success: boolean; created_at: string; detail?: string }[];
};

type HealthData = {
  status: string;
  database: string;
  cache: string;
  version: string;
  timestamp: string;
};

export default function AdminOverviewPage() {
  const overviewQuery = useQuery({
    queryKey: ["admin-overview"],
    queryFn: async () => apiData<OverviewData>(await api.get("/api/admin/system/overview/")),
  });

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: async () => apiData<HealthData>(await api.get("/api/health/")),
    staleTime: 60_000,
  });

  const overview = overviewQuery.data;
  const health = healthQuery.data;
  const healthy = health?.status === "healthy" && health?.database === "connected";

  return (
    <DashboardLayout
      role="admin"
      title="Admin Overview"
      subtitle="System visibility, security posture, and quick links."
      actions={
        <DashboardPageActions>
          <Link to="/dashboard/admin/users">
            <Button variant="ghost" className="border border-slate-200 bg-white">
              User Management
            </Button>
          </Link>
          <Link to="/dashboard/admin/security">
            <Button>Security Center</Button>
          </Link>
        </DashboardPageActions>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Active users" value={overview?.active_users ?? "—"} tone="indigo" />
        <StatCard label="Failed logins (24h)" value={overview?.failed_logins_24h ?? "—"} tone="rose" />
        <StatCard label="Blocked IPs" value={overview?.blocked_ips ?? "—"} tone="amber" />
        <StatCard
          label="System health"
          value={healthy ? "Healthy" : "Degraded"}
          tone={healthy ? "emerald" : "rose"}
          helper={health?.cache ? `Cache: ${health.cache}` : undefined}
        />
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-800">Quick links</h2>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link to="/dashboard/admin/users" className="rounded-full border px-3 py-1 text-sm hover:bg-slate-50">
              User Management
            </Link>
            <Link to="/dashboard/admin/security" className="rounded-full border px-3 py-1 text-sm hover:bg-slate-50">
              Security Center
            </Link>
            <Link to="/dashboard/accounting-team/invoices" className="rounded-full border px-3 py-1 text-sm hover:bg-slate-50">
              Invoices
            </Link>
            <Link to="/dashboard/accounting-team/receive-payments" className="rounded-full border px-3 py-1 text-sm hover:bg-slate-50">
              Receive Payment
            </Link>
          </div>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-slate-800">Recent audit</h2>
            <Link to="/dashboard/admin/security" className="text-xs text-indigo-600 hover:underline">
              View all
            </Link>
          </div>
          <ul className="mt-4 space-y-3">
            {(overview?.recent_audit ?? []).map((row) => (
              <li key={row.id} className="flex items-start justify-between gap-3 text-sm">
                <div>
                  <p className="font-medium text-slate-800">{row.action}</p>
                  <p className="text-xs text-slate-500">{new Date(row.created_at).toLocaleString()}</p>
                </div>
                <Badge className={row.success ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}>
                  {row.success ? "OK" : "Fail"}
                </Badge>
              </li>
            ))}
            {!overview?.recent_audit?.length ? <li className="text-sm text-slate-500">No recent events.</li> : null}
          </ul>
        </Card>
      </div>

      <Card className="mt-6 p-5 text-sm text-slate-600">
        Admin can access all accounting modules via the sidebar. Financial edits use the same audited APIs as other roles — no silent backdoor mutations.
      </Card>
    </DashboardLayout>
  );
}
