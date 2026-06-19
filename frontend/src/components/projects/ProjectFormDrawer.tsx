import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";

import { QbDrawer } from "../expenses/qb/QbShell";
import { fetchCustomers } from "../../lib/accountingDocs";
import { createProject, updateProject, type ProjectDetail } from "../../lib/projects";

type Props = {
  open: boolean;
  project?: ProjectDetail | null;
  onClose: () => void;
  onSaved: () => void;
};

export function ProjectFormDrawer({ open, project, onClose, onSaved }: Props) {
  const isEdit = !!project?.id;
  const [name, setName] = useState("");
  const [customerId, setCustomerId] = useState<number | "">("");
  const [externalRef, setExternalRef] = useState("");
  const [status, setStatus] = useState("in_progress");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [notes, setNotes] = useState("");

  const customersQuery = useQuery({
    queryKey: ["customers-dropdown"],
    queryFn: fetchCustomers,
    enabled: open,
  });

  useEffect(() => {
    if (!open) return;
    setName(project?.name ?? "");
    setCustomerId(project?.customer_id ?? "");
    setExternalRef(project?.external_ref ?? "");
    setStatus(project?.status ?? "in_progress");
    setStartDate(project?.start_date ?? "");
    setEndDate(project?.end_date ?? "");
    setNotes(project?.notes ?? "");
  }, [open, project]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!name.trim() || !customerId) throw new Error("Project name and customer are required.");
      const payload = {
        name: name.trim(),
        customer_id: Number(customerId),
        external_ref: externalRef.trim(),
        status,
        start_date: startDate || null,
        end_date: endDate || null,
        notes,
        is_active: true,
      };
      if (isEdit && project) return updateProject(project.id, payload);
      return createProject(payload);
    },
    onSuccess: () => {
      toast.success(isEdit ? "Project updated." : "Project created.");
      onSaved();
      onClose();
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  return (
    <QbDrawer open={open} title={isEdit ? "Edit project" : "New project"} onClose={onClose}>
      <div className="space-y-4 p-4">
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Project name *</label>
          <input value={name} onChange={(e) => setName(e.target.value)} className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm" placeholder="What's the project?" />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Customer *</label>
          <select value={customerId} onChange={(e) => setCustomerId(e.target.value ? Number(e.target.value) : "")} className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm">
            <option value="">Who's the project for?</option>
            {(customersQuery.data ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
                {c.currency_code ? ` (${c.currency_code})` : ""}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">File / unit ref</label>
          <input value={externalRef} onChange={(e) => setExternalRef(e.target.value)} className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm" placeholder="e.g. 4932, Unit 108" />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Status</label>
          <select value={status} onChange={(e) => setStatus(e.target.value)} className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm">
            <option value="in_progress">In progress</option>
            <option value="completed">Completed</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Start date</label>
            <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">End date</label>
            <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm" />
          </div>
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Notes</label>
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={4} className="qb-input w-full rounded border border-slate-200 px-3 py-2 text-sm" placeholder="Add details you want to remember" />
        </div>
      </div>
      <div className="border-t border-slate-100 p-4">
        <button type="button" disabled={saveMutation.isPending} className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold" onClick={() => saveMutation.mutate()}>
          Save
        </button>
      </div>
    </QbDrawer>
  );
}
