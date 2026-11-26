"""Operational SaaS admin endpoints: analytics, KiotViet fleet, AI usage, diagnostics, logs, and health."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import time
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from api.auth import (
    as_utc,
    get_admin_actor,
    get_app_settings,
    require_admin_key,
)
from api.config import Settings
from api.db import get_db
from api.models import (
    CopilotAuditLog,
    DatasetUpload,
    EmailLog,
    PaymentOrder,
    PaymentTransaction,
    PosConnection,
    PurchaseOrder,
    RefundRequest,
    SecurityAuditLog,
    Store,
    Subscription,
    SubscriptionPlan,
    SupportTicket,
    User,
    utcnow,
)
from api.schemas import (
    AdminActionQueueOut,
    AdminAiDailyPointOut,
    AdminAiDeniedReasonOut,
    AdminAiStoreUsageOut,
    AdminAiUsageResponse,
    AdminDashboardAnalyticsOut,
    AdminEmailLogOut,
    AdminEmailLogsResponse,
    AdminKiotVietConnectionRowOut,
    AdminKiotVietConnectionsResponse,
    AdminMonthlyMetricPointOut,
    AdminRecentCustomerOut,
    AdminRevokeSessionsResponse,
    AdminSecurityLogOut,
    AdminSecurityLogsResponse,
    AdminServiceStatusOut,
    AdminStoreDiagnosticsOut,
    AdminStoreDiagnosticsRequest,
    AdminStoreSyncRequest,
    AdminStoreSyncResponse,
    AdminSystemHealthOut,
    KiotVietSyncHealth,
    SubscriptionOut,
)
from api.services.account_security import record_security_event, revoke_all_user_sessions
from api.services.admin_audit import record_admin_audit
from api.services.billing_service import extract_order_code
from api.services.copilot_security import redact_output_secrets
from api.services.email_service import REDACTED_SECRET_EMAIL_BODY, _deliver_email_log_row
from api.services.pos_scheduler import (
    PosSyncExecutionError,
    execute_store_pos_sync,
    read_scheduler_heartbeat,
)
from api.services.pos_sync_progress import PosSyncAlreadyRunningError
from api.services.storage_service import fetch_cloudflare_edge_health

router = APIRouter(
    prefix="/admin",
    tags=["admin-ops"],
    dependencies=[Depends(require_admin_key)],
)

VN_TZ = timezone(timedelta(hours=7))
_UNRECONCILED_TX_STATUSES: tuple[str, ...] = ("unmatched", "ignored_underpaid", "needs_review")
_POS_HEALTH_ORDER: dict[str, int] = {
    "failed": 0,
    "stale": 1,
    "never_synced": 2,
    "healthy": 3,
    "disconnected": 4,
}
_DIAG_SUMMARY_ALLOWLIST: tuple[str, ...] = (
    "sync_mode",
    "branch_name",
    "total_catalog_skus",
    "synced_skus",
    "skipped_missing_cost_count",
    "skipped_unsold_count",
    "skipped_incomplete_invoice_lines",
    "cancelled_invoices_excluded",
    "complete_months_count",
    "ml_available",
    "data_truncated",
    "incoming_po_sync_status",
    "sync_warnings",
    "analyzed_revenue_share_pct",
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
    """Convert an active non-VIP subscription plan into its monthly recurring VND equivalent."""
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


def _classify_pos_health(conn: PosConnection | None, now: datetime) -> KiotVietSyncHealth:
    """Classify store POS connection sync health without decrypting stored credentials."""
    if conn is None or (
        not bool(conn.use_test_mode) and not (conn.encrypted_credentials or "").strip()
    ):
        return "disconnected"
    if (conn.last_sync_status or "").strip().lower() == "failed":
        return "failed"
    last_synced = as_utc(conn.last_synced_at)
    if last_synced is None and (conn.last_sync_status or "").strip().lower() != "running":
        return "never_synced"
    if last_synced is not None and last_synced < (now - timedelta(hours=36)):
        return "stale"
    return "healthy"


def _sanitize_sync_message(
    raw_msg: str | None,
    *,
    settings: Settings | None = None,
) -> str | None:
    text_val = str(raw_msg or "").strip()
    if not text_val:
        return None
    cleaned = redact_output_secrets(text_val, settings=settings)
    return cleaned[:500] if cleaned else None


def _sanitize_sync_diagnostics_summary(
    raw_diag: Any,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Extract strictly counts-only sync diagnostics (zero raw SKU diagnostic arrays)."""
    if not isinstance(raw_diag, dict) or not raw_diag:
        return {}
    summary: dict[str, Any] = {}
    for key in _DIAG_SUMMARY_ALLOWLIST:
        if key not in raw_diag:
            continue
        val = raw_diag[key]
        if key == "sync_warnings":
            if isinstance(val, list):
                summary[key] = [
                    redact_output_secrets(str(item), settings=settings)[:300]
                    for item in val[:10]
                    if str(item).strip()
                ]
            else:
                summary[key] = []
        else:
            summary[key] = val

    if "skipped_missing_cost_count" not in summary and isinstance(
        raw_diag.get("skipped_missing_cost_skus"), list
    ):
        summary["skipped_missing_cost_count"] = len(raw_diag["skipped_missing_cost_skus"])
    if "skipped_unsold_count" not in summary and isinstance(
        raw_diag.get("skipped_unsold_skus"), list
    ):
        summary["skipped_unsold_count"] = len(raw_diag["skipped_unsold_skus"])
    return summary


