"""Bulk import preview/commit API views."""

from __future__ import annotations

import json

from django.http import HttpResponse
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.import_services.base import load_idempotent_result, load_preview, load_tabular_rows, merge_import_options, read_upload_bytes, refresh_parsed_rows_for_commit, store_idempotent_result, store_preview
from core.import_services.file_detection import analyze_export_match
from core.import_services.registry import ENTITIES, get_handler
from core.permissions import IsAccountingTeamOrAbove
from core.throttles import FinancialWriteMixin, SearchReadMixin
from core.utils import fail, ok


def _parse_json_field(raw, default):  # type: ignore[no-untyped-def]
    if raw in (None, ""):
        return default
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return default


class ImportPreviewView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request: Request) -> Response:
        entity = (request.query_params.get("entity") or request.data.get("entity") or "").strip()
        uploaded = request.FILES.get("file")
        if not uploaded:
            return fail("validation_error", "Import file is required.", status=400)
        try:
            handler = get_handler(entity)
            file_bytes, filename = read_upload_bytes(uploaded)
            headers, rows = load_tabular_rows(file_bytes, filename, entity=entity)
            export_info = analyze_export_match(selected_entity=entity, headers=headers, file_bytes=file_bytes)
            if export_info["export_mismatch"]:
                return fail(
                    "import_export_mismatch",
                    export_info["export_mismatch_message"],
                    status=400,
                    details={
                        "detected_export_type": export_info["detected_export_type"],
                        "detected_export_label": export_info["detected_export_label"],
                        "selected_entity": entity,
                        "suggested_entity": export_info["suggested_entity"],
                        "export_mismatch": True,
                    },
                )
            mapping = _parse_json_field(request.data.get("column_mapping"), handler["suggested_mapping"](headers))
            options = _parse_json_field(request.data.get("options"), {})
            if filename and "import_filename" not in options:
                options = {**options, "import_filename": filename}
            preview = handler["preview_rows"](rows, headers, mapping, options)
            token = store_preview(
                user_id=request.user.id,
                entity=entity,
                payload={
                    "parsed_rows": preview.get("parsed_rows") or [],
                    "column_mapping": preview.get("column_mapping") or mapping,
                    "options": options,
                    "csv_text": preview.get("csv_text", ""),
                    "filename": filename,
                    "source_rows": rows,
                    "headers": headers,
                },
            )
            write_audit(
                action="import.preview",
                request=request,
                user=request.user,
                resource_type="import",
                resource_id=entity,
                detail=f"rows={preview.get('total_rows', 0)} file={filename}",
            )
            return ok(
                {
                    "entity": entity,
                    "label": handler["label"],
                    "preview_token": token,
                    "system_fields": preview.get("system_fields") or handler["system_fields"],
                    "suggested_mapping": preview.get("suggested_mapping") or handler["suggested_mapping"](headers),
                    "column_mapping": preview.get("column_mapping") or mapping,
                    "headers": headers,
                    "rows": preview.get("rows") or [],
                    "error_rows": preview.get("error_rows") or [],
                    "total_rows": preview.get("total_rows") or 0,
                    "summary": preview.get("summary") or {},
                    "missing_accounts": preview.get("missing_accounts") or [],
                    "missing_currencies": preview.get("missing_currencies") or [],
                    "detected_export_type": export_info["detected_export_type"],
                    "detected_export_label": export_info["detected_export_label"],
                    "export_mismatch": False,
                    "export_mismatch_message": "",
                    "suggested_entity": entity,
                    "is_general_ledger": preview.get("is_general_ledger", False),
                    "records_only_mode": preview.get("records_only_mode", False),
                    "register_import_mode": preview.get("register_import_mode", False),
                    "balance_reconciliation": preview.get("balance_reconciliation") or [],
                    "supplier_import_health": preview.get("supplier_import_health"),
                },
                message="Import preview ready.",
            )
        except ValueError as exc:
            return fail("import_preview_failed", str(exc), status=400)
        except Exception as exc:
            return fail("import_preview_failed", str(exc), status=400)


class ImportCommitView(FinancialWriteMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def post(self, request: Request) -> Response:
        token = (request.data.get("preview_token") or "").strip()
        if not token:
            return fail("validation_error", "preview_token is required.", status=400)
        idempotency_key = (request.headers.get("Idempotency-Key") or request.data.get("idempotency_key") or "").strip()
        cached = load_idempotent_result(idempotency_key)
        if cached:
            return ok(cached, message="Import already completed for this idempotency key.")

        try:
            payload = load_preview(token, request.user.id)
            entity = payload["entity"]
            handler = get_handler(entity)
            options = merge_import_options(payload.get("options"), _parse_json_field(request.data.get("options"), {}))
            if payload.get("csv_text"):
                options["csv_text"] = payload["csv_text"]
            if payload.get("filename") and "import_filename" not in options:
                options = {**options, "import_filename": payload["filename"]}
            parsed_rows = refresh_parsed_rows_for_commit(handler=handler, payload=payload, options=options)
            result = handler["commit_rows"](parsed_rows, options, request.user)
            store_idempotent_result(idempotency_key, result)
            write_audit(
                action="import.commit",
                request=request,
                user=request.user,
                resource_type="import",
                resource_id=entity,
                detail=(
                    f"created={result.get('created', 0)} updated={result.get('updated', 0)} "
                    f"skipped={result.get('skipped', 0)} errors={result.get('errors', 0)}"
                ),
            )
            return ok(result, message="Import completed.", status=201)
        except ValueError as exc:
            return fail("import_commit_failed", str(exc), status=400)
        except Exception as exc:
            write_audit(
                action="import.commit",
                request=request,
                user=request.user,
                resource_type="import",
                resource_id=token[:16],
                success=False,
                detail=str(exc)[:500],
            )
            return fail("import_commit_failed", str(exc), status=400)


class ImportTemplateView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request, entity: str) -> HttpResponse:
        try:
            handler = get_handler(entity)
            if entity == "account_history" and request.query_params.get("bank_account_id"):
                from core.import_services import account_history

                csv_text = account_history.register_template_csv()
            else:
                csv_text = handler["template_csv"]()
        except ValueError as exc:
            return HttpResponse(str(exc), status=404, content_type="text/plain")
        response = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{entity}-import-template.csv"'
        return response


class ImportEntitiesView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        items = []
        for key in ENTITIES:
            handler = get_handler(key)
            items.append({"entity": key, "label": handler["label"], "system_fields": handler["system_fields"]})
        return ok({"entities": items})
