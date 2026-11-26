"""Customer-facing VietQR payment order, PDF receipt, and refund request endpoints."""
from __future__ import annotations

from datetime import datetime, timedelta
import secrets
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import (
    as_utc,
    effective_subscription_status,
    get_app_settings,
    get_current_store,
    require_store_owner,
)
from api.config import Settings
from api.db import get_db
from api.models import (
    PaymentOrder,
    PaymentTransaction,
    RefundRequest,
    Store,
    Subscription,
    SubscriptionPlan,
    User,
    utcnow,
)
from api.schemas import (
    CreatePaymentOrderRequest,
    CreateRefundRequest,
    MarkOrderTransferredRequest,
    PaymentOrderDetailOut,
    PaymentOrderOut,
    RefundRequestOut,
    SubscriptionOut,
)
from api.services.account_security import record_security_event
from api.services.billing_service import (
    build_payment_order_qr,
    compute_projected_period,
    format_plan_display_name,
    generate_order_code,
    get_plan_by_code,
    queue_refund_status_email,
    refresh_order_expiry,
)
from api.services.feature_flags import is_feature_enabled, resolve_effective_plan_code
from api.services.rate_limit import enforce_rate_limit
from api.services.receipt_pdf import render_payment_receipt_pdf, resolve_receipt_number
from api.services.vietqr_service import resolve_bank_bin

router = APIRouter(prefix="/billing", tags=["billing"])


def _get_session_factory(request: Request) -> Any:
    return getattr(request.app.state, "session_factory", None)


def _get_store_subscription(db: Session, store_id: int) -> Subscription:
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store_id))
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy thông tin gói dịch vụ.",
        )
    return sub


def _load_plan_name_map(db: Session) -> dict[str, str]:
    plans = db.scalars(select(SubscriptionPlan)).all()
    return {p.plan_code: p.name for p in plans}


def _resolve_plan_name(plan_code: str, plan_names: dict[str, str] | None = None) -> str:
    clean_code = (plan_code or "").strip().lower()
    if plan_names and clean_code in plan_names:
        return plan_names[clean_code]
    return format_plan_display_name(clean_code)


def _generate_unique_order_code(db: Session, now: datetime) -> str:
    for _ in range(8):
        candidate = generate_order_code(now)
        exists = db.scalar(
            select(PaymentOrder.id).where(PaymentOrder.order_code == candidate)
        )
        if exists is None:
            return candidate
    # Fallback with extra entropy if random collisions ever occurred
    return f"RP{secrets.token_hex(6).upper()}"


def _serialize_payment_order(
    order: PaymentOrder,
    *,
    now: datetime,
    sub: Subscription | None = None,
    linked_tx: PaymentTransaction | None = None,
    plan_names: dict[str, str] | None = None,
    include_qr: bool = False,
) -> PaymentOrderOut:
    expires_at = as_utc(order.expires_at) or now
    remaining_seconds = (
        max(0, int((expires_at - now).total_seconds()))
        if order.status == "pending"
        else 0
    )

    receipt_number: str | None = None
    if linked_tx is not None:
        if linked_tx.status in {"applied", "refunded"}:
            receipt_number = resolve_receipt_number(linked_tx)
        else:
            receipt_number = linked_tx.receipt_number or None

    projected_start: datetime | None = None
    projected_end: datetime | None = None
    if order.status == "paid":
        if linked_tx is not None:
            projected_start = as_utc(linked_tx.period_start)
            projected_end = as_utc(linked_tx.period_end)
    elif sub is not None:
        projected_start, projected_end = compute_projected_period(
            sub,
            int(order.period_days),
            extend_existing=True,
            now_utc=now,
        )

    emv_payload: str | None = None
    qr_svg_data_uri: str | None = None
    if include_qr:
        emv_payload, qr_svg_data_uri = build_payment_order_qr(order)

    return PaymentOrderOut(
        id=order.id,
        order_code=order.order_code,
        store_id=order.store_id,
        plan_code=order.plan_code,
        plan_name=_resolve_plan_name(order.plan_code, plan_names),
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
        projected_period_start=projected_start,
        projected_period_end=projected_end,
        emv_payload=emv_payload,
        qr_svg_data_uri=qr_svg_data_uri,
        created_at=as_utc(order.created_at) or now,
    )


