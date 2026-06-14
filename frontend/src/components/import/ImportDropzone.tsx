import { Upload } from "lucide-react";

type ImportDropzoneProps = {
  file: File | null;
  onFile: (file: File | null) => void;
  disabled?: boolean;
};

const ACCEPT = ".csv,.xls,.xlsx";

export function ImportDropzone({ file, onFile, disabled }: ImportDropzoneProps) {
  return (
    <label
      className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition ${
        disabled ? "cursor-not-allowed border-slate-200 bg-slate-50 opacity-60" : "border-sky-200 bg-sky-50/40 hover:border-sky-400"
      }`}
    >
      <Upload className="mb-3 h-8 w-8 text-sky-600" />
      <p className="text-sm font-medium text-slate-800">{file ? file.name : "Drag and drop or click to upload"}</p>
      <p className="mt-1 text-xs text-slate-500">CSV, XLS, or XLSX — max 10 MB</p>
      <input
        type="file"
        accept={ACCEPT}
        className="hidden"
        disabled={disabled}
        onChange={(event) => onFile(event.target.files?.[0] ?? null)}
      />
    </label>
  );
}
