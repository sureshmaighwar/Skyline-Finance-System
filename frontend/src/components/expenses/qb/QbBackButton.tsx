import { ArrowLeft } from "lucide-react";
import { useNavigate } from "react-router-dom";

export function QbBackButton({
  fallbackPath = "/dashboard/accounting-team/bank-accounts",
  label = "Back",
}: {
  fallbackPath?: string;
  label?: string;
}) {
  const navigate = useNavigate();

  return (
    <button
      type="button"
      onClick={() => {
        if (window.history.length > 1) navigate(-1);
        else navigate(fallbackPath);
      }}
      className="qb-no-print mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-sky-700 hover:text-sky-900"
    >
      <ArrowLeft className="h-4 w-4" aria-hidden />
      {label}
    </button>
  );
}
