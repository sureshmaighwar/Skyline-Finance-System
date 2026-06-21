import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.financial_reports.views import _parse_run_body
from core.financial_reports.registry import run_report
from core.financial_reports.export import export_report_response

data = {
    "report_id": "general_ledger",
    "preset": "this_month",
    "format": "pdf",
    "export_all": True,
    "filters": {},
    "number_format": {},
}
try:
    params = _parse_run_body(data, for_export=True)
    result = run_report(params)
    print("rows", len(result.get("rows", [])), "count", result.get("count"))
    for fmt in ("csv", "xlsx", "pdf"):
        resp = export_report_response(result, fmt, number_format=params.number_format)
        print(fmt, len(resp.content))
except Exception:
    import traceback

    traceback.print_exc()
