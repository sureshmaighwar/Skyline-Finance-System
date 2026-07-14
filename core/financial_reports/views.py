"""DRF views for financial reports."""

from __future__ import annotations

from datetime import date
from typing import Any

from django.conf import settings
from django.http import HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit_helpers import audit_financial_export
from core.financial_reports.date_presets import resolve_date_preset
from core.financial_reports.export import export_report_response
from core.financial_reports.registry import REPORT_CATALOG, run_report
from core.financial_reports.schemas import BaseReportParams, ReportDatePreset, validate_sort
from core.permissions import IsAccountingTeamOrAbove
from core.throttles import ExportThrottle
from core.utils import fail, ok


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _normalize_legacy_report_request(report_id: str, data: dict[str, Any]) -> tuple[list[str] | None, str | None]:
    """Map old client column/sort ids to current report ids before validation."""
    columns = data.get("columns")
    sort_by = data.get("sort_by")
    if report_id != "transaction_detail_by_account":
        return columns, sort_by

    if isinstance(columns, list):
        columns = ["transaction_type" if col_id == "source" else col_id for col_id in columns]
    if sort_by == "source":
        sort_by = "transaction_type"
    return columns, sort_by


def _parse_run_body(data: dict[str, Any], *, for_export: bool = False) -> BaseReportParams:
    report_id = (data.get("report_id") or "").strip()
    if not report_id:
        raise ValueError("report_id is required.")

    preset_raw = data.get("preset")
    preset = ReportDatePreset(preset_raw) if preset_raw else ReportDatePreset.THIS_MONTH
    from_date = _parse_date(data.get("from_date"))
    to_date = _parse_date(data.get("to_date"))
    resolved_from, resolved_to = resolve_date_preset(preset, from_date=from_date, to_date=to_date)

    page = 1
    limit = 50
    try:
        page = max(int(data.get("page") or 1), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        limit = min(max(int(data.get("limit") or 50), 1), 100)
    except (TypeError, ValueError):
        limit = 50

    account_id = data.get("account_id")
    parsed_account_id = int(account_id) if account_id not in (None, "") else None

    columns, sort_by = _normalize_legacy_report_request(report_id, data)
    if columns is not None and not isinstance(columns, list):
        raise ValueError("columns must be a list of column ids.")

    filters = data.get("filters")
    if filters is not None and not isinstance(filters, dict):
        raise ValueError("filters must be an object.")

    number_format = data.get("number_format")
    if number_format is not None and not isinstance(number_format, dict):
        raise ValueError("number_format must be an object.")

    sort_dir = data.get("sort_dir") or "asc"
    if sort_by is not None and not isinstance(sort_by, str):
        raise ValueError("sort_by must be a string.")
    sort_by, sort_dir = validate_sort(report_id, sort_by, sort_dir)

    export_all = for_export or bool(data.get("export_all"))

    compare_from = _parse_date(data.get("compare_from_date"))
    compare_to = _parse_date(data.get("compare_to_date"))

    return BaseReportParams(
        report_id=report_id,
        from_date=resolved_from,
        to_date=resolved_to,
        columns=columns,
        filters=filters or {},
        number_format=number_format,
        page=page,
        limit=limit,
        account_id=parsed_account_id,
        sort_by=sort_by,
        sort_dir=sort_dir,
        export_all=export_all,
        compare_from_date=compare_from,
        compare_to_date=compare_to,
    )


def _enrich_result_meta(result: dict[str, Any], params: BaseReportParams, preset: ReportDatePreset) -> dict[str, Any]:
    """Attach resolved preset and date context for the viewer."""
    meta = result.setdefault("meta", {})
    meta["preset"] = preset.value
    meta["resolved_from_date"] = params.from_date.isoformat()
    meta["resolved_to_date"] = params.to_date.isoformat()
    if meta.get("from_date") is None:
        meta["from_date"] = meta["resolved_from_date"]
    if meta.get("to_date") is None:
        meta["to_date"] = meta["resolved_to_date"]
    return result


class FinancialReportCatalogView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        company_name = getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours")
        return ok(
            {
                "company_name": company_name,
                "reports": REPORT_CATALOG,
                "presets": [p.value for p in ReportDatePreset],
            }
        )


def _export_format_from_body(data: dict[str, Any]) -> str | None:
    """Return csv/xlsx/pdf when the client requests a file export, else None."""
    export_format = (data.get("format") or data.get("export_format") or "").lower()
    if not export_format:
        return None
    if export_format not in ("csv", "xlsx", "pdf"):
        raise ValueError("format must be csv, xlsx, or pdf.")
    return export_format


def _handle_report_export(request: Request, data: dict[str, Any]) -> HttpResponse | Response:
    """Build a CSV/XLSX/PDF response from the same run payload used for preview."""
    export_format = _export_format_from_body(data)
    if export_format is None:
        raise ValueError("format must be csv, xlsx, or pdf.")

    params = _parse_run_body(data, for_export=True)
    preset_raw = data.get("preset")
    preset = ReportDatePreset(preset_raw) if preset_raw else ReportDatePreset.THIS_MONTH
    collapsed_row_keys = data.get("collapsed_row_keys")
    if collapsed_row_keys is not None:
        if not isinstance(collapsed_row_keys, list):
            raise ValueError("collapsed_row_keys must be a list of strings.")
        collapsed_row_keys = [str(key) for key in collapsed_row_keys]
    result = run_report(params)
    result = _enrich_result_meta(result, params, preset)
    response = export_report_response(
        result,
        export_format,
        collapsed_row_keys=collapsed_row_keys,
        number_format=params.number_format,
    )
    audit_financial_export(request, f"financial-report-{params.report_id}.{export_format}")
    return response


class FinancialReportRunView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get_throttles(self) -> list:
        data = self.request.data if isinstance(self.request.data, dict) else {}
        try:
            if _export_format_from_body(data):
                return [ExportThrottle()]
        except ValueError:
            pass
        return super().get_throttles()

    def post(self, request: Request) -> HttpResponse | Response:
        data = request.data if isinstance(request.data, dict) else {}
        try:
            export_format = _export_format_from_body(data)
            if export_format is not None:
                return _handle_report_export(request, data)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        except Exception as exc:
            return fail("export_failed", str(exc), status=400)

        try:
            preset_raw = data.get("preset")
            preset = ReportDatePreset(preset_raw) if preset_raw else ReportDatePreset.THIS_MONTH
            params = _parse_run_body(data)
            result = run_report(params)
            result = _enrich_result_meta(result, params, preset)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        except Exception as exc:
            return fail("report_failed", str(exc), status=400)
        return ok(result)


class FinancialReportExportView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def post(self, request: Request) -> HttpResponse | Response:
        data = request.data if isinstance(request.data, dict) else {}
        try:
            return _handle_report_export(request, data)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        except Exception as exc:
            return fail("export_failed", str(exc), status=400)
