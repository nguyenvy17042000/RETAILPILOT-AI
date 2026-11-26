"""Fail-soft persistent in-app notification bell helper and retention cleanup."""
from __future__ import annotations

from datetime import datetime, timedelta
import logging

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from api.auth import as_utc
from api.models import Notification, Store, User, utcnow

logger = logging.getLogger("retailpilot.notifications")

_ALLOWED_CATEGORIES: frozenset[str] = frozenset(
    {"billing", "pos_sync", "low_stock", "support", "system", "onboarding"}
)
_ALLOWED_SEVERITIES: frozenset[str] = frozenset({"info", "success", "warning", "error"})


def _sanitize_action_url(raw: str | None) -> str | None:
    """Allow only safe relative app routes starting with '/' (never '//')."""
    clean = (raw or "").strip()
    if not clean or not clean.startswith("/") or clean.startswith("//"):
        return None
    return clean[:255]


def create_notification(
    db: Session,
    *,
    user_id: int,
    store_id: int | None = None,
    category: str = "system",
    severity: str = "info",
    title: str,
    body: str = "",
    action_url: str | None = None,
    dedupe_key: str | None = None,
    commit: bool = False,
    now_utc: datetime | None = None,
) -> Notification | None:
    """Persist an in-app notification with optional per-user deduplication (fail-soft)."""
    clean_cat = (category or "").strip().lower()
    norm_cat = clean_cat if clean_cat in _ALLOWED_CATEGORIES else "system"

    clean_sev = (severity or "").strip().lower()
    norm_sev = clean_sev if clean_sev in _ALLOWED_SEVERITIES else "info"

    clean_title = (title or "").strip()[:160]
    if not clean_title:
        return None

    clean_body = (body or "").strip()
    clean_url = _sanitize_action_url(action_url)
    clean_dedupe = (dedupe_key or "").strip()[:128] or None

    try:
        if clean_dedupe is not None:
            existing = db.scalar(
                select(Notification).where(
                    Notification.user_id == user_id,
                    Notification.dedupe_key == clean_dedupe,
                )
            )
            if existing is not None:
                return existing

        now = as_utc(now_utc) or utcnow()
        row = Notification(
            user_id=user_id,
            store_id=store_id,
            category=norm_cat,
            severity=norm_sev,
            title=clean_title,
            body=clean_body,
            action_url=clean_url,
            dedupe_key=clean_dedupe,
            is_read=False,
            read_at=None,
            created_at=now,
        )
        with db.begin_nested():
            db.add(row)
            db.flush()
        if commit:
            db.commit()
        return row
    except Exception as exc:
        logger.warning(
            "Failed to create in-app notification (user_id=%s, category=%s): %s",
            user_id,
            norm_cat,
            exc,
        )
        if commit:
            try:
                db.rollback()
            except Exception:
                pass
        return None


def create_store_owner_notification(
    db: Session,
    store: Store,
    *,
    category: str,
    severity: str = "info",
    title: str,
    body: str = "",
    action_url: str | None = None,
    dedupe_key: str | None = None,
    commit: bool = False,
    now_utc: datetime | None = None,
) -> Notification | None:
    """Look up the active non-deleted owner of a store and emit a notification for them."""
    if store is None or getattr(store, "owner_id", None) is None:
        return None
    try:
        owner = db.scalar(select(User).where(User.id == store.owner_id))
    except Exception as exc:
        logger.warning(
            "Failed to resolve owner for store notification (store_id=%s): %s",
            getattr(store, "id", None),
            exc,
        )
        return None

    if (
        owner is None
        or not bool(getattr(owner, "is_active", True))
        or getattr(owner, "deleted_at", None) is not None
    ):
        return None

    return create_notification(
        db,
        user_id=owner.id,
        store_id=store.id,
        category=category,
        severity=severity,
        title=title,
        body=body,
        action_url=action_url,
        dedupe_key=dedupe_key,
        commit=commit,
        now_utc=now_utc,
    )


def purge_old_notifications(
    db: Session,
    *,
    retention_days: int = 90,
    now_utc: datetime | None = None,
) -> int:
    """Purge notifications older than retention_days and return the deleted count."""
    cutoff = (as_utc(now_utc) or utcnow()) - timedelta(days=max(1, int(retention_days)))
    res = db.execute(delete(Notification).where(Notification.created_at < cutoff))
    db.commit()
    return int(res.rowcount or 0)
