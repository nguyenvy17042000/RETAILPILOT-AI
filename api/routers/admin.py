"""Internal commercial SaaS admin endpoints protected by role='admin' JWT/cookie or X-Admin-Key."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import secrets
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import (
    as_utc,
    get_admin_actor,
    get_app_settings,
    hash_password,
    require_admin_key,
)
from api.config import Settings
from api.db import get_db
from api.models import (
    AdminAuditLog,
    CopilotAuditLog,
    PaymentOrder,
    PaymentTransaction,
    PosConnection,
    PurchaseOrder,
    RefundRequest,
    Store,
    Subscription,
    SubscriptionPlan,
    SupportTicket,
    User,
    UserSession,
    utcnow,
)
from api.routers.webhooks import process_vietqr_transfer
from api.schemas import (
    DEFAULT_STORE_NAME,
    AdminActivateRequest,
    AdminApproveOrderRequest,
    AdminAuditLogOut,
    AdminAuditLogsResponse,
    AdminCreateUserRequest,
    AdminDecideRefundRequest,
    AdminDeleteResponse,
    AdminOverviewOut,
    AdminPaymentOrderRowOut,
    AdminPaymentOrdersResponse,
    AdminPaymentTxOut,
    AdminQuotaUpdateRequest,
    AdminReconcileTransactionRequest,
    AdminRefundRequestRowOut,
    AdminRefundRequestsResponse,
    AdminRejectOrderRequest,
    AdminRejectUpgradeRequest,
    AdminResetPasswordRequest,
    AdminResetPasswordResponse,
    AdminRevokeSubscriptionRequest,
    AdminServiceStatusOut,
    AdminSimulateVietQRRequest,
    AdminStoreRowOut,
    AdminTransactionRowOut,
    AdminTransactionsResponse,
    AdminUpdateUserRequest,
    AdminUserRowOut,
    AdminUsersListResponse,
    AdminUserStatusRequest,
    AdminUserStatusResponse,
    PaymentOrderOut,
    SubscriptionOut,
    VietQRWebhookResponse,
)
from api.services.admin_audit import record_admin_audit
from api.services.billing_service import (
    CLAIMABLE_ORDER_STATUSES,
    StoreOwnerDeletedError,
    apply_verified_payment,
    extract_order_code,
    format_plan_display_name,
    get_plan_by_code,
    is_store_owner_deleted,
    queue_payment_failed_email,
    queue_payment_success_email,
    queue_refund_status_email,
)
from api.services.pos_scheduler import run_due_scheduled_pos_syncs
from api.services.receipt_pdf import resolve_receipt_number
from api.services.storage_service import fetch_cloudflare_edge_health

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin_key)],
)

RECONCILABLE_TX_STATUSES: tuple[str, ...] = ("unmatched", "ignored_underpaid", "needs_review")
_REFUND_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "open": {"approved", "rejected", "refunded"},
    "approved": {"refunded", "rejected"},
}


def _get_session_factory(request: Request) -> Any:
    return getattr(request.app.state, "session_factory", None)


def _lookup_order_codes(db: Session, txs: list[PaymentTransaction]) -> dict[int, str]:
    order_ids = {
        int(tx.payment_order_id)
        for tx in txs
        if getattr(tx, "payment_order_id", None) is not None
    }
    if not order_ids:
        return {}
    rows = db.execute(
        select(PaymentOrder.id, PaymentOrder.order_code).where(PaymentOrder.id.in_(order_ids))
    ).all()
    return {int(oid): str(code) for oid, code in rows}


def _resolve_tx_receipt_number(tx: PaymentTransaction | None) -> str | None:
    if tx is None:
        return None
    if (tx.status or "").strip().lower() in {"applied", "refunded"}:
        return resolve_receipt_number(tx)
    existing = (getattr(tx, "receipt_number", None) or "").strip()
    return existing or None


def _serialize_payment_order_out(
    db: Session,
    order: PaymentOrder,
    *,
    now: datetime | None = None,
) -> PaymentOrderOut:
    now_dt = as_utc(now) or utcnow()
    expires_at = as_utc(order.expires_at) or now_dt
    remaining_seconds = (
        max(0, int((expires_at - now_dt).total_seconds())) if order.status == "pending" else 0
    )
    plan_row = db.scalar(
        select(SubscriptionPlan).where(SubscriptionPlan.plan_code == order.plan_code)
    )
    plan_name = (
        plan_row.name
        if plan_row is not None and (plan_row.name or "").strip()
        else format_plan_display_name(order.plan_code)
    )
    receipt_number: str | None = None
    if order.payment_tx_id is not None:
        linked_tx = db.scalar(
            select(PaymentTransaction).where(PaymentTransaction.id == order.payment_tx_id)
        )
        receipt_number = _resolve_tx_receipt_number(linked_tx)

    return PaymentOrderOut(
        id=order.id,
        order_code=order.order_code,
        store_id=order.store_id,
        plan_code=order.plan_code,
        plan_name=plan_name,
        order_type=order.order_type,
        amount_vnd=int(order.amount_vnd),
        period_days=int(order.period_days),
        status=order.status,
        bank_name=order.bank_name,
        bank_bin=order.bank_bin,
        account_no=order.account_no,
        account_name=order.account_name,
        transfer_content=order.transfer_content,
        customer_note=order.customer_note,
        reject_reason=order.reject_reason,
        expires_at=expires_at,
        remaining_seconds=remaining_seconds,
        paid_at=as_utc(order.paid_at),
        payment_tx_id=order.payment_tx_id,
        receipt_number=receipt_number,
        projected_period_start=None,
        projected_period_end=None,
        emv_payload=None,
        qr_svg_data_uri=None,
        created_at=as_utc(order.created_at) or now_dt,
    )


def _serialize_admin_refund_row(
    req: RefundRequest,
    *,
    tx: PaymentTransaction | None,
    store_name: str | None,
    owner_identifier: str | None,
) -> AdminRefundRequestRowOut:
    return AdminRefundRequestRowOut(
        id=req.id,
        store_id=req.store_id,
        payment_tx_id=req.payment_tx_id,
        receipt_number=_resolve_tx_receipt_number(tx),
        amount_vnd=int(req.amount_vnd),
        reason=req.reason,
        bank_name=req.bank_name,
        bank_account_no=req.bank_account_no,
        bank_account_name=req.bank_account_name,
        status=req.status,
        admin_note=req.admin_note,
        resolved_by=req.resolved_by,
        resolved_at=req.resolved_at,
        created_at=req.created_at,
        store_name=store_name or f"Cửa hàng #{req.store_id}",
        owner_identifier=owner_identifier or "—",
    )


def _month_start_utc(now: datetime) -> datetime:
    return datetime(now.year, now.month, 1, tzinfo=timezone.utc)


def _resolve_effective_ai_quota(
    sub: Subscription | None,
    settings: Settings,
    plans_by_code: dict[str, SubscriptionPlan] | None = None,
) -> int:
    """Return effective monthly AI quota for a store (0 means unlimited)."""
    if sub is not None and getattr(sub, "custom_ai_quota_monthly", None) is not None:
        return max(0, int(sub.custom_ai_quota_monthly))  # type: ignore[arg-type]
    plan_code = ((sub.plan_code if sub is not None else "trial") or "trial").strip().lower()
    if plans_by_code is not None:
        plan_row = plans_by_code.get(plan_code)
        if plan_row is not None and getattr(plan_row, "ai_quota_monthly", None) is not None:
            return max(0, int(plan_row.ai_quota_monthly))
    if plan_code == "vip":
        return 0
    if plan_code in {"starter_monthly", "starter_yearly"}:
        return int(settings.copilot_monthly_quota_paid)
    return int(settings.copilot_monthly_quota_trial)


def _compute_store_mrr_vnd(
    plan_code: str,
    plans_by_code: dict[str, SubscriptionPlan],
    settings: Settings,
) -> int:
    """Convert an active non-VIP paid subscription plan into its monthly recurring VND equivalent."""
    clean_code = (plan_code or "").strip().lower()
    if not clean_code or clean_code == "vip":
        return 0
    plan = plans_by_code.get(clean_code)
    if plan is not None:
        price_vnd = int(plan.price_vnd or 0)
        if price_vnd <= 0:
            return 0
        if plan.billing_cycle == "monthly" or plan.plan_code == "starter_monthly":
            return price_vnd
        if plan.billing_cycle == "yearly" or plan.plan_code == "starter_yearly":
            return round(price_vnd / 12)
        if int(plan.period_days or 0) > 0:
            return round(price_vnd * 30 / int(plan.period_days))
        return 0
    if clean_code == "starter_monthly":
        return int(settings.price_monthly_vnd)
    if clean_code == "starter_yearly":
        return round(int(settings.price_yearly_vnd) / 12)
    return 0


def _record_admin_audit(
    db: Session,
    actor: tuple[int | None, str],
    *,
    action: str,
    target_type: str,
    target_id: int | None,
    target_label: str,
    details: dict[str, Any] | None = None,
) -> AdminAuditLog:
    """Delegate admin audit creation to the shared admin_audit service helper."""
    return record_admin_audit(
        db,
        actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        target_label=target_label,
        details=details,
    )


def _count_other_active_admins(db: Session, exclude_user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(User.id)).where(
                User.role == "admin",
                User.is_active.is_(True),
                User.deleted_at.is_(None),
                User.id != exclude_user_id,
            )
        )
        or 0
    )


def _serialize_admin_user(
    user: User,
    stores_by_id: dict[int, Store],
    stores_by_owner_id: dict[int, Store],
    subs_by_store: dict[int, Subscription],
    active_sessions_by_user: dict[int, int] | None = None,
    now_utc: datetime | None = None,
) -> AdminUserRowOut:
    now = now_utc or utcnow()
    store = stores_by_owner_id.get(user.id)
    if store is None and getattr(user, "store_id", None) is not None:
        store = stores_by_id.get(int(user.store_id))  # type: ignore[arg-type]
    sub = subs_by_store.get(store.id) if store is not None else None
    sub_out = SubscriptionOut.from_model(sub) if sub is not None else None
    locked_dt = as_utc(getattr(user, "locked_until", None))
    active_locked_until = locked_dt if (locked_dt is not None and locked_dt > now) else None
    return AdminUserRowOut(
        id=user.id,
        identifier=user.identifier,
        full_name=user.full_name,
        role=(user.role or "owner").strip().lower(),
        is_active=bool(getattr(user, "is_active", True)),
        email_verified=bool(getattr(user, "email_verified", True)),
        locked_until=active_locked_until,
        active_sessions_count=int((active_sessions_by_user or {}).get(user.id, 0)),
        store_id=store.id if store is not None else getattr(user, "store_id", None),
        store_name=store.name if store is not None else None,
        plan_code=sub_out.plan_code if sub_out is not None else None,
        subscription_status=sub_out.status if sub_out is not None else None,
        is_lifetime=sub_out.is_lifetime if sub_out is not None else False,
        created_at=user.created_at,
    )


@router.get("/overview", response_model=AdminOverviewOut)
def get_admin_overview(
    request: Request,
    db: Session = Depends(get_db),
) -> AdminOverviewOut:
    """Return platform operational metrics, connected SaaS service status, and store subscriptions."""
    settings = get_app_settings(request)
    now = utcnow()
    m_start = _month_start_utc(now)

    stores = db.scalars(
        select(Store)
        .outerjoin(User, Store.owner_id == User.id)
        .where(User.deleted_at.is_(None))
        .order_by(Store.created_at.desc(), Store.id.desc())
    ).all()
    subs_by_store = {s.store_id: s for s in db.scalars(select(Subscription)).all()}
    plans_by_code = {p.plan_code: p for p in db.scalars(select(SubscriptionPlan)).all()}
    pos_conns_by_store = {c.store_id: c for c in db.scalars(select(PosConnection)).all()}
    all_users = db.scalars(select(User).where(User.deleted_at.is_(None))).all()
    users_by_id = {u.id: u for u in all_users}

    order_counts = dict(
        db.execute(
            select(PurchaseOrder.store_id, func.count(PurchaseOrder.id)).group_by(
                PurchaseOrder.store_id
            )
        ).all()
    )
    ai_counts = dict(
        db.execute(
            select(CopilotAuditLog.store_id, func.count(CopilotAuditLog.id))
            .where(CopilotAuditLog.created_at >= m_start)
            .group_by(CopilotAuditLog.store_id)
        ).all()
    )
    blocked_total = int(
        db.scalar(
            select(func.count(CopilotAuditLog.id)).where(
                CopilotAuditLog.created_at >= m_start,
                CopilotAuditLog.decision != "allowed",
            )
        )
        or 0
    )
    ai_total = int(sum(int(v) for v in ai_counts.values()))

    total_revenue_vnd = int(
        db.scalar(
            select(func.coalesce(func.sum(PaymentTransaction.amount_vnd), 0)).where(
                PaymentTransaction.status == "applied"
            )
        )
        or 0
    )
    revenue_this_month_vnd = int(
        db.scalar(
            select(func.coalesce(func.sum(PaymentTransaction.amount_vnd), 0)).where(
                PaymentTransaction.status == "applied",
                PaymentTransaction.created_at >= m_start,
            )
        )
        or 0
    )

    awaiting_order_rows = db.execute(
        select(PaymentOrder.store_id, PaymentOrder.order_code)
        .join(Store, PaymentOrder.store_id == Store.id)
        .join(User, Store.owner_id == User.id)
        .where(
            PaymentOrder.status == "awaiting_review",
            User.deleted_at.is_(None),
        )
    ).all()
    awaiting_store_ids = {int(sid) for sid, _ in awaiting_order_rows}
    awaiting_order_codes = {str(code).upper() for _, code in awaiting_order_rows if code}

    open_refund_requests = int(
        db.scalar(
            select(func.count(RefundRequest.id))
            .join(Store, RefundRequest.store_id == Store.id)
            .join(User, Store.owner_id == User.id)
            .where(
                RefundRequest.status.in_(("open", "approved")),
                User.deleted_at.is_(None),
            )
        )
        or 0
    )
    open_support_tickets = int(
        db.scalar(
            select(func.count(SupportTicket.id))
            .join(Store, SupportTicket.store_id == Store.id)
            .join(User, Store.owner_id == User.id)
            .where(
                SupportTicket.status.in_(("open", "in_progress")),
                User.deleted_at.is_(None),
            )
        )
        or 0
    )

    pending_activation_stores = 0
    trialing_n = 0
    active_paid_n = 0
    vip_n = 0
    expired_n = 0
    pending_upgrades = 0
    legacy_upgrade_requests = 0
    kiotviet_error_stores = 0
    mrr_vnd = 0
    store_rows: list[AdminStoreRowOut] = []

    for st in stores:
        sub = subs_by_store.get(st.id)
        sub_out = SubscriptionOut.from_model(sub) if sub is not None else None
        eff_status = sub_out.status if sub_out else "expired"
        plan_code = sub_out.plan_code if sub_out else "trial"
        days_rem = sub_out.days_remaining if sub_out else 0
        is_lifetime = sub_out.is_lifetime if sub_out else False

        if eff_status == "pending_activation":
            pending_activation_stores += 1
        elif eff_status == "trialing":
            trialing_n += 1
        elif eff_status == "active":
            if plan_code == "vip":
                vip_n += 1
            else:
                active_paid_n += 1
                mrr_vnd += _compute_store_mrr_vnd(plan_code, plans_by_code, settings)
        else:
            expired_n += 1

        if sub is not None and (sub.upgrade_request_note or "").strip():
            pending_upgrades += 1
            note_order_code = extract_order_code(sub.upgrade_request_note)
            if st.id not in awaiting_store_ids and (
                not note_order_code or note_order_code not in awaiting_order_codes
            ):
                legacy_upgrade_requests += 1

        conn = pos_conns_by_store.get(st.id)
        kiotviet_connected = bool(
            conn is not None
            and (
                bool(conn.use_test_mode)
                or bool((conn.encrypted_credentials or "").strip())
            )
        )
        if conn is not None and conn.last_sync_status == "failed":
            kiotviet_error_stores += 1

        owner = users_by_id.get(st.owner_id)
        store_rows.append(
            AdminStoreRowOut(
                store_id=st.id,
                store_name=st.name,
                owner_id=st.owner_id,
                owner_name=owner.full_name if owner else "—",
                owner_identifier=owner.identifier if owner else "—",
                owner_is_active=bool(getattr(owner, "is_active", True)) if owner else False,
                pos_source=st.pos_source,
                plan_code=plan_code,
                subscription_status=eff_status,
                is_lifetime=is_lifetime,
                days_remaining=days_rem,
                custom_ai_quota_monthly=getattr(sub, "custom_ai_quota_monthly", None) if sub else None,
                effective_ai_quota=_resolve_effective_ai_quota(sub, settings, plans_by_code),
                admin_note=getattr(sub, "admin_note", None) if sub else None,
                upgrade_request_note=sub.upgrade_request_note if sub else None,
                upgrade_requested_at=sub.upgrade_requested_at if sub else None,
                orders_count=int(order_counts.get(st.id) or 0),
                ai_calls_this_month=int(ai_counts.get(st.id) or 0),
                kiotviet_connected=kiotviet_connected,
                kiotviet_retailer=((conn.retailer_name or "").strip() or None) if conn is not None else None,
                kiotviet_last_sync_status=conn.last_sync_status if conn is not None else None,
                kiotviet_last_synced_at=as_utc(conn.last_synced_at) if conn is not None else None,
                created_at=st.created_at,
            )
        )

    pending_payment_orders = len(awaiting_order_rows) + legacy_upgrade_requests
    arr_vnd = mrr_vnd * 12

    recent_txs = list(
        db.scalars(
            select(PaymentTransaction)
            .order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id.desc())
            .limit(20)
        ).all()
    )
    recent_order_codes = _lookup_order_codes(db, recent_txs)

    r2_bucket_label = settings.cloudflare_r2_bucket or settings.s3_bucket or "retailpilot-uploads"
    if settings.is_r2_edge_configured:
        storage_status = f"Cloudflare R2 ({r2_bucket_label} · Edge Worker)"
    elif settings.is_r2_s3_configured:
        storage_status = f"Cloudflare R2 / S3 ({r2_bucket_label})"
    else:
        storage_status = "Ổ đĩa cục bộ (Chế độ test)"

    using_cf_ai = (
        bool(settings.llm_api_key)
        and bool(settings.cloudflare_edge_url)
        and settings.llm_base_url.rstrip("/").startswith(settings.cloudflare_edge_url.rstrip("/"))
    )
    if using_cf_ai:
        gw_label = settings.cloudflare_ai_gateway_id or "retailpilot-ai"
        llm_status = f"Cloudflare Workers AI ({settings.llm_model or 'Llama 3.3 70B'} · Gateway: {gw_label})"
    elif settings.llm_api_key:
        llm_status = f"{settings.llm_model or 'OpenAI-compatible'} (Đã cấu hình)"
    else:
        llm_status = "Chỉ tính toán cục bộ (Chưa điền LLM_API_KEY)"

    cf_edge_status = (
        f"Workers + KV + AI Gateway ({settings.cloudflare_ai_gateway_id or 'retailpilot-ai'})"
        if settings.is_cloudflare_edge_configured
        else "Chưa kết nối (Chế độ cục bộ)"
    )
    public_tunnel_status = (
        f"https://{settings.cloudflare_public_hostname}"
        if settings.cloudflare_public_hostname
        else "Chỉ chạy cục bộ (localhost)"
    )

    services = AdminServiceStatusOut(
        database="PostgreSQL (Production)" if settings.is_postgres else "SQLite (Chế độ cục bộ)",
        storage=storage_status,
        email=(
            f"{settings.email_provider.upper()} (Đã kết nối)"
            if settings.is_live_email_configured
            else "Console nội bộ (Chế độ test)"
        ),
        payment_webhook=(
            f"{settings.payment_webhook_provider.upper()} (Đã bật bảo vệ chữ ký)"
            if settings.payment_webhook_secret
            else f"{settings.payment_webhook_provider.upper()} (Chế độ test nội bộ)"
        ),
        llm=llm_status,
        pos_scheduler=(
            "Đang bật tự động mỗi đêm"
            if settings.pos_sync_scheduler_enabled
            else "Chạy thủ công / Chế độ test"
        ),
        cloudflare_edge=cf_edge_status,
        public_tunnel=public_tunnel_status,
    )

    return AdminOverviewOut(
        total_stores=len(stores),
        pending_activation_stores=pending_activation_stores,
        trialing_stores=trialing_n,
        active_paid_stores=active_paid_n,
        vip_stores=vip_n,
        expired_stores=expired_n,
        pending_upgrade_requests=pending_upgrades,
        total_users=len(all_users),
        total_revenue_vnd=total_revenue_vnd,
        revenue_this_month_vnd=revenue_this_month_vnd,
        mrr_vnd=mrr_vnd,
        arr_vnd=arr_vnd,
        pending_payment_orders=pending_payment_orders,
        open_refund_requests=open_refund_requests,
        kiotviet_error_stores=kiotviet_error_stores,
        open_support_tickets=open_support_tickets,
        total_ai_calls_this_month=ai_total,
        blocked_ai_calls_this_month=blocked_total,
        services=services,
        stores=store_rows,
        recent_transactions=[
            AdminPaymentTxOut(
                id=tx.id,
                store_id=tx.store_id,
                provider=tx.provider,
                external_tx_id=tx.external_tx_id,
                amount_vnd=tx.amount_vnd,
                transfer_content=tx.transfer_content,
                plan_code=tx.plan_code,
                status=tx.status,
                payment_order_id=tx.payment_order_id,
                receipt_number=_resolve_tx_receipt_number(tx),
                order_code=(
                    recent_order_codes.get(int(tx.payment_order_id))
                    if tx.payment_order_id is not None
                    else None
                ),
                period_start=tx.period_start,
                period_end=tx.period_end,
                created_at=tx.created_at,
            )
            for tx in recent_txs
        ],
    )


@router.post("/subscriptions/{store_id}/activate", response_model=SubscriptionOut)
def activate_subscription(
    store_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    payload: AdminActivateRequest = Body(default_factory=AdminActivateRequest),
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> SubscriptionOut:
    """Activate, stack-extend, or grant VIP to a store subscription with idempotency and PaymentOrder sync."""
    settings = get_app_settings(request)
    store = db.scalar(select(Store).where(Store.id == store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng.",
        )

    idem_key = (idempotency_key_header or payload.idempotency_key or "").strip() or None
    idem_tx_id: str | None = None
    if idem_key:
        idem_tx_id = (
            f"ADM-{hashlib.sha256(f'{store_id}:{idem_key}'.encode('utf-8')).hexdigest()[:16].upper()}"
        )
        existing_idem_tx = db.scalar(
            select(PaymentTransaction).where(PaymentTransaction.external_tx_id == idem_tx_id)
        )
        if existing_idem_tx is not None:
            existing_sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
            if existing_sub is not None:
                return SubscriptionOut.from_model(existing_sub)

    if is_store_owner_deleted(db, store):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Chủ cửa hàng đã xóa hoặc bị khóa tài khoản — không thể kích hoạt gói dịch vụ.",
        )

    plan_row = get_plan_by_code(db, settings, payload.plan_code)
    now = utcnow()
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    prev_upgrade_note = (sub.upgrade_request_note or "").strip() if sub is not None else ""

    # Dual-channel PaymentOrder sync: payload.order_code -> note [RP...] -> latest awaiting_review
    matched_order: PaymentOrder | None = None
    explicit_order_requested = bool(payload.order_code)
    if payload.order_code:
        req_order_code = payload.order_code.strip().upper()
        matched_order = db.scalar(
            select(PaymentOrder).where(
                PaymentOrder.order_code == req_order_code,
                PaymentOrder.store_id == store.id,
            )
        )
        if matched_order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy đơn thanh toán gắn với cửa hàng này.",
            )
    else:
        note_order_code = extract_order_code(prev_upgrade_note)
        if note_order_code:
            matched_order = db.scalar(
                select(PaymentOrder).where(
                    PaymentOrder.order_code == note_order_code,
                    PaymentOrder.store_id == store.id,
                )
            )
        if matched_order is None:
            matched_order = db.scalar(
                select(PaymentOrder)
                .where(
                    PaymentOrder.store_id == store.id,
                    PaymentOrder.status == "awaiting_review",
                )
                .order_by(PaymentOrder.created_at.desc(), PaymentOrder.id.desc())
            )

    claimed_order: PaymentOrder | None = None
    cancelled_order_codes: list[str] = []
    if matched_order is not None:
        if matched_order.status == "paid":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Đơn thanh toán gắn với yêu cầu này đã được kích hoạt trước đó.",
            )
        if matched_order.plan_code == payload.plan_code:
            if matched_order.status in CLAIMABLE_ORDER_STATUSES:
                claim_res = db.execute(
                    update(PaymentOrder)
                    .where(
                        PaymentOrder.id == matched_order.id,
                        PaymentOrder.status.in_(CLAIMABLE_ORDER_STATUSES),
                    )
                    .values(status="paid", paid_at=now, updated_at=now)
                )
                if int(claim_res.rowcount or 0) == 0:
                    db.rollback()
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Đơn thanh toán gắn với yêu cầu này đã được kích hoạt trước đó.",
                    )
                db.refresh(matched_order)
                claimed_order = matched_order
            elif explicit_order_requested:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Đơn thanh toán này đã bị hủy hoặc từ chối, không thể kích hoạt.",
                )
        elif matched_order.status == "awaiting_review":
            matched_order.status = "cancelled"
            matched_order.reject_reason = "Đã kích hoạt gói khác bởi quản trị viên"
            matched_order.updated_at = now
            db.add(matched_order)
            cancelled_order_codes.append(matched_order.order_code)

    if claimed_order is None:
        superseded_orders = db.scalars(
            select(PaymentOrder).where(
                PaymentOrder.store_id == store.id,
                PaymentOrder.status == "awaiting_review",
            )
        ).all()
        for aw_order in superseded_orders:
            if aw_order.plan_code != payload.plan_code:
                aw_order.status = "cancelled"
                aw_order.reject_reason = "Đã kích hoạt gói khác bởi quản trị viên"
                aw_order.updated_at = now
                db.add(aw_order)
                if aw_order.order_code not in cancelled_order_codes:
                    cancelled_order_codes.append(aw_order.order_code)

    grant_lifetime = False
    if payload.plan_code == "vip":
        grant_lifetime = (
            payload.is_lifetime
            if payload.is_lifetime is not None
            else (payload.period_days is None)
        )
        applied_days: int | None = None if grant_lifetime else (payload.period_days or 365)
    else:
        default_days = (
            int(plan_row.period_days)
            if plan_row is not None and int(plan_row.period_days) > 0
            else (365 if payload.plan_code == "starter_yearly" else 30)
        )
        if payload.period_days is not None:
            applied_days = int(payload.period_days)
        elif claimed_order is not None and int(claimed_order.period_days or 0) > 0:
            applied_days = int(claimed_order.period_days)
        else:
            applied_days = default_days

    should_record_payment = (
        payload.record_payment
        if payload.record_payment is not None
        else (payload.plan_code in {"starter_monthly", "starter_yearly"} or claimed_order is not None)
    )
    if payload.payment_amount_vnd is not None:
        recorded_amount_vnd = int(payload.payment_amount_vnd)
    elif claimed_order is not None and int(claimed_order.amount_vnd or 0) > 0:
        recorded_amount_vnd = int(claimed_order.amount_vnd)
    elif plan_row is not None and int(plan_row.price_vnd or 0) > 0:
        recorded_amount_vnd = int(plan_row.price_vnd)
    elif payload.plan_code == "starter_yearly":
        recorded_amount_vnd = int(settings.price_yearly_vnd)
    elif payload.plan_code == "starter_monthly":
        recorded_amount_vnd = int(settings.price_monthly_vnd)
    else:
        recorded_amount_vnd = 0

    if idem_tx_id:
        external_tx_id = idem_tx_id
    elif claimed_order is not None:
        external_tx_id = f"ORD-{claimed_order.order_code}"
    else:
        external_tx_id = f"MAN-{secrets.token_hex(6).upper()}"

    transfer_content = (
        claimed_order.transfer_content
        if claimed_order is not None and (claimed_order.transfer_content or "").strip()
        else (prev_upgrade_note or f"Duyệt thủ công bởi {actor[1]}")
    )
    effective_admin_note = (
        (payload.admin_note or "").strip() or None
        if "admin_note" in payload.model_fields_set
        else (sub.admin_note if sub is not None else None)
    )

    try:
        sub, primary_tx, receipt_number = apply_verified_payment(
            db,
            settings,
            store=store,
            plan_code=payload.plan_code,
            amount_vnd=recorded_amount_vnd,
            period_days=applied_days or 365,
            provider="manual_admin",
            external_tx_id=external_tx_id,
            transfer_content=transfer_content,
            raw_payload={
                "approved_by": actor[1],
                "admin_note": effective_admin_note,
                "period_days": applied_days,
                "order_code": claimed_order.order_code if claimed_order is not None else None,
                "idempotency_key": idem_key,
            },
            order=claimed_order,
            extend_existing=payload.extend_existing,
            is_lifetime_vip=grant_lifetime,
            custom_ai_quota_monthly=payload.custom_ai_quota_monthly,
            set_custom_ai_quota="custom_ai_quota_monthly" in payload.model_fields_set,
            admin_note=payload.admin_note,
            set_admin_note="admin_note" in payload.model_fields_set,
            record_payment=should_record_payment,
            now_utc=now,
        )
    except StoreOwnerDeletedError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except IntegrityError as exc:
        db.rollback()
        if idem_tx_id:
            existing_idem_tx = db.scalar(
                select(PaymentTransaction).where(PaymentTransaction.external_tx_id == idem_tx_id)
            )
            existing_sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
            if existing_idem_tx is not None and existing_sub is not None:
                return SubscriptionOut.from_model(existing_sub)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán hoặc mã giao dịch này đã được kích hoạt trước đó.",
        ) from exc

    _record_admin_audit(
        db,
        actor,
        action="subscription.vip_grant" if payload.plan_code == "vip" else "subscription.activate",
        target_type="store",
        target_id=store.id,
        target_label=f"#{store.id} · {store.name}",
        details={
            "plan_code": sub.plan_code,
            "is_lifetime": bool(sub.is_lifetime),
            "period_days": applied_days,
            "extend_existing": bool(payload.extend_existing),
            "recorded_payment_vnd": int(primary_tx.amount_vnd) if primary_tx is not None else 0,
            "tx_id": primary_tx.external_tx_id if primary_tx is not None else None,
            "receipt_number": receipt_number,
            "order_code": claimed_order.order_code if claimed_order is not None else None,
            "cancelled_order_codes": cancelled_order_codes or None,
            "idempotency_key": idem_key,
            "admin_note": sub.admin_note,
        },
    )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if idem_tx_id:
            existing_idem_tx = db.scalar(
                select(PaymentTransaction).where(PaymentTransaction.external_tx_id == idem_tx_id)
            )
            existing_sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
            if existing_idem_tx is not None and existing_sub is not None:
                return SubscriptionOut.from_model(existing_sub)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán hoặc mã giao dịch này đã được kích hoạt trước đó.",
        ) from exc

    db.refresh(sub)
    if primary_tx is not None:
        db.refresh(primary_tx)
    sub_out = SubscriptionOut.from_model(sub)

    queue_payment_success_email(
        db,
        settings,
        store=store,
        sub=sub,
        tx=primary_tx,
        order_code=claimed_order.order_code if claimed_order is not None else None,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )

    return sub_out


@router.post("/subscriptions/{store_id}/reject-upgrade", response_model=SubscriptionOut)
def reject_upgrade_request(
    store_id: int,
    payload: AdminRejectUpgradeRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> SubscriptionOut:
    """Reject a pending customer VietQR upgrade request, sync PaymentOrder, and notify the owner."""
    settings = get_app_settings(request)
    store = db.scalar(select(Store).where(Store.id == store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng.",
        )

    now = utcnow()
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    if sub is None:
        sub = Subscription(store_id=store.id)
        db.add(sub)

    prev_note = sub.upgrade_request_note
    sub.upgrade_request_note = None
    sub.upgrade_rejected_reason = payload.reason
    sub.upgrade_rejected_at = now
    sub.updated_at = now
    db.add(sub)

    matched_order: PaymentOrder | None = None
    note_order_code = extract_order_code(prev_note)
    if note_order_code:
        candidate = db.scalar(
            select(PaymentOrder).where(
                PaymentOrder.order_code == note_order_code,
                PaymentOrder.store_id == store.id,
            )
        )
        if candidate is not None and candidate.status == "awaiting_review":
            matched_order = candidate
    if matched_order is None:
        matched_order = db.scalar(
            select(PaymentOrder)
            .where(
                PaymentOrder.store_id == store.id,
                PaymentOrder.status == "awaiting_review",
            )
            .order_by(PaymentOrder.created_at.desc(), PaymentOrder.id.desc())
        )
    if matched_order is not None:
        matched_order.status = "rejected"
        matched_order.reject_reason = payload.reason
        matched_order.updated_at = now
        db.add(matched_order)

    _record_admin_audit(
        db,
        actor,
        action="subscription.upgrade_rejected",
        target_type="store",
        target_id=store.id,
        target_label=f"#{store.id} · {store.name}",
        details={
            "previous_request_note": prev_note,
            "order_code": matched_order.order_code if matched_order is not None else None,
            "reason": payload.reason,
        },
    )
    db.commit()
    db.refresh(sub)
    sub_out = SubscriptionOut.from_model(sub)

    queue_payment_failed_email(
        db,
        settings,
        store=store,
        reason=payload.reason,
        order_code=matched_order.order_code if matched_order is not None else None,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )

    return sub_out


@router.post("/subscriptions/{store_id}/revoke", response_model=SubscriptionOut)
def revoke_subscription(
    store_id: int,
    payload: AdminRevokeSubscriptionRequest = Body(default_factory=AdminRevokeSubscriptionRequest),
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> SubscriptionOut:
    """Revoke a store's paid/VIP subscription back to expired or fresh trial."""
    store = db.scalar(select(Store).where(Store.id == store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng.",
        )

    now = utcnow()
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    if sub is None:
        sub = Subscription(store_id=store.id)
        db.add(sub)

    prev_plan = sub.plan_code
    sub.is_lifetime = False
    sub.upgrade_request_note = None

    if payload.target == "trial":
        sub.plan_code = "trial"
        sub.status = "trialing"
        sub.trial_ends_at = now + timedelta(days=payload.trial_days)
        sub.current_period_end = None
    else:
        if sub.plan_code == "vip":
            sub.plan_code = "trial"
        sub.status = "expired"
        sub.current_period_end = now

    if payload.reason is not None and payload.reason.strip():
        sub.admin_note = payload.reason.strip()
    sub.updated_at = now
    db.add(sub)

    _record_admin_audit(
        db,
        actor,
        action="subscription.revoke",
        target_type="store",
        target_id=store.id,
        target_label=f"#{store.id} · {store.name}",
        details={
            "previous_plan": prev_plan,
            "target": payload.target,
            "trial_days": payload.trial_days if payload.target == "trial" else None,
            "reason": (payload.reason or "").strip() or None,
        },
    )

    db.commit()
    db.refresh(sub)
    return SubscriptionOut.from_model(sub)


@router.patch("/subscriptions/{store_id}/quota", response_model=SubscriptionOut)
def update_store_ai_quota(
    store_id: int,
    payload: AdminQuotaUpdateRequest,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> SubscriptionOut:
    """Override or reset monthly AI Copilot quota for a single store (None=plan default, 0=unlimited)."""
    store = db.scalar(select(Store).where(Store.id == store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng.",
        )

    now = utcnow()
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    if sub is None:
        sub = Subscription(store_id=store.id)
        db.add(sub)

    sub.custom_ai_quota_monthly = payload.custom_ai_quota_monthly
    if "admin_note" in payload.model_fields_set:
        sub.admin_note = (payload.admin_note or "").strip() or None
    sub.updated_at = now
    db.add(sub)

    _record_admin_audit(
        db,
        actor,
        action="subscription.quota_update",
        target_type="store",
        target_id=store.id,
        target_label=f"#{store.id} · {store.name}",
        details={
            "custom_ai_quota_monthly": payload.custom_ai_quota_monthly,
            "admin_note": sub.admin_note,
        },
    )

    db.commit()
    db.refresh(sub)
    return SubscriptionOut.from_model(sub)


@router.delete("/stores/{store_id}", response_model=AdminDeleteResponse)
def delete_store(
    store_id: int,
    delete_users: bool = Query(default=True),
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminDeleteResponse:
    """Delete a customer store and (by default) its non-admin owner and staff users."""
    store = db.scalar(select(Store).where(Store.id == store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng.",
        )

    store_label = f"#{store.id} · {store.name}"
    owner = db.scalar(select(User).where(User.id == store.owner_id))
    staff_users = db.scalars(
        select(User).where(User.store_id == store.id, User.id != store.owner_id)
    ).all()

    deleted_user_ids: list[int] = []
    # Delete store first so FK Store.owner_id -> users.id stays valid while cascading store rows
    db.delete(store)
    db.flush()

    if delete_users:
        for member in [*staff_users, *([owner] if owner is not None else [])]:
            if (member.role or "").strip().lower() == "admin":
                continue
            deleted_user_ids.append(member.id)
            db.delete(member)
    else:
        for member in [*staff_users, *([owner] if owner is not None else [])]:
            if member.store_id == store_id:
                member.store_id = None
                db.add(member)

    _record_admin_audit(
        db,
        actor,
        action="store.delete",
        target_type="store",
        target_id=store_id,
        target_label=store_label,
        details={"delete_users": delete_users, "deleted_user_ids": deleted_user_ids},
    )
    db.commit()
    return AdminDeleteResponse(
        ok=True,
        deleted_id=store_id,
        message=f"Đã xóa cửa hàng {store_label}.",
    )


@router.get("/users", response_model=AdminUsersListResponse)
def list_admin_users(
    q: str = Query(default=""),
    role: str = Query(default="all"),
    status_filter: str = Query(default="all", alias="status"),
    db: Session = Depends(get_db),
) -> AdminUsersListResponse:
    """List all platform users (owner, staff, admin) with search, role, and active status filters."""
    now = utcnow()
    users = db.scalars(
        select(User)
        .where(User.deleted_at.is_(None))
        .order_by(User.created_at.desc(), User.id.desc())
    ).all()
    stores = db.scalars(select(Store)).all()
    stores_by_id = {s.id: s for s in stores}
    stores_by_owner_id = {s.owner_id: s for s in stores}
    subs_by_store = {s.store_id: s for s in db.scalars(select(Subscription)).all()}
    active_sessions_by_user = {
        int(uid): int(cnt)
        for uid, cnt in db.execute(
            select(UserSession.user_id, func.count(UserSession.id))
            .where(
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .group_by(UserSession.user_id)
        ).all()
    }

    role_norm = (role or "all").strip().lower()
    status_norm = (status_filter or "all").strip().lower()
    q_norm = (q or "").strip().lower()

    rows: list[AdminUserRowOut] = []
    for u in users:
        row = _serialize_admin_user(
            u,
            stores_by_id,
            stores_by_owner_id,
            subs_by_store,
            active_sessions_by_user=active_sessions_by_user,
            now_utc=now,
        )
        if role_norm != "all" and row.role != role_norm:
            continue
        if status_norm == "active" and not row.is_active:
            continue
        if status_norm == "locked" and row.is_active:
            continue
        if q_norm:
            haystack = " ".join(
                [
                    row.full_name,
                    row.identifier,
                    row.store_name or "",
                    row.role,
                    str(row.id),
                ]
            ).lower()
            if q_norm not in haystack:
                continue
        rows.append(row)

    return AdminUsersListResponse(total=len(rows), users=rows)


@router.post("/users", response_model=AdminUserRowOut, status_code=status.HTTP_201_CREATED)
def create_admin_user(
    payload: AdminCreateUserRequest,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminUserRowOut:
    """Provision a new owner (with store + plan), staff member, or platform admin."""
    existing = db.scalar(select(User).where(User.identifier == payload.identifier))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tài khoản với email hoặc số điện thoại này đã tồn tại.",
        )

    target_store: Store | None = None
    if payload.role == "staff":
        if payload.store_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Tài khoản nhân viên cần gắn với một cửa hàng hợp lệ.",
            )
        target_store = db.scalar(select(Store).where(Store.id == payload.store_id))
        if target_store is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy cửa hàng để gán nhân viên.",
            )

    now = utcnow()
    user = User(
        identifier=payload.identifier,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=payload.role,
        store_id=target_store.id if target_store is not None else None,
        is_active=True,
        email_verified=True,
        email_verified_at=now,
        created_at=now,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tài khoản với email hoặc số điện thoại này đã tồn tại.",
        ) from exc

    created_store: Store | None = None
    created_sub: Subscription | None = None
    if payload.role == "owner":
        created_store = Store(
            owner_id=user.id,
            name=payload.store_name or DEFAULT_STORE_NAME,
            business_type="grocery",
            pos_source="kiotviet",
            default_budget_vnd=6_000_000,
            default_horizon_days=7,
            ai_cloud_enabled=True,
            ai_mask_cost=False,
            is_demo_mode=False,
            created_at=now,
        )
        db.add(created_store)
        db.flush()
        user.store_id = created_store.id

        plan = payload.initial_plan_code
        if plan == "vip":
            is_life = payload.period_days is None
            created_sub = Subscription(
                store_id=created_store.id,
                plan_code="vip",
                status="active",
                is_lifetime=is_life,
                current_period_end=None if is_life else now + timedelta(days=payload.period_days or 365),
                admin_note=(payload.admin_note or "").strip() or None,
                updated_at=now,
            )
        elif plan in {"starter_monthly", "starter_yearly"}:
            days = payload.period_days or (365 if plan == "starter_yearly" else 30)
            created_sub = Subscription(
                store_id=created_store.id,
                plan_code=plan,
                status="active",
                is_lifetime=False,
                current_period_end=now + timedelta(days=days),
                admin_note=(payload.admin_note or "").strip() or None,
                updated_at=now,
            )
        else:
            days = payload.period_days or 14
            created_sub = Subscription(
                store_id=created_store.id,
                plan_code="trial",
                status="trialing",
                is_lifetime=False,
                trial_ends_at=now + timedelta(days=days),
                admin_note=(payload.admin_note or "").strip() or None,
                updated_at=now,
            )
        db.add(created_sub)
        db.flush()

    _record_admin_audit(
        db,
        actor,
        action="user.create",
        target_type="user",
        target_id=user.id,
        target_label=f"{user.full_name} ({user.identifier})",
        details={
            "role": user.role,
            "store_id": created_store.id if created_store else (target_store.id if target_store else None),
            "initial_plan_code": payload.initial_plan_code if payload.role == "owner" else None,
        },
    )
    db.commit()
    db.refresh(user)

    store_ref = created_store or target_store
    stores_by_id = {store_ref.id: store_ref} if store_ref is not None else {}
    stores_by_owner_id = {created_store.owner_id: created_store} if created_store is not None else {}
    subs_by_store: dict[int, Subscription] = {}
    if created_sub is not None and created_store is not None:
        subs_by_store[created_store.id] = created_sub
    elif target_store is not None:
        sub_row = db.scalar(select(Subscription).where(Subscription.store_id == target_store.id))
        if sub_row is not None:
            subs_by_store[target_store.id] = sub_row
    return _serialize_admin_user(user, stores_by_id, stores_by_owner_id, subs_by_store)


@router.patch("/users/{user_id}", response_model=AdminUserRowOut)
def update_admin_user(
    user_id: int,
    payload: AdminUpdateUserRequest,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminUserRowOut:
    """Update a user's display name, login identifier, role, store assignment, or active status."""
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy người dùng.",
        )

    actor_user_id, _ = actor
    prev_role = (user.role or "owner").strip().lower()
    changes: dict[str, Any] = {}

    if payload.identifier is not None and payload.identifier != user.identifier:
        clash = db.scalar(
            select(User).where(User.identifier == payload.identifier, User.id != user.id)
        )
        if clash is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email hoặc số điện thoại này đã được sử dụng bởi tài khoản khác.",
            )
        changes["identifier"] = {"from": user.identifier, "to": payload.identifier}
        user.identifier = payload.identifier

    if payload.full_name is not None and payload.full_name != user.full_name:
        changes["full_name"] = {"from": user.full_name, "to": payload.full_name}
        user.full_name = payload.full_name

    if payload.role is not None and payload.role != prev_role:
        if actor_user_id is not None and actor_user_id == user.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Không thể tự đổi quyền tài khoản quản trị đang đăng nhập.",
            )
        if prev_role == "admin" and _count_other_active_admins(db, user.id) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Phải giữ lại ít nhất một tài khoản quản trị viên đang hoạt động.",
            )
        if payload.role == "staff":
            next_store_id = payload.store_id or user.store_id
            if next_store_id is None or db.scalar(select(Store).where(Store.id == next_store_id)) is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cần chọn cửa hàng hợp lệ khi chuyển tài khoản sang Nhân viên.",
                )
            user.store_id = next_store_id
        elif payload.role == "admin":
            owned = db.scalar(select(Store).where(Store.owner_id == user.id))
            if owned is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Tài khoản này đang sở hữu một cửa hàng. Vui lòng xóa cửa hàng hoặc tạo tài khoản Admin riêng.",
                )
            user.store_id = None
        changes["role"] = {"from": prev_role, "to": payload.role}
        user.role = payload.role

    if payload.store_id is not None and (user.role or "").strip().lower() == "staff":
        if db.scalar(select(Store).where(Store.id == payload.store_id)) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy cửa hàng được chọn.",
            )
        changes["store_id"] = {"from": user.store_id, "to": payload.store_id}
        user.store_id = payload.store_id

    if payload.is_active is not None and bool(payload.is_active) != bool(user.is_active):
        if not payload.is_active:
            if actor_user_id is not None and actor_user_id == user.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Không thể tự khóa tài khoản quản trị viên đang đăng nhập.",
                )
            if (user.role or "").strip().lower() == "admin" and _count_other_active_admins(db, user.id) == 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Không thể khóa quản trị viên hoạt động cuối cùng.",
                )
        changes["is_active"] = {"from": bool(user.is_active), "to": bool(payload.is_active)}
        user.is_active = bool(payload.is_active)

    db.add(user)
    if changes:
        _record_admin_audit(
            db,
            actor,
            action="user.update",
            target_type="user",
            target_id=user.id,
            target_label=f"{user.full_name} ({user.identifier})",
            details=changes,
        )
    db.commit()
    db.refresh(user)

    now_out = utcnow()
    active_sess_cnt = int(
        db.scalar(
            select(func.count(UserSession.id)).where(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now_out,
            )
        )
        or 0
    )
    stores = db.scalars(select(Store)).all()
    stores_by_id = {s.id: s for s in stores}
    stores_by_owner_id = {s.owner_id: s for s in stores}
    subs_by_store = {s.store_id: s for s in db.scalars(select(Subscription)).all()}
    return _serialize_admin_user(
        user,
        stores_by_id,
        stores_by_owner_id,
        subs_by_store,
        active_sessions_by_user={user.id: active_sess_cnt},
        now_utc=now_out,
    )


