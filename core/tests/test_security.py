"""Security controls: throttles, IP block, health."""

from __future__ import annotations

from unittest.mock import Mock, patch

import json

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from core.admin_security_views import AdminSystemOverviewView
from core.views import HealthView

LOC_MEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "security-test",
    }
}


@override_settings(DEBUG=True, CACHES=LOC_MEM_CACHE)
class HealthViewTests(SimpleTestCase):
    def test_health_returns_extended_payload(self) -> None:
        request = APIRequestFactory().get("/api/health/")
        response = HealthView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        data = response.data["data"]
        self.assertIn("cache", data)
        self.assertIn("version", data)
        self.assertIn("timestamp", data)

    @override_settings(DEBUG=False)
    @patch("django.core.cache.cache")
    def test_health_returns_503_when_cache_fails_in_production(self, mock_cache) -> None:
        mock_cache.set.return_value = None
        mock_cache.get.return_value = None
        request = APIRequestFactory().get("/api/health/")
        response = HealthView.as_view()(request)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["data"]["cache"], "error")


class IpBlockLogicTests(SimpleTestCase):
    @override_settings(IP_BLOCK_FAIL_THRESHOLD=3, IP_BLOCK_FAIL_WINDOW_SECONDS=900)
    @patch("core.ip_block_service.write_audit")
    @patch("core.ip_block_service.block_ip")
    @patch("core.ip_block_service.cache")
    @patch("core.ip_block_service.is_ip_blocked", return_value=False)
    def test_auto_block_after_threshold(self, _mock_blocked, mock_cache, mock_block_ip, _mock_audit) -> None:
        from core.ip_block_service import record_ip_login_failure

        mock_cache.get.return_value = 0
        for i in range(3):
            mock_cache.get.return_value = i
            record_ip_login_failure("203.0.113.9")
        mock_block_ip.assert_called_once()

    @patch("core.ip_block_service.cache")
    def test_is_ip_blocked_uses_cache(self, mock_cache) -> None:
        from core.ip_block_service import is_ip_blocked

        mock_cache.get.return_value = True
        self.assertTrue(is_ip_blocked("203.0.113.55"))


class ThrottleScopeTests(SimpleTestCase):
    def test_search_throttle_scope(self) -> None:
        from core.throttles import ExportThrottle, SearchThrottle

        self.assertEqual(SearchThrottle.scope, "search")
        self.assertEqual(ExportThrottle.scope, "exports")


class AuditHelperTests(SimpleTestCase):
    def test_financial_path_detection(self) -> None:
        from core.audit_helpers import is_financial_api_path

        self.assertTrue(is_financial_api_path("/api/invoices/export.csv"))
        self.assertFalse(is_financial_api_path("/api/health/"))

    @patch("core.audit_helpers.write_audit")
    def test_audit_financial_export(self, mock_write) -> None:
        from core.audit_helpers import audit_financial_export

        request = APIRequestFactory().get("/api/invoices/export.csv")
        force_authenticate(request, user=Mock(is_authenticated=True, pk=1))
        audit_financial_export(request, "invoices.csv")
        mock_write.assert_called_once()


class IpBlockMiddlewareTests(SimpleTestCase):
    @patch("finance_backend.ip_block_middleware.audit_ip_block_denied")
    @patch("finance_backend.ip_block_middleware.is_ip_blocked", return_value=True)
    def test_blocked_ip_returns_403(self, _mock_blocked, mock_audit) -> None:
        from finance_backend.ip_block_middleware import IpBlockMiddleware

        request = APIRequestFactory().get("/api/health/")
        request.META["REMOTE_ADDR"] = "203.0.113.99"
        response = IpBlockMiddleware(lambda r: None).process_request(request)
        self.assertEqual(response.status_code, 403)
        payload = json.loads(response.content)
        self.assertEqual(payload["error"]["code"], "ip_blocked")
        mock_audit.assert_called_once()


class AdminSecurityPermissionTests(SimpleTestCase):
    def test_overview_requires_admin(self) -> None:
        factory = APIRequestFactory()
        request = factory.get("/api/admin/system/overview/")
        user = Mock(is_authenticated=True, effective_role="accounting_team")
        force_authenticate(request, user=user)
        response = AdminSystemOverviewView.as_view()(request)
        self.assertEqual(response.status_code, 403)

    @patch("core.admin_security_views.list_active_ip_blocks", return_value=[])
    @patch("core.admin_security_views.SecurityAuditLog.objects.order_by")
    @patch("core.admin_security_views.SecurityAuditLog.objects.filter")
    @patch("core.admin_security_views.User.objects.filter")
    def test_overview_ok_for_admin(self, mock_user_filter, mock_audit_filter, mock_order, _mock_ip) -> None:
        mock_user_filter.return_value.count.return_value = 5
        mock_audit_filter.return_value.count.return_value = 2
        mock_order.return_value.__getitem__.return_value = []
        request = APIRequestFactory().get("/api/admin/system/overview/")
        force_authenticate(request, user=Mock(is_authenticated=True, effective_role="admin"))
        response = AdminSystemOverviewView.as_view()(request)
        self.assertEqual(response.status_code, 200)