def _build_service_status(settings: Settings) -> AdminServiceStatusOut:
    """Summarize non-secret operational configuration across database, storage, email, and AI."""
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

    return AdminServiceStatusOut(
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


def _serialize_email_log_row(
    row: EmailLog,
    store_name: str | None,
) -> AdminEmailLogOut:
    """Serialize EmailLog metadata only (never exposes body_text or body_html)."""
    can_retry = bool(
        (row.status or "").strip().lower() != "sent"
        and row.body_text != REDACTED_SECRET_EMAIL_BODY
    )
    return AdminEmailLogOut(
        id=row.id,
        user_id=row.user_id,
        store_id=row.store_id,
        store_name=store_name,
        email_type=row.email_type,
        recipient=row.recipient,
        subject=row.subject,
        provider=row.provider,
        status=row.status,
        attempt_count=int(row.attempt_count or 0),
        max_attempts=int(row.max_attempts or 3),
        last_error=row.last_error,
        can_retry=can_retry,
        created_at=as_utc(row.created_at) or row.created_at,
        sent_at=as_utc(row.sent_at),
        next_retry_at=as_utc(row.next_retry_at),
    )


@router.get("/analytics/dashboard", response_model=AdminDashboardAnalyticsOut)
def get_admin_dashboard_analytics(
    request: Request,
    months: int = Query(default=6, ge=3, le=12),
    db: Session = Depends(get_db),
) -> AdminDashboardAnalyticsOut:
    """Return MRR/ARR, monthly UTC+7 revenue & growth series, action queue, and recent customers."""
    settings = get_app_settings(request)
    now_utc = utcnow()
    now_vn = now_utc.astimezone(VN_TZ)

    stores = db.scalars(
        select(Store)
        .join(User, Store.owner_id == User.id)
        .where(User.deleted_at.is_(None))
        .order_by(Store.created_at.desc(), Store.id.desc())
    ).all()
    subs_by_store = {s.store_id: s for s in db.scalars(select(Subscription)).all()}
    plans_by_code = {p.plan_code: p for p in db.scalars(select(SubscriptionPlan)).all()}
    pos_conns_by_store = {c.store_id: c for c in db.scalars(select(PosConnection)).all()}
    all_users = db.scalars(select(User).where(User.deleted_at.is_(None))).all()
    users_by_id = {u.id: u for u in all_users}

    # Build continuous monthly buckets in Vietnam timezone (UTC+7)
    month_buckets: list[AdminMonthlyMetricPointOut] = []
    bucket_by_key: dict[str, AdminMonthlyMetricPointOut] = {}
    first_year = now_vn.year
    first_month = now_vn.month
    for offset in range(months - 1, -1, -1):
        total_m = (now_vn.year * 12 + (now_vn.month - 1)) - offset
        y = total_m // 12
        m = (total_m % 12) + 1
        if offset == months - 1:
            first_year, first_month = y, m
        key = f"{y:04d}-{m:02d}"
        point = AdminMonthlyMetricPointOut(
            month=key,
            label=f"T{m:02d}/{y:04d}",
            collected_revenue_vnd=0,
            new_stores=0,
            paid_transactions=0,
        )
        month_buckets.append(point)
        bucket_by_key[key] = point

    window_start_utc = datetime(first_year, first_month, 1, tzinfo=VN_TZ).astimezone(timezone.utc)

    total_revenue_vnd = int(
        db.scalar(
            select(func.coalesce(func.sum(PaymentTransaction.amount_vnd), 0)).where(
                PaymentTransaction.status == "applied"
            )
        )
        or 0
    )

    applied_txs = db.execute(
        select(PaymentTransaction.amount_vnd, PaymentTransaction.created_at).where(
            PaymentTransaction.status == "applied",
            PaymentTransaction.created_at >= window_start_utc,
        )
    ).all()
    for amount_vnd, created_at in applied_txs:
        dt_utc = as_utc(created_at)
        if dt_utc is None:
            continue
        dt_vn = dt_utc.astimezone(VN_TZ)
        bucket = bucket_by_key.get(f"{dt_vn.year:04d}-{dt_vn.month:02d}")
        if bucket is not None:
            bucket.collected_revenue_vnd += int(amount_vnd or 0)
            bucket.paid_transactions += 1

    revenue_this_month_vnd = month_buckets[-1].collected_revenue_vnd if month_buckets else 0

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

    active_paid_n = 0
    vip_n = 0
    trialing_n = 0
    pending_activation_n = 0
    expired_n = 0
    mrr_vnd = 0
    legacy_upgrade_requests = 0
    kiotviet_error_stores = 0
    recent_customers: list[AdminRecentCustomerOut] = []

    for idx, st in enumerate(stores):
        created_utc = as_utc(st.created_at)
        if created_utc is not None:
            created_vn = created_utc.astimezone(VN_TZ)
            st_bucket = bucket_by_key.get(f"{created_vn.year:04d}-{created_vn.month:02d}")
            if st_bucket is not None:
                st_bucket.new_stores += 1

        sub = subs_by_store.get(st.id)
        sub_out = SubscriptionOut.from_model(sub) if sub is not None else None
        eff_status = sub_out.status if sub_out is not None else "expired"
        plan_code = sub_out.plan_code if sub_out is not None else "trial"
        is_lifetime = sub_out.is_lifetime if sub_out is not None else False
        days_rem = sub_out.days_remaining if sub_out is not None else 0

        if eff_status == "pending_activation":
            pending_activation_n += 1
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
            note_code = extract_order_code(sub.upgrade_request_note)
            if st.id not in awaiting_store_ids and (
                not note_code or note_code not in awaiting_order_codes
            ):
                legacy_upgrade_requests += 1

        conn = pos_conns_by_store.get(st.id)
        kv_health = _classify_pos_health(conn, now_utc)
        if conn is not None and conn.last_sync_status == "failed":
            kiotviet_error_stores += 1

        if idx < 10:
            owner = users_by_id.get(st.owner_id)
            recent_customers.append(
                AdminRecentCustomerOut(
                    store_id=st.id,
                    store_name=st.name,
                    owner_id=st.owner_id,
                    owner_name=owner.full_name if owner is not None else "—",
                    owner_identifier=owner.identifier if owner is not None else "—",
                    plan_code=plan_code,
                    subscription_status=eff_status,
                    is_lifetime=is_lifetime,
                    days_remaining=days_rem,
                    kiotviet_connected=(kv_health != "disconnected"),
                    kiotviet_last_sync_status=conn.last_sync_status if conn is not None else None,
                    created_at=created_utc or st.created_at,
                )
            )

    unreconciled_transactions = int(
        db.scalar(
            select(func.count(PaymentTransaction.id)).where(
                PaymentTransaction.status.in_(_UNRECONCILED_TX_STATUSES)
            )
        )
        or 0
    )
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
    failed_emails_24h = int(
        db.scalar(
            select(func.count(EmailLog.id)).where(
                EmailLog.status == "failed",
                EmailLog.created_at >= (now_utc - timedelta(hours=24)),
            )
        )
        or 0
    )

    return AdminDashboardAnalyticsOut(
        months=months,
        mrr_vnd=mrr_vnd,
        arr_vnd=mrr_vnd * 12,
        total_revenue_vnd=total_revenue_vnd,
        revenue_this_month_vnd=revenue_this_month_vnd,
        total_stores=len(stores),
        total_users=len(all_users),
        active_paid_stores=active_paid_n,
        vip_stores=vip_n,
        trialing_stores=trialing_n,
        pending_activation_stores=pending_activation_n,
        expired_stores=expired_n,
        monthly_series=month_buckets,
        action_queue=AdminActionQueueOut(
            pending_payment_orders=len(awaiting_order_rows) + legacy_upgrade_requests,
            unreconciled_transactions=unreconciled_transactions,
            open_refund_requests=open_refund_requests,
            kiotviet_error_stores=kiotviet_error_stores,
            open_support_tickets=open_support_tickets,
            failed_emails_24h=failed_emails_24h,
        ),
        recent_customers=recent_customers,
    )


@router.get("/kiotviet/connections", response_model=AdminKiotVietConnectionsResponse)
def list_admin_kiotviet_connections(
    request: Request,
    status_filter: str = Query(default="all", alias="status"),
    q: str = Query(default=""),
    db: Session = Depends(get_db),
) -> AdminKiotVietConnectionsResponse:
    """List all stores and their sanitized KiotViet connection/sync health (zero credential decryption)."""
    settings = get_app_settings(request)
    now = utcnow()

    stores = db.scalars(
        select(Store)
        .join(User, Store.owner_id == User.id)
        .where(User.deleted_at.is_(None))
        .order_by(Store.created_at.desc(), Store.id.desc())
    ).all()
    users_by_id = {
        u.id: u for u in db.scalars(select(User).where(User.deleted_at.is_(None))).all()
    }
    subs_by_store = {s.store_id: s for s in db.scalars(select(Subscription)).all()}
    conns_by_store = {c.store_id: c for c in db.scalars(select(PosConnection)).all()}

    counts_by_health: dict[str, int] = {
        "healthy": 0,
        "failed": 0,
        "stale": 0,
        "never_synced": 0,
        "disconnected": 0,
    }

    st_norm = (status_filter or "all").strip().lower()
    q_norm = (q or "").strip().lower()
    rows: list[AdminKiotVietConnectionRowOut] = []

    for st in stores:
        owner = users_by_id.get(st.owner_id)
        sub = subs_by_store.get(st.id)
        sub_out = SubscriptionOut.from_model(sub) if sub is not None else None
        conn = conns_by_store.get(st.id)
        health = _classify_pos_health(conn, now)
        counts_by_health[health] = counts_by_health.get(health, 0) + 1

        if st_norm != "all" and health != st_norm:
            continue

        owner_ident = owner.identifier if owner is not None else "—"
        retailer_name = (conn.retailer_name or "").strip() if conn is not None else ""
        branch_name = (conn.branch_name or "").strip() if conn is not None else ""
        if q_norm:
            haystack = " ".join(
                [
                    str(st.id),
                    st.name,
                    owner_ident,
                    retailer_name,
                    branch_name,
                ]
            ).lower()
            if q_norm not in haystack:
                continue

        branches_cnt = (
            len(conn.branches_cache_json)
            if conn is not None and isinstance(conn.branches_cache_json, list)
            else 0
        )
        suppliers_cnt = (
            len(conn.suppliers_cache_json)
            if conn is not None and isinstance(conn.suppliers_cache_json, list)
            else 0
        )

        rows.append(
            AdminKiotVietConnectionRowOut(
                store_id=st.id,
                store_name=st.name,
                owner_identifier=owner_ident,
                plan_code=sub_out.plan_code if sub_out is not None else "trial",
                subscription_status=sub_out.status if sub_out is not None else "expired",
                provider=conn.provider if conn is not None else "kiotviet",
                connected=(health != "disconnected"),
                sync_health=health,
                retailer_name=retailer_name,
                branch_id=conn.branch_id if conn is not None else None,
                branch_name=branch_name,
                use_test_mode=bool(conn.use_test_mode) if conn is not None else False,
                auto_sync_enabled=bool(conn.auto_sync_enabled) if conn is not None else False,
                sync_hour_vn=int(conn.sync_hour_vn) if conn is not None else 22,
                last_synced_at=as_utc(conn.last_synced_at) if conn is not None else None,
                last_sync_status=conn.last_sync_status if conn is not None else None,
                last_sync_message=(
                    _sanitize_sync_message(conn.last_sync_message, settings=settings)
                    if conn is not None
                    else None
                ),
                branches_count=branches_cnt,
                suppliers_count=suppliers_cnt,
                sync_diagnostics_summary=(
                    _sanitize_sync_diagnostics_summary(
                        conn.last_sync_diagnostics_json, settings=settings
                    )
                    if conn is not None
                    else {}
                ),
                updated_at=as_utc(conn.updated_at) if conn is not None else None,
            )
        )

    rows.sort(key=lambda r: (_POS_HEALTH_ORDER.get(r.sync_health, 9), -r.store_id))
    return AdminKiotVietConnectionsResponse(
        total=len(rows),
        counts_by_health=counts_by_health,
        connections=rows,
    )


@router.post("/kiotviet/{store_id}/sync", response_model=AdminStoreSyncResponse)
def trigger_store_kiotviet_sync(
    store_id: int,
    request: Request,
    payload: AdminStoreSyncRequest = Body(default_factory=AdminStoreSyncRequest),
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminStoreSyncResponse:
    """Trigger an immediate single-store KiotViet sync from the Admin Portal."""
    settings = get_app_settings(request)
    store = db.scalar(select(Store).where(Store.id == store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng.",
        )

    owner = db.scalar(select(User).where(User.id == store.owner_id))
    if owner is None or getattr(owner, "deleted_at", None) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Chủ cửa hàng đã xóa tài khoản — không thể đồng bộ dữ liệu.",
        )

    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    if conn is None or (
        not bool(conn.use_test_mode) and not (conn.encrypted_credentials or "").strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cửa hàng chưa cấu hình kết nối KiotViet hợp lệ.",
        )

    try:
        res = execute_store_pos_sync(
            db=db,
            settings=settings,
            store=store,
            conn=conn,
            force_full_backfill=bool(payload.force_full_backfill),
            trigger_source="admin_manual",
        )
    except PosSyncAlreadyRunningError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cửa hàng này đang có tiến trình đồng bộ khác đang chạy.",
        ) from exc
    except PosSyncExecutionError as exc:
        safe_err = redact_output_secrets(str(exc), settings=settings)[:300]
        record_admin_audit(
            db,
            actor,
            action="kiotviet.manual_sync",
            target_type="store",
            target_id=store.id,
            target_label=f"#{store.id} · {store.name}",
            details={
                "ok": False,
                "force_full_backfill": bool(payload.force_full_backfill),
                "provider": conn.provider,
                "error": safe_err or "Upstream POS sync error",
            },
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Không thể đồng bộ dữ liệu từ KiotViet cho cửa hàng này. Vui lòng kiểm tra lại kết nối.",
        ) from exc

    record_admin_audit(
        db,
        actor,
        action="kiotviet.manual_sync",
        target_type="store",
        target_id=store.id,
        target_label=f"#{store.id} · {store.name}",
        details={
            "ok": bool(res.ok),
            "force_full_backfill": bool(payload.force_full_backfill),
            "provider": res.provider,
            "mode": res.mode,
            "upload_id": res.upload_id,
            "ready_skus_count": int(res.ready_skus_count),
        },
    )
    db.commit()

    return AdminStoreSyncResponse(
        ok=bool(res.ok),
        store_id=store.id,
        store_name=store.name,
        provider=res.provider,
        mode=res.mode,
        upload_id=res.upload_id,
        ready_skus_count=int(res.ready_skus_count),
        synced_at=res.synced_at,
        message=res.message,
    )


@router.get("/ai-usage", response_model=AdminAiUsageResponse)
def get_admin_ai_usage(
    request: Request,
    days: int = Query(default=30, ge=1, le=90),
    db: Session = Depends(get_db),
) -> AdminAiUsageResponse:
    """Return platform-wide AI Copilot token, cost, latency, and store ranking telemetry (zero raw questions)."""
    settings = get_app_settings(request)
    now_utc = utcnow()
    now_vn = now_utc.astimezone(VN_TZ)
    today_vn = now_vn.date()
    start_date_vn = today_vn - timedelta(days=days - 1)
    start_utc = datetime(
        start_date_vn.year, start_date_vn.month, start_date_vn.day, tzinfo=VN_TZ
    ).astimezone(timezone.utc)
    month_start = _month_start_utc(now_utc)

    input_rate = float(getattr(settings, "ai_input_cost_per_1m_usd", 0.59))
    output_rate = float(getattr(settings, "ai_output_cost_per_1m_usd", 0.79))
    usd_to_vnd = int(getattr(settings, "usd_to_vnd_rate", 25_500))

    daily_series: list[AdminAiDailyPointOut] = []
    daily_map: dict[str, AdminAiDailyPointOut] = {}
    daily_raw_cost: dict[str, float] = {}
    for offset in range(days):
        d_vn = start_date_vn + timedelta(days=offset)
        d_key = d_vn.isoformat()
        point = AdminAiDailyPointOut(
            date=d_key,
            label=d_vn.strftime("%d/%m"),
        )
        daily_series.append(point)
        daily_map[d_key] = point
        daily_raw_cost[d_key] = 0.0

    # Query strictly non-question columns so raw prompts are never read or returned.
    log_rows = db.execute(
        select(
            CopilotAuditLog.store_id,
            CopilotAuditLog.decision,
            CopilotAuditLog.denied_reason,
            CopilotAuditLog.used_cloud_llm,
            CopilotAuditLog.estimated_tokens,
            CopilotAuditLog.prompt_tokens,
            CopilotAuditLog.completion_tokens,
            CopilotAuditLog.token_source,
            CopilotAuditLog.latency_ms,
            CopilotAuditLog.created_at,
        ).where(CopilotAuditLog.created_at >= start_utc)
    ).all()

    month_allowed_by_store = {
        int(sid): int(cnt)
        for sid, cnt in db.execute(
            select(CopilotAuditLog.store_id, func.count(CopilotAuditLog.id))
            .where(
                CopilotAuditLog.created_at >= month_start,
                CopilotAuditLog.decision == "allowed",
            )
            .group_by(CopilotAuditLog.store_id)
        ).all()
    }

    total_calls = 0
    allowed_calls = 0
    blocked_calls = 0
    cloud_calls = 0
    internal_calls = 0
    actual_prompt_tokens = 0
    actual_completion_tokens = 0
    estimated_fallback_tokens = 0
    total_cost_usd = 0.0
    total_latency_ms = 0
    denied_counter: Counter[str] = Counter()
    store_agg: dict[int, dict[str, Any]] = {}

    for (
        store_id,
        decision,
        denied_reason,
        used_cloud_llm,
        estimated_tokens,
        prompt_tokens,
        completion_tokens,
        token_source,
        latency_ms,
        created_at,
    ) in log_rows:
        total_calls += 1
        is_allowed = decision == "allowed"
        is_cloud = bool(used_cloud_llm)
        if is_allowed:
            allowed_calls += 1
            if is_cloud:
                cloud_calls += 1
            else:
                internal_calls += 1
        else:
            blocked_calls += 1
            reason_key = (denied_reason or decision or "blocked").strip() or "blocked"
            denied_counter[reason_key] += 1

        total_latency_ms += max(0, int(latency_ms or 0))

        p_tok = max(0, int(prompt_tokens or 0))
        c_tok = max(0, int(completion_tokens or 0))
        est_tok = max(0, int(estimated_tokens or 0))
        tok_src = (token_source or "none").strip().lower()

        row_actual = 0
        row_est = 0
        row_cost = 0.0
        if (p_tok + c_tok) > 0:
            row_actual = p_tok + c_tok
            actual_prompt_tokens += p_tok
            actual_completion_tokens += c_tok
            row_cost = (p_tok / 1_000_000.0) * input_rate + (c_tok / 1_000_000.0) * output_rate
        elif est_tok > 0 and (tok_src == "estimated" or (tok_src == "none" and is_cloud)):
            row_est = est_tok
            estimated_fallback_tokens += est_tok
            est_in = est_tok * 0.70
            est_out = est_tok * 0.30
            row_cost = (est_in / 1_000_000.0) * input_rate + (est_out / 1_000_000.0) * output_rate

        total_cost_usd += row_cost

        created_utc = as_utc(created_at)
        if created_utc is not None:
            d_key = created_utc.astimezone(VN_TZ).date().isoformat()
            day_point = daily_map.get(d_key)
            if day_point is not None:
                day_point.total_calls += 1
                if is_allowed:
                    day_point.allowed_calls += 1
                    if is_cloud:
                        day_point.cloud_calls += 1
                    else:
                        day_point.internal_calls += 1
                else:
                    day_point.blocked_calls += 1
                day_point.actual_tokens += row_actual
                day_point.estimated_fallback_tokens += row_est
                daily_raw_cost[d_key] += row_cost

        sid = int(store_id)
        entry = store_agg.setdefault(
            sid,
            {
                "total_calls": 0,
                "cloud_calls": 0,
                "blocked_calls": 0,
                "actual_tokens": 0,
                "estimated_fallback_tokens": 0,
                "cost_usd": 0.0,
            },
        )
        entry["total_calls"] += 1
        if is_allowed and is_cloud:
            entry["cloud_calls"] += 1
        if not is_allowed:
            entry["blocked_calls"] += 1
        entry["actual_tokens"] += row_actual
        entry["estimated_fallback_tokens"] += row_est
        entry["cost_usd"] += row_cost

    for d_key, day_point in daily_map.items():
        d_cost = daily_raw_cost[d_key]
        day_point.estimated_cost_usd = round(d_cost, 4)
        day_point.estimated_cost_vnd = round(d_cost * usd_to_vnd)

    actual_tokens = actual_prompt_tokens + actual_completion_tokens
    total_tokens = actual_tokens + estimated_fallback_tokens
    avg_latency_ms = round(total_latency_ms / total_calls) if total_calls > 0 else 0

    # Hydrate top 10 stores with plan and quota usage metadata
    top_stores: list[AdminAiStoreUsageOut] = []
    if store_agg:
        store_ids = list(store_agg.keys())
        store_rows = db.scalars(
            select(Store).where(Store.id.in_(store_ids))
        ).all()
        stores_by_id = {s.id: s for s in store_rows}
        owner_ids = [s.owner_id for s in store_rows]
        owners_by_id = (
            {u.id: u for u in db.scalars(select(User).where(User.id.in_(owner_ids))).all()}
            if owner_ids
            else {}
        )
        subs_by_store = {
            s.store_id: s
            for s in db.scalars(
                select(Subscription).where(Subscription.store_id.in_(store_ids))
            ).all()
        }
        plans_by_code = {p.plan_code: p for p in db.scalars(select(SubscriptionPlan)).all()}

        ranked = sorted(
            store_agg.items(),
            key=lambda kv: (
                -(kv[1]["actual_tokens"] + kv[1]["estimated_fallback_tokens"]),
                -kv[1]["total_calls"],
                kv[0],
            ),
        )[:10]

        for sid, stats in ranked:
            st = stores_by_id.get(sid)
            owner = owners_by_id.get(st.owner_id) if st is not None else None
            sub = subs_by_store.get(sid)
            plan_code = sub.plan_code if sub is not None else "trial"
            eff_quota = _resolve_effective_ai_quota(sub, settings, plans_by_code)
            calls_month = int(month_allowed_by_store.get(sid, 0))
            usage_pct = round((calls_month / eff_quota) * 100.0, 1) if eff_quota > 0 else None
            s_tokens = stats["actual_tokens"] + stats["estimated_fallback_tokens"]
            s_cost_usd = stats["cost_usd"]
            top_stores.append(
                AdminAiStoreUsageOut(
                    store_id=sid,
                    store_name=st.name if st is not None else f"Cửa hàng #{sid}",
                    owner_identifier=owner.identifier if owner is not None else "—",
                    plan_code=plan_code,
                    total_calls=stats["total_calls"],
                    cloud_calls=stats["cloud_calls"],
                    blocked_calls=stats["blocked_calls"],
                    actual_tokens=stats["actual_tokens"],
                    estimated_fallback_tokens=stats["estimated_fallback_tokens"],
                    total_tokens=s_tokens,
                    estimated_cost_usd=round(s_cost_usd, 4),
                    estimated_cost_vnd=round(s_cost_usd * usd_to_vnd),
                    calls_this_month=calls_month,
                    effective_monthly_quota=eff_quota,
                    quota_usage_pct=usage_pct,
                )
            )

    denied_reasons = [
        AdminAiDeniedReasonOut(reason=reason, count=cnt)
        for reason, cnt in sorted(denied_counter.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    return AdminAiUsageResponse(
        days=days,
        total_calls=total_calls,
        allowed_calls=allowed_calls,
        blocked_calls=blocked_calls,
        cloud_calls=cloud_calls,
        internal_calls=internal_calls,
        actual_prompt_tokens=actual_prompt_tokens,
        actual_completion_tokens=actual_completion_tokens,
        actual_tokens=actual_tokens,
        estimated_fallback_tokens=estimated_fallback_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=round(total_cost_usd, 4),
        estimated_cost_vnd=round(total_cost_usd * usd_to_vnd),
        avg_latency_ms=avg_latency_ms,
        input_cost_per_1m_usd=input_rate,
        output_cost_per_1m_usd=output_rate,
        usd_to_vnd_rate=usd_to_vnd,
        daily_series=daily_series,
        top_stores=top_stores,
        denied_reasons=denied_reasons,
    )


@router.post("/stores/{store_id}/diagnostics", response_model=AdminStoreDiagnosticsOut)
def get_store_diagnostics(
    store_id: int,
    payload: AdminStoreDiagnosticsRequest,
    request: Request,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminStoreDiagnosticsOut:
    """Return audited read-only technical diagnostics for a store (zero secrets, raw prompts, or SKU lists)."""
    settings = get_app_settings(request)
    store = db.scalar(select(Store).where(Store.id == store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng.",
        )

    now = utcnow()
    record_admin_audit(
        db,
        actor,
        action="store.diagnostics_view",
        target_type="store",
        target_id=store.id,
        target_label=f"#{store.id} · {store.name}",
        details={"reason": payload.reason},
    )
    db.commit()

    owner = db.scalar(select(User).where(User.id == store.owner_id))
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    plans_by_code = {p.plan_code: p for p in db.scalars(select(SubscriptionPlan)).all()}
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))

    month_start = _month_start_utc(now)
    copilot_rows = db.execute(
        select(
            CopilotAuditLog.intent,
            CopilotAuditLog.decision,
            CopilotAuditLog.denied_reason,
            CopilotAuditLog.created_at,
        )
        .where(
            CopilotAuditLog.store_id == store.id,
            CopilotAuditLog.created_at >= month_start,
        )
        .order_by(CopilotAuditLog.created_at.desc())
    ).all()

    intent_counts: Counter[str] = Counter()
    denied_reasons_map: Counter[str] = Counter()
    blocked_month = 0
    last_call_at: datetime | None = None
    for intent, decision, denied_reason, created_at in copilot_rows:
        c_dt = as_utc(created_at)
        if last_call_at is None and c_dt is not None:
            last_call_at = c_dt
        if intent:
            intent_counts[str(intent)] += 1
        if decision != "allowed":
            blocked_month += 1
            denied_reasons_map[str(denied_reason or decision or "blocked")] += 1

    if last_call_at is None:
        latest_any = db.scalar(
            select(func.max(CopilotAuditLog.created_at)).where(
                CopilotAuditLog.store_id == store.id
            )
        )
        last_call_at = as_utc(latest_any)

    kv_health = _classify_pos_health(conn, now)
    if conn is not None:
        kv_payload: dict[str, Any] = {
            "sync_health": kv_health,
            "connected": kv_health != "disconnected",
            "provider": conn.provider,
            "retailer_name": (conn.retailer_name or "").strip(),
            "branch_id": conn.branch_id,
            "branch_name": (conn.branch_name or "").strip(),
            "use_test_mode": bool(conn.use_test_mode),
            "auto_sync_enabled": bool(conn.auto_sync_enabled),
            "sync_hour_vn": int(conn.sync_hour_vn),
            "last_synced_at": as_utc(conn.last_synced_at).isoformat()
            if conn.last_synced_at is not None
            else None,
            "last_sync_status": conn.last_sync_status,
            "last_sync_message": _sanitize_sync_message(
                conn.last_sync_message, settings=settings
            ),
            "branches_count": (
                len(conn.branches_cache_json)
                if isinstance(conn.branches_cache_json, list)
                else 0
            ),
            "suppliers_count": (
                len(conn.suppliers_cache_json)
                if isinstance(conn.suppliers_cache_json, list)
                else 0
            ),
            "sync_diagnostics_summary": _sanitize_sync_diagnostics_summary(
                conn.last_sync_diagnostics_json, settings=settings
            ),
        }
    else:
        kv_payload = {
            "sync_health": "disconnected",
            "connected": False,
            "provider": "kiotviet",
            "retailer_name": "",
            "branch_id": None,
            "branch_name": "",
            "use_test_mode": False,
            "auto_sync_enabled": False,
            "sync_hour_vn": 22,
            "last_synced_at": None,
            "last_sync_status": None,
            "last_sync_message": None,
            "branches_count": 0,
            "suppliers_count": 0,
            "sync_diagnostics_summary": {},
        }

    uploads = db.scalars(
        select(DatasetUpload)
        .where(DatasetUpload.store_id == store.id)
        .order_by(DatasetUpload.created_at.desc(), DatasetUpload.id.desc())
        .limit(5)
    ).all()
    recent_uploads = [
        {
            "id": u.id,
            "pos_source": u.pos_source,
            "is_demo": bool(u.is_demo),
            "status": u.status,
            "branch": u.branch,
            "stock_date": u.stock_date,
            "has_terms_file": bool(u.has_terms_file),
            "warnings_count": len(u.warnings_json) if isinstance(u.warnings_json, list) else 0,
            "reconciliation_issues_count": (
                len(u.reconciliation_issues_json)
                if isinstance(u.reconciliation_issues_json, list)
                else 0
            ),
            "created_at": (as_utc(u.created_at) or u.created_at).isoformat(),
        }
        for u in uploads
    ]

    orders = db.scalars(
        select(PurchaseOrder)
        .where(PurchaseOrder.store_id == store.id)
        .order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id.desc())
        .limit(5)
    ).all()
    recent_orders = [
        {
            "id": po.id,
            "status": po.status,
            "horizon_days": int(po.horizon_days),
            "budget_vnd": int(po.budget_vnd),
            "total_cost_vnd": int(po.total_cost_vnd),
            "item_count": int(po.item_count),
            "created_at": (as_utc(po.created_at) or po.created_at).isoformat(),
        }
        for po in orders
    ]

    payment_orders = db.scalars(
        select(PaymentOrder)
        .where(PaymentOrder.store_id == store.id)
        .order_by(PaymentOrder.created_at.desc(), PaymentOrder.id.desc())
        .limit(5)
    ).all()
    recent_payment_orders = [
        {
            "id": po.id,
            "order_code": po.order_code,
            "plan_code": po.plan_code,
            "amount_vnd": int(po.amount_vnd),
            "status": po.status,
            "created_at": (as_utc(po.created_at) or po.created_at).isoformat(),
        }
        for po in payment_orders
    ]

    refunds = db.scalars(
        select(RefundRequest)
        .where(RefundRequest.store_id == store.id)
        .order_by(RefundRequest.created_at.desc(), RefundRequest.id.desc())
        .limit(5)
    ).all()
    recent_refund_requests = [
        {
            "id": rf.id,
            "payment_tx_id": rf.payment_tx_id,
            "amount_vnd": int(rf.amount_vnd),
            "status": rf.status,
            "created_at": (as_utc(rf.created_at) or rf.created_at).isoformat(),
        }
        for rf in refunds
    ]

    tickets = db.scalars(
        select(SupportTicket)
        .where(SupportTicket.store_id == store.id)
        .order_by(SupportTicket.created_at.desc(), SupportTicket.id.desc())
        .limit(5)
    ).all()
    recent_support_tickets = [
        {
            "id": tk.id,
            "ticket_code": tk.ticket_code,
            "subject": tk.subject,
            "category": tk.category,
            "priority": tk.priority,
            "status": tk.status,
            "created_at": (as_utc(tk.created_at) or tk.created_at).isoformat(),
        }
        for tk in tickets
    ]

    failed_emails = db.scalars(
        select(EmailLog)
        .where(
            EmailLog.store_id == store.id,
            EmailLog.status.in_(("failed", "retrying")),
        )
        .order_by(EmailLog.created_at.desc(), EmailLog.id.desc())
        .limit(5)
    ).all()
    recent_failed_emails = [
        {
            "id": em.id,
            "email_type": em.email_type,
            "recipient": em.recipient,
            "status": em.status,
            "attempt_count": int(em.attempt_count or 0),
            "last_error": em.last_error,
            "created_at": (as_utc(em.created_at) or em.created_at).isoformat(),
        }
        for em in failed_emails
    ]

    return AdminStoreDiagnosticsOut(
        store_id=store.id,
        store_name=store.name,
        business_type=store.business_type,
        pos_source=store.pos_source,
        is_demo_mode=bool(store.is_demo_mode),
        default_budget_vnd=int(store.default_budget_vnd),
        default_horizon_days=int(store.default_horizon_days),
        ai_cloud_enabled=bool(store.ai_cloud_enabled),
        ai_mask_cost=bool(store.ai_mask_cost),
        morning_digest_enabled=bool(getattr(store, "morning_digest_enabled", False)),
        morning_digest_hour_vn=int(getattr(store, "morning_digest_hour_vn", 7)),
        morning_digest_last_sent_date=getattr(store, "morning_digest_last_sent_date", None),
        active_upload_id=store.active_upload_id,
        created_at=as_utc(store.created_at) or store.created_at,
        owner_id=store.owner_id,
        owner_name=owner.full_name if owner is not None else "—",
        owner_identifier=owner.identifier if owner is not None else "—",
        owner_is_active=(
            bool(getattr(owner, "is_active", True) and getattr(owner, "deleted_at", None) is None)
            if owner is not None
            else False
        ),
        owner_email_verified=(
            bool(getattr(owner, "email_verified", True)) if owner is not None else False
        ),
        subscription=SubscriptionOut.from_model(sub) if sub is not None else None,
        effective_ai_quota=_resolve_effective_ai_quota(sub, settings, plans_by_code),
        ai_calls_this_month=len(copilot_rows),
        blocked_ai_calls_this_month=blocked_month,
        kiotviet=kv_payload,
        recent_uploads=recent_uploads,
        recent_orders=recent_orders,
        copilot_summary={
            "total_calls": len(copilot_rows),
            "blocked_calls": blocked_month,
            "last_call_at": last_call_at.isoformat() if last_call_at is not None else None,
            "intent_counts": dict(intent_counts),
            "denied_reasons": dict(denied_reasons_map),
        },
        recent_payment_orders=recent_payment_orders,
        recent_refund_requests=recent_refund_requests,
        recent_support_tickets=recent_support_tickets,
        recent_failed_emails=recent_failed_emails,
        diagnostics_reason=payload.reason,
        viewed_at=now,
    )


@router.post("/users/{user_id}/revoke-sessions", response_model=AdminRevokeSessionsResponse)
def admin_revoke_user_sessions(
    user_id: int,
    request: Request,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminRevokeSessionsResponse:
    """Revoke all active login sessions and bump token_version for a user."""
    user = db.scalar(
        select(User).where(User.id == user_id, User.deleted_at.is_(None))
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy người dùng.",
        )

    now = utcnow()
    revoked_count = revoke_all_user_sessions(
        db,
        user.id,
        bump_token_version=True,
        now_utc=now,
    )
    record_security_event(
        db,
        event_type="sessions_revoked_all",
        user_id=user.id,
        store_id=user.store_id,
        request=request,
        details={
            "revoked_count": revoked_count,
            "revoked_by_admin": actor[1],
        },
        now_utc=now,
    )
    record_admin_audit(
        db,
        actor,
        action="user.revoke_sessions",
        target_type="user",
        target_id=user.id,
        target_label=f"{user.full_name} ({user.identifier})",
        details={"revoked_count": revoked_count, "bump_token_version": True},
    )
    db.commit()

    return AdminRevokeSessionsResponse(
        ok=True,
        user_id=user.id,
        identifier=user.identifier,
        revoked_count=revoked_count,
        message=f"Đã thu hồi {revoked_count} phiên đăng nhập đang hoạt động của {user.identifier}.",
    )


@router.get("/logs/security", response_model=AdminSecurityLogsResponse)
def list_admin_security_logs(
    event_type: str = Query(default="all"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> AdminSecurityLogsResponse:
    """Return platform-wide security & account lifecycle audit logs newest-first."""
    stmt = select(SecurityAuditLog).order_by(
        SecurityAuditLog.created_at.desc(), SecurityAuditLog.id.desc()
    )
    ev_clean = (event_type or "all").strip().lower()
    if ev_clean and ev_clean != "all":
        stmt = stmt.where(SecurityAuditLog.event_type == ev_clean)

    rows = db.scalars(stmt.limit(limit)).all()
    user_ids = {int(r.user_id) for r in rows if r.user_id is not None}
    store_ids = {int(r.store_id) for r in rows if r.store_id is not None}

    user_ident_by_id = (
        {
            int(uid): str(ident)
            for uid, ident in db.execute(
                select(User.id, User.identifier).where(User.id.in_(user_ids))
            ).all()
        }
        if user_ids
        else {}
    )
    store_name_by_id = (
        {
            int(sid): str(name)
            for sid, name in db.execute(
                select(Store.id, Store.name).where(Store.id.in_(store_ids))
            ).all()
        }
        if store_ids
        else {}
    )

    logs_out = [
        AdminSecurityLogOut(
            id=r.id,
            user_id=r.user_id,
            user_identifier=user_ident_by_id.get(int(r.user_id)) if r.user_id is not None else None,
            store_id=r.store_id,
            store_name=store_name_by_id.get(int(r.store_id)) if r.store_id is not None else None,
            event_type=r.event_type,
            ip_address=r.ip_address or "",
            user_agent=r.user_agent or "",
            details_json=dict(r.details_json) if isinstance(r.details_json, dict) else {},
            created_at=as_utc(r.created_at) or r.created_at,
        )
        for r in rows
    ]
    return AdminSecurityLogsResponse(total=len(logs_out), logs=logs_out)


@router.get("/logs/emails", response_model=AdminEmailLogsResponse)
def list_admin_email_logs(
    status_filter: str = Query(default="all", alias="status"),
    email_type: str = Query(default="all"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> AdminEmailLogsResponse:
    """Return transactional email delivery metadata logs (never exposes body_text or body_html)."""
    stmt = select(EmailLog).order_by(EmailLog.created_at.desc(), EmailLog.id.desc())
    st_clean = (status_filter or "all").strip().lower()
    if st_clean and st_clean != "all":
        stmt = stmt.where(EmailLog.status == st_clean)
    type_clean = (email_type or "all").strip().lower()
    if type_clean and type_clean != "all":
        stmt = stmt.where(EmailLog.email_type == type_clean)

    rows = db.scalars(stmt.limit(limit)).all()
    store_ids = {int(r.store_id) for r in rows if r.store_id is not None}
    store_name_by_id = (
        {
            int(sid): str(name)
            for sid, name in db.execute(
                select(Store.id, Store.name).where(Store.id.in_(store_ids))
            ).all()
        }
        if store_ids
        else {}
    )

    logs_out = [
        _serialize_email_log_row(
            r,
            store_name_by_id.get(int(r.store_id)) if r.store_id is not None else None,
        )
        for r in rows
    ]
    return AdminEmailLogsResponse(total=len(logs_out), logs=logs_out)


@router.post("/logs/emails/{log_id}/retry", response_model=AdminEmailLogOut)
def retry_admin_email_log(
    log_id: int,
    request: Request,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminEmailLogOut:
    """Manually retry a failed/queued non-secret transactional email from Admin Logs."""
    settings = get_app_settings(request)
    log = db.scalar(select(EmailLog).where(EmailLog.id == log_id))
    if log is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy bản ghi nhật ký email.",
        )
    if (log.status or "").strip().lower() == "sent":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email này đã được gửi thành công trước đó.",
        )
    if log.body_text == REDACTED_SECRET_EMAIL_BODY:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email chứa mã bảo mật nhạy cảm đã được ẩn nội dung nên không thể gửi lại.",
        )

    updated = _deliver_email_log_row(db=db, settings=settings, log=log)
    record_admin_audit(
        db,
        actor,
        action="email.retry",
        target_type="email_log",
        target_id=updated.id,
        target_label=f"#{updated.id} · {updated.email_type} → {updated.recipient}",
        details={
            "email_type": updated.email_type,
            "recipient": updated.recipient,
            "result_status": updated.status,
            "attempt_count": int(updated.attempt_count or 0),
            "last_error": updated.last_error,
        },
    )
    db.commit()
    db.refresh(updated)

    store_name: str | None = None
    if updated.store_id is not None:
        store_name = db.scalar(select(Store.name).where(Store.id == updated.store_id))
    return _serialize_email_log_row(updated, store_name)


@router.get("/system/health", response_model=AdminSystemHealthOut)
def get_admin_system_health(
    request: Request,
    probe_edge: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> AdminSystemHealthOut:
    """Run live DB latency check, read scheduler DB heartbeat, and summarize queues & adapters."""
    settings = get_app_settings(request)
    now = utcnow()

    database_ok = True
    database_error: str | None = None
    database_latency_ms = 0.0
    t0 = time.perf_counter()
    try:
        db.execute(text("SELECT 1")).scalar()
        database_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    except Exception as exc:
        database_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        database_ok = False
        database_error = (
            redact_output_secrets(str(exc), settings=settings)[:300]
            or "Database health check failed."
        )
        try:
            db.rollback()
        except Exception:
            pass

    try:
        bind = db.get_bind()
        database_dialect = (
            bind.dialect.name
            if bind is not None
            else ("postgresql" if settings.is_postgres else "sqlite")
        )
    except Exception:
        database_dialect = "postgresql" if settings.is_postgres else "sqlite"

    if database_ok:
        scheduler_info = read_scheduler_heartbeat(
            db,
            settings,
            inline_scheduler=getattr(request.app.state, "pos_scheduler", None),
        )
        scheduler_info["enabled_in_web"] = bool(settings.pos_sync_scheduler_enabled)
        scheduler_info["is_stale"] = bool(scheduler_info.get("heartbeat_stale", False))

        cutoff_24h = now - timedelta(hours=24)
        email_queue = {
            "queued": int(
                db.scalar(select(func.count(EmailLog.id)).where(EmailLog.status == "queued"))
                or 0
            ),
            "retrying": int(
                db.scalar(select(func.count(EmailLog.id)).where(EmailLog.status == "retrying"))
                or 0
            ),
            "failed_24h": int(
                db.scalar(
                    select(func.count(EmailLog.id)).where(
                        EmailLog.status == "failed",
                        EmailLog.created_at >= cutoff_24h,
                    )
                )
                or 0
            ),
            "sent_24h": int(
                db.scalar(
                    select(func.count(EmailLog.id)).where(
                        EmailLog.status == "sent",
                        EmailLog.created_at >= cutoff_24h,
                    )
                )
                or 0
            ),
        }

        valid_store_ids = list(
            db.scalars(
                select(Store.id)
                .join(User, Store.owner_id == User.id)
                .where(User.deleted_at.is_(None))
            ).all()
        )
        conns_by_store = {c.store_id: c for c in db.scalars(select(PosConnection)).all()}
        kv_summary = {
            "total": len(valid_store_ids),
            "healthy": 0,
            "failed": 0,
            "stale": 0,
            "never_synced": 0,
            "disconnected": 0,
        }
        for sid in valid_store_ids:
            health = _classify_pos_health(conns_by_store.get(sid), now)
            kv_summary[health] = kv_summary.get(health, 0) + 1
    else:
        scheduler_info = {
            "service_name": "pos_scheduler",
            "enabled": bool(settings.pos_sync_scheduler_enabled),
            "enabled_in_web": bool(settings.pos_sync_scheduler_enabled),
            "status": "unknown",
            "heartbeat_stale": False,
            "is_stale": False,
        }
        email_queue = {"queued": 0, "retrying": 0, "failed_24h": 0, "sent_24h": 0}
        kv_summary = {
            "total": 0,
            "healthy": 0,
            "failed": 0,
            "stale": 0,
            "never_synced": 0,
            "disconnected": 0,
        }

    cloudflare_edge: dict[str, Any] | None = None
    if probe_edge:
        if not settings.is_cloudflare_edge_configured:
            cloudflare_edge = {
                "configured": False,
                "ok": False,
                "message": "Chưa cấu hình CLOUDFLARE_EDGE_URL / CLOUDFLARE_EDGE_SECRET trong .env.",
            }
        else:
            probe = fetch_cloudflare_edge_health(settings)
            if not probe or not probe.get("ok"):
                cloudflare_edge = {
                    "configured": True,
                    "ok": False,
                    "edge_url": settings.cloudflare_edge_url,
                    "message": "Không kết nối được tới Cloudflare Edge Worker.",
                }
            else:
                cloudflare_edge = {
                    "configured": True,
                    "ok": True,
                    "edge_url": settings.cloudflare_edge_url,
                    "public_hostname": settings.cloudflare_public_hostname,
                    "services": probe.get("services") or {},
                }

    if not database_ok:
        overall_status = "error"
    elif (
        email_queue["failed_24h"] > 0
        or kv_summary["failed"] > 0
        or bool(scheduler_info.get("heartbeat_stale"))
    ):
        overall_status = "degraded"
    else:
        overall_status = "healthy"

    return AdminSystemHealthOut(
        status=overall_status,
        checked_at=now,
        app_env=settings.app_env,
        database_ok=database_ok,
        database_dialect=database_dialect,
        database_latency_ms=database_latency_ms,
        database_error=database_error,
        scheduler=scheduler_info,
        email_queue=email_queue,
        kiotviet_summary=kv_summary,
        cloudflare_edge=cloudflare_edge,
        services=_build_service_status(settings),
    )