@router.delete("/users/{user_id}", response_model=AdminDeleteResponse)
def delete_admin_user(
    user_id: int,
    cascade_store: bool = Query(default=False),
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminDeleteResponse:
    """Delete a user account (with self/last-admin protection and explicit cascade for store owners)."""
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy người dùng.",
        )

    actor_user_id, _ = actor
    if actor_user_id is not None and actor_user_id == user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể tự xóa tài khoản quản trị viên đang đăng nhập.",
        )
    if (user.role or "").strip().lower() == "admin" and _count_other_active_admins(db, user.id) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể xóa tài khoản quản trị viên cuối cùng của hệ thống.",
        )

    owned_stores = db.scalars(select(Store).where(Store.owner_id == user.id)).all()
    if owned_stores and not cascade_store:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tài khoản này đang là chủ cửa hàng. Hãy xác nhận xóa kèm cửa hàng (cascade_store=true) hoặc xóa tại tab Cửa hàng.",
        )

    label = f"{user.full_name} ({user.identifier})"
    deleted_store_ids: list[int] = []
    for st in owned_stores:
        deleted_store_ids.append(st.id)
        staff_rows = db.scalars(
            select(User).where(User.store_id == st.id, User.id != user.id)
        ).all()
        db.delete(st)
        db.flush()
        for staff in staff_rows:
            if (staff.role or "").strip().lower() != "admin":
                db.delete(staff)

    db.delete(user)
    _record_admin_audit(
        db,
        actor,
        action="user.delete",
        target_type="user",
        target_id=user_id,
        target_label=label,
        details={"role": user.role, "cascade_store": cascade_store, "deleted_store_ids": deleted_store_ids},
    )
    db.commit()
    return AdminDeleteResponse(
        ok=True,
        deleted_id=user_id,
        message=f"Đã xóa tài khoản {label}.",
    )