def _load_linked_tx(
    db: Session,
    store_id: int,
    payment_tx_id: int | None,
) -> PaymentTransaction | None:
    if payment_tx_id is None:
        return None
    return db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.id == payment_tx_id,
            PaymentTransaction.store_id == store_id,
        )
    )


@router.post("/orders", response_model=PaymentOrderOut, status_code=status.HTTP_201_CREATED)
def create_payment_order(
    payload: CreatePaymentOrderRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> PaymentOrderOut:
    """Create or reuse a trackable VietQR payment order for the store owner."""
    enforce_rate_limit(
        request,
        bucket="billing_create_order",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn tạo đơn thanh toán quá nhiều lần trong 1 phút. Vui lòng đợi ít giây rồi thử lại.",
    )
    settings = get_app_settings(request)
    now = utcnow()
    sub = _get_store_subscription(db, store.id)
    eff_status = effective_subscription_status(sub)

    # Higher-tier guards (Spec 3.2.3)
    if sub.plan_code == "vip" and eff_status == "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cửa hàng đang sử dụng gói VIP đang hoạt động. Bạn có thể gia hạn sau khi hết hạn VIP hoặc liên hệ hỗ trợ.",
        )
    if (
        payload.plan_code == "starter_monthly"
        and sub.plan_code == "starter_yearly"
        and eff_status == "active"
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cửa hàng đang dùng Gói năm còn hạn — vui lòng chọn gia hạn Gói năm hoặc chờ hết chu kỳ hiện tại.",
        )

    plan = get_plan_by_code(db, settings, payload.plan_code)
    if plan is None or not plan.is_active or not plan.is_public or int(plan.price_vnd) <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Gói dịch vụ không hợp lệ hoặc hiện không khả dụng.",
        )

    plan_names = {plan.plan_code: plan.name}
    clean_idemp = (idempotency_key or "").strip()[:128] or None

    # Idempotency check
    if clean_idemp is not None:
        existing_idemp = db.scalar(
            select(PaymentOrder).where(
                PaymentOrder.store_id == store.id,
                PaymentOrder.idempotency_key == clean_idemp,
            )
        )
        if existing_idemp is not None:
            if refresh_order_expiry(db, existing_idemp, now_utc=now):
                db.commit()
                db.refresh(existing_idemp)
            linked_tx = _load_linked_tx(db, store.id, existing_idemp.payment_tx_id)
            response.status_code = status.HTTP_200_OK
            return _serialize_payment_order(
                existing_idemp,
                now=now,
                sub=sub,
                linked_tx=linked_tx,
                plan_names=_load_plan_name_map(db),
                include_qr=existing_idemp.status in {"pending", "awaiting_review"},
            )

    # Active-order reuse
    if not payload.force_new:
        reuse_cutoff = now + timedelta(minutes=2)
        existing_pending = db.scalar(
            select(PaymentOrder)
            .where(
                PaymentOrder.store_id == store.id,
                PaymentOrder.plan_code == plan.plan_code,
                PaymentOrder.status == "pending",
                PaymentOrder.amount_vnd == int(plan.price_vnd),
                PaymentOrder.expires_at > reuse_cutoff,
            )
            .order_by(PaymentOrder.created_at.desc(), PaymentOrder.id.desc())
        )
        if existing_pending is not None:
            response.status_code = status.HTTP_200_OK
            return _serialize_payment_order(
                existing_pending,
                now=now,
                sub=sub,
                linked_tx=None,
                plan_names=plan_names,
                include_qr=True,
            )
    else:
        db.execute(
            update(PaymentOrder)
            .where(
                PaymentOrder.store_id == store.id,
                PaymentOrder.plan_code == plan.plan_code,
                PaymentOrder.status == "pending",
            )
            .values(status="cancelled", updated_at=now)
        )

    if (
        eff_status == "active"
        and sub.plan_code == "starter_monthly"
        and plan.plan_code == "starter_yearly"
    ):
        order_type = "upgrade_to_yearly"
    elif sub.plan_code in {"starter_monthly", "starter_yearly"}:
        order_type = "renewal"
    else:
        order_type = "new"

    bank_name = settings.vietqr_bank_name
    bank_bin = resolve_bank_bin(settings.vietqr_bank_name, settings.vietqr_bank_bin)
    account_no = settings.vietqr_account_no
    account_name = settings.vietqr_account_name

    order_code = _generate_unique_order_code(db, now)
    transfer_content = f"RP {order_code}"
    ttl_minutes = max(1, int(getattr(settings, "payment_order_ttl_minutes", 30) or 30))
    expires_at = now + timedelta(minutes=ttl_minutes)

    order = PaymentOrder(
        order_code=order_code,
        store_id=store.id,
        user_id=owner.id,
        plan_code=plan.plan_code,
        order_type=order_type,
        amount_vnd=int(plan.price_vnd),
        period_days=int(plan.period_days),
        status="pending",
        bank_name=bank_name,
        bank_bin=bank_bin,
        account_no=account_no,
        account_name=account_name,
        transfer_content=transfer_content,
        idempotency_key=clean_idemp,
        expires_at=expires_at,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if clean_idemp is not None:
            raced = db.scalar(
                select(PaymentOrder).where(
                    PaymentOrder.store_id == store.id,
                    PaymentOrder.idempotency_key == clean_idemp,
                )
            )
            if raced is not None:
                if refresh_order_expiry(db, raced, now_utc=now):
                    db.commit()
                    db.refresh(raced)
                linked_tx = _load_linked_tx(db, store.id, raced.payment_tx_id)
                response.status_code = status.HTTP_200_OK
                return _serialize_payment_order(
                    raced,
                    now=now,
                    sub=sub,
                    linked_tx=linked_tx,
                    plan_names=_load_plan_name_map(db),
                    include_qr=raced.status in {"pending", "awaiting_review"},
                )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Không thể tạo đơn thanh toán do xung đột mã đơn. Vui lòng thử lại.",
        )

    db.refresh(order)
    return _serialize_payment_order(
        order,
        now=now,
        sub=sub,
        linked_tx=None,
        plan_names=plan_names,
        include_qr=True,
    )


