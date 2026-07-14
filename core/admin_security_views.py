"""Admin-only security and system overview APIs."""

from __future__ import annotations

import csv
from datetime import timedelta
from io import StringIO

from django.db.models import Q
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.ip_block_service import block_ip, list_active_ip_blocks, unblock_ip
from core.models import IpBlock, ModelHistory, SecurityAuditLog, User
from core.permissions import IsAdmin
from core.throttles import ExportThrottle
from core.utils import fail, ok

AUTH_AUDIT_Q = (
    Q(action__startswith="auth.")
    | Q(detail__icontains="session established")
    | Q(detail__icontains="login")
    | Q(detail__icontains="logout")
)


def _page_limit(request: Request) -> tuple[int, int]:
    try:
        page = max(int(request.query_params.get("page", 1)), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        limit = min(max(int(request.query_params.get("limit", 20)), 1), 100)
    except (TypeError, ValueError):
        limit = 20
    return page, limit


class AdminSystemOverviewView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    throttle_classes = []

    def get(self, request: Request) -> Response:
        since = timezone.now() - timedelta(hours=24)
        active_users = User.objects.filter(is_active=True).count()
        failed_logins = SecurityAuditLog.objects.filter(
            action=SecurityAuditLog.ACTION_AUTH_LOGIN_FAIL,
            created_at__gte=since,
        ).count()
        blocked_ips = len(list_active_ip_blocks())
        recent_audit = SecurityAuditLog.objects.order_by("-created_at")[:5]
        return ok(
            {
                "active_users": active_users,
                "failed_logins_24h": failed_logins,
                "blocked_ips": blocked_ips,
                "recent_audit": [
                    {
                        "id": row.id,
                        "action": row.action,
                        "success": row.success,
                        "created_at": row.created_at.isoformat(),
                        "actor_label": row.actor_label,
                        "resource_type": row.resource_type,
                        "resource_id": row.resource_id,
                    }
                    for row in recent_audit
                ],
            }
        )


class AdminAuditLogListView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    throttle_classes = []

    def get(self, request: Request) -> Response:
        page, limit = _page_limit(request)
        qs = SecurityAuditLog.objects.select_related("user", "history_entry").order_by("-created_at")
        action = (request.query_params.get("action") or "").strip()
        if action:
            qs = qs.filter(action=action)
        category = (request.query_params.get("category") or "").strip().lower()
        include_auth = str(request.query_params.get("include_auth") or "").lower() in ("1", "true", "yes")
        exclude_auth = str(request.query_params.get("exclude_auth") or "").lower() in ("1", "true", "yes")
        if category in ("auth", "login", "login_activity"):
            qs = qs.filter(AUTH_AUDIT_Q)
        elif exclude_auth or not include_auth:
            qs = qs.exclude(AUTH_AUDIT_Q)
        success_raw = request.query_params.get("success")
        if success_raw in ("true", "false"):
            qs = qs.filter(success=success_raw == "true")
        email = (request.query_params.get("email") or request.query_params.get("search") or "").strip()
        if email:
            qs = qs.filter(Q(actor_label__icontains=email) | Q(user__email__icontains=email))
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)

        total = qs.count()
        offset = (page - 1) * limit
        rows = qs[offset : offset + limit]
        return ok(
            {
                "count": total,
                "page": page,
                "limit": limit,
                "results": [
                    {
                        "id": row.id,
                        "created_at": row.created_at.isoformat(),
                        "action": row.action,
                        "success": row.success,
                        "user_id": row.user_id,
                        "user_email": row.user.email if row.user_id else "",
                        "actor_label": row.actor_label,
                        "resource_type": row.resource_type,
                        "resource_id": row.resource_id,
                        "ip_address": row.ip_address,
                        "detail": (row.detail or "")[:500],
                        "history_id": row.history_entry_id,
                        "change_url": f"/dashboard/admin/security/history/{row.history_entry_id}"
                        if row.history_entry_id
                        else "",
                    }
                    for row in rows
                ],
            }
        )


class AdminAuditLogExportView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request):
        qs = (
            SecurityAuditLog.objects.select_related("user", "history_entry")
            .exclude(AUTH_AUDIT_Q)
            .order_by("-created_at")[:5000]
        )
        from core.export_services import build_csv_text, csv_response

        headers = ["Time", "Action", "Success", "User", "Resource", "History ID", "IP", "Detail"]
        body = [
            [
                row.created_at.isoformat(),
                row.action,
                row.success,
                row.user.email if row.user_id else row.actor_label,
                f"{row.resource_type}:{row.resource_id}",
                row.history_entry_id or "",
                row.ip_address or "",
                (row.detail or "")[:500],
            ]
            for row in qs
        ]
        write_audit(
            action="security.audit_export",
            request=request,
            user=request.user,
            resource_type="audit_log",
            success=True,
            detail="admin exported audit log csv",
        )
        return csv_response(build_csv_text(headers, body), filename="security-audit-log.csv")


class AdminModelHistoryDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    throttle_classes = []

    def get(self, request: Request, history_id: int) -> Response:
        row = ModelHistory.objects.select_related("actor").filter(pk=history_id).first()
        if not row:
            return fail("not_found", "History entry not found.", status=404)
        audit = row.audit_logs.order_by("-created_at").first()
        return ok(
            {
                "id": row.id,
                "created_at": row.created_at.isoformat(),
                "action": row.action,
                "app_label": row.app_label,
                "model_name": row.model_name,
                "object_pk": row.object_pk,
                "object_repr": row.object_repr,
                "actor_id": row.actor_id,
                "actor_email": row.actor.email if row.actor_id else "",
                "actor_label": row.actor_label,
                "request_path": row.request_path,
                "ip_address": row.ip_address,
                "user_agent": row.user_agent,
                "changes": row.changes or {},
                "audit_log_id": audit.id if audit else None,
            }
        )


class AdminIpBlockListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    throttle_classes = []

    def get(self, request: Request) -> Response:
        return ok({"results": list_active_ip_blocks()})

    def post(self, request: Request) -> Response:
        ip = (request.data.get("ip_address") or request.data.get("ip") or "").strip()
        reason = (request.data.get("reason") or "Manual block")[:255]
        try:
            hours = int(request.data.get("duration_hours", 24))
        except (TypeError, ValueError):
            hours = 24
        if not ip:
            return fail("validation_error", "ip_address is required.", status=400)
        row = block_ip(ip, reason=reason, hours=hours, is_auto=False, created_by=request.user, request=request)
        return ok(
            {
                "id": row.id,
                "ip_address": row.ip_address,
                "reason": row.reason,
                "blocked_until": row.blocked_until.isoformat() if row.blocked_until else None,
            },
            message="IP blocked.",
            status=201,
        )


class AdminIpBlockDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    throttle_classes = []

    def delete(self, request: Request, block_id: int) -> Response:
        row = IpBlock.objects.filter(pk=block_id).first()
        if not row:
            return fail("not_found", "IP block not found.", status=404)
        unblock_ip(row.ip_address, user=request.user, request=request)
        return ok(None, message="IP unblocked.")