@router.post("/webhooks/simulate-vietqr", response_model=VietQRWebhookResponse)
def simulate_vietqr_payment(
    payload: AdminSimulateVietQRRequest,
    request: Request,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> VietQRWebhookResponse:
    """Simulate a SePay/PayOS VietQR transfer webhook locally to verify auto-activation."""
    settings = get_app_settings(request)
    store = db.scalar(select(Store).where(Store.id == payload.store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng.",
        )
    owner = db.scalar(select(User).where(User.id == store.owner_id))
    amount = (
        settings.price_yearly_vnd
        if payload.plan_code == "starter_yearly"
        else settings.price_monthly_vnd
    )
    tx_id = f"SIM-{secrets.token_hex(6).upper()}"
    memo = f"RETAILPILOT {owner.identifier if owner else f'RP{store.id}'}"
    result = process_vietqr_transfer(
        db=db,
        settings=settings,
        provider=settings.payment_webhook_provider,
        tx_id=tx_id,
        amount_vnd=amount,
        content=memo,
        raw_payload={"simulated": True, "store_id": store.id, "amount": amount, "content": memo},
        explicit_store_id=store.id,
    )
    _record_admin_audit(
        db,
        actor,
        action="vietqr.simulate",
        target_type="store",
        target_id=store.id,
        target_label=f"#{store.id} · {store.name}",
        details={"plan_code": payload.plan_code, "amount_vnd": amount, "tx_id": tx_id},
    )
    db.commit()
    return result


@router.post("/users/{user_id}/reset-password", response_model=AdminResetPasswordResponse)
def reset_user_password(
    user_id: int,
    payload: AdminResetPasswordRequest,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminResetPasswordResponse:
    """Set a new temporary password hash for a user."""
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy người dùng.",
        )

    user.password_hash = hash_password(payload.new_password)
    user.token_version = int(getattr(user, "token_version", 0) or 0) + 1
    db.add(user)
    _record_admin_audit(
        db,
        actor,
        action="user.reset_password",
        target_type="user",
        target_id=user.id,
        target_label=f"{user.full_name} ({user.identifier})",
        details={},
    )
    db.commit()
    return AdminResetPasswordResponse(ok=True, user_id=user.id, identifier=user.identifier)


@router.patch("/users/{user_id}/status", response_model=AdminUserStatusResponse)
def update_customer_status(
    user_id: int,
    payload: AdminUserStatusRequest,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminUserStatusResponse:
    """Lock or unlock a customer account from the platform admin console."""
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tài khoản khách hàng.",
        )
    if (user.role or "").strip().lower() == "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể tự khóa tài khoản quản trị viên.",
        )
    user.is_active = bool(payload.is_active)
    db.add(user)
    _record_admin_audit(
        db,
        actor,
        action="user.status_change",
        target_type="user",
        target_id=user.id,
        target_label=f"{user.full_name} ({user.identifier})",
        details={"is_active": bool(user.is_active)},
    )
    db.commit()
    return AdminUserStatusResponse(
        ok=True,
        user_id=user.id,
        identifier=user.identifier,
        is_active=bool(user.is_active),
    )


@router.get("/transactions", response_model=AdminTransactionsResponse)
def list_admin_transactions(
    q: str = Query(default=""),
    status_filter: str = Query(default="all", alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> AdminTransactionsResponse:
    """Return searchable VietQR payment ledger with net realized platform revenue aggregates."""
    now = utcnow()
    m_start = _month_start_utc(now)

    total_revenue_vnd = int(
        db.scalar(
            select(func.coalesce(func.sum(PaymentTransaction.amount_vnd), 0)).where(
                PaymentTransaction.status == "applied"
            )
        )
        or 0
    )
    revenue_this_month_vnd = int(
        db.scalar(
            select(func.coalesce(func.sum(PaymentTransaction.amount_vnd), 0)).where(
                PaymentTransaction.status == "applied",
                PaymentTransaction.created_at >= m_start,
            )
        )
        or 0
    )

    stores_by_id = {s.id: s.name for s in db.scalars(select(Store)).all()}
    raw_txs = list(
        db.scalars(
            select(PaymentTransaction)
            .order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id.desc())
            .limit(500)
        ).all()
    )
    order_codes_by_id = _lookup_order_codes(db, raw_txs)

    q_norm = (q or "").strip().lower()
    st_norm = (status_filter or "all").strip().lower()

    rows: list[AdminTransactionRowOut] = []
    for tx in raw_txs:
        if st_norm != "all" and (tx.status or "").lower() != st_norm:
            continue
        store_name = stores_by_id.get(tx.store_id) if tx.store_id is not None else None
        order_code = (
            order_codes_by_id.get(int(tx.payment_order_id))
            if tx.payment_order_id is not None
            else None
        )
        receipt_num = _resolve_tx_receipt_number(tx)
        if q_norm:
            hay = " ".join(
                [
                    tx.external_tx_id,
                    tx.transfer_content,
                    tx.provider,
                    tx.plan_code or "",
                    store_name or "",
                    order_code or "",
                    receipt_num or "",
                ]
            ).lower()
            if q_norm not in hay:
                continue
        rows.append(
            AdminTransactionRowOut(
                id=tx.id,
                store_id=tx.store_id,
                store_name=store_name,
                provider=tx.provider,
                external_tx_id=tx.external_tx_id,
                amount_vnd=tx.amount_vnd,
                transfer_content=tx.transfer_content,
                plan_code=tx.plan_code,
                status=tx.status,
                payment_order_id=tx.payment_order_id,
                receipt_number=receipt_num,
                order_code=order_code,
                period_start=tx.period_start,
                period_end=tx.period_end,
                created_at=tx.created_at,
            )
        )
        if len(rows) >= limit:
            break

    return AdminTransactionsResponse(
        total=len(rows),
        total_revenue_vnd=total_revenue_vnd,
        revenue_this_month_vnd=revenue_this_month_vnd,
        transactions=rows,
    )


@router.post("/transactions/{tx_id}/reconcile", response_model=SubscriptionOut)
def reconcile_admin_transaction(
    tx_id: int,
    payload: AdminReconcileTransactionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> SubscriptionOut:
    """Reconcile an unmatched/underpaid/needs_review bank transfer to a store plan and activate once."""
    settings = get_app_settings(request)
    tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.id == tx_id))
    if tx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy giao dịch thanh toán.",
        )
    if (tx.status or "").strip().lower() not in RECONCILABLE_TX_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Giao dịch này đã được đối soát hoặc hoàn tiền trước đó.",
        )

    store = db.scalar(select(Store).where(Store.id == payload.store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng cần đối soát.",
        )
    if is_store_owner_deleted(db, store):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Chủ cửa hàng đã xóa hoặc bị khóa tài khoản — không thể kích hoạt gói dịch vụ.",
        )

    plan = get_plan_by_code(db, settings, payload.plan_code)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mã gói dịch vụ không hợp lệ hoặc không còn hoạt động.",
        )

    matched_order: PaymentOrder | None = None
    if payload.order_code:
        req_order_code = payload.order_code.strip().upper()
        matched_order = db.scalar(
            select(PaymentOrder).where(
                PaymentOrder.order_code == req_order_code,
                PaymentOrder.store_id == store.id,
            )
        )
        if matched_order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy đơn thanh toán gắn với cửa hàng được chọn.",
            )
        if matched_order.status == "paid":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Đơn thanh toán này đã được kích hoạt trước đó.",
            )
        if matched_order.status not in CLAIMABLE_ORDER_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Đơn thanh toán này không ở trạng thái có thể đối soát.",
            )

    clean_extra_ids: list[int] = []
    seen_ids: set[int] = {int(tx.id)}
    for raw_eid in payload.extra_tx_ids or []:
        eid = int(raw_eid)
        if eid in seen_ids:
            continue
        seen_ids.add(eid)
        extra_tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.id == eid))
        if extra_tx is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Không tìm thấy giao dịch bổ sung #{eid}.",
            )
        if extra_tx.store_id is not None and int(extra_tx.store_id) != int(store.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Giao dịch bổ sung #{eid} thuộc về một cửa hàng khác.",
            )
        if (extra_tx.status or "").strip().lower() not in RECONCILABLE_TX_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Giao dịch bổ sung #{eid} đã được đối soát hoặc hoàn tiền trước đó.",
            )
        clean_extra_ids.append(eid)

    now = utcnow()
    if matched_order is not None:
        order_claim = db.execute(
            update(PaymentOrder)
            .where(
                PaymentOrder.id == matched_order.id,
                PaymentOrder.status.in_(CLAIMABLE_ORDER_STATUSES),
            )
            .values(status="paid", paid_at=now, updated_at=now)
        )
        if int(order_claim.rowcount or 0) == 0:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Đơn thanh toán này đã được kích hoạt trước đó.",
            )
        db.refresh(matched_order)

    tx_claim = db.execute(
        update(PaymentTransaction)
        .where(
            PaymentTransaction.id == tx.id,
            PaymentTransaction.status.in_(RECONCILABLE_TX_STATUSES),
        )
        .values(status="applied")
    )
    if int(tx_claim.rowcount or 0) == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Giao dịch này đã được đối soát đồng thời trước đó.",
        )
    db.refresh(tx)

    for eid in clean_extra_ids:
        extra_claim = db.execute(
            update(PaymentTransaction)
            .where(
                PaymentTransaction.id == eid,
                PaymentTransaction.status.in_(RECONCILABLE_TX_STATUSES),
            )
            .values(store_id=store.id)
        )
        if int(extra_claim.rowcount or 0) == 0:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Giao dịch bổ sung #{eid} đã được đối soát đồng thời trước đó.",
            )

    period_days = (
        int(matched_order.period_days)
        if matched_order is not None and int(matched_order.period_days or 0) > 0
        else int(plan.period_days)
    )
    try:
        sub, primary_tx, receipt_number = apply_verified_payment(
            db,
            settings,
            store=store,
            plan_code=plan.plan_code,
            amount_vnd=int(tx.amount_vnd),
            period_days=period_days,
            provider=tx.provider,
            external_tx_id=tx.external_tx_id,
            transfer_content=tx.transfer_content,
            raw_payload={
                "reconciled_by": actor[1],
                "reconciled_at": now.isoformat(),
                "reconcile_note": payload.note,
                "order_code": matched_order.order_code if matched_order is not None else None,
                "extra_tx_ids": clean_extra_ids,
            },
            order=matched_order,
            existing_tx=tx,
            extra_tx_ids=clean_extra_ids or None,
            extend_existing=True,
            admin_note=payload.note,
            set_admin_note=payload.note is not None,
            now_utc=now,
        )
    except StoreOwnerDeletedError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    _record_admin_audit(
        db,
        actor,
        action="payment_tx.reconcile",
        target_type="payment_transaction",
        target_id=tx.id,
        target_label=f"{tx.external_tx_id} · #{store.id} {store.name}",
        details={
            "tx_id": tx.id,
            "external_tx_id": tx.external_tx_id,
            "extra_tx_ids": clean_extra_ids,
            "store_id": store.id,
            "plan_code": plan.plan_code,
            "order_code": matched_order.order_code if matched_order is not None else None,
            "amount_vnd": int(tx.amount_vnd),
            "receipt_number": receipt_number,
            "note": payload.note,
        },
    )
    db.commit()
    db.refresh(sub)
    if primary_tx is not None:
        db.refresh(primary_tx)
    sub_out = SubscriptionOut.from_model(sub)

    queue_payment_success_email(
        db,
        settings,
        store=store,
        sub=sub,
        tx=primary_tx,
        order_code=matched_order.order_code if matched_order is not None else None,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )
    return sub_out