@router.get("/orders", response_model=list[PaymentOrderOut])
def list_payment_orders(
    limit: int = Query(default=20, ge=1, le=50),
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[PaymentOrderOut]:
    """List recent VietQR payment orders for the authenticated store (omits QR SVG bytes)."""
    now = utcnow()
    orders = list(
        db.scalars(
            select(PaymentOrder)
            .where(PaymentOrder.store_id == store.id)
            .order_by(PaymentOrder.created_at.desc(), PaymentOrder.id.desc())
            .limit(limit)
        ).all()
    )

    any_expired = False
    for order in orders:
        if refresh_order_expiry(db, order, now_utc=now):
            any_expired = True
    if any_expired:
        db.commit()

    tx_ids = {
        int(order.payment_tx_id)
        for order in orders
        if order.payment_tx_id is not None
    }
    tx_by_id: dict[int, PaymentTransaction] = {}
    if tx_ids:
        tx_rows = db.scalars(
            select(PaymentTransaction).where(
                PaymentTransaction.id.in_(tx_ids),
                PaymentTransaction.store_id == store.id,
            )
        ).all()
        tx_by_id = {int(tx.id): tx for tx in tx_rows}

    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    plan_names = _load_plan_name_map(db)

    return [
        _serialize_payment_order(
            order,
            now=now,
            sub=sub,
            linked_tx=(
                tx_by_id.get(int(order.payment_tx_id))
                if order.payment_tx_id is not None
                else None
            ),
            plan_names=plan_names,
            include_qr=False,
        )
        for order in orders
    ]


@router.get("/orders/{order_code}", response_model=PaymentOrderDetailOut)
def get_payment_order(
    order_code: str,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> PaymentOrderDetailOut:
    """Return live status, VietQR payload (when active), receipt metadata, and store subscription."""
    clean_code = (order_code or "").strip().upper()
    order = db.scalar(
        select(PaymentOrder).where(
            PaymentOrder.order_code == clean_code,
            PaymentOrder.store_id == store.id,
        )
    )
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy đơn thanh toán.",
        )

    now = utcnow()
    if refresh_order_expiry(db, order, now_utc=now):
        db.commit()
        db.refresh(order)

    sub = _get_store_subscription(db, store.id)
    linked_tx = _load_linked_tx(db, store.id, order.payment_tx_id)
    plan_names = _load_plan_name_map(db)

    base = _serialize_payment_order(
        order,
        now=now,
        sub=sub,
        linked_tx=linked_tx,
        plan_names=plan_names,
        include_qr=order.status in {"pending", "awaiting_review"},
    )
    return PaymentOrderDetailOut(
        **base.model_dump(),
        subscription=SubscriptionOut.from_model(sub),
    )


@router.post("/orders/{order_code}/mark-transferred", response_model=PaymentOrderOut)
def mark_order_transferred(
    order_code: str,
    request: Request,
    payload: MarkOrderTransferredRequest = Body(default_factory=MarkOrderTransferredRequest),
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> PaymentOrderOut:
    """Mark a VietQR payment order as awaiting admin review (never activates subscription)."""
    enforce_rate_limit(
        request,
        bucket="billing_mark_transferred",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn thao tác xác nhận chuyển khoản quá nhiều lần. Vui lòng đợi ít giây rồi thử lại.",
    )
    clean_code = (order_code or "").strip().upper()
    order = db.scalar(
        select(PaymentOrder).where(
            PaymentOrder.order_code == clean_code,
            PaymentOrder.store_id == store.id,
        )
    )
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy đơn thanh toán.",
        )

    now = utcnow()
    sub = _get_store_subscription(db, store.id)
    plan_names = _load_plan_name_map(db)

    if order.status == "paid":
        linked_tx = _load_linked_tx(db, store.id, order.payment_tx_id)
        return _serialize_payment_order(
            order,
            now=now,
            sub=sub,
            linked_tx=linked_tx,
            plan_names=plan_names,
            include_qr=False,
        )

    if order.status in {"rejected", "cancelled"} or order.status not in {
        "pending",
        "expired",
        "awaiting_review",
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán này đã bị hủy, từ chối hoặc không thể đánh dấu đã chuyển khoản. Vui lòng tạo đơn mới.",
        )

    cleaned_note = (payload.note or "").strip() or None
    order.status = "awaiting_review"
    if cleaned_note is not None or order.customer_note is None:
        order.customer_note = cleaned_note
    order.updated_at = now
    db.add(order)

    note_suffix = cleaned_note or order.customer_note or order.plan_code
    sub.upgrade_request_note = f"[{order.order_code}] {note_suffix}"
    sub.upgrade_requested_at = now
    sub.upgrade_rejected_reason = None
    sub.upgrade_rejected_at = None
    sub.updated_at = now
    db.add(sub)

    db.commit()
    db.refresh(order)
    return _serialize_payment_order(
        order,
        now=now,
        sub=sub,
        linked_tx=None,
        plan_names=plan_names,
        include_qr=False,
    )


@router.post("/orders/{order_code}/cancel", response_model=PaymentOrderOut)
def cancel_payment_order(
    order_code: str,
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> PaymentOrderOut:
    """Cancel an unpaid pending VietQR payment order scoped to the authenticated store."""
    enforce_rate_limit(
        request,
        bucket="billing_cancel_order",
        subject=f"store:{store.id}",
        limit=20,
        window_seconds=60,
        detail="Bạn thao tác hủy đơn thanh toán quá nhiều lần. Vui lòng đợi ít giây rồi thử lại.",
    )
    clean_code = (order_code or "").strip().upper()
    order = db.scalar(
        select(PaymentOrder).where(
            PaymentOrder.order_code == clean_code,
            PaymentOrder.store_id == store.id,
        )
    )
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy đơn thanh toán.",
        )

    now = utcnow()
    did_expire = refresh_order_expiry(db, order, now_utc=now)
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    plan_names = _load_plan_name_map(db)

    if order.status in {"paid", "awaiting_review", "underpaid"}:
        if did_expire:
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán này đã được ghi nhận hoặc đang chờ đối soát, không thể hủy.",
        )

    if order.status in {"cancelled", "expired"}:
        if did_expire:
            db.commit()
            db.refresh(order)
        return _serialize_payment_order(
            order,
            now=now,
            sub=sub,
            linked_tx=None,
            plan_names=plan_names,
            include_qr=False,
        )

    if order.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn thanh toán này không ở trạng thái chờ thanh toán, không thể hủy.",
        )

    order.status = "cancelled"
    order.updated_at = now
    db.add(order)
    if (
        sub is not None
        and sub.upgrade_request_note
        and sub.upgrade_request_note.startswith(f"[{order.order_code}]")
    ):
        sub.upgrade_request_note = None
        sub.updated_at = now
        db.add(sub)
    db.commit()
    db.refresh(order)

    return _serialize_payment_order(
        order,
        now=now,
        sub=sub,
        linked_tx=None,
        plan_names=plan_names,
        include_qr=False,
    )


