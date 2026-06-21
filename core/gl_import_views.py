"""API orchestration views for GL all-accounts imports."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.import_services.gl_workbook_parser import compute_source_file_hash
from core.models import ImportRun
from core.permissions import IsAccountingHeadOrAbove, IsAccountingTeamOrAbove


def _org_id(request) -> int:
    return int(
        request.data.get("organization_id")
        or request.query_params.get("organization_id")
        or settings.DEFAULT_ORGANIZATION_ID
    )


class GlImportRunCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def post(self, request):
        file_obj = request.FILES.get("file")
        if not file_obj:
            return Response({"detail": "file is required."}, status=status.HTTP_400_BAD_REQUEST)

        mode = (request.data.get("mode") or ImportRun.MODE_INCREMENTAL).strip()
        if mode not in {ImportRun.MODE_INITIAL_MIGRATION, ImportRun.MODE_INCREMENTAL}:
            return Response({"detail": "invalid mode"}, status=status.HTTP_400_BAD_REQUEST)
        if mode == ImportRun.MODE_INITIAL_MIGRATION and request.user.effective_role not in {"accounting_head", "admin"}:
            return Response({"detail": "initial_migration requires Accounting Head/Admin."}, status=status.HTTP_403_FORBIDDEN)

        organization_id = _org_id(request)
        file_bytes = b"".join(chunk for chunk in file_obj.chunks())
        source_hash = compute_source_file_hash(file_bytes)

        run = ImportRun.objects.create(
            organization_id=organization_id,
            mode=mode,
            source_file_name=file_obj.name,
            source_file_size_bytes=len(file_bytes),
            source_file_hash=source_hash,
            created_by=request.user,
        )

        run_dir = Path(settings.MEDIA_ROOT) / "import_runs" / str(run.id)
        run_dir.mkdir(parents=True, exist_ok=True)
        file_path = run_dir / file_obj.name
        with file_path.open("wb") as out:
            out.write(file_bytes)
        run.source_file_path = str(file_path)
        run.save(update_fields=["source_file_path", "updated_at"])

        cli_command = (
            f'python manage.py import_gl_workbook --file "{file_path}" --run-id {run.id} '
            f"--organization-id {organization_id} --mode {mode}"
        )

        run_now = request.data.get("run_now") in {"1", "true", "True"} or request.data.get("auto_start") in {"1", "true", "True"}
        subprocess_spawned = False
        if run_now and file_obj.size <= 5 * 1024 * 1024:
            subprocess.Popen(  # noqa: S603,S607
                [
                    sys.executable,
                    "manage.py",
                    "import_gl_workbook",
                    "--file",
                    str(file_path),
                    "--run-id",
                    str(run.id),
                    "--organization-id",
                    str(organization_id),
                    "--mode",
                    mode,
                ],
                cwd=str(settings.BASE_DIR),
            )
            subprocess_spawned = True

        return Response(
            {
                "run_id": run.id,
                "organization_id": run.organization_id,
                "mode": run.mode,
                "status": run.status,
                "cli_command": cli_command,
                "subprocess_spawned": subprocess_spawned,
                "auto_started": subprocess_spawned,
                "file_size_bytes": file_obj.size,
            },
            status=status.HTTP_201_CREATED,
        )


class GlImportRunStatusView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request, run_id: int):
        run = ImportRun.objects.filter(pk=run_id, organization_id=_org_id(request)).first()
        if not run:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            {
                "run_id": run.id,
                "organization_id": run.organization_id,
                "mode": run.mode,
                "status": run.status,
                "summary": run.summary,
                "checkpoint": run.checkpoint,
                "source_file_name": run.source_file_name,
                "source_file_hash": run.source_file_hash,
                "created_at": run.created_at,
                "started_at": run.started_at,
                "completed_at": run.completed_at,
                "audit_events": [
                    {
                        "id": event.id,
                        "event_type": event.event_type,
                        "severity": getattr(event, "severity", ""),
                        "message": event.message,
                        "payload": event.payload,
                        "created_at": event.created_at,
                    }
                    for event in run.audit_events.order_by("id")
                ],
            }
        )


class GlImportRunAuditView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingHeadOrAbove]

    def get(self, request, run_id: int):
        run = ImportRun.objects.filter(pk=run_id, organization_id=_org_id(request)).first()
        if not run:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        events = [
            {
                "id": event.id,
                "event_type": event.event_type,
                "severity": getattr(event, "severity", ""),
                "message": event.message,
                "payload": event.payload,
                "created_at": event.created_at,
            }
            for event in run.audit_events.order_by("id")
        ]
        return Response({"run_id": run.id, "events": events})
