"""Per-user in-app notification bell feed and read-state endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from api.auth import as_utc, get_current_verified_user
from api.db import get_db
from api.models import Notification, User, utcnow
from api.schemas import NotificationListOut, NotificationOut, NotificationReadResponse
from api.services.rate_limit import enforce_rate_limit

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _serialize_notification(row: Notification) -> NotificationOut:
    return NotificationOut(
        id=row.id,
        category=row.category,
        severity=row.severity,
        title=row.title,
        body=row.body,
        action_url=row.action_url,
        is_read=bool(row.is_read),
        read_at=as_utc(row.read_at),
        created_at=as_utc(row.created_at) or utcnow(),
    )


def _count_unread(db: Session, user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )


@router.get("", response_model=NotificationListOut)
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> NotificationListOut:
    """List recent notifications for the authenticated user with live unread count."""
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = db.scalars(
        stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit)
    ).all()
    return NotificationListOut(
        unread_count=_count_unread(db, user.id),
        items=[_serialize_notification(row) for row in rows],
    )


@router.post("/{notification_id}/read", response_model=NotificationReadResponse)
def mark_notification_read(
    notification_id: int,
    request: Request,
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> NotificationReadResponse:
    """Mark a single notification belonging to the current user as read."""
    enforce_rate_limit(
        request,
        bucket="notifications_read",
        subject=f"user:{user.id}",
        limit=60,
        window_seconds=60,
    )
    row = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy thông báo.",
        )
    if not row.is_read:
        row.is_read = True
        row.read_at = utcnow()
        db.add(row)
        db.commit()
    return NotificationReadResponse(ok=True, unread_count=_count_unread(db, user.id))


@router.post("/read-all", response_model=NotificationReadResponse)
def mark_all_notifications_read(
    request: Request,
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> NotificationReadResponse:
    """Mark all unread notifications belonging to the current user as read."""
    enforce_rate_limit(
        request,
        bucket="notifications_read_all",
        subject=f"user:{user.id}",
        limit=20,
        window_seconds=60,
    )
    db.execute(
        update(Notification)
        .where(
            Notification.user_id == user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=utcnow())
    )
    db.commit()
    return NotificationReadResponse(ok=True, unread_count=0)
