"""Admin security API tests."""

from __future__ import annotations

from unittest.mock import MagicMock, Mock, patch

from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from core.admin_security_views import AdminAuditLogListView, AdminIpBlockListCreateView


def _admin_user() -> Mock:
    return Mock(is_authenticated=True, effective_role="admin", pk=1, id=1)


class AdminSecurityApiTests(SimpleTestCase):
    @patch("core.admin_security_views.SecurityAuditLog.objects.select_related")
    def test_audit_list_paginates(self, mock_select) -> None:
        qs = MagicMock()
        qs.order_by.return_value = qs
        qs.filter.return_value = qs
        qs.count.return_value = 0
        qs.__getitem__.return_value = []
        mock_select.return_value = qs
        request = APIRequestFactory().get("/api/admin/security/audit-logs/", {"page": 1, "limit": 20})
        force_authenticate(request, user=_admin_user())
        response = AdminAuditLogListView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        self.assertIn("results", response.data["data"])

    @patch("core.admin_security_views.list_active_ip_blocks", return_value=[])
    def test_ip_block_list(self, _mock_list) -> None:
        request = APIRequestFactory().get("/api/admin/security/ip-blocks/")
        force_authenticate(request, user=_admin_user())
        response = AdminIpBlockListCreateView.as_view()(request)
        self.assertEqual(response.status_code, 200)

    @patch("core.admin_security_views.block_ip")
    def test_ip_block_create(self, mock_block) -> None:
        mock_block.return_value = MagicMock(id=1, ip_address="203.0.113.1", reason="test", blocked_until=None)
        request = APIRequestFactory().post(
            "/api/admin/security/ip-blocks/",
            {"ip_address": "203.0.113.1", "reason": "test", "duration_hours": 24},
            format="json",
        )
        force_authenticate(request, user=_admin_user())
        response = AdminIpBlockListCreateView.as_view()(request)
        self.assertEqual(response.status_code, 201)

    def test_ip_block_list_requires_admin(self) -> None:
        request = APIRequestFactory().get("/api/admin/security/ip-blocks/")
        force_authenticate(request, user=Mock(is_authenticated=True, effective_role="accounting_team"))
        response = AdminIpBlockListCreateView.as_view()(request)
        self.assertEqual(response.status_code, 403)
