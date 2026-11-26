"""Shared admin audit logging helper across admin routers."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from api.models import AdminAuditLog, utcnow


def record_admin_audit(
    db: Session,
    actor: tuple[int | None, str],
    *,
    action: str,
    target_type: str,
    target_id: int | None,
    target_label: str,
    details: dict[str, Any] | None = None,
) -> AdminAuditLog:
    """Append an AdminAuditLog row to the current session without committing."""
    actor_user_id, actor_identifier = actor
    entry = AdminAuditLog(
        actor_user_id=actor_user_id,
        actor_identifier=(actor_identifier or "X-Admin-Key")[:255],
        action=(action or "")[:64],
        target_type=(target_type or "system")[:32],
        target_id=target_id,
        target_label=(target_label or "")[:255],
        details_json=details or {},
        created_at=utcnow(),
    )
    db.add(entry)
    return entry