@router.get("/payment-orders", response_model=AdminPaymentOrdersResponse)
def list_admin_payment_orders(
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> AdminPaymentOrdersResponse:
    """List customer VietQR payment orders (auto-expiring elapsed pending rows) for Admin billing review."""
    now = utcnow()
    expired_res = db.execute(
        update(PaymentOrder)
        .where(
            PaymentOrder.status == "pending",
            PaymentOrder.expires_at < now,
        )
        .values(status="expired", updated_at=now)
    )
    if int(expired_res.rowcount or 0) > 0:
        db.commit()

    stmt = (
        select(PaymentOrder, Store.name, User.identifier)
        .outerjoin(Store, PaymentOrder.store_id == Store.id)
        .outerjoin(User, Store.owner_id == User.id)
        .order_by(PaymentOrder.created_at.desc(), PaymentOrder.id.desc())
    )
    st_norm = (status_filter or "").strip().lower()
    if st_norm and st_norm != "all":
        stmt = stmt.where(PaymentOrder.status == st_norm)

    raw_rows = db.execute(stmt.limit(500)).all()
    q_norm = (search or "").strip().lower()

    orders_out: list[AdminPaymentOrderRowOut] = []
    for order, store_name, owner_identifier in raw_rows:
        s_name = store_name or f"Cửa hàng #{order.store_id}"
        o_ident = owner_identifier or "—"
        if q_norm:
            hay = " ".join(
                [
                    order.order_code,
                    order.plan_code,
                    order.status,
                    order.transfer_content or "",
                    order.customer_note or "",
                    s_name,
                    o_ident,
                    str(order.store_id),
                ]
            ).lower()
            if q_norm not in hay:
                continue
        orders_out.append(
            AdminPaymentOrderRowOut(
                id=order.id,
                order_code=order.order_code,
                store_id=order.store_id,
                store_name=s_name,
                owner_identifier=o_ident,
                plan_code=order.plan_code,
                order_type=order.order_type,
                amount_vnd=int(order.amount_vnd),
                period_days=int(order.period_days),
                status=order.status,
                customer_note=order.customer_note,
                reject_reason=order.reject_reason,
                payment_tx_id=order.payment_tx_id,
                expires_at=order.expires_at,
                paid_at=order.paid_at,
                created_at=order.created_at,
            )
        )
        if len(orders_out) >= limit:
            break

    return AdminPaymentOrdersResponse(total=len(orders_out), orders=orders_out)


@router.post("/payment-orders/{order_code}/approve", response_model=SubscriptionOut)
def approve_admin_payment_order(
    order_code: str,
    request: Request,
    background_tasks: BackgroundTasks,
    payload: AdminApproveOrderRequest = Body(default_factory=AdminApproveOrderRequest),
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> SubscriptionOut:
    """Atomically approve a customer VietQR payment order, extend subscription once, and send confirmation."""
    settings = get_app_settings(request)
    clean_code = (order_code or "").strip().upper()
    order = db.scalar(select(PaymentOrder).where(PaymentOrder.order_code == clean_code))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy đơn thanh toán.",
        )

    store = db.scalar(select(Store).where(Store.id == order.store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng của đơn thanh toán này.",
        )
    if is_store_owner_deleted(db, store):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Chủ cửa hàng đã xóa hoặc bị khóa tài khoản — không thể kích hoạt gói dịch vụ.",
        )

    if order.status == "paid":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán này đã được kích hoạt trước đó.",
        )
    if order.status not in CLAIMABLE_ORDER_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán này đã bị hủy hoặc từ chối, không thể phê duyệt.",
        )

    now = utcnow()
    claim_res = db.execute(
        update(PaymentOrder)
        .where(
            PaymentOrder.id == order.id,
            PaymentOrder.status.in_(CLAIMABLE_ORDER_STATUSES),
        )
        .values(status="paid", paid_at=now, updated_at=now)
    )
    if int(claim_res.rowcount or 0) == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán này đã được kích hoạt trước đó.",
        )
    db.refresh(order)

    external_tx_id = f"ORD-{order.order_code}"
    try:
        sub, primary_tx, receipt_number = apply_verified_payment(
            db,
            settings,
            store=store,
            plan_code=order.plan_code,
            amount_vnd=int(order.amount_vnd),
            period_days=int(order.period_days),
            provider="manual_admin",
            external_tx_id=external_tx_id,
            transfer_content=order.transfer_content or f"RP {order.order_code}",
            raw_payload={
                "approved_by": actor[1],
                "order_code": order.order_code,
                "admin_note": payload.admin_note,
                "customer_note": order.customer_note,
            },
            order=order,
            extend_existing=True,
            admin_note=payload.admin_note,
            set_admin_note=payload.admin_note is not None,
            record_payment=True,
            now_utc=now,
        )
    except StoreOwnerDeletedError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán này đã được kích hoạt trước đó.",
        ) from exc

    _record_admin_audit(
        db,
        actor,
        action="payment_order.approve",
        target_type="payment_order",
        target_id=order.id,
        target_label=f"{order.order_code} · #{store.id} {store.name}",
        details={
            "order_code": order.order_code,
            "store_id": store.id,
            "plan_code": order.plan_code,
            "amount_vnd": int(order.amount_vnd),
            "period_days": int(order.period_days),
            "tx_id": primary_tx.external_tx_id if primary_tx is not None else external_tx_id,
            "receipt_number": receipt_number,
            "admin_note": payload.admin_note,
        },
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán này đã được kích hoạt trước đó.",
        ) from exc

    db.refresh(sub)
    if primary_tx is not None:
        db.refresh(primary_tx)
    sub_out = SubscriptionOut.from_model(sub)

    queue_payment_success_email(
        db,
        settings,
        store=store,
        sub=sub,
        tx=primary_tx,
        order_code=order.order_code,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )
    return sub_out