@router.get("/payments/{tx_id}/receipt")
def download_payment_receipt(
    tx_id: int,
    request: Request,
    owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> Response:
    """Download an offline Vietnamese Unicode PDF payment receipt for an applied or refunded transaction."""
    enforce_rate_limit(
        request,
        bucket="billing_receipt_pdf",
        subject=f"store:{store.id}",
        limit=20,
        window_seconds=60,
        detail="Bạn tải biên nhận PDF quá nhanh. Vui lòng thử lại sau ít giây.",
    )
    tx = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.id == tx_id,
            PaymentTransaction.store_id == store.id,
        )
    )
    if (
        tx is None
        or tx.status not in {"applied", "refunded"}
        or int(tx.amount_vnd or 0) <= 0
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy biên nhận thanh toán hợp lệ.",
        )

    order_code: str | None = None
    if tx.payment_order_id is not None:
        order_code = db.scalar(
            select(PaymentOrder.order_code).where(
                PaymentOrder.id == tx.payment_order_id,
                PaymentOrder.store_id == store.id,
            )
        )

    plan_names = _load_plan_name_map(db)
    plan_name = _resolve_plan_name(tx.plan_code or "", plan_names)
    receipt_no = resolve_receipt_number(tx)

    pdf_bytes = render_payment_receipt_pdf(
        tx=tx,
        store=store,
        owner=owner,
        plan_name=plan_name,
        order_code=order_code,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="bien-nhan-thanh-toan-{receipt_no}.pdf"'
        },
    )


