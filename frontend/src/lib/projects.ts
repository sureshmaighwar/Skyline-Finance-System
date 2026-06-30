import api from "../api";
import { apiData } from "../envelope";
import type { Paginated } from "./accountingDocs";

export type ProjectListRow = {
  id: number;
  name: string;
  customer_id: number;
  customer_name: string;
  customer_currency_code: string | null;
  room_id?: number | null;
  status: "in_progress" | "completed" | "cancelled";
  start_date: string | null;
  end_date: string | null;
  notes: string;
  external_ref: string;
  budget_amount: string | null;
  reported_income?: string | null;
  reported_costs?: string | null;
  reported_profit?: string | null;
  is_active: boolean;
  income?: string;
  costs?: string;
  profit?: string;
  profit_margin_pct?: string;
  summary_source?: "quickbooks_import" | "transactions";
  live_income?: string;
  live_costs?: string;
  live_profit?: string;
};

export type ProjectDetail = ProjectListRow;

export type ProjectTransactionRow = {
  id: string;
  date: string;
  type: string;
  number: string;
  name: string;
  memo: string;
  amount: string;
  currency_code: string;
  status: string;
  source: string;
  source_id: number;
};

export async function fetchProjects(params: {
  search?: string;
  status?: string;
  customer_id?: number;
  is_active?: string;
  ordering?: string;
  page?: number;
  limit?: number;
}): Promise<Paginated<ProjectListRow>> {
  const qs = new URLSearchParams();
  if (params.search) qs.set("search", params.search);
  if (params.status) qs.set("status", params.status);
  if (params.customer_id) qs.set("customer_id", String(params.customer_id));
  if (params.is_active) qs.set("is_active", params.is_active);
  if (params.ordering) qs.set("ordering", params.ordering);
  qs.set("page", String(params.page ?? 1));
  qs.set("limit", String(params.limit ?? 50));
  return apiData<Paginated<ProjectListRow>>(await api.get(`/api/projects/?${qs.toString()}`));
}

export async function fetchProject(id: number): Promise<ProjectDetail> {
  return apiData<ProjectDetail>(await api.get(`/api/projects/${id}/`));
}

export async function createProject(payload: Record<string, unknown>): Promise<ProjectDetail> {
  return apiData<ProjectDetail>(await api.post("/api/projects/", payload));
}

export async function updateProject(id: number, payload: Record<string, unknown>): Promise<ProjectDetail> {
  return apiData<ProjectDetail>(await api.put(`/api/projects/${id}/`, payload));
}

export async function deleteProject(id: number): Promise<void> {
  await api.delete(`/api/projects/${id}/`);
}

export async function fetchProjectTransactions(
  projectId: number,
  params?: {
    search?: string;
    type?: string;
    date_from?: string;
    date_to?: string;
    ordering?: string;
    page?: number;
    limit?: number;
  },
): Promise<Paginated<ProjectTransactionRow>> {
  const qs = new URLSearchParams();
  if (params?.search) qs.set("search", params.search);
  if (params?.type) qs.set("type", params.type);
  if (params?.date_from) qs.set("date_from", params.date_from);
  if (params?.date_to) qs.set("date_to", params.date_to);
  if (params?.ordering) qs.set("ordering", params.ordering);
  qs.set("page", String(params?.page ?? 1));
  qs.set("limit", String(params?.limit ?? 50));
  return apiData<Paginated<ProjectTransactionRow>>(
    await api.get(`/api/projects/${projectId}/transactions/?${qs.toString()}`),
  );
}

export async function fetchProjectSummary(projectId: number): Promise<{
  income: string;
  costs: string;
  profit: string;
  profit_margin_pct: string;
}> {
  return apiData(await api.get(`/api/projects/${projectId}/summary/`));
}