@router.post("/payment-orders/{order_code}/reject", response_model=PaymentOrderOut)
def reject_admin_payment_order(
    order_code: str,
    payload: AdminRejectOrderRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> PaymentOrderOut:
    """Reject a pending, awaiting_review, or underpaid payment order and notify the store owner."""
    settings = get_app_settings(request)
    clean_code = (order_code or "").strip().upper()
    order = db.scalar(select(PaymentOrder).where(PaymentOrder.order_code == clean_code))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy đơn thanh toán.",
        )

    if order.status not in {"pending", "awaiting_review", "underpaid"}:
        if order.status == "paid":
            detail = "Đơn thanh toán này đã được thanh toán, không thể từ chối."
        else:
            detail = "Đơn thanh toán này không ở trạng thái có thể từ chối."
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)

    now = utcnow()
    order.status = "rejected"
    order.reject_reason = payload.reason
    order.updated_at = now
    db.add(order)

    store = db.scalar(select(Store).where(Store.id == order.store_id))
    sub = db.scalar(select(Subscription).where(Subscription.store_id == order.store_id))
    if sub is not None:
        sub.upgrade_request_note = None
        sub.upgrade_rejected_reason = payload.reason
        sub.upgrade_rejected_at = now
        sub.updated_at = now
        db.add(sub)

    _record_admin_audit(
        db,
        actor,
        action="payment_order.reject",
        target_type="payment_order",
        target_id=order.id,
        target_label=f"{order.order_code} · #{order.store_id}"
        + (f" {store.name}" if store is not None else ""),
        details={
            "order_code": order.order_code,
            "store_id": order.store_id,
            "plan_code": order.plan_code,
            "reason": payload.reason,
        },
    )
    db.commit()
    db.refresh(order)
    order_out = _serialize_payment_order_out(db, order, now=now)

    if store is not None:
        queue_payment_failed_email(
            db,
            settings,
            store=store,
            reason=payload.reason,
            order_code=order.order_code,
            background_tasks=background_tasks,
            session_factory=_get_session_factory(request),
        )
    return order_out


