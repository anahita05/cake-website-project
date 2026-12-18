from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from .models import AuditLog


def _json_safe(value):
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if isinstance(value, Decimal):
        return format(value, 'f')
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    return value


def record_audit(
    *,
    actor,
    action: str,
    target_type: str,
    target_id,
    changes=None,
) -> AuditLog:
    """Record a staff-panel write. Safe to call from domain services."""
    actor_obj = None
    if (
        actor is not None
        and getattr(actor, 'is_authenticated', False)
        and getattr(actor, 'pk', None) is not None
    ):
        actor_obj = actor
    return AuditLog.objects.create(
        actor=actor_obj,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        changes=_json_safe(changes or {}),
    )
