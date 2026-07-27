import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { KeyRound, Plus, RefreshCw, Search, Shield, ShieldUser, UserMinus, UserPen } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData, apiDataWithMessage } from "../envelope";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, CompactFilterBar, DataTable, Drawer, EmptyState, Field, Input, Modal, Pagination, SectionHeader, Select, SkeletonRows, SortHeader, StatCard } from "../components/ui";
import { formatRoleLabel } from "../lib/utils";

type UserRow = {
  id: number;
  firstname: string;
  lastname: string;
  email: string;
  mobile?: string | null;
  is_active: boolean;
  user_type_id?: number | null;
  role?: string | null;
};

type UserForm = {
  firstname: string;
  lastname: string;
  email: string;
  mobile: string;
  password: string;
  user_type_id: string;
  role: string;
  is_active: boolean;
};

export default function AdminDashboard() {
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [filterDrawerOpen, setFilterDrawerOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editingUser, setEditingUser] = useState<UserRow | null>(null);
  const [form, setForm] = useState<UserForm>({
    firstname: "",
    lastname: "",
    email: "",
    mobile: "",
    password: "",
    user_type_id: "8",
    role: "receptionist",
    is_active: true,
  });
  const [resetTarget, setResetTarget] = useState<UserRow | null>(null);
  const [resetPassword, setResetPassword] = useState("");
  const [deactivateTarget, setDeactivateTarget] = useState<UserRow | null>(null);
  const [page, setPage] = useState(1);
  const [sortBy, setSortBy] = useState<"id" | "name" | "mobile" | "email" | "role" | "status">("id");
  const [sortDirection, setSortDirection] = useState<"asc" | "desc">("desc");
  const pageSize = 10;
  const activeFilterCount = [
    roleFilter !== "all" ? roleFilter : "",
    statusFilter !== "all" ? statusFilter : "",
    sortBy !== "id" || sortDirection !== "desc" ? `${sortBy}_${sortDirection}` : "",
  ].filter(Boolean).length;

  function clearUserFilters() {
    setSearch("");
    setRoleFilter("all");
    setStatusFilter("all");
    setSortBy("id");
    setSortDirection("desc");
  }

  const usersQuery = useQuery({
    queryKey: ["admin-users", search, statusFilter],
    queryFn: async () =>
      apiData<{ results: UserRow[] }>(
        await api.get("/api/admin/users/", {
          params: {
            search: search || undefined,
            is_active: statusFilter === "all" ? undefined : statusFilter === "active",
            limit: 100,
          },
        }),
      ),
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      if (!form.mobile.trim()) throw new Error("Mobile number is required.");
      return apiDataWithMessage<{ id: number }>(
        await api.post("/api/admin/users/", {
          firstname: form.firstname,
          lastname: form.lastname,
          email: form.email,
          mobile: form.mobile,
          password: form.password,
          user_type_id: Number(form.user_type_id),
          role: form.role,
          is_active: form.is_active,
        }),
      );
    },
    onSuccess: ({ message }) => {
      toast.success(message || "Employee created.");
      setDrawerOpen(false);
      resetForm();
      void usersQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Failed to create employee."),
  });

  const updateMutation = useMutation({
    mutationFn: async () => {
      if (!form.mobile.trim()) throw new Error("Mobile number is required.");
      return apiDataWithMessage<{ id: number }>(
        await api.put(`/api/admin/users/${editingUser?.id}/`, {
          firstname: form.firstname,
          lastname: form.lastname,
          email: form.email,
          mobile: form.mobile,
          user_type_id: Number(form.user_type_id),
          role: form.role,
          is_active: form.is_active,
        }),
      );
    },
    onSuccess: ({ message }) => {
      toast.success(message || "Employee updated.");
      setDrawerOpen(false);
      setEditingUser(null);
      resetForm();
      void usersQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Failed to update employee."),
  });

  const deactivateMutation = useMutation({
    mutationFn: async (userId: number) => apiData(await api.delete(`/api/admin/users/${userId}/`)),
    onSuccess: () => {
      toast.success("Employee deactivated.");
      void usersQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Failed to deactivate employee."),
  });

  const resetPasswordMutation = useMutation({
    mutationFn: async () =>
      apiData(await api.post(`/api/admin/users/${resetTarget?.id}/reset-password/`, { new_password: resetPassword })),
    onSuccess: () => {
      toast.success("Password reset successfully.");
      setResetTarget(null);
      setResetPassword("");
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Failed to reset password."),
  });

  const rows = usersQuery.data?.results || [];
  const filteredRows = useMemo(() => {
    const scoped = rows.filter((row) => (roleFilter === "all" ? true : row.role === roleFilter));
    const sorted = [...scoped].sort((left, right) => {
      const mult = sortDirection === "asc" ? 1 : -1;
      switch (sortBy) {
        case "id":
          return (left.id - right.id) * mult;
        case "name":
          return (`${left.firstname} ${left.lastname}`).localeCompare(`${right.firstname} ${right.lastname}`) * mult;
        case "email":
          return (left.email || "").localeCompare(right.email || "") * mult;
        case "mobile":
          return String(left.mobile || "").localeCompare(String(right.mobile || "")) * mult;
        case "role":
          return String(left.role || "").localeCompare(String(right.role || "")) * mult;
        case "status":
          return Number(left.is_active) === Number(right.is_active) ? 0 : left.is_active ? -1 * mult : 1 * mult;
        default:
          return 0;
      }
    });
    return sorted;
  }, [rows, roleFilter, sortBy, sortDirection]);
  const totalPages = Math.max(1, Math.ceil(filteredRows.length / pageSize));
  const pagedRows = useMemo(() => filteredRows.slice((page - 1) * pageSize, page * pageSize), [filteredRows, page]);

  useEffect(() => {
    setPage(1);
  }, [search, roleFilter, statusFilter, sortBy, sortDirection]);

  useEffect(() => {
    if (page > totalPages) {
      setPage(totalPages);
    }
  }, [page, totalPages]);

  const stats = useMemo(() => {
    const total = rows.length;
    const active = rows.filter((row) => row.is_active).length;
    const inactive = total - active;
    const roles = rows.reduce<Record<string, number>>((acc, row) => {
      const key = row.role || "unassigned";
      acc[key] = (acc[key] || 0) + 1;
      return acc;
    }, {});
    return { total, active, inactive, roles };
  }, [rows]);

  const roles = useMemo(() => Array.from(new Set(rows.map((row) => row.role).filter(Boolean))) as string[], [rows]);

  function resetForm() {
    setForm({
      firstname: "",
      lastname: "",
      email: "",
      mobile: "",
      password: "",
      user_type_id: "8",
      role: "receptionist",
      is_active: true,
    });
  }

  function openCreateDrawer() {
    setEditingUser(null);
    resetForm();
    setDrawerOpen(true);
  }

  function openEditDrawer(user: UserRow) {
    setEditingUser(user);
    setForm({
      firstname: user.firstname,
      lastname: user.lastname,
      email: user.email,
      mobile: user.mobile || "",
      password: "",
      user_type_id: String(user.user_type_id || 8),
      role: user.role || "receptionist",
      is_active: user.is_active,
    });
    setDrawerOpen(true);
  }

  function toggleSort(next: typeof sortBy) {
    if (sortBy === next) {
      setSortDirection((prev) => (prev === "asc" ? "desc" : "asc"));
      return;
    }
    setSortBy(next);
    setSortDirection(next === "id" ? "desc" : "asc");
  }

  const userLabel = (user: UserRow | null) =>
    user ? `${user.firstname} ${user.lastname}`.trim() || user.mobile || user.email || `User #${user.id}` : "";

  return (
    <DashboardLayout
      role="admin"
      title="User Management"
      subtitle="Manage employees, account status, and role assignments."
      actions={
        <DashboardPageActions>
          <Link to="/dashboard/admin">
            <Button variant="ghost" className="border border-slate-200 bg-white">
              Overview
            </Button>
          </Link>
          <Link to="/dashboard/admin/security">
            <Button variant="ghost" className="border border-slate-200 bg-white">
              <Shield className="h-4 w-4" />
              Security
            </Button>
          </Link>
          <Button className="w-auto" onClick={openCreateDrawer}>
            <Plus className="h-4 w-4" />
            Add employee
          </Button>
        </DashboardPageActions>
      }
    >
      <div className="space-y-6">
        <p className="text-sm text-slate-500">
          <Link to="/dashboard/admin" className="text-indigo-600 hover:underline">
            Admin
          </Link>
          <span className="mx-2">/</span>
          User Management
        </p>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label="Total Users" value={stats.total} tone="indigo" />
          <StatCard label="Active" value={stats.active} tone="emerald" />
          <StatCard label="Inactive" value={stats.inactive} tone="rose" />
          <StatCard
            label="Roles Breakdown"
            value={Object.keys(stats.roles).length || 0}
            tone="amber"
            helper={
              Object.entries(stats.roles)
                .map(([role, count]) => `${formatRoleLabel(role)}: ${count}`)
                .join(" | ") || "No roles"
            }
          />
        </div>

        <Card>
          <SectionHeader
            title="User Management"
            description="Search, filter, add, update, deactivate, and reset employee credentials."
            action={
              <>
                <Badge className="border-slate-200 bg-slate-50 text-slate-600">{filteredRows.length} visible</Badge>
                <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void usersQuery.refetch()}>
                  <RefreshCw className="h-4 w-4" />
                  Refresh listing
                </Button>
              </>
            }
          />
          <CompactFilterBar
            searchValue={search}
            searchPlaceholder="Search by name, mobile, or email"
            onSearchChange={setSearch}
            onClear={clearUserFilters}
            onOpenFilters={() => setFilterDrawerOpen(true)}
            activeFilterCount={activeFilterCount}
          />
          <div className="hidden">
            <Field label="Search">
              <Input placeholder="Search by name, mobile, or email" value={search} onChange={(event) => setSearch(event.target.value)} />
            </Field>
            <Field label="Role filter">
              <Select value={roleFilter} onChange={(event) => setRoleFilter(event.target.value)}>
                <option value="all">All roles</option>
                {roles.map((role) => (
                  <option key={role} value={role}>
                    {formatRoleLabel(role)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Status filter">
              <Select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
                <option value="all">All statuses</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </Select>
            </Field>
            <div className="flex items-end">
              <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={clearUserFilters}>
                <Search className="h-4 w-4" />
                Reset filters
              </Button>
            </div>
          </div>

          <div className="px-4 pb-4 sm:px-6 sm:pb-6">
            {usersQuery.isLoading ? (
              <SkeletonRows rows={8} />
            ) : filteredRows.length ? (
              <>
                <div className="space-y-3 md:hidden">
                  {pagedRows.map((user) => (
                    <Card key={user.id} className="p-4 shadow-none">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="font-medium text-slate-900">
                            {user.firstname} {user.lastname}
                          </p>
                          <p className="break-all text-sm text-slate-500">{user.mobile || "No mobile"}</p>
                          {user.email ? <p className="break-all text-xs text-slate-400">{user.email}</p> : null}
                        </div>
                        <Badge className={user.is_active ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}>
                          {user.is_active ? "Active" : "Inactive"}
                        </Badge>
                      </div>
                      <div className="mt-4 grid gap-3 sm:grid-cols-2">
                        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                          <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Role</p>
                          <p className="mt-2 text-sm text-slate-700">{formatRoleLabel(user.role)}</p>
                        </div>
                        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                          <p className="text-xs uppercase tracking-[0.2em] text-slate-400">User Type</p>
                          <p className="mt-2 text-sm text-slate-700">#{user.user_type_id ?? "—"}</p>
                        </div>
                      </div>
                      <div className="mt-4 flex flex-col gap-2">
                        <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={() => openEditDrawer(user)}>
                          <UserPen className="h-4 w-4" />
                          Edit
                        </Button>
                        <Button variant="secondary" className="w-full" onClick={() => setResetTarget(user)}>
                          <KeyRound className="h-4 w-4" />
                          Reset password
                        </Button>
                        <Button variant="danger" className="w-full" onClick={() => setDeactivateTarget(user)} disabled={!user.is_active}>
                          <UserMinus className="h-4 w-4" />
                          Deactivate
                        </Button>
                      </div>
                    </Card>
                  ))}
                </div>

                <div className="hidden md:block">
                  <DataTable
                    columns={[
                      <SortHeader key="id" label="ID" active={sortBy === "id"} direction={sortDirection} onClick={() => toggleSort("id")} />,
                      <SortHeader key="name" label="Name" active={sortBy === "name"} direction={sortDirection} onClick={() => toggleSort("name")} />,
                      <SortHeader key="mobile" label="Mobile" active={sortBy === "mobile"} direction={sortDirection} onClick={() => toggleSort("mobile")} />,
                      <SortHeader key="email" label="Email" active={sortBy === "email"} direction={sortDirection} onClick={() => toggleSort("email")} />,
                      <SortHeader key="role" label="Role" active={sortBy === "role"} direction={sortDirection} onClick={() => toggleSort("role")} />,
                      <SortHeader key="status" label="Status" active={sortBy === "status"} direction={sortDirection} onClick={() => toggleSort("status")} />,
                      "Actions",
                    ]}
                    scrollClassName="max-h-[60vh] overflow-auto"
                    stickyHeader
                  >
                    {pagedRows.map((user) => (
                      <tr key={user.id} className="hover:bg-slate-50/80">
                        <td className="px-4 py-3 text-slate-900">{user.id}</td>
                        <td className="px-4 py-3">
                          <div className="font-medium text-slate-900">
                            {user.firstname} {user.lastname}
                          </div>
                          <div className="text-xs text-slate-500">User type #{user.user_type_id ?? "—"}</div>
                        </td>
                        <td className="px-4 py-3 text-slate-600">{user.mobile || "—"}</td>
                        <td className="px-4 py-3 text-slate-600">{user.email || <span className="text-slate-400">No email</span>}</td>
                        <td className="px-4 py-3">
                          <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">{formatRoleLabel(user.role)}</Badge>
                        </td>
                        <td className="px-4 py-3">
                          <Badge className={user.is_active ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}>
                            {user.is_active ? "Active" : "Inactive"}
                          </Badge>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap gap-2">
                            <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => openEditDrawer(user)}>
                              <UserPen className="h-4 w-4" />
                              Edit
                            </Button>
                            <Button variant="danger" className="w-auto" onClick={() => setDeactivateTarget(user)} disabled={!user.is_active}>
                              <UserMinus className="h-4 w-4" />
                              Deactivate
                            </Button>
                            <Button variant="secondary" className="w-auto" onClick={() => setResetTarget(user)}>
                              <KeyRound className="h-4 w-4" />
                              Reset password
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </DataTable>
                </div>
              </>
            ) : (
              <EmptyState
                title="No employees match the current filter"
                description="Adjust the search/filter values or add a new employee from the drawer."
              />
            )}
            <Pagination page={page} totalPages={totalPages} onPageChange={setPage} />
          </div>
        </Card>
      </div>

      <Drawer
        open={filterDrawerOpen}
        onClose={() => setFilterDrawerOpen(false)}
        title="Custom user filters"
        description="Keep the page clean and apply detailed user filters only when needed."
      >
        <div className="space-y-5">
          <div>
            <p className="text-sm font-medium text-slate-700">Shortcut filters</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setStatusFilter("active")}>
                Active users
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setStatusFilter("inactive")}>
                Inactive users
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setRoleFilter("receptionist")}>
                Receptionists
              </Button>
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Role filter">
              <Select value={roleFilter} onChange={(event) => setRoleFilter(event.target.value)}>
                <option value="all">All roles</option>
                {roles.map((role) => (
                  <option key={role} value={role}>
                    {formatRoleLabel(role)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Status filter">
              <Select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
                <option value="all">All statuses</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </Select>
            </Field>
            <Field label="Sort by">
              <Select value={sortBy} onChange={(event) => setSortBy(event.target.value as typeof sortBy)}>
                <option value="id">Created order</option>
                <option value="name">Name</option>
                <option value="mobile">Mobile</option>
                <option value="email">Email</option>
                <option value="role">Role</option>
                <option value="status">Status</option>
              </Select>
            </Field>
            <Field label="Sort direction">
              <Select value={sortDirection} onChange={(event) => setSortDirection(event.target.value as "asc" | "desc")}>
                <option value="asc">Ascending</option>
                <option value="desc">Descending</option>
              </Select>
            </Field>
          </div>
          <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={clearUserFilters}>
            <Search className="h-4 w-4" />
            Clear all user filters
          </Button>
        </div>
      </Drawer>

      <Drawer
        open={drawerOpen}
        onClose={() => {
          setDrawerOpen(false);
          setEditingUser(null);
        }}
        title={editingUser ? "Edit employee" : "Add employee"}
        description="This form creates or updates `users` plus `users_profile.role` using the existing admin API."
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="First name">
              <Input value={form.firstname} onChange={(event) => setForm((prev) => ({ ...prev, firstname: event.target.value }))} />
            </Field>
            <Field label="Last name">
              <Input value={form.lastname} onChange={(event) => setForm((prev) => ({ ...prev, lastname: event.target.value }))} />
            </Field>
          </div>

          <Field label="Email (optional)">
            <Input type="email" value={form.email} onChange={(event) => setForm((prev) => ({ ...prev, email: event.target.value }))} />
          </Field>

          <Field label="Mobile number">
            <Input required value={form.mobile} onChange={(event) => setForm((prev) => ({ ...prev, mobile: event.target.value }))} />
          </Field>

          {!editingUser ? (
            <Field label="Temporary password">
              <Input type="password" value={form.password} onChange={(event) => setForm((prev) => ({ ...prev, password: event.target.value }))} />
            </Field>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="User type ID" hint="Backend currently exposes user_type_id, not a label catalog.">
              <Input value={form.user_type_id} onChange={(event) => setForm((prev) => ({ ...prev, user_type_id: event.target.value }))} />
            </Field>
            <Field label="Role">
              <Select value={form.role} onChange={(event) => setForm((prev) => ({ ...prev, role: event.target.value }))}>
                <option value="receptionist">Receptionist</option>
                <option value="accounting_team">Accounting Team</option>
                <option value="accounting_head">Accounting Head</option>
                <option value="admin">Admin</option>
              </Select>
            </Field>
          </div>

          <label className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={form.is_active}
              onChange={(event) => setForm((prev) => ({ ...prev, is_active: event.target.checked }))}
            />
            Active employee
          </label>

          <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-500">
            Separate dashboards already exist for receptionist, accounting team, accounting head, and admin. The chosen
            role controls the post-login redirect. Email-only functions are skipped for users without an email.
          </div>

          <div className="flex flex-col gap-3 sm:flex-row">
            <Button
              className="w-full"
              loading={createMutation.isPending || updateMutation.isPending}
              onClick={() => {
                if (editingUser) {
                  updateMutation.mutate();
                } else {
                  createMutation.mutate();
                }
              }}
            >
              {editingUser ? "Save changes" : "Create employee"}
            </Button>
            <Button
              variant="ghost"
              className="w-full border border-slate-200 bg-white"
              onClick={() => {
                setDrawerOpen(false);
                setEditingUser(null);
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      </Drawer>

      <Modal
        open={resetTarget !== null}
        onClose={() => {
          setResetTarget(null);
          setResetPassword("");
        }}
        title="Reset employee password"
        description={resetTarget ? `Set a new password for ${userLabel(resetTarget)}.` : undefined}
      >
        <div className="space-y-4">
          <Field label="New password">
            <Input type="password" value={resetPassword} onChange={(event) => setResetPassword(event.target.value)} />
          </Field>
          <div className="flex flex-col gap-3 sm:flex-row">
            <Button className="w-full" loading={resetPasswordMutation.isPending} onClick={() => resetPasswordMutation.mutate()}>
              Reset password
            </Button>
            <Button
              variant="ghost"
              className="w-full border border-slate-200 bg-white"
              onClick={() => {
                setResetTarget(null);
                setResetPassword("");
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      </Modal>

      <Modal
        open={deactivateTarget !== null}
        onClose={() => setDeactivateTarget(null)}
        title="Deactivate employee"
        description={deactivateTarget ? `This will set is_active=false for ${userLabel(deactivateTarget)}.` : undefined}
      >
        <div className="space-y-4">
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            The user will remain in the system for audit purposes but will no longer be able to sign in.
          </div>
          <div className="flex flex-col gap-3 sm:flex-row">
            <Button
              variant="danger"
              className="w-full"
              loading={deactivateMutation.isPending}
              onClick={() => {
                if (!deactivateTarget) return;
                deactivateMutation.mutate(deactivateTarget.id, {
                  onSuccess: () => setDeactivateTarget(null),
                });
              }}
            >
              Confirm deactivate
            </Button>
            <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={() => setDeactivateTarget(null)}>
              Cancel
            </Button>
          </div>
        </div>
      </Modal>
    </DashboardLayout>
  );
}
