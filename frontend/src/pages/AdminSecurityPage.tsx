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

const ACTION_LABELS: Record<string, string> = {
  "auth.login": "Signed in",
  "auth.login_fail": "Sign-in failed",
  "auth.logout": "Signed out",
  "auth.refresh": "Session refreshed",
  "auth.lockout": "Account locked",
  "auth.permission_denied": "Permission denied",
  "financial.mutation": "Financial record changed",
  "import.preview": "Import previewed",
  "import.commit": "Import completed",
  "model.create": "Record created",
  "model.update": "Record updated",
  "model.delete": "Record deleted",
  "security.audit_export": "Audit log exported",
  "security.ip_block": "IP address blocked",
  "security.ip_unblock": "IP address unblocked",
  "security.ip_block_denied": "Blocked IP denied",
  payment_create: "Payment created",
  payment_update: "Payment updated",
  payment_delete: "Payment deleted",
  payment_restore: "Payment restored",
  payment_approve: "Payment approved",
  payment_reject: "Payment rejected",
  expense_create: "Expense created",
  expense_update: "Expense updated",
  expense_delete: "Expense deleted",
  expense_attachment_delete: "Expense attachment removed",
  ceo_approve: "CEO approved",
  ceo_reject: "CEO rejected",
  ceo_comment: "CEO commented",
  head_resubmit_ceo: "Sent back to CEO",
};

const RESOURCE_LABELS: Record<string, string> = {
  auditlog: "Audit log",
  audit_log: "Audit log",
  bankaccount: "Account",
  bill: "Bill",
  billpayment: "Bill payment",
  customer: "Customer",
  customerproject: "Project",
  expense: "Expense",
  expensetaxrate: "Tax rate",
  import: "Import",
  invoice: "Invoice",
  invoicepayment: "Payment",
  ipblock: "IP block",
  ip_block: "IP block",
  journalentry: "Journal entry",
  security: "Security",
  supplier: "Supplier",
  transfer: "Transfer",
  user: "User",
};