@router.get("/refund-requests", response_model=list[RefundRequestOut])
def list_refund_requests(
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[RefundRequestOut]:
    """List refund requests submitted by the authenticated store owner, newest first."""
    rows = list(
        db.scalars(
            select(RefundRequest)
            .where(RefundRequest.store_id == store.id)
            .order_by(RefundRequest.created_at.desc(), RefundRequest.id.desc())
        ).all()
    )

    tx_ids = {int(r.payment_tx_id) for r in rows}
    tx_by_id: dict[int, PaymentTransaction] = {}
    if tx_ids:
        tx_rows = db.scalars(
            select(PaymentTransaction).where(
                PaymentTransaction.id.in_(tx_ids),
                PaymentTransaction.store_id == store.id,
            )
        ).all()
        tx_by_id = {int(tx.id): tx for tx in tx_rows}

    result: list[RefundRequestOut] = []
    for row in rows:
        linked_tx = tx_by_id.get(int(row.payment_tx_id))
        receipt_no = resolve_receipt_number(linked_tx) if linked_tx is not None else None
        result.append(
            RefundRequestOut(
                id=row.id,
                store_id=row.store_id,
                payment_tx_id=row.payment_tx_id,
                receipt_number=receipt_no,
                amount_vnd=int(row.amount_vnd),
                reason=row.reason,
                bank_name=row.bank_name,
                bank_account_no=row.bank_account_no,
                bank_account_name=row.bank_account_name,
                status=row.status,
                admin_note=row.admin_note,
                resolved_by=row.resolved_by,
                resolved_at=as_utc(row.resolved_at),
                created_at=as_utc(row.created_at) or row.created_at,
            )
        )
    return result


@router.post(
    "/refund-requests",
    response_model=RefundRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def create_refund_request(
    payload: CreateRefundRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> RefundRequestOut:
    """Submit a refund request for an eligible applied payment transaction within the refund window."""
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    if not is_feature_enabled(
        db,
        "self_serve_refunds",
        store_id=store.id,
        plan_code=resolve_effective_plan_code(sub),
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tính năng tự gửi yêu cầu hoàn tiền hiện đang tạm tắt. Vui lòng gửi yêu cầu hỗ trợ.",
        )

    enforce_rate_limit(
        request,
        bucket="billing_refund_request",
        subject=f"store:{store.id}",
        limit=5,
        window_seconds=600,
        detail="Bạn đã gửi quá nhiều yêu cầu hoàn tiền. Vui lòng thử lại sau ít phút.",
    )

    settings: Settings = get_app_settings(request)
    now = utcnow()

    tx = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.id == payload.payment_tx_id,
            PaymentTransaction.store_id == store.id,
        )
    )
    if tx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy giao dịch thanh toán thuộc cửa hàng này.",
        )
    if tx.status != "applied" or int(tx.amount_vnd or 0) <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chỉ có thể gửi yêu cầu hoàn tiền cho giao dịch đã thanh toán thành công và có số tiền hợp lệ.",
        )

    window_days = max(1, int(getattr(settings, "refund_request_window_days", 14) or 14))
    tx_created = as_utc(tx.created_at)
    if tx_created is not None and (now - tx_created) > timedelta(days=window_days):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Giao dịch này đã quá thời hạn {window_days} ngày để gửi yêu cầu hoàn tiền.",
        )

    existing = db.scalar(
        select(RefundRequest).where(
            RefundRequest.payment_tx_id == tx.id,
            RefundRequest.status.in_(("open", "approved", "refunded")),
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Giao dịch này đã có yêu cầu hoàn tiền đang xử lý hoặc đã được hoàn tiền.",
        )

    refund_req = RefundRequest(
        store_id=store.id,
        user_id=owner.id,
        payment_tx_id=tx.id,
        amount_vnd=int(tx.amount_vnd),
        reason=payload.reason,
        bank_name=payload.bank_name,
        bank_account_no=payload.bank_account_no,
        bank_account_name=payload.bank_account_name,
        status="open",
        created_at=now,
        updated_at=now,
    )
    db.add(refund_req)
    db.flush()

    receipt_no = resolve_receipt_number(tx)
    record_security_event(
        db,
        event_type="refund_requested",
        user_id=owner.id,
        store_id=store.id,
        request=request,
        details={
            "refund_request_id": refund_req.id,
            "payment_tx_id": tx.id,
            "receipt_number": receipt_no,
            "amount_vnd": int(tx.amount_vnd),
            "bank_name": payload.bank_name,
        },
        now_utc=now,
    )
    db.commit()
    db.refresh(refund_req)

    queue_refund_status_email(
        db,
        settings,
        store=store,
        status="open",
        amount_vnd=int(refund_req.amount_vnd),
        receipt_number=receipt_no,
        dedupe_key=f"refund_status:{refund_req.id}:open",
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )

    return RefundRequestOut(
        id=refund_req.id,
        store_id=refund_req.store_id,
        payment_tx_id=refund_req.payment_tx_id,
        receipt_number=receipt_no,
        amount_vnd=int(refund_req.amount_vnd),
        reason=refund_req.reason,
        bank_name=refund_req.bank_name,
        bank_account_no=refund_req.bank_account_no,
        bank_account_name=refund_req.bank_account_name,
        status=refund_req.status,
        admin_note=refund_req.admin_note,
        resolved_by=refund_req.resolved_by,
        resolved_at=as_utc(refund_req.resolved_at),
        created_at=as_utc(refund_req.created_at) or now,
    )
