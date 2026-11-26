"""Customer and Admin support ticket lifecycle endpoints."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from api.auth import (
    as_utc,
    effective_subscription_status,
    get_admin_actor,
    get_app_settings,
    get_current_store,
    get_current_verified_user,
    require_admin_key,
)
from api.db import get_db
from api.models import (
    Store,
    Subscription,
    SupportTicket,
    SupportTicketMessage,
    User,
    utcnow,
)
from api.schemas import (
    AdminSupportTicketDetailOut,
    AdminSupportTicketReplyRequest,
    AdminSupportTicketRowOut,
    AdminSupportTicketsResponse,
    AdminSupportTicketUpdateRequest,
    SupportTicketCreateRequest,
    SupportTicketDetailOut,
    SupportTicketMessageOut,
    SupportTicketReplyRequest,
    SupportTicketSummaryOut,
)
from api.services.admin_audit import record_admin_audit
from api.services.email_service import queue_or_send_email
from api.services.email_templates import render_lifecycle_email
from api.services.feature_flags import is_feature_enabled, resolve_effective_plan_code
from api.services.in_app_notifications import create_notification
from api.services.rate_limit import enforce_rate_limit, extract_client_ip

logger = logging.getLogger("retailpilot.support")

router = APIRouter(tags=["support"])

VN_TZ = timezone(timedelta(hours=7))
_TICKET_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_TICKET_STATUS_LABELS: dict[str, str] = {
    "open": "Mới mở",
    "in_progress": "Đang xử lý",
    "waiting_customer": "Chờ phản hồi từ bạn",
    "resolved": "Đã giải quyết",
    "closed": "Đã đóng",
}


def _generate_ticket_code(now_utc: datetime | None = None) -> str:
    """Generate a public ticket identifier: TK-YYMMDD-XXXX using unambiguous characters."""
    now_vn = (as_utc(now_utc) or utcnow()).astimezone(VN_TZ)
    suffix = "".join(secrets.choice(_TICKET_ALPHABET) for _ in range(4))
    return f"TK-{now_vn:%y%m%d}-{suffix}"


def _generate_unique_ticket_code(db: Session, now_utc: datetime | None = None) -> str:
    now = as_utc(now_utc) or utcnow()
    for _ in range(12):
        candidate = _generate_ticket_code(now)
        exists = db.scalar(
            select(SupportTicket.id).where(SupportTicket.ticket_code == candidate)
        )
        if exists is None:
            return candidate
    now_vn = now.astimezone(VN_TZ)
    return f"TK-{now_vn:%y%m%d}-{secrets.token_hex(3).upper()}"


def _format_user_identifier_safe(user: User | None) -> str | None:
    if user is None:
        return None
    ident = (user.identifier or "").strip()
    if getattr(user, "deleted_at", None) is not None or ident.lower().endswith("@deleted.local"):
        return "[Tài khoản đã xóa]"
    return ident or None


def _is_active_email_user(user: User | None) -> tuple[bool, str]:
    if user is None:
        return False, ""
    if not bool(getattr(user, "is_active", True)) or getattr(user, "deleted_at", None) is not None:
        return False, ""
    email = (user.identifier or "").strip()
    if not email or "@" not in email or email.lower().endswith("@deleted.local"):
        return False, ""
    return True, email


def _serialize_message(msg: SupportTicketMessage) -> SupportTicketMessageOut:
    return SupportTicketMessageOut(
        id=msg.id,
        ticket_id=msg.ticket_id,
        sender_role=msg.sender_role,
        sender_label=msg.sender_label,
        body=msg.body,
        is_internal=bool(msg.is_internal),
        created_at=as_utc(msg.created_at) or utcnow(),
    )


def _fetch_ticket_messages(
    db: Session,
    ticket_id: int,
    *,
    include_internal: bool,
) -> list[SupportTicketMessageOut]:
    stmt = select(SupportTicketMessage).where(SupportTicketMessage.ticket_id == ticket_id)
    if not include_internal:
        stmt = stmt.where(SupportTicketMessage.is_internal.is_(False))
    stmt = stmt.order_by(
        SupportTicketMessage.created_at.asc(),
        SupportTicketMessage.id.asc(),
    )
    rows = db.scalars(stmt).all()
    return [_serialize_message(row) for row in rows]


def _serialize_customer_ticket_summary(
    ticket: SupportTicket,
    *,
    messages_count: int,
) -> SupportTicketSummaryOut:
    return SupportTicketSummaryOut(
        id=ticket.id,
        ticket_code=ticket.ticket_code,
        store_id=ticket.store_id,
        category=ticket.category,
        priority=ticket.priority,
        status=ticket.status,
        subject=ticket.subject,
        last_customer_reply_at=as_utc(ticket.last_customer_reply_at),
        last_admin_reply_at=as_utc(ticket.last_admin_reply_at),
        resolved_at=as_utc(ticket.resolved_at),
        closed_at=as_utc(ticket.closed_at),
        created_at=as_utc(ticket.created_at) or utcnow(),
        updated_at=as_utc(ticket.updated_at) or utcnow(),
        messages_count=int(messages_count),
    )


def _serialize_customer_ticket_detail(
    db: Session,
    ticket: SupportTicket,
) -> SupportTicketDetailOut:
    public_messages = _fetch_ticket_messages(db, ticket.id, include_internal=False)
    return SupportTicketDetailOut(
        id=ticket.id,
        ticket_code=ticket.ticket_code,
        store_id=ticket.store_id,
        category=ticket.category,
        priority=ticket.priority,
        status=ticket.status,
        subject=ticket.subject,
        description=ticket.description,
        last_customer_reply_at=as_utc(ticket.last_customer_reply_at),
        last_admin_reply_at=as_utc(ticket.last_admin_reply_at),
        resolved_at=as_utc(ticket.resolved_at),
        closed_at=as_utc(ticket.closed_at),
        created_at=as_utc(ticket.created_at) or utcnow(),
        updated_at=as_utc(ticket.updated_at) or utcnow(),
        messages_count=len(public_messages),
        messages=public_messages,
    )


def _load_ticket_admin_context(
    db: Session,
    ticket: SupportTicket,
) -> tuple[str, str, str | None, str | None, str | None]:
    store = db.scalar(select(Store).where(Store.id == ticket.store_id))
    owner = (
        db.scalar(select(User).where(User.id == store.owner_id))
        if store is not None
        else None
    )
    sub = (
        db.scalar(select(Subscription).where(Subscription.store_id == store.id))
        if store is not None
        else None
    )
    creator = (
        db.scalar(select(User).where(User.id == ticket.user_id))
        if ticket.user_id is not None
        else None
    )
    store_name = store.name if store is not None else f"Cửa hàng #{ticket.store_id}"
    owner_identifier = _format_user_identifier_safe(owner) or "—"
    creator_identifier = _format_user_identifier_safe(creator)
    plan_code = sub.plan_code if sub is not None else None
    sub_status = effective_subscription_status(sub) if sub is not None else None
    return store_name, owner_identifier, plan_code, sub_status, creator_identifier


def _serialize_admin_ticket_detail(
    db: Session,
    ticket: SupportTicket,
) -> AdminSupportTicketDetailOut:
    store_name, owner_identifier, plan_code, sub_status, creator_identifier = (
        _load_ticket_admin_context(db, ticket)
    )
    all_messages = _fetch_ticket_messages(db, ticket.id, include_internal=True)
    return AdminSupportTicketDetailOut(
        id=ticket.id,
        ticket_code=ticket.ticket_code,
        store_id=ticket.store_id,
        store_name=store_name,
        owner_identifier=owner_identifier,
        plan_code=plan_code,
        subscription_status=sub_status,
        assigned_admin=ticket.assigned_admin,
        creator_identifier=creator_identifier,
        category=ticket.category,
        priority=ticket.priority,
        status=ticket.status,
        subject=ticket.subject,
        description=ticket.description,
        last_customer_reply_at=as_utc(ticket.last_customer_reply_at),
        last_admin_reply_at=as_utc(ticket.last_admin_reply_at),
        resolved_at=as_utc(ticket.resolved_at),
        closed_at=as_utc(ticket.closed_at),
        created_at=as_utc(ticket.created_at) or utcnow(),
        updated_at=as_utc(ticket.updated_at) or utcnow(),
        messages_count=len(all_messages),
        messages=all_messages,
    )


def _sync_ticket_status_timestamps(
    ticket: SupportTicket,
    *,
    prev_status: str,
    now: datetime,
) -> None:
    if ticket.status == "resolved":
        if ticket.resolved_at is None:
            ticket.resolved_at = now
        ticket.closed_at = None
    elif ticket.status == "closed":
        if ticket.closed_at is None:
            ticket.closed_at = now
    elif ticket.status in {"open", "in_progress", "waiting_customer"}:
        if prev_status in {"resolved", "closed"} and ticket.status != prev_status:
            ticket.resolved_at = None
            ticket.closed_at = None


def _resolve_admin_sender_label(db: Session, actor: tuple[int | None, str]) -> str:
    actor_uid = actor[0]
    if actor_uid is not None:
        admin_user = db.scalar(select(User).where(User.id == actor_uid))
        if admin_user is not None and (admin_user.full_name or "").strip():
            return admin_user.full_name.strip()[:255]
    return "Quản trị viên RetailPilot"


def _send_admin_reply_notifications(
    db: Session,
    request: Request,
    background_tasks: BackgroundTasks,
    *,
    ticket: SupportTicket,
    msg: SupportTicketMessage,
) -> None:
    """Safely queue HTML reply emails to active owner and active staff creator (deduped)."""
    try:
        settings = get_app_settings(request)
        base_url = (settings.app_public_url or "http://127.0.0.1:8000").strip().rstrip("/")
        action_url = f"{base_url}/app/settings?section=support"

        store = db.scalar(select(Store).where(Store.id == ticket.store_id))
        owner = (
            db.scalar(select(User).where(User.id == store.owner_id))
            if store is not None
            else None
        )
        creator = (
            db.scalar(select(User).where(User.id == ticket.user_id))
            if ticket.user_id is not None
            else None
        )

        recipients: list[tuple[User, str]] = []
        seen_emails: set[str] = set()

        owner_ok, owner_email = _is_active_email_user(owner)
        if owner is not None and owner_ok:
            recipients.append((owner, owner_email))
            seen_emails.add(owner_email.lower())

        if (
            creator is not None
            and (getattr(creator, "role", "") or "").strip().lower() == "staff"
        ):
            creator_ok, creator_email = _is_active_email_user(creator)
            if creator_ok and creator_email.lower() not in seen_emails:
                recipients.append((creator, creator_email))
                seen_emails.add(creator_email.lower())

        store_name = store.name if store is not None else f"Cửa hàng #{ticket.store_id}"
        status_label = _TICKET_STATUS_LABELS.get(ticket.status, ticket.status)
        session_factory = getattr(request.app.state, "session_factory", None)

        for recipient_user, recipient_email in recipients:
            try:
                recipient_uid = recipient_user.id
                ticket_id = ticket.id
                ticket_store_id = ticket.store_id
                ticket_code = ticket.ticket_code
                msg_id = msg.id
                msg_body = msg.body
                email_subject, body_text, body_html = render_lifecycle_email(
                    "support_ticket_reply",
                    {
                        "full_name": recipient_user.full_name,
                        "recipient_name": recipient_user.full_name,
                        "store_name": store_name,
                        "ticket_code": ticket_code,
                        "subject": ticket.subject,
                        "reply_preview": msg_body,
                        "status_label": status_label,
                        "action_url": action_url,
                    },
                )
                queue_or_send_email(
                    db,
                    settings,
                    email_type="support_ticket_reply",
                    recipient=recipient_email,
                    subject=email_subject,
                    body_text=body_text,
                    body_html=body_html,
                    user_id=recipient_uid,
                    store_id=ticket_store_id,
                    dedupe_key=f"support_reply:{ticket_id}:{msg_id}:{recipient_email}",
                    contains_secret=False,
                    background_tasks=background_tasks,
                    session_factory=session_factory,
                )
                create_notification(
                    db,
                    user_id=recipient_uid,
                    store_id=ticket_store_id,
                    category="support",
                    severity="info",
                    title=f"Hỗ trợ đã phản hồi {ticket_code}",
                    body=(msg_body or "").strip()[:240],
                    action_url="/app/settings?section=support",
                    dedupe_key=f"notif:support_reply:{ticket_id}:{msg_id}:{recipient_uid}",
                    commit=True,
                )
            except Exception as exc:
                logger.warning(
                    "Failed to queue support reply email for ticket=%s recipient=%s: %s",
                    ticket.ticket_code,
                    recipient_email,
                    exc,
                )
    except Exception as exc:
        logger.warning(
            "Support reply email notification error for ticket=%s: %s",
            ticket.ticket_code,
            exc,
        )


# ---------------------------------------------------------------------------
# Customer Support Ticket Endpoints (allowed under ALL subscription states)
# ---------------------------------------------------------------------------


@router.get("/support/tickets", response_model=list[SupportTicketSummaryOut])
def list_customer_support_tickets(
    _user: User = Depends(get_current_verified_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[SupportTicketSummaryOut]:
    """List support tickets scoped to the authenticated customer store, newest updated first."""
    tickets = list(
        db.scalars(
            select(SupportTicket)
            .where(SupportTicket.store_id == store.id)
            .order_by(SupportTicket.updated_at.desc(), SupportTicket.id.desc())
        ).all()
    )
    ticket_ids = [t.id for t in tickets]
    counts_by_ticket: dict[int, int] = {}
    if ticket_ids:
        count_rows = db.execute(
            select(SupportTicketMessage.ticket_id, func.count(SupportTicketMessage.id))
            .where(
                SupportTicketMessage.ticket_id.in_(ticket_ids),
                SupportTicketMessage.is_internal.is_(False),
            )
            .group_by(SupportTicketMessage.ticket_id)
        ).all()
        counts_by_ticket = {int(tid): int(cnt) for tid, cnt in count_rows}

    return [
        _serialize_customer_ticket_summary(
            t,
            messages_count=counts_by_ticket.get(t.id, 0),
        )
        for t in tickets
    ]


@router.post(
    "/support/tickets",
    response_model=SupportTicketDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def create_customer_support_ticket(
    payload: SupportTicketCreateRequest,
    request: Request,
    user: User = Depends(get_current_verified_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> SupportTicketDetailOut:
    """Create a new support ticket for the customer store under any subscription state."""
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    if not is_feature_enabled(
        db,
        "support_tickets",
        store_id=store.id,
        plan_code=resolve_effective_plan_code(sub),
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tính năng gửi yêu cầu hỗ trợ trong ứng dụng hiện đang tạm tắt.",
        )

    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="support_ticket_create",
        subject=f"{store.id}:{client_ip}",
        limit=5,
        window_seconds=600,
        detail="Bạn đã gửi quá nhiều yêu cầu hỗ trợ. Vui lòng thử lại sau ít phút.",
    )

    now = utcnow()
    ticket_code = _generate_unique_ticket_code(db, now)
    ticket = SupportTicket(
        ticket_code=ticket_code,
        store_id=store.id,
        user_id=user.id,
        category=payload.category,
        priority=payload.priority,
        status="open",
        subject=payload.subject,
        description=payload.description,
        created_at=now,
        updated_at=now,
    )
    db.add(ticket)
    db.flush()

    sender_label = (user.full_name or user.identifier or "Khách hàng").strip()[:255]
    initial_msg = SupportTicketMessage(
        ticket_id=ticket.id,
        sender_role="customer",
        sender_user_id=user.id,
        sender_label=sender_label,
        body=payload.description,
        is_internal=False,
        created_at=now,
    )
    db.add(initial_msg)
    db.commit()
    db.refresh(ticket)
    return _serialize_customer_ticket_detail(db, ticket)


@router.get("/support/tickets/{ticket_code}", response_model=SupportTicketDetailOut)
def get_customer_support_ticket(
    ticket_code: str,
    _user: User = Depends(get_current_verified_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> SupportTicketDetailOut:
    """Fetch a single support ticket thread scoped to the customer store (strips internal notes)."""
    clean_code = (ticket_code or "").strip().upper()
    ticket = db.scalar(
        select(SupportTicket).where(
            SupportTicket.ticket_code == clean_code,
            SupportTicket.store_id == store.id,
        )
    )
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu hỗ trợ.",
        )
    return _serialize_customer_ticket_detail(db, ticket)


@router.post("/support/tickets/{ticket_code}/reply", response_model=SupportTicketDetailOut)
def reply_customer_support_ticket(
    ticket_code: str,
    payload: SupportTicketReplyRequest,
    request: Request,
    user: User = Depends(get_current_verified_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> SupportTicketDetailOut:
    """Append a customer reply to a non-closed support ticket, reopening resolved/waiting tickets."""
    enforce_rate_limit(
        request,
        bucket="support_ticket_reply",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn đang gửi phản hồi hỗ trợ quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
    )
    clean_code = (ticket_code or "").strip().upper()
    ticket = db.scalar(
        select(SupportTicket).where(
            SupportTicket.ticket_code == clean_code,
            SupportTicket.store_id == store.id,
        )
    )
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu hỗ trợ.",
        )

    if ticket.status == "closed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Yêu cầu hỗ trợ này đã được đóng vĩnh viễn. Vui lòng tạo yêu cầu mới nếu cần hỗ trợ thêm.",
        )

    now = utcnow()
    sender_label = (user.full_name or user.identifier or "Khách hàng").strip()[:255]
    reply_msg = SupportTicketMessage(
        ticket_id=ticket.id,
        sender_role="customer",
        sender_user_id=user.id,
        sender_label=sender_label,
        body=payload.body,
        is_internal=False,
        created_at=now,
    )
    db.add(reply_msg)

    ticket.last_customer_reply_at = now
    if ticket.status in {"waiting_customer", "resolved"}:
        ticket.status = "open"
        ticket.resolved_at = None
    ticket.updated_at = now
    db.add(ticket)

    db.commit()
    db.refresh(ticket)
    return _serialize_customer_ticket_detail(db, ticket)


# ---------------------------------------------------------------------------
# Admin Support Ticket Triage Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/admin/support/tickets",
    response_model=AdminSupportTicketsResponse,
    dependencies=[Depends(require_admin_key)],
)
def list_admin_support_tickets(
    status_filter: str = Query(default="all", alias="status"),
    category: str = Query(default="all"),
    priority: str = Query(default="all"),
    q: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> AdminSupportTicketsResponse:
    """List support tickets for Admin triage with filters, open_count, and store/owner context."""
    open_count = int(
        db.scalar(
            select(func.count(SupportTicket.id)).where(
                SupportTicket.status.in_(("open", "in_progress"))
            )
        )
        or 0
    )

    owner_user = aliased(User)
    creator_user = aliased(User)

    stmt = (
        select(SupportTicket, Store, owner_user, Subscription, creator_user)
        .outerjoin(Store, SupportTicket.store_id == Store.id)
        .outerjoin(owner_user, Store.owner_id == owner_user.id)
        .outerjoin(Subscription, Store.id == Subscription.store_id)
        .outerjoin(creator_user, SupportTicket.user_id == creator_user.id)
        .order_by(SupportTicket.updated_at.desc(), SupportTicket.id.desc())
    )

    status_clean = (status_filter or "all").strip().lower()
    if status_clean and status_clean != "all":
        stmt = stmt.where(SupportTicket.status == status_clean)

    category_clean = (category or "all").strip().lower()
    if category_clean and category_clean != "all":
        stmt = stmt.where(SupportTicket.category == category_clean)

    priority_clean = (priority or "all").strip().lower()
    if priority_clean and priority_clean != "all":
        stmt = stmt.where(SupportTicket.priority == priority_clean)

    q_clean = (q or "").strip()
    if q_clean:
        pattern = f"%{q_clean}%"
        stmt = stmt.where(
            or_(
                SupportTicket.ticket_code.ilike(pattern),
                SupportTicket.subject.ilike(pattern),
                Store.name.ilike(pattern),
                owner_user.identifier.ilike(pattern),
                creator_user.identifier.ilike(pattern),
            )
        )

    raw_rows = db.execute(stmt.limit(limit)).all()
    ticket_ids = [ticket.id for ticket, _, _, _, _ in raw_rows]
    counts_by_ticket: dict[int, int] = {}
    if ticket_ids:
        count_rows = db.execute(
            select(SupportTicketMessage.ticket_id, func.count(SupportTicketMessage.id))
            .where(SupportTicketMessage.ticket_id.in_(ticket_ids))
            .group_by(SupportTicketMessage.ticket_id)
        ).all()
        counts_by_ticket = {int(tid): int(cnt) for tid, cnt in count_rows}

    tickets_out: list[AdminSupportTicketRowOut] = []
    for ticket, store, owner, sub, creator in raw_rows:
        tickets_out.append(
            AdminSupportTicketRowOut(
                id=ticket.id,
                ticket_code=ticket.ticket_code,
                store_id=ticket.store_id,
                store_name=store.name if store is not None else f"Cửa hàng #{ticket.store_id}",
                owner_identifier=_format_user_identifier_safe(owner) or "—",
                plan_code=sub.plan_code if sub is not None else None,
                assigned_admin=ticket.assigned_admin,
                creator_identifier=_format_user_identifier_safe(creator),
                category=ticket.category,
                priority=ticket.priority,
                status=ticket.status,
                subject=ticket.subject,
                last_customer_reply_at=as_utc(ticket.last_customer_reply_at),
                last_admin_reply_at=as_utc(ticket.last_admin_reply_at),
                resolved_at=as_utc(ticket.resolved_at),
                closed_at=as_utc(ticket.closed_at),
                created_at=as_utc(ticket.created_at) or utcnow(),
                updated_at=as_utc(ticket.updated_at) or utcnow(),
                messages_count=counts_by_ticket.get(ticket.id, 0),
            )
        )

    return AdminSupportTicketsResponse(
        total=len(tickets_out),
        open_count=open_count,
        tickets=tickets_out,
    )


@router.get(
    "/admin/support/tickets/{ticket_code}",
    response_model=AdminSupportTicketDetailOut,
    dependencies=[Depends(require_admin_key)],
)
def get_admin_support_ticket(
    ticket_code: str,
    db: Session = Depends(get_db),
) -> AdminSupportTicketDetailOut:
    """Fetch full support ticket thread including internal notes and subscription context."""
    clean_code = (ticket_code or "").strip().upper()
    ticket = db.scalar(
        select(SupportTicket).where(SupportTicket.ticket_code == clean_code)
    )
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu hỗ trợ.",
        )
    return _serialize_admin_ticket_detail(db, ticket)


@router.post(
    "/admin/support/tickets/{ticket_code}/reply",
    response_model=AdminSupportTicketDetailOut,
)
def reply_admin_support_ticket(
    ticket_code: str,
    payload: AdminSupportTicketReplyRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminSupportTicketDetailOut:
    """Post a public admin reply (emailing owner + staff creator) or an internal admin note."""
    clean_code = (ticket_code or "").strip().upper()
    ticket = db.scalar(
        select(SupportTicket).where(SupportTicket.ticket_code == clean_code)
    )
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu hỗ trợ.",
        )

    now = utcnow()
    prev_status = ticket.status
    sender_label = _resolve_admin_sender_label(db, actor)

    msg = SupportTicketMessage(
        ticket_id=ticket.id,
        sender_role="admin",
        sender_user_id=actor[0],
        sender_label=sender_label,
        body=payload.body,
        is_internal=bool(payload.is_internal),
        created_at=now,
    )
    db.add(msg)
    db.flush()

    if not payload.is_internal:
        ticket.last_admin_reply_at = now
        if payload.new_status is not None:
            ticket.status = payload.new_status
        elif ticket.status in {"open", "in_progress"}:
            ticket.status = "waiting_customer"
    else:
        if payload.new_status is not None:
            ticket.status = payload.new_status

    _sync_ticket_status_timestamps(ticket, prev_status=prev_status, now=now)
    ticket.updated_at = now
    db.add(ticket)

    record_admin_audit(
        db,
        actor,
        action="support.reply",
        target_type="support_ticket",
        target_id=ticket.id,
        target_label=f"{ticket.ticket_code} · {ticket.subject}",
        details={
            "ticket_code": ticket.ticket_code,
            "store_id": ticket.store_id,
            "message_id": msg.id,
            "is_internal": bool(payload.is_internal),
            "previous_status": prev_status,
            "new_status": ticket.status,
        },
    )
    db.commit()
    db.refresh(ticket)
    db.refresh(msg)

    if not payload.is_internal:
        _send_admin_reply_notifications(
            db,
            request,
            background_tasks,
            ticket=ticket,
            msg=msg,
        )

    return _serialize_admin_ticket_detail(db, ticket)


@router.patch(
    "/admin/support/tickets/{ticket_code}",
    response_model=AdminSupportTicketDetailOut,
)
def update_admin_support_ticket(
    ticket_code: str,
    payload: AdminSupportTicketUpdateRequest,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminSupportTicketDetailOut:
    """Update support ticket status, priority, category, or assignee with audit logging."""
    clean_code = (ticket_code or "").strip().upper()
    ticket = db.scalar(
        select(SupportTicket).where(SupportTicket.ticket_code == clean_code)
    )
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu hỗ trợ.",
        )

    now = utcnow()
    prev_status = ticket.status
    fields_set = payload.model_fields_set

    if "status" in fields_set and payload.status is not None:
        ticket.status = payload.status
        _sync_ticket_status_timestamps(ticket, prev_status=prev_status, now=now)
    if "priority" in fields_set and payload.priority is not None:
        ticket.priority = payload.priority
    if "category" in fields_set and payload.category is not None:
        ticket.category = payload.category
    if "assigned_admin" in fields_set:
        ticket.assigned_admin = payload.assigned_admin

    ticket.updated_at = now
    db.add(ticket)

    record_admin_audit(
        db,
        actor,
        action="support.update",
        target_type="support_ticket",
        target_id=ticket.id,
        target_label=f"{ticket.ticket_code} · {ticket.subject}",
        details={
            "ticket_code": ticket.ticket_code,
            "store_id": ticket.store_id,
            "changed_fields": sorted(fields_set),
            "previous_status": prev_status,
            "status": ticket.status,
            "priority": ticket.priority,
            "category": ticket.category,
            "assigned_admin": ticket.assigned_admin,
        },
    )
    db.commit()
    db.refresh(ticket)
    return _serialize_admin_ticket_detail(db, ticket)
