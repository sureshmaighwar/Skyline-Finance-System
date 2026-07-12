"""Lightweight automatic model history for core app models."""

from __future__ import annotations

import json
import threading
from decimal import Decimal
from typing import Any

from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.models import Model
from django.db.models.signals import post_save, pre_delete, pre_save
from django.dispatch import receiver
from django.http import HttpRequest

from core.models import ModelHistory, SecurityAuditLog, User

_local = threading.local()

EXCLUDED_MODELS = {
    "ModelHistory",
    "SecurityAuditLog",
    "ImportRunAuditEvent",
}

NOISY_FIELDS = {
    "created_at",
    "updated_at",
    "last_login",
}

SENSITIVE_TOKENS = (
    "password",
    "token",
    "secret",
    "otp",
    "session",
    "csrf",
    "cookie",
    "authorization",
)

MAX_VALUE_CHARS = 500
_history_table_ready_cache = False


class ModelHistoryMiddleware:
    """Expose the current request to model-history signals."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest):
        _local.request = request
        try:
            return self.get_response(request)
        finally:
            _local.request = None


def get_current_request() -> HttpRequest | None:
    request = getattr(_local, "request", None)
    return request if isinstance(request, HttpRequest) else None


def _client_ip(request: HttpRequest | None) -> str | None:
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return (xff.split(",")[0] or "").strip() or None
    return request.META.get("REMOTE_ADDR")


def _user_agent(request: HttpRequest | None) -> str:
    if request is None:
        return ""
    return (request.META.get("HTTP_USER_AGENT") or "")[:500]


def _actor_from_request(request: HttpRequest | None) -> User | None:
    user = getattr(request, "user", None) if request is not None else None
    if user is not None and getattr(user, "is_authenticated", False) and getattr(user, "pk", None):
        return user
    return None


def _actor_from_instance(instance: Model) -> User | None:
    for field_name in ("updated_by", "created_by", "actor", "settled_by"):
        user = getattr(instance, field_name, None)
        if user is not None and getattr(user, "pk", None):
            return user
    return None


def _actor(instance: Model, request: HttpRequest | None) -> User | None:
    return _actor_from_request(request) or _actor_from_instance(instance)


def _actor_label(user: User | None) -> str:
    if not user:
        return "system"
    return (getattr(user, "email", "") or str(user))[:254]


def _should_track(sender: type[Model]) -> bool:
    meta = sender._meta
    return meta.app_label == "core" and meta.object_name not in EXCLUDED_MODELS and not meta.proxy


def _history_table_ready() -> bool:
    global _history_table_ready_cache
    if _history_table_ready_cache:
        return True
    try:
        ready = ModelHistory._meta.db_table in connection.introspection.table_names()
    except Exception:
        return False
    if ready:
        _history_table_ready_cache = True
    return ready


def _is_sensitive(field_name: str) -> bool:
    lowered = field_name.lower()
    return any(token in lowered for token in SENSITIVE_TOKENS)


def _compact(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        if isinstance(value, str) and len(value) > MAX_VALUE_CHARS:
            return f"{value[:MAX_VALUE_CHARS]}…"
        return value
    if isinstance(value, bytes):
        return f"<bytes:{len(value)}>"
    try:
        encoded = json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False)
    except TypeError:
        encoded = str(value)
    if len(encoded) > MAX_VALUE_CHARS:
        return f"{encoded[:MAX_VALUE_CHARS]}…"
    try:
        return json.loads(encoded)
    except (TypeError, ValueError):
        return encoded


def _field_snapshot(instance: Model) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for field in instance._meta.concrete_fields:
        name = field.name
        if name in NOISY_FIELDS:
            continue
        if _is_sensitive(name) or _is_sensitive(getattr(field, "attname", name)):
            data[name] = "***"
            continue
        try:
            value = field.value_from_object(instance)
        except Exception:
            continue
        data[name] = _compact(value)
    return data


def _diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, Any]]:
    fields = sorted(set(before) | set(after))
    changes: dict[str, dict[str, Any]] = {}
    for field in fields:
        old = before.get(field)
        new = after.get(field)
        if old != new:
            changes[field] = {"from": old, "to": new}
    return changes


def _create_diff(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {field: {"from": None, "to": value} for field, value in snapshot.items()}


def _delete_diff(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {field: {"from": value, "to": None} for field, value in snapshot.items()}


def _record_history(instance: Model, action: str, changes: dict[str, Any], request: HttpRequest | None) -> None:
    if not changes:
        return
    if not _history_table_ready():
        return

    sender = instance.__class__
    meta = sender._meta
    user = _actor(instance, request)
    object_pk = str(getattr(instance, "pk", "") or "")
    object_repr = str(instance)[:255]

    def write() -> None:
        history = ModelHistory.objects.create(
            app_label=meta.app_label,
            model_name=meta.object_name,
            object_pk=object_pk,
            object_repr=object_repr,
            action=action,
            actor=user,
            actor_label=_actor_label(user),
            changes=changes,
            request_path=(getattr(request, "path", "") or "")[:500] if request is not None else "",
            ip_address=_client_ip(request),
            user_agent=_user_agent(request),
        )
        from core.audit import write_audit

        write_audit(
            action=f"model.{action}",
            request=request,
            user=user,
            actor_label=history.actor_label,
            resource_type=f"{meta.app_label}.{meta.object_name}",
            resource_id=object_pk,
            success=True,
            detail=f"{meta.object_name} {object_pk} {action}",
            history_entry=history,
        )

    transaction.on_commit(write)


@receiver(pre_save, dispatch_uid="core_model_history_pre_save")
def capture_model_before_save(sender: type[Model], instance: Model, raw: bool = False, **_: Any) -> None:
    if raw or not _should_track(sender):
        return
    if not getattr(instance, "pk", None):
        setattr(instance, "_model_history_before", None)
        return
    try:
        before = sender._default_manager.get(pk=instance.pk)
    except sender.DoesNotExist:
        setattr(instance, "_model_history_before", None)
        return
    setattr(instance, "_model_history_before", _field_snapshot(before))


@receiver(post_save, dispatch_uid="core_model_history_post_save")
def record_model_save(sender: type[Model], instance: Model, created: bool, raw: bool = False, **_: Any) -> None:
    if raw or not _should_track(sender):
        return
    request = get_current_request()
    after = _field_snapshot(instance)
    if created:
        changes = _create_diff(after)
        action = ModelHistory.ACTION_CREATE
    else:
        before = getattr(instance, "_model_history_before", None) or {}
        changes = _diff(before, after)
        action = ModelHistory.ACTION_UPDATE
    _record_history(instance, action, changes, request)


@receiver(pre_delete, dispatch_uid="core_model_history_pre_delete")
def record_model_delete(sender: type[Model], instance: Model, **_: Any) -> None:
    if not _should_track(sender):
        return
    request = get_current_request()
    _record_history(instance, ModelHistory.ACTION_DELETE, _delete_diff(_field_snapshot(instance)), request)


def register_model_history() -> None:
    """Import target for CoreConfig.ready; receivers are connected by decorators."""
    for model in apps.get_app_config("core").get_models():
        _should_track(model)
