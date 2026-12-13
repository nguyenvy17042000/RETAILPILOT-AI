"""Shared atomic billing activation, plan catalog, VietQR order helpers, and subscription lifecycle engine."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import math
import re
import secrets
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from api.auth import as_utc, effective_subscription_status
from api.config import Settings
from api.models import (
    EmailLog,
    PaymentOrder,
    PaymentTransaction,
    Store,
    Subscription,
    SubscriptionPlan,
    User,
    utcnow,
)
from api.services.email_service import queue_or_send_email
from api.services.email_templates import format_vn_datetime, render_lifecycle_email
from api.services.in_app_notifications import create_notification
from api.services.vietqr_service import (
    build_vietqr_emv_payload,
    render_qr_svg_data_uri,
    resolve_bank_bin,
)

logger = logging.getLogger("retailpilot.billing")

VN_TZ = timezone(timedelta(hours=7))
ORDER_CODE_RE = re.compile(r"\b(RP[A-Z0-9]{10,16})\b", re.IGNORECASE)
_ORDER_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CLAIMABLE_ORDER_STATUSES: tuple[str, ...] = ("pending", "awaiting_review", "expired", "underpaid")


class StoreOwnerDeletedError(ValueError):
    """Raised if an activation attempts to activate a store whose owner is deleted or inactive."""


def _resolve_now(now_utc: datetime | None = None) -> datetime:
    return as_utc(now_utc) or utcnow()


def _format_int_vn(value: int) -> str:
    return f"{int(value):,}".replace(",", ".")


def _public_base_url(settings: Settings) -> str:
    return (settings.app_public_url or "http://127.0.0.1:8000").strip().rstrip("/")


def generate_order_code(now_utc: datetime | None = None) -> str:
    """Generate a 14-character bank-safe VietQR order code: RP + YYMMDD (VN TZ) + 6 random chars."""
    now_vn = _resolve_now(now_utc).astimezone(VN_TZ)
    suffix = "".join(secrets.choice(_ORDER_ALPHABET) for _ in range(6))
    return f"RP{now_vn:%y%m%d}{suffix}"


def generate_receipt_number(now_utc: datetime | None = None) -> str:
    """Generate a unique payment receipt identifier: RCP-YYYYMMDD-XXXXXX (VN TZ)."""
    now_vn = _resolve_now(now_utc).astimezone(VN_TZ)
    suffix = "".join(secrets.choice(_ORDER_ALPHABET) for _ in range(6))
    return f"RCP-{now_vn:%Y%m%d}-{suffix}"


def extract_order_code(text: str | None) -> str | None:
    """Extract an uppercase RetailPilot order code (e.g. RP261125K9X2A4) from a bank memo or note."""
    if not text:
        return None
    match = ORDER_CODE_RE.search(str(text))
    if not match:
        return None
    return match.group(1).upper()


def format_plan_display_name(
    plan_code: str | None,
    period_days: int | None = None,
    is_lifetime: bool = False,
) -> str:
    """Return a clean Vietnamese display label for a subscription plan code."""
    code = (plan_code or "").strip().lower()
    days = int(period_days) if period_days is not None and int(period_days) > 0 else None

    if code == "vip":
        if is_lifetime:
            return "Gói VIP (Vĩnh viễn)"
        return f"Gói VIP ({days} ngày)" if days is not None else "Gói VIP"
    if code == "starter_yearly":
        return f"Gói năm ({days} ngày)" if days is not None else "Gói năm"
    if code == "starter_monthly":
        return f"Gói tháng ({days} ngày)" if days is not None else "Gói tháng"
    if code == "trial":
        return f"Dùng thử miễn phí ({days} ngày)" if days is not None else "Dùng thử miễn phí"
    if code:
        return f"{code} ({days} ngày)" if days is not None else code
    return "Gói dịch vụ RetailPilot AI"


def _default_plan_specs(settings: Settings) -> list[dict[str, Any]]:
    trial_quota = int(settings.copilot_monthly_quota_trial)
    paid_quota = int(settings.copilot_monthly_quota_paid)
    return [
        {
            "plan_code": "trial",
            "name": "Dùng thử miễn phí",
            "description": "Trải nghiệm cơ bản trong 14 ngày bằng tệp Excel / CSV (giới hạn 50 lượt hỏi Trợ lý AI, chưa gồm kết nối KiotViet).",
            "price_vnd": 0,
            "billing_cycle": "trial",
            "period_days": 14,
            "ai_quota_monthly": trial_quota,
            "features_json": [
                "Dùng thử miễn phí 14 ngày (chỉ hỗ trợ tải tệp Excel / CSV)",
                f"{_format_int_vn(trial_quota)} lượt hỏi Trợ lý AI trong kỳ dùng thử",
                "Dự báo nhu cầu & gợi ý đơn nhập hàng tối ưu vốn",
                "Chưa bao gồm kết nối đồng bộ tự động KiotViet",
            ],
            "is_public": False,
            "is_active": True,
            "is_custom_price": False,
            "sort_order": 0,
        },
        {
            "plan_code": "starter_monthly",
            "name": "Gói tháng",
            "description": "Linh hoạt gia hạn từng tháng cho cửa hàng bán lẻ 1 chi nhánh.",
            "price_vnd": int(settings.price_monthly_vnd),
            "billing_cycle": "monthly",
            "period_days": 30,
            "ai_quota_monthly": paid_quota,
            "features_json": [
                "Đầy đủ tính năng cho 1 chi nhánh KiotViet",
                f"{_format_int_vn(paid_quota)} lượt hỏi Trợ lý AI mỗi tháng",
                "Đồng bộ dữ liệu KiotViet tự động mỗi đêm",
                "Chủ động gia hạn từng tháng",
            ],
            "is_public": True,
            "is_active": True,
            "is_custom_price": False,
            "sort_order": 1,
        },
        {
            "plan_code": "starter_yearly",
            "name": "Gói năm",
            "description": "Tiết kiệm chi phí so với thanh toán từng tháng, trọn vẹn 12 tháng sử dụng.",
            "price_vnd": int(settings.price_yearly_vnd),
            "billing_cycle": "yearly",
            "period_days": 365,
            "ai_quota_monthly": paid_quota,
            "features_json": [
                "Toàn bộ quyền lợi Gói tháng trong 12 tháng",
                f"{_format_int_vn(paid_quota)} lượt hỏi Trợ lý AI mỗi tháng",
                "Tiết kiệm chi phí so với đóng từng tháng",
                "Hỗ trợ thiết lập kết nối KiotViet ban đầu",
            ],
            "is_public": True,
            "is_active": True,
            "is_custom_price": False,
            "sort_order": 2,
        },
        {
            "plan_code": "vip",
            "name": "Gói VIP",
            "description": "Gói ưu đãi đặc biệt do quản trị viên RetailPilot AI cấp trực tiếp.",
            "price_vnd": 0,
            "billing_cycle": "custom",
            "period_days": 365,
            "ai_quota_monthly": 0,
            "features_json": [
                "Toàn bộ tính năng RetailPilot AI không giới hạn",
                "Không giới hạn lượt hỏi Trợ lý AI mỗi tháng",
                "Ưu tiên hỗ trợ triển khai và vận hành cửa hàng",
            ],
            "is_public": False,
            "is_active": True,
            "is_custom_price": False,
            "sort_order": 3,
        },
    ]


def seed_default_subscription_plans(db: Session, settings: Settings) -> int:
    """Idempotently seed default subscription plans and sync non-custom prices/quotas from Settings."""
    now = utcnow()
    changed = 0

    for spec in _default_plan_specs(settings):
        plan_code = spec["plan_code"]
        existing = db.scalar(
            select(SubscriptionPlan).where(SubscriptionPlan.plan_code == plan_code)
        )
        if existing is None:
            try:
                with db.begin_nested():
                    db.add(SubscriptionPlan(**spec, updated_at=now))
                    db.flush()
                changed += 1
            except IntegrityError:
                # Concurrent worker already inserted this plan code
                existing = db.scalar(
                    select(SubscriptionPlan).where(SubscriptionPlan.plan_code == plan_code)
                )

        if existing is not None and not bool(getattr(existing, "is_custom_price", False)):
            row_changed = False
            if int(existing.price_vnd) != int(spec["price_vnd"]):
                existing.price_vnd = int(spec["price_vnd"])
                row_changed = True
            if int(existing.ai_quota_monthly) != int(spec["ai_quota_monthly"]):
                existing.ai_quota_monthly = int(spec["ai_quota_monthly"])
                row_changed = True
            if plan_code == "trial":
                if existing.description != spec["description"]:
                    existing.description = spec["description"]
                    row_changed = True
                if existing.features_json != spec["features_json"]:
                    existing.features_json = list(spec["features_json"])
                    row_changed = True
            if row_changed:
                existing.updated_at = now
                db.add(existing)
                changed += 1

    if changed > 0:
        db.commit()
    return changed


def get_public_plans(db: Session, settings: Settings) -> list[SubscriptionPlan]:
    """Ensure default plans are seeded and return active public plans ordered by sort_order."""
    seed_default_subscription_plans(db, settings)
    return list(
        db.scalars(
            select(SubscriptionPlan)
            .where(
                SubscriptionPlan.is_active.is_(True),
                SubscriptionPlan.is_public.is_(True),
            )
            .order_by(SubscriptionPlan.sort_order.asc(), SubscriptionPlan.plan_code.asc())
        ).all()
    )


def get_plan_by_code(
    db: Session,
    settings: Settings,
    plan_code: str,
) -> SubscriptionPlan | None:
    """Ensure default plans are seeded and return a single active SubscriptionPlan by plan_code."""
    clean_code = (plan_code or "").strip().lower()
    if not clean_code:
        return None
    seed_default_subscription_plans(db, settings)
    return db.scalar(
        select(SubscriptionPlan).where(
            SubscriptionPlan.plan_code == clean_code,
            SubscriptionPlan.is_active.is_(True),
        )
    )


def build_payment_order_qr(order: PaymentOrder) -> tuple[str, str]:
    """Build EMVCo NAPAS VietQR payload and offline SVG data URI for a PaymentOrder."""
    bank_bin = resolve_bank_bin(order.bank_name or "", order.bank_bin or "")
    description = (order.transfer_content or "").strip() or f"RP {order.order_code}"
    emv_payload = build_vietqr_emv_payload(
        bank_bin=bank_bin,
        account_no=order.account_no or "",
        amount_vnd=int(order.amount_vnd or 0),
        description=description,
    )
    qr_svg_data_uri = render_qr_svg_data_uri(emv_payload)
    return emv_payload, qr_svg_data_uri


def compute_projected_period(
    sub: Subscription | None,
    period_days: int,
    *,
    extend_existing: bool = True,
    now_utc: datetime | None = None,
) -> tuple[datetime, datetime]:
    """Compute (period_start, period_end), stacking onto active non-lifetime current_period_end."""
    now = _resolve_now(now_utc)
    days = max(1, int(period_days))
    base_time = now

    if extend_existing and sub is not None:
        is_lifetime = bool(getattr(sub, "is_lifetime", False)) or (
            sub.plan_code == "vip" and sub.current_period_end is None
        )
        curr_end = as_utc(sub.current_period_end)
        if sub.status == "active" and not is_lifetime and curr_end is not None and curr_end > now:
            base_time = curr_end

    return base_time, base_time + timedelta(days=days)


def refresh_order_expiry(
    db: Session,
    order: PaymentOrder,
    *,
    now_utc: datetime | None = None,
) -> bool:
    """Lazily transition an elapsed pending PaymentOrder to expired and flush."""
    now = _resolve_now(now_utc)
    expires_at = as_utc(order.expires_at)
    if order.status == "pending" and expires_at is not None and expires_at < now:
        order.status = "expired"
        order.updated_at = now
        db.add(order)
        db.flush()
        return True
    return False


def is_store_owner_deleted(db: Session, store: Store) -> bool:
    """Return True if the store owner is missing, soft-deleted, or inactive."""
    owner = db.scalar(select(User).where(User.id == store.owner_id))
    if owner is None:
        return True
    return bool(
        getattr(owner, "deleted_at", None) is not None
        or not bool(getattr(owner, "is_active", True))
    )


def _generate_unique_receipt_number(db: Session, now: datetime) -> str:
    for _ in range(8):
        candidate = generate_receipt_number(now)
        exists = db.scalar(
            select(PaymentTransaction.id).where(PaymentTransaction.receipt_number == candidate)
        )
        if exists is None:
            return candidate
    now_vn = now.astimezone(VN_TZ)
    return f"RCP-{now_vn:%Y%m%d}-{secrets.token_hex(4).upper()}"


def apply_verified_payment(
    db: Session,
    settings: Settings,
    *,
    store: Store,
    plan_code: str,
    amount_vnd: int,
    period_days: int,
    provider: str,
    external_tx_id: str,
    transfer_content: str,
    raw_payload: dict[str, Any],
    order: PaymentOrder | None = None,
    existing_tx: PaymentTransaction | None = None,
    extra_tx_ids: list[int] | None = None,
    extend_existing: bool = True,
    is_lifetime_vip: bool = False,
    custom_ai_quota_monthly: int | None = None,
    set_custom_ai_quota: bool = False,
    admin_note: str | None = None,
    set_admin_note: bool = False,
    record_payment: bool = True,
    now_utc: datetime | None = None,
) -> tuple[Subscription, PaymentTransaction | None, str | None]:
    """Atomically activate/extend a store subscription and record or reconcile PaymentTransaction(s).

    Flushes changes without committing so the caller can commit (and handle IntegrityError races)
    and subsequently trigger queue_payment_success_email().
    """
    _ = settings
    if is_store_owner_deleted(db, store):
        raise StoreOwnerDeletedError(
            "Chủ cửa hàng đã xóa hoặc bị khóa tài khoản — không thể kích hoạt gói dịch vụ."
        )

    now = _resolve_now(now_utc)
    clean_plan = (plan_code or "starter_monthly").strip().lower()

    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    if sub is None:
        sub = Subscription(store_id=store.id)
        db.add(sub)

    period_start: datetime | None
    period_end: datetime | None
    if clean_plan == "vip" and is_lifetime_vip:
        period_start = now
        period_end = None
        sub.plan_code = "vip"
        sub.status = "active"
        sub.is_lifetime = True
        sub.current_period_end = None
    else:
        effective_days = (
            int(period_days)
            if period_days is not None and int(period_days) > 0
            else (365 if clean_plan in {"starter_yearly", "vip"} else 30)
        )
        period_start, period_end = compute_projected_period(
            sub,
            effective_days,
            extend_existing=extend_existing,
            now_utc=now,
        )
        sub.plan_code = clean_plan
        sub.status = "active"
        sub.is_lifetime = False
        sub.current_period_end = period_end

    sub.upgrade_request_note = None
    sub.upgrade_rejected_reason = None
    sub.upgrade_rejected_at = None
    if set_custom_ai_quota:
        sub.custom_ai_quota_monthly = custom_ai_quota_monthly
    if set_admin_note:
        sub.admin_note = (admin_note or "").strip() or None
    sub.updated_at = now
    db.add(sub)

    primary_tx: PaymentTransaction | None = None
    receipt_number: str | None = None
    clean_amount = max(0, int(amount_vnd or 0))
    clean_provider = (provider or "sepay").strip()[:32] or "sepay"
    clean_content = (transfer_content or "").strip()

    if existing_tx is not None:
        receipt_number = (existing_tx.receipt_number or "").strip() or _generate_unique_receipt_number(
            db, now
        )
        existing_tx.store_id = store.id
        existing_tx.plan_code = clean_plan
        existing_tx.status = "applied"
        existing_tx.receipt_number = receipt_number
        existing_tx.period_start = period_start
        existing_tx.period_end = period_end
        if order is not None:
            existing_tx.payment_order_id = order.id
        if raw_payload:
            merged_payload = (
                dict(existing_tx.raw_payload_json)
                if isinstance(existing_tx.raw_payload_json, dict)
                else {}
            )
            merged_payload.update(raw_payload)
            existing_tx.raw_payload_json = merged_payload
            flag_modified(existing_tx, "raw_payload_json")
        db.add(existing_tx)
        db.flush()
        primary_tx = existing_tx
    elif record_payment and clean_amount > 0:
        receipt_number = _generate_unique_receipt_number(db, now)
        clean_ext_id = (external_tx_id or "").strip() or f"MAN-{secrets.token_hex(6).upper()}"
        primary_tx = PaymentTransaction(
            store_id=store.id,
            payment_order_id=order.id if order is not None else None,
            provider=clean_provider,
            external_tx_id=clean_ext_id,
            amount_vnd=clean_amount,
            transfer_content=clean_content,
            plan_code=clean_plan,
            status="applied",
            receipt_number=receipt_number,
            period_start=period_start,
            period_end=period_end,
            raw_payload_json=dict(raw_payload or {}),
            created_at=now,
        )
        db.add(primary_tx)
        db.flush()

    if extra_tx_ids:
        seen_ids: set[int] = set()
        if primary_tx is not None and primary_tx.id is not None:
            seen_ids.add(int(primary_tx.id))
        for raw_extra_id in extra_tx_ids:
            try:
                extra_id = int(raw_extra_id)
            except (TypeError, ValueError):
                continue
            if extra_id in seen_ids:
                continue
            seen_ids.add(extra_id)
            extra_tx = db.scalar(
                select(PaymentTransaction).where(PaymentTransaction.id == extra_id)
            )
            if extra_tx is None or extra_tx.status in {"applied", "refunded"}:
                continue
            extra_tx.store_id = store.id
            extra_tx.plan_code = clean_plan
            extra_tx.status = "applied"
            if not (extra_tx.receipt_number or "").strip():
                extra_tx.receipt_number = _generate_unique_receipt_number(db, now)
            extra_tx.period_start = period_start
            extra_tx.period_end = period_end
            if order is not None:
                extra_tx.payment_order_id = order.id
            extra_payload = (
                dict(extra_tx.raw_payload_json)
                if isinstance(extra_tx.raw_payload_json, dict)
                else {}
            )
            if raw_payload:
                extra_payload.update(raw_payload)
            if primary_tx is not None and primary_tx.id is not None:
                extra_payload["reconciled_with_tx_id"] = primary_tx.id
            extra_tx.raw_payload_json = extra_payload
            flag_modified(extra_tx, "raw_payload_json")
            db.add(extra_tx)

    if order is not None:
        order.status = "paid"
        if order.paid_at is None:
            order.paid_at = now
        order.reject_reason = None
        if primary_tx is not None and primary_tx.id is not None:
            order.payment_tx_id = primary_tx.id
        order.updated_at = now
        db.add(order)

    db.flush()
    return sub, primary_tx, receipt_number


def _resolve_active_owner(db: Session, store: Store) -> tuple[User, str] | None:
    owner = db.scalar(select(User).where(User.id == store.owner_id))
    if owner is None:
        return None
    if getattr(owner, "deleted_at", None) is not None or not bool(getattr(owner, "is_active", True)):
        return None
    recipient = (owner.identifier or "").strip()
    if not recipient or recipient.lower().endswith("@deleted.local"):
        return None
    return owner, recipient


def queue_payment_success_email(
    db: Session,
    settings: Settings,
    *,
    store: Store,
    sub: Subscription,
    tx: PaymentTransaction | None,
    order_code: str | None = None,
    background_tasks: BackgroundTasks | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> EmailLog | None:
    """Render and queue the branded Vietnamese payment_success lifecycle email."""
    resolved = _resolve_active_owner(db, store)
    if resolved is None:
        return None
    owner, recipient = resolved

    is_lifetime = bool(getattr(sub, "is_lifetime", False)) or (
        sub.plan_code == "vip" and sub.current_period_end is None
    )
    period_days: int | None = None
    if tx is not None and tx.period_start is not None and tx.period_end is not None:
        p_start = as_utc(tx.period_start)
        p_end = as_utc(tx.period_end)
        if p_start is not None and p_end is not None and p_end > p_start:
            period_days = max(1, round((p_end - p_start).total_seconds() / 86400))

    plan_label = format_plan_display_name(
        sub.plan_code,
        period_days=period_days,
        is_lifetime=is_lifetime,
    )
    period_end_dt = as_utc(sub.current_period_end)
    period_end_vn = (
        "Vĩnh viễn"
        if is_lifetime
        else (format_vn_datetime(period_end_dt) if period_end_dt is not None else "")
    )

    base_url = _public_base_url(settings)
    billing_url = f"{base_url}/app/settings?section=billing"

    context: dict[str, Any] = {
        "full_name": owner.full_name,
        "store_name": store.name,
        "plan_label": plan_label,
        "amount_vnd": int(tx.amount_vnd) if tx is not None else 0,
        "tx_id": tx.external_tx_id if tx is not None else "",
        "receipt_number": (tx.receipt_number or "") if tx is not None else "",
        "order_code": (order_code or "").strip(),
        "period_end_vn": period_end_vn,
        "billing_url": billing_url,
    }
    subject, body_text, body_html = render_lifecycle_email("payment_success", context)
    owner_id = owner.id
    store_id = store.id
    store_name = store.name
    tx_id = getattr(tx, "id", None) if tx is not None else None
    dedupe_key = f"payment_success:tx:{tx_id}" if tx_id is not None else None

    email_log = queue_or_send_email(
        db,
        settings,
        email_type="payment_success",
        recipient=recipient,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=owner_id,
        store_id=store_id,
        dedupe_key=dedupe_key,
        contains_secret=False,
        background_tasks=background_tasks,
        session_factory=session_factory,
    )
    create_notification(
        db,
        user_id=owner_id,
        store_id=store_id,
        category="billing",
        severity="success",
        title=f"Đã kích hoạt {plan_label}",
        body=f"Gói dịch vụ của {store_name} đã được kích hoạt thành công (hiệu lực: {period_end_vn or 'đã cập nhật'}).",
        action_url="/app/settings?section=billing",
        dedupe_key=f"notif:payment_success:tx:{tx_id}" if tx_id is not None else None,
        commit=True,
    )
    return email_log


def queue_payment_failed_email(
    db: Session,
    settings: Settings,
    *,
    store: Store,
    reason: str,
    order_code: str | None = None,
    received_vnd: int | None = None,
    expected_vnd: int | None = None,
    background_tasks: BackgroundTasks | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> EmailLog | None:
    """Render and queue the branded Vietnamese payment_failed lifecycle email."""
    resolved = _resolve_active_owner(db, store)
    if resolved is None:
        return None
    owner, recipient = resolved
    owner_id = owner.id
    store_id = store.id

    base_url = _public_base_url(settings)
    billing_url = f"{base_url}/app/settings?section=billing"
    context: dict[str, Any] = {
        "full_name": owner.full_name,
        "store_name": store.name,
        "reason": (reason or "").strip(),
        "order_code": (order_code or "").strip(),
        "received_vnd": received_vnd,
        "expected_vnd": expected_vnd,
        "billing_url": billing_url,
        "checkout_url": billing_url,
    }
    subject, body_text, body_html = render_lifecycle_email("payment_failed", context)

    email_log = queue_or_send_email(
        db,
        settings,
        email_type="payment_failed",
        recipient=recipient,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=owner_id,
        store_id=store_id,
        dedupe_key=None,
        contains_secret=False,
        background_tasks=background_tasks,
        session_factory=session_factory,
    )
    create_notification(
        db,
        user_id=owner_id,
        store_id=store_id,
        category="billing",
        severity="warning",
        title="Cần kiểm tra đơn thanh toán VietQR",
        body=((reason or "").strip() or "Giao dịch chuyển khoản cần được kiểm tra lại.")[:300],
        action_url="/app/settings?section=billing",
        commit=True,
    )
    return email_log


def queue_refund_status_email(
    db: Session,
    settings: Settings,
    *,
    store: Store,
    status: str,
    amount_vnd: int,
    receipt_number: str | None = None,
    admin_note: str | None = None,
    dedupe_key: str | None = None,
    background_tasks: BackgroundTasks | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> EmailLog | None:
    """Render and queue the branded Vietnamese refund_status_updated lifecycle email."""
    resolved = _resolve_active_owner(db, store)
    if resolved is None:
        return None
    owner, recipient = resolved
    owner_id = owner.id
    store_id = store.id
    store_name = store.name
    status_clean = (status or "open").strip().lower()

    base_url = _public_base_url(settings)
    billing_url = f"{base_url}/app/settings?section=billing"
    context: dict[str, Any] = {
        "full_name": owner.full_name,
        "store_name": store_name,
        "status": status_clean,
        "amount_vnd": int(amount_vnd or 0),
        "receipt_number": (receipt_number or "").strip(),
        "admin_note": (admin_note or "").strip(),
        "billing_url": billing_url,
    }
    subject, body_text, body_html = render_lifecycle_email("refund_status_updated", context)

    email_log = queue_or_send_email(
        db,
        settings,
        email_type="refund_status_updated",
        recipient=recipient,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=owner_id,
        store_id=store_id,
        dedupe_key=dedupe_key,
        contains_secret=False,
        background_tasks=background_tasks,
        session_factory=session_factory,
    )
    amount_fmt = f"{_format_int_vn(int(amount_vnd or 0))}đ"
    refund_notif_map: dict[str, tuple[str, str, str]] = {
        "refunded": (
            "Hoàn tiền thành công",
            "success",
            f"Yêu cầu hoàn tiền {amount_fmt} cho {store_name} đã hoàn tất chuyển khoản.",
        ),
        "approved": (
            "Yêu cầu hoàn tiền đã được duyệt",
            "info",
            f"Yêu cầu hoàn tiền {amount_fmt} cho {store_name} đã được duyệt và đang chờ chuyển khoản.",
        ),
        "rejected": (
            "Yêu cầu hoàn tiền chưa được duyệt",
            "warning",
            (
                (admin_note or "").strip()
                or f"Yêu cầu hoàn tiền cho {store_name} chưa được duyệt."
            )[:300],
        ),
    }
    notif_title, notif_severity, notif_body = refund_notif_map.get(
        status_clean,
        (
            "Đã tiếp nhận yêu cầu hoàn tiền",
            "info",
            f"Hệ thống đã ghi nhận yêu cầu hoàn tiền {amount_fmt} cho {store_name}.",
        ),
    )
    clean_dedupe = (dedupe_key or "").strip()
    create_notification(
        db,
        user_id=owner_id,
        store_id=store_id,
        category="billing",
        severity=notif_severity,
        title=notif_title,
        body=notif_body,
        action_url="/app/settings?section=billing",
        dedupe_key=f"notif:{clean_dedupe}" if clean_dedupe else None,
        commit=True,
    )
    return email_log


def _effective_status_at(sub: Subscription, now: datetime) -> str:
    """Evaluate effective subscription status at a specific UTC timestamp (mirrors api.auth)."""
    if sub.status == "pending_activation":
        deadline = as_utc(getattr(sub, "activation_deadline_at", None))
        if deadline is not None and deadline < now:
            return "expired"
        return "pending_activation"
    if sub.status == "trialing":
        trial_end = as_utc(sub.trial_ends_at)
        if trial_end is not None and trial_end < now:
            return "expired"
        return "trialing"
    if sub.status == "active":
        if bool(getattr(sub, "is_lifetime", False)) or (
            sub.plan_code == "vip" and sub.current_period_end is None
        ):
            return "active"
        period_end = as_utc(sub.current_period_end)
        if period_end is not None and period_end < now:
            return "expired"
        return "active"
    return sub.status


def _queue_deduped_lifecycle_email(
    db: Session,
    settings: Settings,
    *,
    email_type: str,
    dedupe_key: str,
    owner_id: int,
    owner_email: str,
    store_id: int,
    context: dict[str, Any],
) -> bool:
    """Queue a lifecycle email once per dedupe_key; return True only when newly queued/sent."""
    clean_recipient = (owner_email or "").strip()
    if not clean_recipient or clean_recipient.lower().endswith("@deleted.local"):
        return False

    existing = db.scalar(select(EmailLog).where(EmailLog.dedupe_key == dedupe_key))
    if existing is not None and existing.status in {"queued", "sent"}:
        return False

    subject, body_text, body_html = render_lifecycle_email(email_type, context)
    log = queue_or_send_email(
        db,
        settings,
        email_type=email_type,
        recipient=clean_recipient,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=owner_id,
        store_id=store_id,
        dedupe_key=dedupe_key,
        contains_secret=False,
    )
    return log.status in {"queued", "sent", "retrying"}


def run_subscription_lifecycle_checks(
    db: Session,
    settings: Settings,
    now_utc: datetime | None = None,
) -> dict[str, int]:
    """Expire elapsed payment orders & subscriptions and send deduped lifecycle reminder emails."""
    now = _resolve_now(now_utc)
    orders_expired = 0
    subscriptions_expired = 0
    reminders_queued = 0

    # 1. Bulk-expire elapsed pending payment orders
    expire_result = db.execute(
        update(PaymentOrder)
        .where(
            PaymentOrder.status == "pending",
            PaymentOrder.expires_at < now,
        )
        .values(status="expired", updated_at=now)
    )
    orders_expired = int(expire_result.rowcount or 0)
    if orders_expired > 0:
        db.commit()

    # 2. Evaluate active/trialing/pending subscriptions joined with active non-deleted owners
    base_url = _public_base_url(settings)
    checkout_url = f"{base_url}/app/checkout"

    rows = db.execute(
        select(Subscription, Store, User)
        .join(Store, Subscription.store_id == Store.id)
        .join(User, Store.owner_id == User.id)
        .where(
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
        .order_by(Subscription.id.asc())
    ).all()

    for sub, store, owner in rows:
        store_id = store.id
        store_name = store.name
        owner_id = owner.id
        owner_name = owner.full_name
        owner_email = owner.identifier
        prev_status = sub.status
        plan_code = sub.plan_code

        try:
            eff_status = (
                effective_subscription_status(sub)
                if now_utc is None
                else _effective_status_at(sub, now)
            )

            if prev_status in {"trialing", "active"} and eff_status == "expired":
                sub.status = "expired"
                sub.updated_at = now
                db.add(sub)
                db.commit()
                subscriptions_expired += 1

                end_dt = (
                    as_utc(sub.trial_ends_at) or as_utc(sub.current_period_end) or now
                    if prev_status == "trialing"
                    else as_utc(sub.current_period_end) or as_utc(sub.trial_ends_at) or now
                )
                end_date_iso = end_dt.date().isoformat()
                dedupe_key = f"sub_expired:{store_id}:{end_date_iso}"
                queued = _queue_deduped_lifecycle_email(
                    db,
                    settings,
                    email_type="subscription_expired",
                    dedupe_key=dedupe_key,
                    owner_id=owner_id,
                    owner_email=owner_email,
                    store_id=store_id,
                    context={
                        "full_name": owner_name,
                        "store_name": store_name,
                        "plan_label": format_plan_display_name(plan_code),
                        "expired_at_vn": format_vn_datetime(end_dt),
                        "checkout_url": checkout_url,
                    },
                )
                if queued:
                    reminders_queued += 1
                create_notification(
                    db,
                    user_id=owner_id,
                    store_id=store_id,
                    category="billing",
                    severity="error",
                    title="Gói dịch vụ đã hết hạn",
                    body=f"Gói {format_plan_display_name(plan_code)} của {store_name} đã hết hạn. Gia hạn để tiếp tục đồng bộ KiotViet và tạo đơn nhập.",
                    action_url="/app/settings?section=billing",
                    dedupe_key=f"notif:{dedupe_key}",
                    commit=True,
                )
                continue

            if prev_status == "pending_activation" and eff_status == "expired":
                sub.status = "expired"
                sub.updated_at = now
                db.add(sub)
                db.commit()
                subscriptions_expired += 1
                continue

            if sub.status == "trialing" and eff_status == "trialing":
                trial_end = as_utc(sub.trial_ends_at)
                if trial_end is not None and trial_end > now:
                    days_left = math.ceil((trial_end - now).total_seconds() / 86400)
                    if days_left in {1, 3}:
                        end_date_iso = trial_end.date().isoformat()
                        dedupe_key = f"trial_ending:{store_id}:{end_date_iso}:d{days_left}"
                        queued = _queue_deduped_lifecycle_email(
                            db,
                            settings,
                            email_type="trial_ending",
                            dedupe_key=dedupe_key,
                            owner_id=owner_id,
                            owner_email=owner_email,
                            store_id=store_id,
                            context={
                                "full_name": owner_name,
                                "store_name": store_name,
                                "days_remaining": days_left,
                                "trial_end_vn": format_vn_datetime(trial_end),
                                "checkout_url": checkout_url,
                            },
                        )
                        if queued:
                            reminders_queued += 1
                        create_notification(
                            db,
                            user_id=owner_id,
                            store_id=store_id,
                            category="billing",
                            severity="warning",
                            title=f"Dùng thử còn {days_left} ngày",
                            body=f"Kỳ dùng thử 14 ngày của {store_name} sẽ kết thúc sau {days_left} ngày.",
                            action_url="/app/settings?section=billing",
                            dedupe_key=f"notif:{dedupe_key}",
                            commit=True,
                        )
                continue

            if sub.status == "active" and eff_status == "active":
                is_lifetime = bool(getattr(sub, "is_lifetime", False)) or (
                    plan_code == "vip" and sub.current_period_end is None
                )
                period_end = as_utc(sub.current_period_end)
                if not is_lifetime and period_end is not None and period_end > now:
                    days_left = math.ceil((period_end - now).total_seconds() / 86400)
                    if days_left in {3, 7}:
                        end_date_iso = period_end.date().isoformat()
                        dedupe_key = f"sub_expiring:{store_id}:{end_date_iso}:d{days_left}"
                        queued = _queue_deduped_lifecycle_email(
                            db,
                            settings,
                            email_type="subscription_expiring",
                            dedupe_key=dedupe_key,
                            owner_id=owner_id,
                            owner_email=owner_email,
                            store_id=store_id,
                            context={
                                "full_name": owner_name,
                                "store_name": store_name,
                                "plan_label": format_plan_display_name(plan_code),
                                "days_remaining": days_left,
                                "period_end_vn": format_vn_datetime(period_end),
                                "checkout_url": checkout_url,
                            },
                        )
                        if queued:
                            reminders_queued += 1
                        create_notification(
                            db,
                            user_id=owner_id,
                            store_id=store_id,
                            category="billing",
                            severity="warning",
                            title=f"Gói dịch vụ sắp hết hạn ({days_left} ngày)",
                            body=f"Gói {format_plan_display_name(plan_code)} của {store_name} sẽ hết hạn sau {days_left} ngày.",
                            action_url="/app/settings?section=billing",
                            dedupe_key=f"notif:{dedupe_key}",
                            commit=True,
                        )
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            logger.warning(
                "Subscription lifecycle check failed for store_id=%s: %s",
                store_id,
                exc,
            )

    return {
        "orders_expired": orders_expired,
        "subscriptions_expired": subscriptions_expired,
        "reminders_queued": reminders_queued,
    }