function titleCase(value: string): string {
  return value
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .replace(/[._-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function auditActionLabel(action: string): string {
  if (!action) return "Activity recorded";
  if (ACTION_LABELS[action]) return ACTION_LABELS[action];
  if (action.startsWith("model.")) return `Record ${titleCase(action.replace("model.", "")).toLowerCase()}`;
  if (action.startsWith("auth.")) return titleCase(action.replace("auth.", ""));
  if (action.startsWith("security.")) return titleCase(action.replace("security.", ""));
  return titleCase(action);
}

function resourceLabel(type: string): string {
  if (!type) return "";
  const compact = type.toLowerCase().replace(/[^a-z0-9]/g, "");
  return RESOURCE_LABELS[type.toLowerCase()] ?? RESOURCE_LABELS[compact] ?? titleCase(type);
}

function auditTarget(row: AuditRow): string {
  const label = resourceLabel(row.resource_type);
  if (!label && !row.resource_id) return "No target";
  if (!row.resource_id) return label;
  return `${label || "Record"} #${row.resource_id}`;
}

function actorLabel(row: AuditRow): string {
  return row.user_email || row.actor_label || "System";
}

function readableDetail(detail: string): string {
  const trimmed = (detail || "").trim();
  if (!trimmed) return "";
  if (/\s/.test(trimmed) && !/^[a-z0-9_.-]+$/i.test(trimmed)) return trimmed;
  return titleCase(trimmed);
}

function isLoginAuditEvent(row: AuditRow): boolean {
  const action = (row.action || "").toLowerCase();
  const detail = (row.detail || "").toLowerCase();
  return (
    action.startsWith("auth.") ||
    detail.includes("session established") ||
    detail.includes("login") ||
    detail.includes("logout")
  );
}

export default function AdminSecurityPage() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<"audit" | "login" | "ip" | "status">("audit");
  const [auditPage, setAuditPage] = useState(1);
  const [loginPage, setLoginPage] = useState(1);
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
            exclude_auth: true,
          },
        }),
      ),
  });

  const loginQuery = useQuery({
    queryKey: ["admin-login-audit", loginPage, emailFilter],
    enabled: tab === "login",
    queryFn: async () =>
      apiData<{ count: number; results: AuditRow[]; limit: number }>(
        await api.get("/api/admin/security/audit-logs/", {
          params: {
            page: loginPage,
            limit: 20,
            email: emailFilter || undefined,
            category: "auth",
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

  const auditRows = (auditQuery.data?.results ?? []).filter((row) => !isLoginAuditEvent(row));
  const auditTotalPages = Math.max(1, Math.ceil((auditQuery.data?.count ?? 0) / (auditQuery.data?.limit ?? 20)));
  const loginRows = loginQuery.data?.results ?? [];
  const loginTotalPages = Math.max(1, Math.ceil((loginQuery.data?.count ?? 0) / (loginQuery.data?.limit ?? 20)));

  const tabs = useMemo(
    () => [
      { id: "audit" as const, label: "Audit log" },
      { id: "login" as const, label: "Login activity" },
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
      title="Audit Log"
      subtitle="A clear timeline of important system and financial activity."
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
            onSearchChange={(value) => {
              setEmailFilter(value);
              setAuditPage(1);
              setLoginPage(1);
            }}
            searchPlaceholder="Filter by email or actor"
            onClear={() => {
              setEmailFilter("");
              setActionFilter("");
              setAuditPage(1);
              setLoginPage(1);
            }}
          />
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <Field label="Event type">
              <Input value={actionFilter} onChange={(e) => setActionFilter(e.target.value)} placeholder="Optional exact event filter" />
            </Field>
          </div>
          <div className="mt-4">
            <DataTable
              columns={["When", "Event", "Person", "Target", "Location", "Result", "Change"]}
              scrollClassName="max-h-[60vh] overflow-auto"
              stickyHeader
            >
              {auditRows.map((row) => (
                <tr key={row.id} className="hover:bg-slate-50/80">
                  <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                    <div className="font-medium text-slate-800">{new Date(row.created_at).toLocaleDateString()}</div>
                    <div className="text-xs text-slate-500">{new Date(row.created_at).toLocaleTimeString()}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-semibold text-slate-900">{auditActionLabel(row.action)}</div>
                    <div className="mt-0.5 max-w-sm truncate text-xs text-slate-500">
                      {readableDetail(row.detail) || "No extra note recorded"}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{actorLabel(row)}</td>
                  <td className="px-4 py-3 text-slate-600">{auditTarget(row)}</td>
                  <td className="px-4 py-3 text-slate-600">{row.ip_address || "Not recorded"}</td>
                  <td className="px-4 py-3">
                    <Badge className={row.success ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}>
                      {row.success ? "Successful" : "Needs review"}
                    </Badge>
                  </td>
                  <td className="px-4 py-3">
                    {row.history_id ? (
                      <Link to={row.change_url} className="text-sm font-medium text-indigo-600 hover:underline">
                        View change
                      </Link>
                    ) : (
                      <span className="text-slate-400">No change view</span>
                    )}
                  </td>
                </tr>
              ))}
            </DataTable>
            {!auditRows.length ? (
              <div className="mt-4 rounded-2xl border border-dashed border-slate-200 bg-slate-50 p-6 text-center">
                <p className="font-medium text-slate-800">No matching activity yet</p>
                <p className="mt-1 text-sm text-slate-500">Try clearing the filters or searching for another user.</p>
              </div>
            ) : null}
          </div>
          <Pagination page={auditPage} totalPages={auditTotalPages} onPageChange={setAuditPage} />
        </Card>
      ) : null}

      {tab === "login" ? (
        <Card className="p-4 sm:p-6">
          <CompactFilterBar
            searchValue={emailFilter}
            onSearchChange={(value) => {
              setEmailFilter(value);
              setAuditPage(1);
              setLoginPage(1);
            }}
            searchPlaceholder="Filter login activity by email or actor"
            onClear={() => {
              setEmailFilter("");
              setLoginPage(1);
            }}
          />
          <div className="mt-4">
            <DataTable
              columns={["When", "Activity", "Person", "Location", "Result", "Note"]}
              scrollClassName="max-h-[60vh] overflow-auto"
              stickyHeader
            >
              {loginRows.map((row) => (
                <tr key={row.id} className="hover:bg-slate-50/80">
                  <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                    <div className="font-medium text-slate-800">{new Date(row.created_at).toLocaleDateString()}</div>
                    <div className="text-xs text-slate-500">{new Date(row.created_at).toLocaleTimeString()}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-semibold text-slate-900">{auditActionLabel(row.action)}</div>
                    <div className="mt-0.5 text-xs text-slate-500">Authentication and access activity</div>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{actorLabel(row)}</td>
                  <td className="px-4 py-3 text-slate-600">{row.ip_address || "Not recorded"}</td>
                  <td className="px-4 py-3">
                    <Badge className={row.success ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}>
                      {row.success ? "Successful" : "Needs review"}
                    </Badge>
                  </td>
                  <td className="max-w-sm truncate px-4 py-3 text-slate-600">
                    {readableDetail(row.detail) || "No extra note recorded"}
                  </td>
                </tr>
              ))}
            </DataTable>
            {!loginRows.length ? (
              <div className="mt-4 rounded-2xl border border-dashed border-slate-200 bg-slate-50 p-6 text-center">
                <p className="font-medium text-slate-800">No login activity found</p>
                <p className="mt-1 text-sm text-slate-500">Try clearing the search or checking another user.</p>
              </div>
            ) : null}
          </div>
          <Pagination page={loginPage} totalPages={loginTotalPages} onPageChange={setLoginPage} />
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
