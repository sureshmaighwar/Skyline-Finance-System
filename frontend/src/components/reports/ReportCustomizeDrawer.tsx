import { useEffect, useMemo, useState } from "react";

import {

  DndContext,

  closestCenter,

  KeyboardSensor,

  PointerSensor,

  useSensor,

  useSensors,

  type DragEndEvent,

} from "@dnd-kit/core";

import {

  SortableContext,

  arrayMove,

  sortableKeyboardCoordinates,

  useSortable,

  verticalListSortingStrategy,

} from "@dnd-kit/sortable";

import { CSS } from "@dnd-kit/utilities";

import { GripVertical } from "lucide-react";



import { QbDrawer } from "../expenses/qb/QbShell";

import type { NumberFormatOptions, ReportColumnDef } from "../../lib/reports";
import { cn } from "../../lib/utils";

type Props = {
  open: boolean;

  onClose: () => void;

  allColumns: ReportColumnDef[];

  reportId?: string;

  selectedColumns: string[];

  onColumnsChange: (cols: string[]) => void;

  numberFormat: NumberFormatOptions;

  onNumberFormatChange: (fmt: NumberFormatOptions) => void;

  onApply: (columns: string[], numberFormat: NumberFormatOptions) => void;

};



function SortableColumnRow({

  id,

  label,

  visible,

  onToggle,

}: {

  id: string;

  label: string;

  visible: boolean;

  onToggle: () => void;

}) {

  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id, disabled: !visible });

  const style = {

    transform: CSS.Transform.toString(transform),

    transition,

    opacity: isDragging ? 0.6 : 1,

  };

  return (

    <li

      ref={setNodeRef}

      style={style}

      className={cn(

        "flex items-center gap-2 rounded border px-2 py-2",

        visible ? "border-slate-100 bg-white" : "border-slate-50 bg-slate-50/80",

      )}

    >

      <button

        type="button"

        className={cn("cursor-grab text-slate-400", !visible && "cursor-not-allowed opacity-40")}

        disabled={!visible}

        {...attributes}

        {...listeners}

      >

        <GripVertical className="h-4 w-4" />

      </button>

      <label className="flex flex-1 cursor-pointer items-center gap-2 text-sm text-slate-800">

        <input type="checkbox" checked={visible} onChange={onToggle} />

        {label}

      </label>

    </li>

  );

}

export function ReportCustomizeDrawer({

  open,

  onClose,

  allColumns,

  reportId,

  selectedColumns,

  onColumnsChange,

  numberFormat,

  onNumberFormatChange,

  onApply,

}: Props) {

  const [draftVisible, setDraftVisible] = useState<string[]>(selectedColumns);

  const [draftFormat, setDraftFormat] = useState<NumberFormatOptions>(numberFormat);



  useEffect(() => {

    if (!open) return;

    const onKey = (event: KeyboardEvent) => {

      if (event.key === "Escape") onClose();

    };

    document.addEventListener("keydown", onKey);

    return () => document.removeEventListener("keydown", onKey);

  }, [open, onClose]);



  useEffect(() => {

    if (open) {

      setDraftVisible(selectedColumns);

      setDraftFormat(numberFormat);

    }

  }, [open, selectedColumns, numberFormat]);



  const sensors = useSensors(

    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),

    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),

  );



  const orderedColumnIds = useMemo(() => {

    const allIds = allColumns.map((c) => c.id);

    const visibleSet = new Set(draftVisible);

    const orderedVisible = draftVisible.filter((id) => allIds.includes(id));

    const hidden = allIds.filter((id) => !visibleSet.has(id));

    return [...orderedVisible, ...hidden];

  }, [allColumns, draftVisible]);



  const labelById = useMemo(() => {

    const map = new Map<string, string>();

    for (const col of allColumns) {
      if (reportId === "transaction_detail_by_account" && col.id === "source") {
        map.set(col.id, "Transaction Type");
        map.set("transaction_type", "Transaction Type");
      } else {
        map.set(col.id, col.label);
      }
    }

    return map;

  }, [allColumns, reportId]);



  const handleDragEnd = (event: DragEndEvent) => {

    const { active, over } = event;

    if (!over || active.id === over.id) return;

    const visibleOnly = draftVisible.filter((id) => allColumns.some((c) => c.id === id));

    const oldIndex = visibleOnly.indexOf(String(active.id));

    const newIndex = visibleOnly.indexOf(String(over.id));

    if (oldIndex < 0 || newIndex < 0) return;

    setDraftVisible(arrayMove(visibleOnly, oldIndex, newIndex));

  };



  const toggleColumn = (id: string) => {

    setDraftVisible((prev) => {

      if (prev.includes(id)) {

        if (prev.length <= 1) return prev;

        return prev.filter((c) => c !== id);

      }

      return [...prev, id];

    });

  };



  const handleApply = () => {

    onColumnsChange(draftVisible);

    onNumberFormatChange(draftFormat);

    onApply(draftVisible, draftFormat);

    onClose();

  };



  if (!open) return null;



  return (

    <QbDrawer

      open={open}

      title="Customise"

      subtitle="Columns and number format"

      onClose={onClose}

      footer={

        <div className="flex justify-end gap-2">

          <button type="button" onClick={onClose} className="rounded px-3 py-2 text-sm text-emerald-700">

            Cancel

          </button>

          <button type="button" onClick={handleApply} className="qb-btn-primary rounded px-4 py-2 text-sm">

            Apply changes

          </button>

        </div>

      }

    >

      <div className="space-y-6">

        <section>

          <h3 className="mb-1 text-sm font-semibold text-slate-700">Report columns</h3>

          <p className="mb-2 text-xs text-slate-500">

            All supported columns for this report. Check to show; drag visible rows to reorder.

          </p>

          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>

            <SortableContext items={draftVisible} strategy={verticalListSortingStrategy}>

              <ul className="max-h-[min(420px,50vh)] space-y-2 overflow-y-auto pr-1">

                {orderedColumnIds.map((id) => (

                  <SortableColumnRow

                    key={id}

                    id={id}

                    label={labelById.get(id) ?? id}

                    visible={draftVisible.includes(id)}

                    onToggle={() => toggleColumn(id)}

                  />

                ))}

              </ul>

            </SortableContext>

          </DndContext>

        </section>



        <section>

          <h3 className="mb-2 text-sm font-semibold text-slate-700">Number format</h3>

          <label className="mb-2 flex items-center gap-2 text-sm">

            <input

              type="checkbox"

              checked={!!draftFormat.divide_by_1000}

              onChange={(e) => setDraftFormat({ ...draftFormat, divide_by_1000: e.target.checked })}

            />

            Divide by 1000

          </label>

          <label className="mb-2 flex items-center gap-2 text-sm">

            <input

              type="checkbox"

              checked={!!draftFormat.round_whole}

              onChange={(e) => setDraftFormat({ ...draftFormat, round_whole: e.target.checked })}

            />

            Round to nearest whole number

          </label>

          <label className="flex items-center gap-2 text-sm">

            <input

              type="checkbox"

              checked={!!draftFormat.negative_red}

              onChange={(e) => setDraftFormat({ ...draftFormat, negative_red: e.target.checked })}

            />

            Show negatives in red

          </label>

        </section>

      </div>

    </QbDrawer>

  );

}