@router.get("/refund-requests", response_model=AdminRefundRequestsResponse)
def list_admin_refund_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> AdminRefundRequestsResponse:
    """List customer refund requests enriched with store, owner, and receipt metadata."""
    stmt = (
        select(RefundRequest, PaymentTransaction, Store.name, User.identifier)
        .outerjoin(PaymentTransaction, RefundRequest.payment_tx_id == PaymentTransaction.id)
        .outerjoin(Store, RefundRequest.store_id == Store.id)
        .outerjoin(User, Store.owner_id == User.id)
        .order_by(RefundRequest.created_at.desc(), RefundRequest.id.desc())
    )
    st_norm = (status_filter or "").strip().lower()
    if st_norm and st_norm != "all":
        stmt = stmt.where(RefundRequest.status == st_norm)

    raw_rows = db.execute(stmt.limit(limit)).all()
    requests_out = [
        _serialize_admin_refund_row(
            req,
            tx=tx,
            store_name=store_name,
            owner_identifier=owner_identifier,
        )
        for req, tx, store_name, owner_identifier in raw_rows
    ]
    return AdminRefundRequestsResponse(total=len(requests_out), requests=requests_out)


@router.post("/refund-requests/{request_id}/decide", response_model=AdminRefundRequestRowOut)
def decide_admin_refund_request(
    request_id: int,
    payload: AdminDecideRefundRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminRefundRequestRowOut:
    """Approve, reject, or settle a customer refund request with net-revenue & subscription sync."""
    settings = get_app_settings(request)
    req = db.scalar(select(RefundRequest).where(RefundRequest.id == request_id))
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu hoàn tiền.",
        )

    current_status = (req.status or "").strip().lower()
    allowed_next = _REFUND_ALLOWED_TRANSITIONS.get(current_status, set())
    if payload.decision not in allowed_next:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Không thể chuyển yêu cầu hoàn tiền từ trạng thái '{current_status}' "
                f"sang '{payload.decision}'."
            ),
        )

    now = utcnow()
    resolved_by = actor[1] or "X-Admin-Key"
    upd_res = db.execute(
        update(RefundRequest)
        .where(
            RefundRequest.id == req.id,
            RefundRequest.status == current_status,
        )
        .values(
            status=payload.decision,
            admin_note=payload.admin_note,
            resolved_by=resolved_by,
            resolved_at=now,
            updated_at=now,
        )
    )
    if int(upd_res.rowcount or 0) == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Yêu cầu hoàn tiền đã được xử lý đồng thời trước đó.",
        )
    db.refresh(req)

    tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.id == req.payment_tx_id))
    store = db.scalar(select(Store).where(Store.id == req.store_id))
    owner = (
        db.scalar(select(User).where(User.id == store.owner_id))
        if store is not None
        else None
    )

    subscription_revoked = False
    if payload.decision == "refunded":
        if tx is not None:
            tx.status = "refunded"
            db.add(tx)
        if payload.revoke_subscription:
            sub = db.scalar(select(Subscription).where(Subscription.store_id == req.store_id))
            if sub is not None:
                sub.status = "expired"
                sub.current_period_end = now
                sub.is_lifetime = False
                sub.updated_at = now
                db.add(sub)
                subscription_revoked = True

    receipt_number = _resolve_tx_receipt_number(tx)
    _record_admin_audit(
        db,
        actor,
        action=f"refund.{payload.decision}",
        target_type="refund_request",
        target_id=req.id,
        target_label=f"Hoàn tiền #{req.id} · #{req.store_id}"
        + (f" {store.name}" if store is not None else ""),
        details={
            "refund_request_id": req.id,
            "payment_tx_id": req.payment_tx_id,
            "store_id": req.store_id,
            "amount_vnd": int(req.amount_vnd),
            "previous_status": current_status,
            "decision": payload.decision,
            "admin_note": payload.admin_note,
            "revoke_subscription": bool(payload.revoke_subscription),
            "subscription_revoked": subscription_revoked,
            "receipt_number": receipt_number,
        },
    )
    db.commit()
    db.refresh(req)
    if tx is not None:
        db.refresh(tx)

    row_out = _serialize_admin_refund_row(
        req,
        tx=tx,
        store_name=store.name if store is not None else None,
        owner_identifier=owner.identifier if owner is not None else None,
    )

    if store is not None:
        queue_refund_status_email(
            db,
            settings,
            store=store,
            status=payload.decision,
            amount_vnd=int(req.amount_vnd),
            receipt_number=receipt_number,
            admin_note=payload.admin_note,
            dedupe_key=f"refund_status:{req.id}:{payload.decision}",
            background_tasks=background_tasks,
            session_factory=_get_session_factory(request),
        )
    return row_out


@router.get("/audit-logs", response_model=AdminAuditLogsResponse)
def list_admin_audit_logs(
    action: str = Query(default="all"),
    q: str = Query(default=""),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> AdminAuditLogsResponse:
    """Return recent administrator action audit logs newest-first."""
    stmt = select(AdminAuditLog).order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc())
    action_clean = (action or "all").strip().lower()
    if action_clean and action_clean != "all":
        stmt = stmt.where(AdminAuditLog.action == action_clean)
    q_norm = (q or "").strip().lower()
    if q_norm:
        candidates = db.scalars(stmt.limit(1000)).all()
        rows: list[AdminAuditLog] = []
        for row in candidates:
            details_str = json.dumps(row.details_json or {}, ensure_ascii=False, default=str)
            haystack = " ".join(
                [
                    row.action or "",
                    row.actor_identifier or "",
                    row.target_label or "",
                    details_str,
                ]
            ).lower()
            if q_norm in haystack:
                rows.append(row)
                if len(rows) >= limit:
                    break
    else:
        rows = list(db.scalars(stmt.limit(limit)).all())
    return AdminAuditLogsResponse(
        total=len(rows),
        logs=[AdminAuditLogOut.model_validate(r) for r in rows],
    )


@router.get("/cloudflare/health")
def get_cloudflare_edge_health(request: Request) -> dict[str, object]:
    """Return live health & telemetry from the deployed Cloudflare Edge Worker (R2, AI Gateway, KV)."""
    settings = get_app_settings(request)
    if not settings.is_cloudflare_edge_configured:
        return {
            "configured": False,
            "ok": False,
            "message": "Chưa cấu hình CLOUDFLARE_EDGE_URL / CLOUDFLARE_EDGE_SECRET trong .env.",
        }
    probe = fetch_cloudflare_edge_health(settings)
    if not probe or not probe.get("ok"):
        return {
            "configured": True,
            "ok": False,
            "edge_url": settings.cloudflare_edge_url,
            "message": "Không kết nối được tới Cloudflare Edge Worker.",
        }
    return {
        "configured": True,
        "ok": True,
        "edge_url": settings.cloudflare_edge_url,
        "public_hostname": settings.cloudflare_public_hostname,
        "services": probe.get("services") or {},
    }


@router.post("/pos-sync/run-scheduled")
def trigger_scheduled_pos_syncs(
    request: Request,
    force_all_enabled: bool = False,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Run scheduled nightly POS sync for all due auto-sync stores (callable by Admin or Cron)."""
    settings = get_app_settings(request)
    result = run_due_scheduled_pos_syncs(
        db=db,
        settings=settings,
        force_all_enabled=force_all_enabled,
    )
    _record_admin_audit(
        db,
        actor,
        action="pos_sync.run_scheduled",
        target_type="system",
        target_id=None,
        target_label="Lịch đồng bộ POS toàn hệ thống",
        details={"force_all_enabled": force_all_enabled, "result": result},
    )
    db.commit()
    return result
